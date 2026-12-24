from celery import shared_task
from apps.jobs.helpers import process_job, recover_stale_jobs

@shared_task(bind=True, max_retries=0)
def process_job_task(self, job_id: str):
    return process_job(job_id)

@shared_task
def recover_stale_jobs_task():
    """Periodic reaper task to recover jobs stuck in PROCESSING."""
    return recover_stale_jobs()