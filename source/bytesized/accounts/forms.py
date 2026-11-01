from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import CustomerProfile, User


class CustomerSignUpForm(UserCreationForm):
    def clean_email(self):
        return self.cleaned_data["email"].lower()

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")


class CustomerProfileForm(forms.ModelForm):
    class Meta:
        model = CustomerProfile
        fields = (
            "phone_number",
            "sms_reminders",
            "payout_method",
            "payout_number",
            "address_line",
            "postal_code",
        )
