from django.contrib import admin
from django.urls import include,path
from job_service.api import CustomDefaultRouter
from job_service.task_registry import run_tasks

router=CustomDefaultRouter()
router.extend("apps.jobs.urls:router")
urlpatterns=[
    path("admin/",admin.site.urls),
    path("api/", include(router.urls))
]
run_tasks()