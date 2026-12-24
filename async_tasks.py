from celery import Task, shared_task
from django.conf import settings

def enqueue_task(func, *args, **kwargs):
    if isinstance(func, Task):
        return func.apply_async(
            args=args,
            kwargs=kwargs,
            queue=settings.CELERY_MAIN_QUEUE
        )
    return run_method.apply_async(
        args=[func, *args],
        kwargs=kwargs,
        queue=settings.CELERY_MAIN_QUEUE
    )
@shared_task
def run_method(func,*args,**kwargs):
    func(*args,**kwargs)