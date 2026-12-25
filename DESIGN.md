# Design Notes

## 1. Concurrency (Preventing Negative Credits)
Every new `POST /api/jobs/` runs inside `transaction.atomic()` with three guards in `apps/jobs/helpers.py`:
1. `Tenant.objects.select_for_update().get(pk=tenant.id)` locks the tenant row so concurrent requests wait in line.
2. `Tenant.objects.filter(pk=tenant.id, credits__gte=1).update(credits=F("credits") - 1)` checks and deducts atomically; 0 updated rows returns `402 Payment Required`.
3. A `CHECK (credits >= 0)` constraint (`tenant_credits_non_negative`) blocks negative balances at the database level.

## 2. Idempotency Race
`Job` enforces a unique constraint on `(tenant, idempotency_key)`. If two identical requests arrive together, the tenant row lock lets one commit first. The second re-checks inside the lock, skips charging another credit, and returns the original job (`200 OK`, or `409 Conflict` if the payload hash differs). Even without the lock, the unique constraint raises `IntegrityError`, rolls back the debit, and returns the winning row.

## 3. Crash Recovery (Jobs Stuck in `PROCESSING`)
In production, Celery Beat runs `recover_stale_jobs_task` every 30 seconds (locally, run `manage.py recover_stale_jobs`). It re-dispatches `PENDING` jobs untouched for over 60 seconds and reclaims `PROCESSING` jobs older than 60 seconds. Under 3 attempts, they reset to `PENDING` and re-queue; at 3 attempts, `fail_job_and_refund()` marks them `FAILED` and refunds 1 credit once via a conditional `UPDATE`. Without a heartbeat, a healthy job taking over 60 seconds can run twice.
