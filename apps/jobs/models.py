import uuid

import django
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone
from model_utils import Choices

from job_service.fields import SanitisedCharField
from job_service.helpers import generate_api_key
from job_service.models import BaseModel


def _check_constraint(expression: Q, name: str) -> models.CheckConstraint:
    if django.VERSION >= (5, 1):
        return models.CheckConstraint(condition=expression, name=name)
    return models.CheckConstraint(check=expression, name=name)


class Tenant(BaseModel):
    """Organization that owns credits and submits background jobs."""

    name = SanitisedCharField(max_length=255)
    api_key = SanitisedCharField(
        max_length=128,
        unique=True,
        db_index=True,
        default=generate_api_key,
    )
    credits = models.IntegerField(
        default=0,
        validators=[MinValueValidator(0)],
    )

    class Meta:
        ordering = ("id",)
        constraints = [
            _check_constraint(
                Q(credits__gte=0),
                name="tenant_credits_non_negative",
            ),
        ]

    def __str__(self):
        return f"{self.name} (credits={self.credits})"


class Job(BaseModel):
    """Asynchronous tenant job backed by atomic credit deduction and idempotency."""

    STATUS_CHOICES = Choices(
        ("PENDING", "PENDING"),
        ("PROCESSING", "PROCESSING"),
        ("COMPLETED", "COMPLETED"),
        ("FAILED", "FAILED"),
    )

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name="jobs",
        related_query_name="job",
    )
    idempotency_key = SanitisedCharField(max_length=255)
    payload = models.JSONField(default=dict, blank=True)
    payload_hash = models.CharField(max_length=64, editable=False, blank=True)
    status = SanitisedCharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_CHOICES.PENDING,
        db_index=True,
    )
    result = models.JSONField(null=True, blank=True)
    error_message = models.TextField(null=True, blank=True)
    credit_refunded = models.BooleanField(default=False)
    attempts = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(
        default=timezone.now,
        editable=False,
        db_index=True,
    )

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "idempotency_key"],
                name="unique_tenant_idempotency_key",
            ),
        ]
        indexes = [
            models.Index(fields=["tenant", "created_at"]),
            models.Index(fields=["status", "started_at"]),
        ]

    def pre_save_populate(self):
        if not self.payload_hash:
            from apps.jobs.helpers import hash_payload

            self.payload_hash = hash_payload(self.payload)

    def __str__(self):
        return f"Job({self.id}) [{self.status}] - {self.tenant.name}"
