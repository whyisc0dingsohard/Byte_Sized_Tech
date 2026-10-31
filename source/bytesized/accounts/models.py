from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser): #alr contains username, password, email, first_name, last_name
    email = models.EmailField(unique=True)
    role = models.CharField(
        max_length=8,
        choices=[
            ("customer", "Customer"),
            ("staff", "Staff"),
        ],
        default="customer",
    )
