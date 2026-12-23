from django.contrib import admin
from apps.jobs import models
from job_service.admin import BaseModelAdmin,ff

@admin.register(models.Tenant)
class TenantAdmin(BaseModelAdmin):
    list_display=("id","name","api_key","credits","created")
    search_fields=("id","name","api_key")

@admin.register(models.Job)
class JobAdmin(BaseModelAdmin):
    list_display = (
        "id",
        ff("tenant__name"),
        "idempotency_key",
        "status",
        "credit_refunded",
        "attempts",
        "created_at"
    )
    list_filter=("status","credit_refunded")
    search_fields=("id","tenant__name","idempotency_key")
    readonly_fields=("id","payload_hash","created_at","created","modified")

    def has_add_permission(self,request):
        return False

    def has_change_permission(self,request,obj=None):
        return False

    def has_delete_permission(self,request,obj=None):
        return False