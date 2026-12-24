from django.core.management.base import BaseCommand
from apps.jobs.helpers import recover_stale_jobs
class Command(BaseCommand):
    help="Recover jobs stuck in PROCESSING beyond the lease timeout."
    def add_arguments(self,parser):
        parser.add_argument("--timeout",type=int,default=None,help="Timeout in seconds.")
        parser.add_argument("--max-attempts",type=int,default=None,help="Max processing attempts.")

    def handle(self,*args,**options):
        stats=recover_stale_jobs(timeout_seconds=options["timeout"],max_attempts=options["max_attempts"])
        self.stdout.write(
            self.style.SUCCESS(
                f"Recovered stale jobs: requeued={stats['requeued']}, "
                f"failed_and_refunded={stats['failed_and_refunded']}",
            ),
        )