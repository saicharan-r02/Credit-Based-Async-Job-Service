"""Django settings for job_service project."""

import os
from contextlib import suppress
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
ENVIRONMENT = os.environ.get("ENVIRONMENT", "LOCAL")

SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "django-insecure-local-dev-credit-job-service-change-in-production",
)

DEBUG = os.environ.get("DJANGO_DEBUG", "true").lower() in ("1", "true", "yes")

ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "*").split(",")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "django_filters",
]

OWN_APPS = (
    "apps.jobs",
)

INSTALLED_APPS += OWN_APPS

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "job_service.misc.AllowCorsMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "job_service.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "job_service.wsgi.application"

# Database: defaults to SQLite (WAL + busy timeout) for zero-setup local dev.
# Set POSTGRES_DB (or override in job_service/local_settings.py) for PostgreSQL.
if os.environ.get("POSTGRES_DB"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("POSTGRES_DB", "job_service"),
            "USER": os.environ.get("POSTGRES_USER", "job_service"),
            "PASSWORD": os.environ.get("POSTGRES_PASSWORD", "job_service"),
            "HOST": os.environ.get("POSTGRES_HOST", "localhost"),
            "PORT": os.environ.get("POSTGRES_PORT", "5432"),
            "CONN_MAX_AGE": int(os.environ.get("DB_CONN_MAX_AGE", "60")),
        },
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
            "OPTIONS": {
                "timeout": 30,
            },
            # File-based test DB so multi-threaded concurrency tests share WAL state.
            "TEST": {
                "NAME": BASE_DIR / "test_db.sqlite3",
            },
        },
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
APPEND_SLASH = True

# Redis / Celery settings
REDIS_HOST_NAME = os.environ.get("REDIS_HOST", "127.0.0.1")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))
REDIS_DB_NUMBER = int(os.environ.get("REDIS_DB", "1"))

CELERY_MAIN_QUEUE = os.environ.get("CELERY_MAIN_QUEUE", "celery_job_service")
CELERY_SETTINGS = {
    "task_time_limit": 300,
    "task_acks_late": True,
    "worker_prefetch_multiplier": 1,
    "accept_content": ("json",),
    "task_serializer": "json",
    "result_serializer": "json",
    "broker_url": os.environ.get(
        "CELERY_BROKER_URL",
        f"redis://{REDIS_HOST_NAME}:{REDIS_PORT}/{REDIS_DB_NUMBER}",
    ),
    "task_default_queue": CELERY_MAIN_QUEUE,
    "beat_schedule": {
        "recover-stale-jobs": {
            "task": "apps.jobs.tasks.recover_stale_jobs_task",
            "schedule": 30.0,
        },
    },
}

# Job service configuration
JOB_CREDIT_COST = 1
JOB_EXECUTION_BACKEND = os.environ.get("JOB_EXECUTION_BACKEND", "thread")  # "thread" or "celery"
JOB_WORKER_MAX_WORKERS = int(os.environ.get("JOB_WORKER_MAX_WORKERS", "4"))
JOB_MOCK_SLEEP_SECONDS = float(os.environ.get("JOB_MOCK_SLEEP_SECONDS", "1.0"))
JOB_MOCK_FAILURE_RATE = float(os.environ.get("JOB_MOCK_FAILURE_RATE", "0.25"))
JOB_STALE_TIMEOUT_SECONDS = int(os.environ.get("JOB_STALE_TIMEOUT_SECONDS", "60"))
JOB_MAX_ATTEMPTS = int(os.environ.get("JOB_MAX_ATTEMPTS", "3"))

REST_FRAMEWORK = {
    "DEFAULT_PAGINATION_CLASS": "job_service.misc.LimitOffsetPagination",
    "PAGE_SIZE": 100,
    "DEFAULT_FILTER_BACKENDS": (
        "job_service.filters.CustomFilterBackend",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DATETIME_FORMAT": "%Y-%m-%d %H:%M:%S",
    "EXCEPTION_HANDLER": "job_service.misc.custom_exception_handler",
    "DEFAULT_RENDERER_CLASSES": (
        "rest_framework.renderers.JSONRenderer",
    ),
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "%(levelname)s %(asctime)s [%(name)s:%(lineno)d] %(message)s",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
    },
    "root": {
        "handlers": ["console"],
        "level": os.environ.get("LOG_LEVEL", "INFO"),
    },
}

with suppress(ImportError):
    from job_service.local_settings import *  # noqa: F401, F403
