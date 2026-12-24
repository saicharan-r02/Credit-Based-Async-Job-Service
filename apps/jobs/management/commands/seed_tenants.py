from django.core.management.base import BaseCommand
from django.db import transaction
from apps.jobs.models import Tenant

SAMPLE_TENANTS=(
    {
        "name": "Acme Corp",
        "api_key": "acme-test-key-123",
        "credits": 10
    },
    {
        "name": "Globex Inc",
        "api_key": "globex-test-key-456",
        "credits": 1
    },
)

class Command(BaseCommand):
    help="Idempotently seed sample tenants for local testing."
    def add_arguments(self,parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Reset existing sample tenants back to their initial credit balance."
        )

    def handle(self,*args,**options):
        reset = options["reset"]
        with transaction.atomic():
            for spec in SAMPLE_TENANTS:
                if reset:
                    tenant, created = Tenant.objects.update_or_create(
                        api_key=spec["api_key"],
                        defaults={
                            "name": spec["name"],
                            "credits": spec["credits"],
                        },
                    )
                else:
                    tenant,created=Tenant.objects.get_or_create(
                        api_key=spec["api_key"],
                        defaults={
                            "name": spec["name"],
                            "credits": spec["credits"],
                        },
                    )
                verb="Created" if created else ("Reset" if reset else "Exists")
                self.stdout.write(
                    self.style.SUCCESS(
                        f"{verb}: {tenant.name} | X-API-Key={tenant.api_key} | credits={tenant.credits}",
                    ),
                )