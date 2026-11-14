from datetime import datetime, time, timedelta

from django import forms
from django.utils import timezone

from django.core.files.images import get_image_dimensions

from .models import Banner, ReturnRequest, Review, WarrantyClaim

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


class ReturnRequestForm(forms.ModelForm):
    class Meta:
        model = ReturnRequest
        fields = ["reason", "details", "return_method", "scheduled_return_date"]
        widgets = {
            "reason": forms.RadioSelect,
            "return_method": forms.RadioSelect,
            "scheduled_return_date": forms.DateInput(attrs={"type": "date"}), #browser calendar
        }

    def __init__(self, *args, order, **kwargs):
        super().__init__(*args, **kwargs)
        self.order = order #its return window decides the latest pickup date
        self.fields["reason"].choices = ReturnRequest.REASON_CHOICES #without the blank "---------" option
        self.fields["return_method"].choices = ReturnRequest.METHOD_CHOICES

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("reason") == "other" and not cleaned_data.get("details", "").strip():
            self.add_error("details", "Tell us more when the reason is Other.")

        if cleaned_data.get("return_method") == "pickup":
            date = cleaned_data.get("scheduled_return_date")
            last_day = timezone.localtime(self.order.return_window_ends).date()
            if not date:
                self.add_error("scheduled_return_date", "Choose the day we collect it.")
            elif date <= timezone.localdate():
                self.add_error("scheduled_return_date", "Choose a day after today.")
            elif date > last_day:
                self.add_error("scheduled_return_date", f"Collection must be on or before {last_day:%d %b %Y}, when your return window closes.")
        else: #drop off has no date
            cleaned_data["scheduled_return_date"] = None
        return cleaned_data


class WarrantyClaimForm(forms.ModelForm):
    class Meta:
        model = WarrantyClaim
        fields = ["fault", "details"]
        widgets = {"fault": forms.RadioSelect}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["fault"].choices = WarrantyClaim.FAULT_CHOICES #without the blank "---------" option


class ReviewForm(forms.ModelForm):
    class Meta:
        model = Review
        fields = ["rating", "comment"]
        labels = {"rating": "Did the item match its description?", "comment": "Comment (optional)"}
        help_texts = {"comment": f"Up to {Review.COMMENT_MAX_LENGTH} characters."}
        widgets = {"rating": forms.RadioSelect, "comment": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["rating"].choices = Review.RATING_CHOICES #without the blank "---------" option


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


class ClaimOutcomeForm(forms.Form): #support staff's decision on a warranty claim
    outcome = forms.ChoiceField(choices=WarrantyClaim.OUTCOME_CHOICES, widget=forms.RadioSelect)
    response = forms.CharField(
        label="Message to the buyer",
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Shown to the buyer in Buy History, e.g. what was found and what happens next.",
    )


class BannerForm(forms.ModelForm): #the manager adds a slide, or replaces a slide's image or description
    class Meta:
        model = Banner
        fields = ("image", "alt_text")
        widgets = {"image": forms.FileInput(attrs={"accept": "image/*"})}  # no "clear" box: every slide needs an image

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["image"].help_text = f"Must be {Banner.WIDTH} × {Banner.HEIGHT} px, or the same shape (about 20 : 7)."
        if self.instance.pk:  # editing a slide: keep its image unless a new one is chosen
            self.fields["image"].required = False

    def clean_image(self):
        image = self.cleaned_data.get("image")
        if not image or image == self.instance.image:  # no new file, so the current image stays
            return image
        width, height = get_image_dimensions(image)
        if not width or not height:
            raise forms.ValidationError("That file is not an image.")
        wanted = Banner.WIDTH / Banner.HEIGHT
        if abs(width / height - wanted) / wanted > Banner.RATIO_TOLERANCE:
            raise forms.ValidationError(
                f"This image is {width} × {height} px. Banners must be the same shape as "
                f"{Banner.WIDTH} × {Banner.HEIGHT} px (about 20 : 7), so crop it to that shape first."
            )
        if width < Banner.WIDTH / 2:
            raise forms.ValidationError(f"This image is only {width} px wide, so it would look blurry. Use at least {Banner.WIDTH // 2} px.")
        return image
