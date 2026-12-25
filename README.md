# Credit-Based Async Job Service

A Django REST API where tenants submit background jobs. Each new job costs 1 credit, retries are idempotent, and failed jobs are refunded once.

## Quick start

Uses SQLite and an in-process thread pool, so no other services are needed.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1    # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_tenants
python manage.py runserver
```

| Tenant | API key | Credits |
|---|---|---|
| Acme Corp | `acme-test-key-123` | 10 |
| Globex Inc | `globex-test-key-456` | 1 |

These are demo keys. Reset balances with `python manage.py seed_tenants --reset`. For the admin panel at `/admin/`, run `python manage.py createsuperuser`.

## Tests

```powershell
python manage.py test apps.jobs
```

The required test (5 concurrent requests, 1 credit):

```powershell
python manage.py test apps.jobs.tests.JobAPITests.test_concurrency_five_requests_one_credit
```

## API

Every request needs `X-API-Key`. Submitting also needs `Idempotency-Key`.

```powershell
$headers = @{"X-API-Key"="acme-test-key-123"; "Idempotency-Key"="report-1"}
$job = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/jobs/ -Headers $headers -ContentType "application/json" -Body '{"payload":{"type":"pdf_report"}}'
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/jobs/$($job.id)/" -Headers @{"X-API-Key"="acme-test-key-123"}
```

| Endpoint | Purpose |
|---|---|
| `POST /api/jobs/` | Submit a job |
| `GET /api/jobs/<job_id>/` | Status and result |
| `GET /api/jobs/` | List your own jobs |

| Status | Meaning |
|---|---|
| 201 | Job created |
| 200 | Same key and payload: original job returned |
| 409 | Same key, different payload |
| 402 | Not enough credits |
| 400 | Missing or invalid input |
| 401 | Missing or wrong API key |
| 404 | Job not found, or owned by another tenant |

## How it works, end to end

### 1. Tenants are seeded with credits

![Seeded tenants](docs/screenshots/tenants.png)

### 2. A job is submitted and processed

```text
POST /api/jobs/       -> 201  status=PENDING
GET  /api/jobs/{id}/  -> 200  status=COMPLETED  attempts=1
```

### 3. Retries are safe and tenants are isolated

```text
Same key, same payload      -> 200  same job
Same key, different payload -> 409
Wrong API key               -> 401
Another tenant's job        -> 404
```

### 4. Five requests, one credit

```text
HTTP status codes: [201, 402, 402, 402, 402]
Credits left: 0
```

### 5. A failed job is refunded

![Completed and refunded failed job](docs/screenshots/jobs.png)

### 6. Credits cannot be negative

![Admin rejecting -1 credits](docs/screenshots/negative-credits.png)

### 7. Tests

```text
Ran 13 tests
OK
```

## PostgreSQL, Redis and Celery

Start PostgreSQL (database, user and password `job_service`) and Redis. Set these in each terminal:

```powershell
$env:POSTGRES_DB = "job_service"
$env:JOB_EXECUTION_BACKEND = "celery"
```

Then run one command per terminal:

```powershell
python manage.py migrate; python manage.py seed_tenants; python manage.py runserver
celery -A job_service.celery worker -l INFO -Q celery_job_service --pool=solo
celery -A job_service.celery beat -l INFO
```

## Recovery

Celery Beat recovers stuck jobs every 30 seconds. In thread mode, run:

```powershell
python manage.py recover_stale_jobs --timeout 60 --max-attempts 3
```

## Notes

SQLite ignores `select_for_update`, so local mode also uses a process lock. PostgreSQL uses real row locks. See `DESIGN.md`.