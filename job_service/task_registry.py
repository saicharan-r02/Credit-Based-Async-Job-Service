task_registry=[]

def register_task(func):
    task_registry.append(func)
    return func

def run_tasks():
    for each in task_registry:
        each()
