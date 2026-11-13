from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import CustomerProfile, User


class CustomerSignUpForm(UserCreationForm):
    def clean_email(self):
        return self.cleaned_data["email"].lower()

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")


class DeleteAccountForm(forms.Form):
    password = forms.CharField(widget=forms.PasswordInput, label="Your password")
    understand = forms.BooleanField(label="I understand my personal details will be deleted and this cannot be undone")

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.user.check_password(password):
            raise forms.ValidationError("That password is not correct.")
        return password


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
        labels = {
            "sms_reminders": "Send me SMS reminders",
            "payout_method": "Payout method",
            "payout_number": "PayNow or PayLah number",
            "address_line": "Address",
        }
        widgets = {"payout_method": forms.RadioSelect} 
