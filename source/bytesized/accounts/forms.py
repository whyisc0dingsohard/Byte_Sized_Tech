from django.contrib.auth.forms import UserCreationForm

from .models import User


class CustomerSignUpForm(UserCreationForm):
    def clean_email(self):
        return self.cleaned_data["email"].lower()

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")
