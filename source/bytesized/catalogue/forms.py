from django import forms
from django.utils import timezone

class CheckoutForm(forms.Form):
    DELIVERY_METHOD_CHOICES = [
        ("", "-----"),
        ("pickup", "Pickup"),
        ("delivery", "Delivery"),
    ]

    delivery_method = forms.ChoiceField(choices=DELIVERY_METHOD_CHOICES)
    delivery_address = forms.CharField(required=False)
    delivery_postal_code = forms.CharField(required=False)

    def clean_delivery_postal_code(self):
        postal_code = self.cleaned_data["delivery_postal_code"]
        if postal_code and (
            len(postal_code) != 6 or not postal_code.isdigit()
        ):
            raise forms.ValidationError("Enter a 6-digit postal code.")
        return postal_code

    def clean(self):
        cleaned_data = super().clean()
        delivery_method = cleaned_data.get("delivery_method")
        delivery_address = cleaned_data.get("delivery_address", "").strip()
        delivery_postal_code = cleaned_data.get("delivery_postal_code", "")

        if delivery_method == "pickup":
            cleaned_data["delivery_address"] = ""
            cleaned_data["delivery_postal_code"] = ""
        elif delivery_method == "delivery":
            if not delivery_address:
                self.add_error(
                    "delivery_address",
                    "Enter a delivery address.",
                )
            if not delivery_postal_code:
                self.add_error(
                    "delivery_postal_code",
                    "Enter a 6-digit postal code.",
                )
        return cleaned_data

class DeliveryDateForm(forms.Form):
    delivery_date_time = forms.DateTimeField(
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}),
    )

    def clean_delivery_date_time(self):
        value = self.cleaned_data["delivery_date_time"]
        if value < timezone.now():
            raise forms.ValidationError("Delivery date can't be in the past.")
        return value
