from rest_framework.permissions import BasePermission


class IsTenantAuthenticated(BasePermission):
    """Base permission requiring a resolved tenant on the request."""

    def has_permission(self, request, view):
        return getattr(request, "tenant", None) is not None
