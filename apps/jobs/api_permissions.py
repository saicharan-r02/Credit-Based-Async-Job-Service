from rest_framework.permissions import BasePermission

class HasValidTenantAPIKey(BasePermission):
    message="Valid X-API-Key header is required."

    def has_permission(self,request,view):
        return getattr(request,"tenant",None) is not None