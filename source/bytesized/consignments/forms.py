from django import forms

from .models import Consignment


class SpecsForm(forms.Form):
    def __init__(self, category, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, kind in category.category_spec.items(): #ADDS FIELDS TO THE FORM BASED ON THE CATEGORY'S SPECIFICATIONS
            label = name.replace("_", " ").capitalize() 
            if kind == "int":
                self.fields[name] = forms.IntegerField(label=label, min_value=0)
            elif kind == "str":
                self.fields[name] = forms.CharField(label=label, max_length=100)
            else:
                choices = [("", "---------")] + [(option, option) for option in kind]
                self.fields[name] = forms.ChoiceField(
                    label=label,
                    choices=choices,
                )


class ConditionForm(forms.Form):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, options in Consignment.CONDITION_QUESTIONS.items():
            label = name.replace("_", " ").capitalize()
            choices = [("", "---------")] + [(option, option) for option in options]
            self.fields[name] = forms.ChoiceField(
                label=label,
                choices=choices,
            )
