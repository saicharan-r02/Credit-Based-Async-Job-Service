from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed
from apps.jobs.models import Tenant

class TenantPrincipal:
    """Lightweight authenticated principal bound to a Tenant API key."""

    def __init__(self,tenant: Tenant):
        self.tenant=tenant
        self.id=tenant.id
        self.pk=tenant.pk
        self.is_authenticated=True
        self.is_anonymous=False
        self.is_active=True

    def __str__(self):
        return f"TenantPrincipal({self.tenant.name})"

class TenantAPIKeyAuthentication(BaseAuthentication):
    """Authenticates requests using the X-API-Key header."""

    header_name="HTTP_X_API_KEY"

    def authenticate_header(self, request):
        return "X-API-Key"

    def authenticate(self, request):
        api_key=request.headers.get("X-API-Key") or request.META.get(self.header_name)
        if not api_key or not api_key.strip():
            raise AuthenticationFailed("X-API-Key header is required.")

        tenant=Tenant.objects.filter(api_key=api_key.strip()).first()
        if tenant is None:
            raise AuthenticationFailed("Invalid X-API-Key.")

        request.tenant=tenant
        return (TenantPrincipal(tenant),tenant)