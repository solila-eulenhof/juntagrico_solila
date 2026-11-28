from django.core.exceptions import ValidationError
from juntagrico.forms import ShareOrderForm as JuntagricoShareOrderForm


class ShareOrderForm(JuntagricoShareOrderForm):
    """Validate an omitted share count instead of adding None to an integer.

    Juntagrico 2.0.14's optional main-member field returns None for blank input,
    but its form-wide validation assumes a number. Validate zero through the
    field so both the main-member minimum and combined share total still apply.
    """

    def clean(self):
        if self.cleaned_data.get("of_member") is None:
            try:
                self.cleaned_data["of_member"] = self.fields["of_member"].clean(0)
            except ValidationError as error:
                self.add_error("of_member", error)
        return super().clean()
