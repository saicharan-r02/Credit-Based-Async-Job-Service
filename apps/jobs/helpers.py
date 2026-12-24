import hashlib
import json
import logging
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError,OperationalError,close_old_connections,connection,transaction
from django.db.models import F
from django.utils import timezone

from apps.jobs.exceptions import IdempotencyConflictError, InsufficientCreditsError
from apps.jobs.models import Job, Tenant
from async_tasks import enqueue_task

logger=logging.getLogger(__name__)

# Process-local lock used strictly on SQLite (where SELECT ... FOR UPDATE is a no-op).
# On PostgreSQL this lock is bypassed completely in favor of database row locks.
_sqlite_write_lock = threading.RLock()
_executor_lock = threading.Lock()
_executor: ThreadPoolExecutor | None = None


def _get_executor() -> ThreadPoolExecutor:
    global _executor
    if _executor is None:
        with _executor_lock:
            if _executor is None:
                _executor = ThreadPoolExecutor(
                    max_workers=settings.JOB_WORKER_MAX_WORKERS,
                    thread_name_prefix="job-worker"
                )
    return _executor

def wait_for_background_workers(timeout: float = 10.0) -> None:
    """Wait until currently queued thread-pool jobs finish (used in tests)."""
    global _executor
    with _executor_lock:
        executor = _executor
        _executor = None
    if executor is not None:
        executor.shutdown(wait=True)

@contextmanager
def _write_transaction():
    """
    PostgreSQL: relies on row-level locks via SELECT ... FOR UPDATE inside transaction.atomic().
    SQLite: serializes in-process writes because SQLite ignores SELECT ... FOR UPDATE.
    """
    if connection.vendor == "sqlite":
        with _sqlite_write_lock:
            with transaction.atomic():
                yield
    else:
        with transaction.atomic():
            yield

def _retry_on_sqlite_lock(func):
    max_retries = 10 if connection.vendor == "sqlite" else 1
    for attempt in range(max_retries):
        try:
            return func()
        except OperationalError as exc:
            msg = str(exc).lower()
            if (
                connection.vendor == "sqlite"
                and ("locked" in msg or "busy" in msg)
                and attempt < max_retries-1
            ):
                time.sleep(0.02*(attempt+1))
                continue
            raise

def canonicalize_payload(payload) -> str:
    return json.dumps(payload,sort_keys=True,separators=(",",":"),ensure_ascii=False)

def hash_payload(payload) -> str:
    return hashlib.sha256(canonicalize_payload(payload).encode("utf-8")).hexdigest()

def _resolve_existing_job(existing: Job, payload_hash: str) -> tuple[Job, bool]:
    if existing.payload_hash != payload_hash:
        raise IdempotencyConflictError()
    return existing, False

def _is_unique_idempotency_validation_error(exc: DjangoValidationError, tenant_id, idempotency_key: str) -> bool:
    return Job.objects.filter(tenant_id=tenant_id,idempotency_key=idempotency_key).exists()

def submit_job(tenant: Tenant,idempotency_key: str,payload) -> tuple[Job, bool]:
    """
    Atomically verify idempotency, deduct 1 credit, create a PENDING Job, and schedule
    background processing strictly after commit.
    Returns (job, created):
      - created=True  -> new job created (HTTP 201)
      - created=False -> idempotent replay of original job (HTTP 200)
    Raises:
      - IdempotencyConflictError (HTTP 409) when key is reused with a different payload
      - InsufficientCreditsError (HTTP 402) when tenant has fewer than JOB_CREDIT_COST credits
    """
    credit_cost=settings.JOB_CREDIT_COST
    payload_hash=hash_payload(payload)

    existing=Job.objects.filter(
        tenant_id=tenant.id,
        idempotency_key=idempotency_key
    ).first()
    if existing is not None:
        return _resolve_existing_job(existing,payload_hash)

    def _create_atomic():
        try:
            with _write_transaction():
                locked_tenant = Tenant.objects.select_for_update().get(pk=tenant.id)
                existing_locked = Job.objects.filter(
                    tenant_id=locked_tenant.id,
                    idempotency_key=idempotency_key
                ).first()
                if existing_locked is not None:
                    return _resolve_existing_job(existing_locked,payload_hash)
                debited=Tenant.objects.filter(
                    pk=locked_tenant.id,
                    credits__gte=credit_cost
                ).update(
                    credits=F("credits")-credit_cost,
                    modified=timezone.now()
                )
                if debited==0:
                    raise InsufficientCreditsError()
                job = Job.objects.create(
                    tenant=locked_tenant,
                    idempotency_key=idempotency_key,
                    payload=payload,
                    payload_hash=payload_hash,
                    status=Job.STATUS_CHOICES.PENDING
                )

                job_id=str(job.id)
                transaction.on_commit(lambda: dispatch_job(job_id), robust=True)
                return job,True
        except IntegrityError:
            winner=Job.objects.filter(
                tenant_id=tenant.id,
                idempotency_key=idempotency_key
            ).first()
            if winner is None:
                raise
            return _resolve_existing_job(winner,payload_hash)
        except DjangoValidationError as exc:
            if not _is_unique_idempotency_validation_error(exc,tenant.id,idempotency_key):
                raise
            winner = Job.objects.filter(
                tenant_id=tenant.id,
                idempotency_key=idempotency_key
            ).first()
            if winner is None:
                raise
            return _resolve_existing_job(winner,payload_hash)

    return _retry_on_sqlite_lock(_create_atomic)

def _run_job_in_worker(job_id: str) -> None:
    close_old_connections()
    try:
        process_job(job_id)
    except Exception:
        logger.exception("Unhandled error in background worker thread for job %s",job_id)
    finally:
        close_old_connections()

def dispatch_job(job_id: str) -> None:
    backend=getattr(settings,"JOB_EXECUTION_BACKEND","thread").lower()
    if backend=="celery":
        from apps.jobs.tasks import process_job_task

        enqueue_task(process_job_task, str(job_id))
        logger.info("Dispatched job %s to Celery queue %s",job_id,settings.CELERY_MAIN_QUEUE)
    else:
        _get_executor().submit(_run_job_in_worker,str(job_id))
        logger.info("Dispatched job %s to local thread pool",job_id)

def run_mock_processor(job: Job) -> dict:
    sleep_seconds=getattr(settings, "JOB_MOCK_SLEEP_SECONDS",1.0)
    failure_rate=getattr(settings, "JOB_MOCK_FAILURE_RATE",0.25)

    if sleep_seconds>0:
        time.sleep(sleep_seconds)

    if failure_rate>0 and random.random()<failure_rate:
        raise RuntimeError("Mock processor failed while generating job output.")

    return {
        "message": "Job processed successfully",
        "job_id": str(job.id),
        "payload_echo": job.payload,
        "processed_at": timezone.now().isoformat()
    }

def fail_job_and_refund(job_id, error_message: str) -> bool:
    """
    Atomically mark a non-completed job as FAILED and refund 1 credit exactly once.
    Returns True if this call issued the refund, False if already refunded or completed.
    """
    credit_cost=settings.JOB_CREDIT_COST

    def _refund_atomic():
        with _write_transaction():
            job=Job.objects.filter(pk=job_id).values("id","tenant_id").first()
            if job is None:
                return False

            now=timezone.now()
            marked=(
                Job.objects.filter(
                    pk=job_id,
                    credit_refunded=False
                )
                .exclude(status=Job.STATUS_CHOICES.COMPLETED)
                .update(
                    status=Job.STATUS_CHOICES.FAILED,
                    error_message=error_message,
                    result={"error": error_message},
                    credit_refunded=True,
                    completed_at=now,
                    modified=now
                )
            )
            if marked==0:
                return False

            Tenant.objects.filter(pk=job["tenant_id"]).update(
                credits=F("credits")+credit_cost,
                modified=now
            )
            return True

    return _retry_on_sqlite_lock(_refund_atomic)

def process_job(job_id: str) -> str | None:
    """
    Claim a PENDING job atomically, execute the mock processor, and transition to
    COMPLETED or FAILED (with atomic exact-once credit refund on failure).
    """
    def _claim_atomic():
        with _write_transaction():
            now=timezone.now()
            claimed=Job.objects.filter(
                pk=job_id,
                status=Job.STATUS_CHOICES.PENDING
            ).update(
                status=Job.STATUS_CHOICES.PROCESSING,
                attempts=F("attempts")+1,
                started_at=now,
                modified=now
            )
            if claimed==0:
                return None
            return Job.objects.select_related("tenant").get(pk=job_id)

    job=_retry_on_sqlite_lock(_claim_atomic)
    if job is None:
        logger.info("Skipping job %s: already claimed or does not exist",job_id)
        return None
    try:
        result=run_mock_processor(job)
    except Exception as exc:
        logger.warning("Job %s failed: %s",job_id, exc)
        refunded=fail_job_and_refund(job_id,str(exc))
        logger.info("Job %s marked FAILED (credit_refunded=%s)",job_id,refunded)
        return Job.STATUS_CHOICES.FAILED

    def _complete_atomic():
        with _write_transaction():
            now=timezone.now()
            Job.objects.filter(
                pk=job_id,
                status=Job.STATUS_CHOICES.PROCESSING
            ).update(
                status=Job.STATUS_CHOICES.COMPLETED,
                result=result,
                error_message=None,
                completed_at=now,
                modified=now
            )

    _retry_on_sqlite_lock(_complete_atomic)
    logger.info("Job %s marked COMPLETED",job_id)
    return Job.STATUS_CHOICES.COMPLETED

def recover_stale_jobs(timeout_seconds: int | None = None,max_attempts: int | None = None) -> dict[str, int]:
    """
    Reclaim jobs stuck in PROCESSING beyond the lease timeout.
    Re-queues jobs under max_attempts; fails and refunds jobs that exhausted retries.
    """
    timeout_seconds=(
        settings.JOB_STALE_TIMEOUT_SECONDS
        if timeout_seconds is None
        else timeout_seconds
    )
    max_attempts=(
        settings.JOB_MAX_ATTEMPTS if max_attempts is None else max_attempts
    )
    cutoff=timezone.now()-timedelta(seconds=timeout_seconds)

    stale_ids=list(
        Job.objects.filter(
            status=Job.STATUS_CHOICES.PROCESSING,
            started_at__lt=cutoff,
        ).values_list("id","attempts")
    )

    stuck_pending=list(
        Job.objects.filter(
            status=Job.STATUS_CHOICES.PENDING,
            modified__lt=cutoff,
        ).values_list("id",flat=True)
    )

    requeued=0
    failed=0

    for job_id in stuck_pending:
        dispatch_job(str(job_id))
        requeued+=1

    for job_id,attempts in stale_ids:
        if attempts>=max_attempts:
            if fail_job_and_refund(
                job_id,
                f"Worker timed out after {attempts} attempt(s)."
            ):
                failed+=1
            continue

        def _requeue():
            with _write_transaction():
                updated = Job.objects.filter(
                    pk=job_id,
                    status=Job.STATUS_CHOICES.PROCESSING,
                    started_at__lt=cutoff
                ).update(
                    status=Job.STATUS_CHOICES.PENDING,
                    started_at=None,
                    modified=timezone.now()
                )
                if updated==1:
                    transaction.on_commit(lambda jid=str(job_id): dispatch_job(jid))
                return updated

        if _retry_on_sqlite_lock(_requeue)==1:
            requeued+=1
    return {"requeued": requeued,"failed_and_refunded": failed}