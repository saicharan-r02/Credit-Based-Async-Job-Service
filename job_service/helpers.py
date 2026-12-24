import logging
import os
import random
import secrets
import string
from datetime import datetime
from functools import wraps

import lazy_object_proxy
from django.conf import settings
from django.utils import timezone
from kombu.utils import symbol_by_name
from lazy_object_proxy import compat
from lazy_object_proxy.slots import _ProxyMetaType

logger=logging.getLogger(__name__)
pid=os.getpid()

class _ServiceProxyMethods(object):
    @property
    def __module__(self):
        return self.__wrapped__.__module__

    @__module__.setter
    def __module__(self,value):
        self.__wrapped__.__module__ = value

    @property
    def __doc__(self):
        return self.__wrapped__.__doc__

    @__doc__.setter
    def __doc__(self,value):
        self.__wrapped__.__doc__=value

    @property
    def __weakref__(self):
        return self.__wrapped__.__weakref__

    def __instancecheck__(self,instance):
        return isinstance(instance,self.__wrapped__)

    def __subclasscheck__(self,subclass):
        return issubclass(self.__wrapped__,subclass)

class _ServiceProxyMetaType(_ProxyMetaType):
    def __new__(cls,name,bases,dictionary):
        dictionary.update(vars(_ServiceProxyMethods))
        dictionary.pop("__dict__")
        return type.__new__(cls,name,bases,dictionary)

class LazyObjectProxy(
    compat.with_metaclass(_ServiceProxyMetaType),
    lazy_object_proxy.Proxy
):
    pass

def lazy_import(import_str):
    return LazyObjectProxy(lambda: symbol_by_name(import_str))

class cached_property(object):
    def __init__(self,func):
        self.func=func

    def __get__(self,instance,cls):
        if instance is None:
            return self
        value=self.func(instance)
        setattr(instance,self.func.__name__,value)
        return value

class Singleton(type):
    def __init__(cls,*args,**kw):
        super(Singleton,cls).__init__(*args,**kw)
        cls.__instance=None

    def __call__(cls,*args,**kw):
        if cls.__instance is None:
            cls.__instance=super(Singleton,cls).__call__(*args,**kw)
        return cls.__instance

def diff_checker(object1, object2):
    if object1 is None and object2 is None:
        return []
    if object1 is None:
        return [each for each in object2.__dict__ if not each.startswith("_")]
    if object2 is None:
        return [each for each in object1.__dict__ if not each.startswith("_")]

    obj1_keys=[each for each in object1.__dict__ if not each.startswith("_")]
    obj2_keys=[each for each in object2.__dict__ if not each.startswith("_")]

    differences=[]
    for each in set(obj1_keys+obj2_keys):
        try:
            if object1.__dict__[each] != object2.__dict__[each]:
                differences.append(each)
        except KeyError:
            differences.append(each)
    return differences

def random_string(length=8):
    return "".join(
        random.choice(random_string.possible_characters) for _ in range(length)
    )

random_string.possible_characters=string.ascii_letters+string.digits

def generate_api_key(nbytes=32):
    return secrets.token_urlsafe(nbytes)

def now():
    return timezone.now() if settings.USE_TZ else datetime.now()

def args_format(*args,**kwargs):
    kwarg_format=", ".join(f"{key}={value}" for key, value in kwargs.items())
    arg_format=", ".join(map(str, args))
    if arg_format and kwarg_format:
        return f"{arg_format}, {kwarg_format}"
    return arg_format or kwarg_format

def log_timestamps(log_args=False):
    def wrapper(f):
        @wraps(f)
        def inner(*args,**kwargs):
            before=now()
            logger.debug(
                "PID [%s] Entry %s(%s)",
                pid,
                f.__name__,
                args_format(*args,**kwargs) if log_args else "*",
            )
            ret=f(*args,**kwargs)
            after=now()
            logger.debug(
                "PID [%s] Exit %s(%s) Execution Time: [%.4fs]",
                pid,
                f.__name__,
                args_format(*args,**kwargs) if log_args else "*",
                (after-before).total_seconds()
            )
            return ret
        return inner
    return wrapper