from datetime import datetime, time, timedelta

from django import forms
from django.utils import timezone

SLOT_STARTS = [10, 12, 14, 16]  # 2-hour slots: 10am-12pm, 12pm-2pm, 2pm-4pm, 4pm-6pm, simulating work hours
MAX_DAYS_AHEAD = 30  # the latest delivery date allowed, counted from today (about 1 month)


def delivery_time_choices():
    """(value, label) for each 2-hour slot, e.g. ("10", "10:00 AM - 12:00 PM")."""
    choices = [("", "-----")]
    for start in SLOT_STARTS:
        begin = datetime.combine(timezone.localdate(), time(start))
        end = begin + timedelta(hours=2)
        choices.append((str(start), f"{begin:%I:%M %p} - {end:%I:%M %p}"))
    return choices


class CheckoutForm(forms.Form):
    DELIVERY_METHOD_CHOICES = [
        ("", "-----"),
        ("pickup", "Pickup"),
        ("delivery", "Delivery"),
    ]

    delivery_method = forms.ChoiceField(choices=DELIVERY_METHOD_CHOICES)
    delivery_address = forms.CharField(required=False)
    delivery_postal_code = forms.CharField(required=False)
    delivery_date = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"})) #browser calendar
    delivery_time = forms.ChoiceField(required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["delivery_time"].choices = delivery_time_choices()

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

        delivery_date = cleaned_data.get("delivery_date")
        delivery_time = cleaned_data.get("delivery_time")

        if delivery_method == "pickup":
            cleaned_data["delivery_address"] = ""
            cleaned_data["delivery_postal_code"] = ""
            cleaned_data["delivery_date_time"] = None
        elif delivery_method == "delivery":
            if delivery_date and delivery_date <= timezone.localdate():
                self.add_error("delivery_date", "Delivery is not available for today or earlier. Choose a later date.")
                delivery_date = None
            elif delivery_date and delivery_date > timezone.localdate() + timedelta(days=MAX_DAYS_AHEAD):
                self.add_error("delivery_date", "Delivery cannot be more than 1 month from today. Choose an earlier date.")
                delivery_date = None
            elif not delivery_date:
                self.add_error("delivery_date", "Choose a delivery date.")
            if not delivery_time:
                self.add_error("delivery_time", "Choose a delivery time.")
            if delivery_date and delivery_time: #the two fields combined, which is what the order stores
                cleaned_data["delivery_date_time"] = timezone.make_aware(
                    datetime.combine(delivery_date, time(int(delivery_time)))
                )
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
