import os
from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "job_service.settings")
app=Celery("job_service")
app.config_from_object("job_service.settings:CELERY_SETTINGS")
app.autodiscover_tasks()