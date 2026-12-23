from rest_framework.permissions import BasePermission

class HasValidTenantAPIKey(BasePermission):
    """Ensures a valid Tenant was resolved via X-API-Key."""
    message="Valid X-API-Key header is required."

    def has_permission(self,request,view):
        return getattr(request,"tenant",None) is not None