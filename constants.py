from enum import Enum
from functools import lru_cache
from django.utils.functional import cached_property

@lru_cache(maxsize=1)
def app_registry():
    from django.apps import apps

    return apps

class EntityType(str):
    def __new__(cls,model):
        values=model.split(".")
        if len(values)==2:
            app_label, model_name=values
            obj = str.__new__(cls,model_name)
            obj.app_label=app_label
        else:
            obj=EntityTypes.get_entity_type(model)

        assert obj is not None,"Incorrect entity type provided"
        return obj

    @cached_property
    def model(self):
        return app_registry().get_model(self.app_label,self)

    def __deepcopy__(self,memo=None):
        if memo is not None:
            memo[id(self)]=str(self)
        return str(self)

class EntityTypes:
    Tenant=EntityType("jobs.Tenant")
    Job=EntityType("jobs.Job")

    @staticmethod
    @lru_cache(maxsize=64)
    def get_entity_type(entity_type: str) -> EntityType:
        for each in EntityTypes.__dict__.values():
            if entity_type==each:
                return each

class RequestModes(Enum):
    ROOT: "RequestModes" =0
    TENANT: "RequestModes" =1