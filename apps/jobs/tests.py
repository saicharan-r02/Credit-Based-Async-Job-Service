import json
import threading
import time
import uuid
from datetime import timedelta
from unittest.mock import patch
from django.core.management import call_command
from django.db import IntegrityError, close_old_connections
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.jobs.helpers import (
    fail_job_and_refund,
    process_job,
    recover_stale_jobs,
    wait_for_background_workers,
)
from apps.jobs.models import Job, Tenant


class JobAPITests(TransactionTestCase):
    def setUp(self):
        self.tenant_a = Tenant.objects.create(
            name="Tenant A",
            api_key="key-tenant-a",
            credits=5,
        )
        self.tenant_b = Tenant.objects.create(
            name="Tenant B",
            api_key="key-tenant-b",
            credits=5,
        )
        self.client = APIClient()

    def tearDown(self):
        wait_for_background_workers()

    def _post_job(self, client, api_key, idempotency_key, payload):
        headers = {}
        if api_key is not None:
            headers["HTTP_X_API_KEY"] = api_key
        if idempotency_key is not None:
            headers["HTTP_IDEMPOTENCY_KEY"] = idempotency_key
        return client.post(
            "/api/jobs/",
            data=json.dumps({"payload": payload}),
            content_type="application/json",
            **headers,
        )

    def test_auth_required_and_invalid_key_rejected(self):
        resp_missing = self._post_job(self.client, None, "k1", {"task": "pdf"})
        self.assertEqual(resp_missing.status_code, status.HTTP_401_UNAUTHORIZED)

        resp_invalid = self._post_job(self.client, "bad-key", "k1", {"task": "pdf"})
        self.assertEqual(resp_invalid.status_code, status.HTTP_401_UNAUTHORIZED)

        resp_get = self.client.get("/api/jobs/", HTTP_X_API_KEY="bad-key")
        self.assertEqual(resp_get.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_validation_errors(self):
        resp_no_key = self._post_job(self.client, self.tenant_a.api_key, None, {"task": "pdf"})
        self.assertEqual(resp_no_key.status_code, status.HTTP_400_BAD_REQUEST)

        resp_blank_key = self._post_job(self.client, self.tenant_a.api_key, "   ", {"task": "pdf"})
        self.assertEqual(resp_blank_key.status_code, status.HTTP_400_BAD_REQUEST)

        resp_no_payload = self.client.post(
            "/api/jobs/",
            data=json.dumps({}),
            content_type="application/json",
            HTTP_X_API_KEY=self.tenant_a.api_key,
            HTTP_IDEMPOTENCY_KEY="k-missing-payload",
        )
        self.assertEqual(resp_no_payload.status_code, status.HTTP_400_BAD_REQUEST)

        resp_bad_uuid = self.client.get(
            "/api/jobs/not-a-uuid/",
            HTTP_X_API_KEY=self.tenant_a.api_key,
        )
        self.assertEqual(resp_bad_uuid.status_code, status.HTTP_404_NOT_FOUND)

    @patch("apps.jobs.helpers.dispatch_job")
    def test_tenant_isolation(self, mock_dispatch):
        resp_b = self._post_job(
            self.client,
            self.tenant_b.api_key,
            "shared-key",
            {"report": "b-secret"},
        )
        self.assertEqual(resp_b.status_code, status.HTTP_201_CREATED)
        job_b_id = resp_b.data["id"]

        resp_a_get_b = self.client.get(
            f"/api/jobs/{job_b_id}/",
            HTTP_X_API_KEY=self.tenant_a.api_key,
        )
        self.assertEqual(resp_a_get_b.status_code, status.HTTP_404_NOT_FOUND)

        # Idempotency keys are scoped per tenant: Tenant A can reuse "shared-key".
        resp_a = self._post_job(
            self.client,
            self.tenant_a.api_key,
            "shared-key",
            {"report": "a-own"},
        )
        self.assertEqual(resp_a.status_code, status.HTTP_201_CREATED)
        self.assertNotEqual(resp_a.data["id"], job_b_id)

        list_a = self.client.get("/api/jobs/", HTTP_X_API_KEY=self.tenant_a.api_key)
        self.assertEqual(list_a.status_code, status.HTTP_200_OK)
        self.assertEqual([item["id"] for item in list_a.data["results"]], [resp_a.data["id"]])

        resp_missing = self.client.get(
            f"/api/jobs/{uuid.uuid4()}/",
            HTTP_X_API_KEY=self.tenant_a.api_key,
        )
        self.assertEqual(resp_missing.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(mock_dispatch.call_count, 2)

    @patch("apps.jobs.helpers.dispatch_job")
    def test_idempotency_replay_and_conflict(self, mock_dispatch):
        self.tenant_a.credits = 1
        self.tenant_a.save(update_fields=["credits"])

        resp1 = self._post_job(
            self.client,
            self.tenant_a.api_key,
            "idem-1",
            {"b": 2, "a": 1},
        )
        self.assertEqual(resp1.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp1["Idempotency-Replayed"], "false")

        # Credits are now 0, yet an identical retry (different key order) succeeds with 200 OK.
        resp2 = self._post_job(
            self.client,
            self.tenant_a.api_key,
            "idem-1",
            {"a": 1, "b": 2},
        )
        self.assertEqual(resp2.status_code, status.HTTP_200_OK)
        self.assertEqual(resp2["Idempotency-Replayed"], "true")
        self.assertEqual(resp2.data["id"], resp1.data["id"])

        resp3 = self._post_job(
            self.client,
            self.tenant_a.api_key,
            "idem-1",
            {"a": 1, "b": 999},
        )
        self.assertEqual(resp3.status_code, status.HTTP_409_CONFLICT)

        self.tenant_a.refresh_from_db()
        self.assertEqual(self.tenant_a.credits, 0)
        self.assertEqual(Job.objects.filter(tenant=self.tenant_a).count(), 1)
        self.assertEqual(mock_dispatch.call_count, 1)

    @patch("apps.jobs.helpers.dispatch_job")
    def test_concurrency_five_requests_one_credit(self, mock_dispatch):
        self.tenant_a.credits = 1
        self.tenant_a.save(update_fields=["credits"])

        barrier = threading.Barrier(5)
        results = []
        lock = threading.Lock()

        def worker(idx):
            close_old_connections()
            client = APIClient()
            try:
                barrier.wait(timeout=5)
                resp = self._post_job(
                    client,
                    self.tenant_a.api_key,
                    f"concurrent-key-{idx}",
                    {"index": idx},
                )
                with lock:
                    results.append((resp.status_code, resp.data))
            finally:
                close_old_connections()

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)

        status_codes = sorted(code for code, _ in results)
        self.assertEqual(status_codes, [201, 402, 402, 402, 402])

        self.tenant_a.refresh_from_db()
        self.assertEqual(self.tenant_a.credits, 0)
        self.assertEqual(Job.objects.filter(tenant=self.tenant_a).count(), 1)
        self.assertEqual(mock_dispatch.call_count, 1)

    @patch("apps.jobs.helpers.dispatch_job")
    def test_idempotency_race_same_key_same_payload(self, mock_dispatch):
        barrier = threading.Barrier(5)
        results = []
        lock = threading.Lock()

        def worker():
            close_old_connections()
            client = APIClient()
            try:
                barrier.wait(timeout=5)
                resp = self._post_job(
                    client,
                    self.tenant_a.api_key,
                    "race-same-key",
                    {"type": "pdf_report", "year": 2026},
                )
                with lock:
                    results.append((resp.status_code, resp.data.get("id")))
            finally:
                close_old_connections()

        threads = [threading.Thread(target=worker) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)

        status_codes = sorted(code for code, _ in results)
        job_ids = {jid for _, jid in results}
        self.assertEqual(status_codes, [200, 200, 200, 200, 201])
        self.assertEqual(len(job_ids), 1)

        self.tenant_a.refresh_from_db()
        self.assertEqual(self.tenant_a.credits, 4)
        self.assertEqual(Job.objects.filter(tenant=self.tenant_a).count(), 1)
        self.assertEqual(mock_dispatch.call_count, 1)

    @patch("apps.jobs.helpers.dispatch_job")
    def test_idempotency_race_same_key_different_payload(self, mock_dispatch):
        barrier = threading.Barrier(2)
        results = []
        lock = threading.Lock()

        def worker(payload):
            close_old_connections()
            client = APIClient()
            try:
                barrier.wait(timeout=5)
                resp = self._post_job(
                    client,
                    self.tenant_a.api_key,
                    "race-conflict-key",
                    payload,
                )
                with lock:
                    results.append(resp.status_code)
            finally:
                close_old_connections()

        t1 = threading.Thread(target=worker, args=({"v": 1},))
        t2 = threading.Thread(target=worker, args=({"v": 2},))
        t1.start()
        t2.start()
        t1.join(timeout=15)
        t2.join(timeout=15)

        self.assertEqual(sorted(results), [201, 409])
        self.tenant_a.refresh_from_db()
        self.assertEqual(self.tenant_a.credits, 4)
        self.assertEqual(Job.objects.filter(tenant=self.tenant_a).count(), 1)
        self.assertEqual(mock_dispatch.call_count, 1)

    @override_settings(
        JOB_EXECUTION_BACKEND="thread",
        JOB_MOCK_SLEEP_SECONDS=0.4,
        JOB_MOCK_FAILURE_RATE=0.0,
    )
    def test_async_submission_returns_immediately_and_completes(self):
        start = time.monotonic()
        resp = self._post_job(
            self.client,
            self.tenant_a.api_key,
            "async-ok-1",
            {"report": "quarterly"},
        )
        elapsed = time.monotonic() - start

        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        self.assertEqual(resp.data["status"], Job.STATUS_CHOICES.PENDING)
        self.assertLess(elapsed, 0.35, "POST /api/jobs/ must return immediately without blocking on worker.")

        job_id = resp.data["id"]
        wait_for_background_workers()

        status_resp = self.client.get(
            f"/api/jobs/{job_id}/",
            HTTP_X_API_KEY=self.tenant_a.api_key,
        )
        self.assertEqual(status_resp.status_code, status.HTTP_200_OK)
        self.assertEqual(status_resp.data["status"], Job.STATUS_CHOICES.COMPLETED)
        self.assertIsNotNone(status_resp.data["result"])
        self.assertFalse(status_resp.data["credit_refunded"])

        self.tenant_a.refresh_from_db()
        self.assertEqual(self.tenant_a.credits, 4)

    @override_settings(
        JOB_MOCK_SLEEP_SECONDS=0.0,
        JOB_MOCK_FAILURE_RATE=1.0,
    )
    @patch("apps.jobs.helpers.dispatch_job")
    def test_failed_job_refunds_credit_exactly_once_under_race(self, _mock_dispatch):
        self.tenant_a.credits = 1
        self.tenant_a.save(update_fields=["credits"])

        resp = self._post_job(
            self.client,
            self.tenant_a.api_key,
            "fail-refund-1",
            {"task": "pdf"},
        )
        self.assertEqual(resp.status_code, status.HTTP_201_CREATED)
        job_id = resp.data["id"]

        self.tenant_a.refresh_from_db()
        self.assertEqual(self.tenant_a.credits, 0)

        final_status = process_job(job_id)
        self.assertEqual(final_status, Job.STATUS_CHOICES.FAILED)

        self.tenant_a.refresh_from_db()
        self.assertEqual(self.tenant_a.credits, 1)

        self.assertIsNone(process_job(job_id))
        barrier = threading.Barrier(5)
        outcomes = []
        lock = threading.Lock()

        def try_refund():
            close_old_connections()
            try:
                barrier.wait(timeout=5)
                refunded = fail_job_and_refund(job_id, "duplicate failure")
                with lock:
                    outcomes.append(refunded)
            finally:
                close_old_connections()

        threads = [threading.Thread(target=try_refund) for _ in range(5)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=15)

        self.assertFalse(any(outcomes))
        self.tenant_a.refresh_from_db()
        self.assertEqual(self.tenant_a.credits, 1)

        job = Job.objects.get(pk=job_id)
        self.assertEqual(job.status, Job.STATUS_CHOICES.FAILED)
        self.assertTrue(job.credit_refunded)

    def test_db_check_constraint_prevents_negative_credits(self):
        with self.assertRaises(IntegrityError):
            Tenant.objects.filter(pk=self.tenant_a.pk).update(credits=-1)

    @patch("apps.jobs.helpers.dispatch_job")
    def test_recover_stale_jobs_requeues_and_refunds(self, mock_dispatch):
        stale_time = timezone.now() - timedelta(minutes=10)
        requeue_job = Job.objects.create(
            tenant=self.tenant_a,
            idempotency_key="stale-requeue",
            payload={"x": 1},
            status=Job.STATUS_CHOICES.PROCESSING,
            attempts=1,
            started_at=stale_time,
        )
        exhausted_job = Job.objects.create(
            tenant=self.tenant_a,
            idempotency_key="stale-exhausted",
            payload={"x": 2},
            status=Job.STATUS_CHOICES.PROCESSING,
            attempts=3,
            started_at=stale_time,
        )

        stats = recover_stale_jobs(timeout_seconds=60, max_attempts=3)
        self.assertEqual(stats, {"requeued": 1, "failed_and_refunded": 1})

        requeue_job.refresh_from_db()
        exhausted_job.refresh_from_db()
        self.tenant_a.refresh_from_db()

        self.assertEqual(requeue_job.status, Job.STATUS_CHOICES.PENDING)
        self.assertEqual(exhausted_job.status, Job.STATUS_CHOICES.FAILED)
        self.assertTrue(exhausted_job.credit_refunded)
        self.assertEqual(self.tenant_a.credits, 6)
        mock_dispatch.assert_called_once_with(str(requeue_job.id))

    def test_seed_tenants_command_is_idempotent(self):
        call_command("seed_tenants")
        call_command("seed_tenants")
        self.assertEqual(
            Tenant.objects.filter(api_key__in=["acme-test-key-123", "globex-test-key-456"]).count(),
            2,
        )

    @override_settings(JOB_STALE_TIMEOUT_SECONDS=60)
    def test_recovery_redispatches_only_old_pending_jobs(self):
        old = Job.objects.create(
            tenant=self.tenant_a, idempotency_key="old", payload={}, payload_hash="x",
        )
        Job.objects.create(
            tenant=self.tenant_a, idempotency_key="new", payload={}, payload_hash="x",
        )
        Job.objects.filter(pk=old.pk).update(modified=timezone.now() - timedelta(minutes=5))

        with patch("apps.jobs.helpers.dispatch_job") as dispatch:
            recover_stale_jobs()

        dispatch.assert_called_once_with(str(old.pk))