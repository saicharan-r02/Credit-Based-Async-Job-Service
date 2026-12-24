# Design Notes

## 1. Concurrency (Preventing Negative Credits)
When a `POST /api/jobs/` comes in, `submit_job()` in `apps/jobs/helpers.py` first checks if `(tenant, idempotency_key)` already exists. If it does, it returns early without opening a transaction or locking anything.

For a new submission, it runs inside `_write_transaction()` (`transaction.atomic()` on Postgres, plus a threading `RLock` on SQLite because SQLite ignores `SELECT ... FOR UPDATE`) with three layers to stop credits going negative:
1. It locks the tenant row with `Tenant.objects.select_for_update().get(pk=tenant.id)`, so two requests for the same tenant have to go one at a time.
2. It checks and subtracts in one query: `Tenant.objects.filter(pk=tenant.id, credits__gte=credit_cost).update(credits=F("credits") - credit_cost, ...)`. If 0 rows changed, there aren't enough credits and the API returns `402`.
3. There's a DB check constraint (`tenant_credits_non_negative`, `credits >= 0`) on `Tenant`, so even a raw update can't push the balance below zero.

## 2. Idempotency Race
`Job` has a unique constraint (`unique_tenant_idempotency_key`) on `(tenant, idempotency_key)`.

If two requests with the same key show up at the same time and both miss that first lookup, they still hit the tenant row lock in `_write_transaction()`. One goes through, charges 1 credit, creates the job, and commits. When the second one gets the lock, it checks for the job again, finds it, skips charging, and returns the original job (`200 OK` if the payload hash matches, or `409 Conflict` if the payload is different).

Even if a race somehow got past the lock, the unique constraint raises `IntegrityError` (or `ValidationError` from `full_clean()`), which rolls back the transaction including the credit debit, and then we just return the winning job.

## 3. Crash Recovery (Jobs Stuck in `PROCESSING`)
With Celery running, Celery Beat calls `recover_stale_jobs_task` every 30 seconds (locally you can run `python manage.py recover_stale_jobs`). It looks back past a 60-second cutoff for two cases:
- `PENDING` jobs whose `modified` time is older than 60s get dispatched again (for example, if the server died between committing the row and handing it off to the worker).
- `PROCESSING` jobs whose `started_at` is older than 60s are treated as stuck. If `attempts < 3`, the job is reset to `PENDING`, `started_at` is cleared, and it gets queued again after commit. Once it hits 3 attempts, `fail_job_and_refund()` marks it `FAILED` and gives the credit back.

The refund can only happen once because the update checks `credit_refunded=False` and excludes `COMPLETED` jobs inside the same transaction, and only adds the credit back if that update actually changed a row. One limitation here is there's no heartbeat while a job is running, so a healthy job that just takes longer than 60 seconds can get picked up and run twice.
