from django_filters import rest_framework as filters
from django_filters.rest_framework import DjangoFilterBackend
from django_filters.utils import get_model_field
from job_service.fields import lookups_for_field

ALL_LOOKUPS="__all__"

class CustomFilterBackend(DjangoFilterBackend):
    def get_filterset_class(self,view,queryset=None):
        filter_class = getattr(view,"filter_class",None)
        if filter_class is not None:
            return filter_class
        return super().get_filterset_class(view,queryset)

class BaseFilterSet(filters.FilterSet):
    @classmethod
    def get_fields(cls):
        fields=super().get_fields()
        for name,lookups in fields.items():
            if lookups==ALL_LOOKUPS:
                field=get_model_field(cls._meta.model,name)
                if field is not None:
                    fields[name]=lookups_for_field(field)
                else:
                    fields[name]=[]
        return fields