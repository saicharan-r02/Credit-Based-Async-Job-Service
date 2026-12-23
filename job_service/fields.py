from django.core.exceptions import ValidationError
from django.core.validators import ProhibitNullCharactersValidator
from django.db import models
from django.db.models import Expression, Transform
from django.db.models.constants import LOOKUP_SEP
from django.utils.deconstruct import deconstructible
from django.utils.html import strip_tags
from django.utils.translation import gettext_lazy as _


def string_input_validator(value):
    if value is not None and hash(strip_tags(value)) != hash(value):
        raise ValidationError(_("HTML is not allowed in input"))


@deconstructible
class MinMaxValidator:
    def __init__(self, min_, max_):
        self.min = min_
        self.max = max_

    def __call__(self, value):
        if not (self.min <= value <= self.max):
            raise ValidationError(
                _(f"Value must be between {self.min} and {self.max}."),
            )

    def __eq__(self, value):
        return (
            isinstance(value, MinMaxValidator)
            and value.min == self.min
            and value.max == self.max
        )


class SanitizationMixin:
    extra_validators = [ProhibitNullCharactersValidator(), string_input_validator]

    def __init__(self, *args, **kwargs):
        validators = list(kwargs.pop("validators", ()))
        validators = [
            each for each in self.extra_validators if each not in validators
        ] + validators
        super().__init__(*args, validators=validators, **kwargs)


class SanitisedCharField(SanitizationMixin, models.CharField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("max_length", 128)
        super().__init__(*args, **kwargs)


class SanitisedTextField(SanitizationMixin, models.TextField):
    pass


def _lookups_for_transform(transform):
    lookups = []
    for expr, lookup in transform.get_lookups().items():
        if issubclass(lookup, Transform):
            sub_transform = lookup(transform)
            lookups += [
                LOOKUP_SEP.join([expr, sub_expr])
                for sub_expr in _lookups_for_transform(sub_transform)
            ]
        else:
            lookups.append(expr)
    return lookups


def lookups_for_field(model_field):
    """Generate a list of all possible lookup expressions for a model field."""
    lookups = []
    try:
        tmp_lookups = model_field.get_lookups().items()
    except AttributeError:
        tmp_lookups = model_field.field.get_lookups().items()

    for expr, lookup in tmp_lookups:
        if issubclass(lookup, Transform):
            transform = lookup(Expression(model_field))
            lookups += [
                LOOKUP_SEP.join([expr, sub_expr])
                for sub_expr in _lookups_for_transform(transform)
            ]
        else:
            lookups.append(expr)

    return lookups
