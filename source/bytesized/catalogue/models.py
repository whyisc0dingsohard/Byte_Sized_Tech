from django.core.exceptions import ValidationError
from django.db import models


def validate_category_spec(value):
    if not isinstance(value, dict):
        raise ValidationError("Category specifications must be a dictionary.")
    if not value:
        raise ValidationError("Category specifications cannot be empty.")

    for key, kind in value.items():
        if kind not in ("str", "int") and not isinstance(kind, list):
            raise ValidationError(f"'{key}' must be 'str', 'int' or a list of choices.")


class Category(models.Model):
    name = models.CharField(max_length=50, unique=True)
    category_spec = models.JSONField(
        default=dict,
        blank=False,
        validators=[validate_category_spec],
    )

    def __str__(self):
        return self.name
