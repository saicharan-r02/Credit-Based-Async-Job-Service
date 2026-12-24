from collections import defaultdict
from contextlib import contextmanager
from threading import local
from typing import Any
from constants import RequestModes
from job_service.helpers import Singleton

class _empty:
    pass

class Context(metaclass=Singleton):
    _local=local()

    @contextmanager
    def __call__(self,var: str,val: Any):
        if not hasattr(self.__class__._local, "vars"):
            self.__class__._local.vars = defaultdict(list)

        self.__class__._local.vars[var].append(val)
        try:
            yield
        finally:
            self.__class__._local.vars[var].pop()

    def get(self,var: str,default: Any = None):
        if not hasattr(self.__class__._local,"vars"):
            return default
        stack=self.__class__._local.vars.get(var)
        if not stack:
            return default
        return stack[-1]

thread_context=Context()

def get_request_mode() -> RequestModes:
    return thread_context.get("request_mode",RequestModes.ROOT)

def get_current_user():
    return thread_context.get("user")

def get_current_request():
    return thread_context.get("request")

def get_current_tenant():
    return thread_context.get("tenant")