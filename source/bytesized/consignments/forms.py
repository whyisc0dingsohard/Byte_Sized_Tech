from decimal import Decimal

from django import forms
from django.core.validators import MinValueValidator
from django.utils import timezone

from .models import Consignment, Inspection, InspectionPhoto, PricingSetting


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField): #an image field that accepts several files at once
    widget = MultipleFileInput(attrs={"accept": "image/*"})

    def clean(self, data, initial=None):
        files = data if isinstance(data, list) else [data]
        return [super(MultipleImageField, self).clean(file, initial) for file in files if file]


def readable(value):
    """'lightly_used' -> 'Lightly used', so stored answers read like the seller saw them."""
    return str(value).replace("_", " ").capitalize()


# spec names that readable() would get wrong, e.g. "Vram gb"
SPEC_LABELS = {
    "vram_gb": "VRAM (GB)",
    "capacity_gb": "Capacity (GB)",
    "speed_mhz": "Speed (MHz)",
    "size_mm": "Size (mm)",
    "screen_size_inch": "Screen size (inches)",
    "refresh_rate_hz": "Refresh rate (Hz)",
}


def spec_label(name):
    """The label shown for a spec, e.g. 'vram_gb' -> 'VRAM (GB)', 'memory_type' -> 'Memory type'."""
    return SPEC_LABELS.get(name, readable(name))


class SellForm(forms.ModelForm):
    class Meta:
        model = Consignment
        fields = (
            "brand", 
            "model_name", 
            "serial_number", 
            "handover_method", 
            "handover_timeslot",
            "handover_day", 
            "pickup_address", 
            "pickup_postal_code")
        widgets = { #controls how a field is drawn as HTML
            "handover_day": forms.DateInput(attrs={"type": "date"}),
            "pickup_address": forms.Textarea(attrs={"rows": 2}),
        }

    def __init__(self, category, seller, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.category = category
        self.seller = seller

        for name, kind in category.category_spec.items():
            label = spec_label(name)
            if kind == "int":
                self.fields[f"spec_{name}"] = forms.IntegerField(label=label, min_value=0)
            elif kind == "str":
                self.fields[f"spec_{name}"] = forms.CharField(label=label, max_length=100)
            else:
                choices = [("", "---------")] + [(o, o) for o in kind]
                self.fields[f"spec_{name}"] = forms.ChoiceField(label=label, choices=choices)

        for name, options in Consignment.CONDITION_QUESTIONS.items():
            choices = [("", "---------")] + [(o, readable(o)) for o in options] #shows "Lightly used", saves "lightly_used"
            self.fields[f"cond_{name}"] = forms.ChoiceField(label=readable(name), choices=choices)

        profile = getattr(seller, "customer_profile", None)
        if profile: #autofills information for seller if filled in profile
            self.fields["pickup_address"].initial = profile.address_line
            self.fields["pickup_postal_code"].initial = profile.postal_code

    def clean(self): #not much required as most clean practice is in consignment model
        cleaned = super().clean() #put as standard practice
        for field_name in ("brand", "serial_number"): #lowercase so the same brand always matches (the ML models use it). Model name stays as typed
            if cleaned.get(field_name):
                cleaned[field_name] = cleaned[field_name].lower()

        self.instance.seller = self.seller
        self.instance.category = self.category
        self.instance.commission_rate = PricingSetting.get().commission_rate
        self.instance.specs_answers = { #puts all field back into dictionary for saving into the model
            name: cleaned.get(f"spec_{name}") for name in self.category.category_spec}
        self.instance.condition_answers = {
            name: cleaned.get(f"cond_{name}") for name in Consignment.CONDITION_QUESTIONS}
        return cleaned  

    def _post_clean(self):
        if not self.errors:
            super()._post_clean()


def spec_field(name, kind):
    """One form field for a category spec: a number box, a text box or a dropdown (the same as SellForm)."""
    label = spec_label(name)
    if kind == "int":
        return forms.IntegerField(label=label, min_value=0)
    if kind == "str":
        return forms.CharField(label=label, max_length=100)
    return forms.ChoiceField(label=label, choices=[(option, option) for option in kind])


class InspectionForm(forms.ModelForm):
    other_photos = MultipleImageField(required=False, label="Other photos (optional)")

    class Meta:
        model = Inspection
        fields = (
            "brand",
            "model_name",
            "serial_number",
            "revised_price",
            "grade",
            "notes",
            "main_photo",
        ) #specs_answers and condition_answers are built from one field per question, see __init__
        widgets = {
            "notes": forms.Textarea(attrs={"rows": 3}),
        }
        labels = {"notes": "Inspector description"}

    def __init__(self, consignment, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.consignment = consignment

        for field_name in ("brand", "model_name", "serial_number"):
            value = getattr(consignment, field_name)
            if value:
                self.fields[field_name].initial = value #auto fills initially, inspector will edit these if needed

        if consignment.suggested_price is not None:
            self.fields["revised_price"].initial = consignment.suggested_price #auto fills initially, inspector will edit these if needed

        # a returned item being checked again starts from its last inspection, a new item from the seller's answers
        checked = self.instance if self.instance.pk else consignment

        # one field per spec of this category, with what the seller said underneath
        for name, kind in consignment.category.category_spec.items():
            field = spec_field(name, kind)
            answer = consignment.specs_answers.get(name)
            field.initial = checked.specs_answers.get(name)
            field.help_text = f"Seller said: {answer if answer not in (None, '') else '-'}"
            self.fields[f"spec_{name}"] = field

        # one dropdown per condition question, with what the seller said underneath
        for name, options in Consignment.CONDITION_QUESTIONS.items():
            answer = consignment.condition_answers.get(name)
            self.fields[f"cond_{name}"] = forms.ChoiceField(
                label=readable(name),
                choices=[(option, readable(option)) for option in options],
                initial=checked.condition_answers.get(name),
                help_text=f"Seller said: {readable(answer) if answer else '-'}",
            )

    # the fields in each section of the page, in order
    def section(self, names):
        return [self[name] for name in names]

    @property
    def item_fields(self):
        return self.section(["brand", "model_name", "serial_number"])

    @property
    def spec_fields(self):
        return self.section([name for name in self.fields if name.startswith("spec_")])

    @property
    def condition_fields(self):
        return self.section([name for name in self.fields if name.startswith("cond_")])

    @property
    def result_fields(self):
        return self.section(["grade", "revised_price", "notes"])

    @property
    def photo_fields(self):
        return self.section(["main_photo", "other_photos"])

    def clean(self):
        cleaned = super().clean()

        for field_name in ("brand", "serial_number"):
            value = cleaned.get(field_name)
            if value:
                cleaned[field_name] = value.lower() #lowercase, the same as SellForm. Model name stays as typed

        self.instance.consignment = self.consignment
        for field_name in ("brand", "model_name", "serial_number"):
            setattr(self.instance, field_name, cleaned.get(field_name))
        self.instance.specs_answers = { #puts the fields back into one dictionary, like SellForm
            name: cleaned.get(f"spec_{name}") for name in self.consignment.category.category_spec}
        self.instance.condition_answers = {
            name: cleaned.get(f"cond_{name}") for name in Consignment.CONDITION_QUESTIONS}

        return cleaned

    def clean_revised_price(self):
        revised_price = self.cleaned_data["revised_price"]
        if revised_price <= 0:
            raise forms.ValidationError(
                "Revised price must be above 0."
            )
        return revised_price

    def save(self):
        if self.instance.pk: #checked again after a return
            self.instance.inspected_at = timezone.now()
        inspection = super().save()
        for image in self.cleaned_data["other_photos"]: #optional, any number
            InspectionPhoto.objects.create(inspection=inspection, image=image)
        # the product page shows the consignment's details, so copy the inspector's corrections onto it
        consignment = self.consignment
        consignment.brand = inspection.brand
        consignment.model_name = inspection.model_name
        consignment.serial_number = inspection.serial_number
        consignment.specs_answers = inspection.specs_answers
        consignment.save(update_fields=["brand", "model_name", "serial_number", "specs_answers"])
        return inspection


class QuoteForm(forms.ModelForm):
    class Meta:
        model = Consignment
        fields = ("agreed_price",) #one step left

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        suggested_price = self.instance.suggested_price
        if suggested_price is None:
            raise ValueError("A suggested price is required before creating a quote.")

        # the form copies agreed_price (still empty) from the item into self.initial, and that wins
        # over the field's initial, so the starting price has to be set on self.initial instead
        if self.instance.agreed_price is None:
            self.initial["agreed_price"] = suggested_price
        self.fields["agreed_price"].widget.attrs.update(
            {"min": "0.01", "max": str(suggested_price), "step": "0.01"}
        )

    def clean_agreed_price(self):
        agreed_price = self.cleaned_data["agreed_price"]
        suggested_price = self.instance.suggested_price
        if agreed_price <= 0 or agreed_price > suggested_price:
            raise forms.ValidationError(
                "Price must be above 0 and not more than the suggested price."
            )
        return agreed_price


class RelistForm(forms.Form): #the new, lower price for an expired product
    new_price = forms.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))

    def __init__(self, consignment, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.consignment = consignment
        self.fields["new_price"].widget.attrs.update({"step": "0.01"})

    def clean_new_price(self):
        new_price = self.cleaned_data["new_price"]
        if new_price >= self.consignment.agreed_price:
            raise forms.ValidationError(
                f"The new price must be lower than the current price of ${self.consignment.agreed_price:.2f}."
            )
        return new_price

class PhotoUpdateForm(forms.ModelForm):
    other_photos = MultipleImageField(required=False, label="Add other photos")
    remove_photos = forms.ModelMultipleChoiceField(
        queryset=InspectionPhoto.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        label="Remove these photos",
    )

    class Meta:
        model = Inspection
        fields = ("main_photo",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["remove_photos"].queryset = self.instance.other_photos.all()
        self.fields["remove_photos"].label_from_instance = lambda photo: photo.image.name.split("/")[-1]  # show the file name

    def save(self):
        inspection = super().save()
        for photo in self.cleaned_data["remove_photos"]:
            photo.delete()
        for image in self.cleaned_data["other_photos"]:
            InspectionPhoto.objects.create(inspection=inspection, image=image)
        return inspection


class ProductDetailsForm(forms.Form):
    # what the product page shows about a listed item; price and grade stay as agreed and inspected
    brand = forms.CharField(max_length=50)
    model_name = forms.CharField(max_length=100)
    notes = forms.CharField(
        label="Inspector description", required=False, widget=forms.Textarea(attrs={"rows": 4}),
        help_text="Shown on the product page under Inspector description.",
    )

    def __init__(self, consignment, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.consignment = consignment
        self.fields["brand"].initial = consignment.brand
        self.fields["model_name"].initial = consignment.model_name
        self.fields["notes"].initial = consignment.inspection.notes
        for name, kind in consignment.category.category_spec.items(): #one field per spec, like SellForm
            field = spec_field(name, kind)
            field.initial = consignment.specs_answers.get(name)
            self.fields[f"spec_{name}"] = field

    def save(self):
        consignment = self.consignment
        inspection = consignment.inspection
        brand = self.cleaned_data["brand"].lower() #lowercase, the same as SellForm saves it
        model_name = self.cleaned_data["model_name"] #as typed
        specs = {name: self.cleaned_data[f"spec_{name}"] for name in consignment.category.category_spec}
        for item in (consignment, inspection): #the product page reads the consignment, staff pages the inspection
            item.brand = brand
            item.model_name = model_name
            item.specs_answers = specs
        inspection.notes = self.cleaned_data["notes"]
        consignment.save(update_fields=["brand", "model_name", "specs_answers"])
        inspection.save(update_fields=["brand", "model_name", "specs_answers", "notes"])
        return consignment


class PricingSettingForm(forms.ModelForm): #the manager's business rules (one row, see PricingSetting.get)
    commission_percent = forms.DecimalField(
        label="Commission (%)", min_value=0, max_value=100, decimal_places=1,
        help_text="Taken from each sale. Applies to new quotes; agreed quotes keep their rate.",
    )
    early_withdrawal_percent = forms.DecimalField(
        label="Early withdrawal fee (%)", min_value=0, max_value=100, decimal_places=1,
        help_text="Charged on the agreed price when a seller withdraws a listed item early.",
    )

    class Meta:
        model = PricingSetting
        fields = (
            "listing_days",
            "decision_days",
            "storage_fee_per_week",
            "return_days",
            "warranty_days_a",
            "warranty_days_b",
            "warranty_days_c",
        )
        labels = {
            "listing_days": "Listing period (days)",
            "decision_days": "Days a seller has to decide on an expired listing",
            "storage_fee_per_week": "Storage fee per week ($)",
            "return_days": "Return window (days)",
            "warranty_days_a": "Warranty for grade A (days)",
            "warranty_days_b": "Warranty for grade B (days)",
            "warranty_days_c": "Warranty for grade C (days)",
        }
        help_texts = {
            "listing_days": "Applies to items listed from now on.",
            "return_days": "Applies to new orders; existing orders keep the days saved at checkout.",
            "warranty_days_a": "Applies to new orders; existing orders keep the days saved at checkout.",
        }

    field_order = ("commission_percent", "early_withdrawal_percent")  # the rates first, then the Meta fields

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("listing_days", "decision_days", "return_days", "warranty_days_a", "warranty_days_b", "warranty_days_c"):
            self.fields[name].validators.append(MinValueValidator(1)) # 0 days would end listings, returns or warranties straight away
            self.fields[name].widget.attrs["min"] = 1 # the browser's number box also stops at 1
        self.fields["commission_percent"].initial = (self.instance.commission_rate * 100).quantize(Decimal("0.1")) #stored as 0.150, shown as 15.0 (the field allows 1 decimal place)
        self.fields["early_withdrawal_percent"].initial = (self.instance.early_withdrawal_fee * 100).quantize(Decimal("0.1"))

    def save(self):
        setting = super().save(commit=False)
        setting.commission_rate = self.cleaned_data["commission_percent"] / 100
        setting.early_withdrawal_fee = self.cleaned_data["early_withdrawal_percent"] / 100
        setting.save()
        return setting
