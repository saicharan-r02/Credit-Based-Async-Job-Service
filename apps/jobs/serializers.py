from rest_framework import serializers
from apps.jobs import models
from job_service.serializer import BaseSerializer

class TenantSerializer(BaseSerializer):
    class Meta:
        model = models.Tenant
        fields = (
            "id",
            "name",
            "credits",
            "created",
            "modified"
        )
        read_only_fields=fields

class JobCreateSerializer(serializers.Serializer):
    payload = serializers.JSONField(required=True, allow_null=False)

class JobSerializer(BaseSerializer):
    tenant_name = serializers.CharField(source="tenant.name", read_only=True)
    class Meta:
        model=models.Job
        fields=(
            "id",
            "tenant",
            "tenant_name",
            "idempotency_key",
            "payload",
            "status",
            "result",
            "error_message",
            "credit_refunded",
            "attempts",
            "created_at",
            "started_at",
            "completed_at",
            "modified"
        )
        read_only_fields=fields