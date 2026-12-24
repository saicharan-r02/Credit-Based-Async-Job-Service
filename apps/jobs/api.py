from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.jobs import filters, helpers, models, serializers
from apps.jobs.api_permissions import HasValidTenantAPIKey
from apps.jobs.authentication import TenantAPIKeyAuthentication
from apps.jobs.exceptions import (
    ConflictAPIException,
    IdempotencyConflictError,
    InsufficientCreditsError,
    PaymentRequiredAPIException
)
from job_service.api import BaseRetrieveListCreateViewSet

class JobViewSet(BaseRetrieveListCreateViewSet):
    queryset=models.Job.objects.all()
    serializer_class=serializers.JobSerializer
    filter_class=filters.JobFilterSet
    authentication_classes=(TenantAPIKeyAuthentication,)
    permission_classes=(HasValidTenantAPIKey,)
    lookup_value_regex=r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
    ordering_fields=("created_at","status")
    search_fields=("idempotency_key","status")

    def get_queryset(self):
        return (
            models.Job.objects.filter(tenant=self.request.tenant)
            .select_related("tenant")
            .order_by("-created_at")
        )

    def create(self, request,*args,**kwargs):
        idempotency_key=(
            request.headers.get("Idempotency-Key")
            or request.META.get("HTTP_IDEMPOTENCY_KEY")
        )
        if not idempotency_key or not idempotency_key.strip():
            raise ValidationError(
                {"detail": "Idempotency-Key header is required."},
            )
        idempotency_key=idempotency_key.strip()
        if len(idempotency_key) > 255:
            raise ValidationError(
                {"detail": "Idempotency-Key must be at most 255 characters."},
            )

        input_serializer=serializers.JobCreateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)

        try:
            job,created=helpers.submit_job(
                tenant=request.tenant,
                idempotency_key=idempotency_key,
                payload=input_serializer.validated_data["payload"]
            )
        except IdempotencyConflictError as exc:
            raise ConflictAPIException(detail=exc.message)
        except InsufficientCreditsError as exc:
            raise PaymentRequiredAPIException(detail=exc.message)

        output_serializer=self.get_serializer(job)
        http_status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
        headers={"Idempotency-Replayed": "false" if created else "true"}
        return Response(output_serializer.data,status=http_status,headers=headers)