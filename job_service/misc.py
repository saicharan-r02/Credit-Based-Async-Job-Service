from collections import OrderedDict
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import ProtectedError
from django.utils.deprecation import MiddlewareMixin
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import LimitOffsetPagination as DRFLimitOffsetPagination,_positive_int
from rest_framework.response import Response
from job_service.helpers import lazy_import

exception_handler=lazy_import("rest_framework.views:exception_handler")

class LimitOffsetPagination(DRFLimitOffsetPagination):
    def get_paginated_response(self,data):
        meta={
            "count": self.count,
            "next": self.get_next_link(),
            "previous": self.get_previous_link()
        }
        return Response(OrderedDict([("meta", meta),("results",data)]))

    def get_limit(self, request):
        if self.limit_query_param:
            try:
                limit_query_param=request.query_params[self.limit_query_param]
                if limit_query_param=="all":
                    return self.count
                return _positive_int(
                    limit_query_param,
                    strict=True,
                    cutoff=self.max_limit
                )
            except (KeyError, ValueError):
                pass
        return self.default_limit

def custom_exception_handler(exc, context):
    if isinstance(exc, DjangoValidationError):
        try:
            detail = exc.message_dict
        except AttributeError:
            detail = {"detail": exc.messages if hasattr(exc, "messages") else str(exc)}
        exc = ValidationError(detail, code=400)

    if isinstance(exc, ProtectedError):
        related=[str(obj) for obj in exc.protected_objects]
        exc=ValidationError(
            {
                "message": "Cannot delete this object because it is referenced by other records.",
                "protected_objects": related
            },
            code=400
        )

    return exception_handler(exc,context)

class AllowCorsMiddleware(MiddlewareMixin):
    def process_response(self, request, response):
        response["Access-Control-Allow-Origin"] = "*"
        response["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, PATCH, OPTIONS"
        response["Access-Control-Allow-Credentials"] = "true"
        response["Access-Control-Allow-Headers"] = (
            "Origin,Content-Type,Accept,Authorization,X-CSRFToken,X-API-Key,Idempotency-Key"
        )
        return response