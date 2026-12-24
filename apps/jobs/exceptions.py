from rest_framework import status
from rest_framework.exceptions import APIException
from job_service.exceptions import ServiceBaseException

class MissingIdempotencyKeyError(ServiceBaseException):
    message="Idempotency-Key header is required."

class InsufficientCreditsError(ServiceBaseException):
    message="Insufficient credits to submit a job."

class IdempotencyConflictError(ServiceBaseException):
    message="Idempotency-Key was already used with a different payload."

class PaymentRequiredAPIException(APIException):
    status_code=status.HTTP_402_PAYMENT_REQUIRED
    default_detail="Insufficient credits to submit a job."
    default_code="insufficient_credits"

class ConflictAPIException(APIException):
    status_code=status.HTTP_409_CONFLICT
    default_detail="Idempotency-Key was already used with a different payload."
    default_code="idempotency_conflict"