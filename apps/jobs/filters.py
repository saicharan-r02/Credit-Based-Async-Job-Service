from apps.jobs import models
from job_service.filters import BaseFilterSet

class JobFilterSet(BaseFilterSet):
    class Meta:
        model=models.Job
        fields={
            "id": ["exact"],
            "status": ["exact","in"],
            "idempotency_key": ["exact","icontains"]
        }