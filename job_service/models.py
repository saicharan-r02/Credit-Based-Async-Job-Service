import copy

from django.db.models import QuerySet
from django.db.models.base import ModelBase
from django_lifecycle import LifecycleModelMixin
from model_utils.models import TimeStampedModel

from job_service.helpers import cached_property, diff_checker


class BaseModelMeta(ModelBase):
    @property
    def entity_name(cls):
        return f"{cls._meta.app_label}.{cls._meta.model_name}"

    @property
    def entity_type(cls):
        return cls.__name__.lower()

    @cached_property
    def create_permission(cls):
        return f"{cls._meta.app_label}.create_{cls._meta.model_name}"

    @cached_property
    def change_permission(cls):
        return f"{cls._meta.app_label}.change_{cls._meta.model_name}"

    @cached_property
    def view_permission(cls):
        return f"{cls._meta.app_label}.view_{cls._meta.model_name}"

    @cached_property
    def delete_permission(cls):
        return f"{cls._meta.app_label}.delete_{cls._meta.model_name}"


class CustomQuerySet(QuerySet):
    def bulk_delete(self, batch_size=100):
        pk_field = self.model._meta.pk.name
        pks = list(self.values_list(pk_field, flat=True))
        lookup = f"{pk_field}__in"
        for counter in range(0, len(pks), batch_size):
            self.model.objects.filter(
                **{lookup: pks[counter : counter + batch_size]},
            ).delete()


class BaseModel(LifecycleModelMixin, TimeStampedModel, metaclass=BaseModelMeta):
    """Abstract base model with lifecycle hooks and timestamps."""

    objects = CustomQuerySet.as_manager()

    class Meta:
        abstract = True

    def __str__(self):
        return f"{self.__class__.entity_type} - {self.pk}"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._context_params = {}

    def set_context_param(self, key, value):
        self._context_params[key] = value

    def get_context_param(self, key, default=None):
        return self._context_params.get(key, default)

    def pre_save_populate(self):
        """Write auto-populations here instead of hooks."""
        pass

    @cached_property
    def changed_fields(self):
        return set(diff_checker(self.old_instance, self))

    def save(self, *args, **kwargs):
        self.pre_save_populate()
        self.full_clean()
        super().save(*args, **kwargs)

    @cached_property
    def old_instance(self):
        return self.pk and self.__class__.objects.filter(pk=self.pk).first()

    def clone(self):
        """Clones the object retaining pk while copying mutable dict/list attrs."""
        new_obj = copy.copy(self)
        for key, item in self.__dict__.items():
            if not key.startswith("_") and type(item) in {list, dict}:
                setattr(new_obj, key, copy.deepcopy(item))
        return new_obj
