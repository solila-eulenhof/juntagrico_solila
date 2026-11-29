from copy import deepcopy
from functools import wraps

from django.core.exceptions import ValidationError
from juntagrico.forms import HorizontalFormMixin, ShareOrderForm


def patch_horizontal_form_helpers():
    """Keep invitation layout/CSRF changes local to each horizontal form."""
    original_init = HorizontalFormMixin.__dict__.get("__init__")
    if getattr(original_init, "_solila_instance_helper", False):
        return

    def initialize(self, *args, **kwargs):
        # MembershipInvitationForm disables the wrapper and CSRF because its
        # fields render inside another form. Never mutate the shared prototype.
        self.helper = deepcopy(self.helper)
        if original_init is None:
            super(HorizontalFormMixin, self).__init__(*args, **kwargs)
        else:
            original_init(self, *args, **kwargs)

    initialize._solila_instance_helper = True
    HorizontalFormMixin.__init__ = initialize


def patch_share_order_validation():
    """Normalize blank share counts in every upstream use of this form.

    Juntagrico 2.1.1 shares its form between signup, invitations, and membership
    requests. Patching the base method also covers already-imported aliases and
    subclasses. Keep upstream minimum and combined-total validation intact.
    """
    original_clean = ShareOrderForm.clean
    if getattr(original_clean, '_solila_blank_count_fix', False):
        return

    original_init = ShareOrderForm.__init__

    @wraps(original_init)
    def initialize(self, *args, **kwargs):
        # Invitation forms disable CSRF/form tags on their helper. Upstream's
        # class-level helper must not carry that state into later signup forms.
        self.helper = deepcopy(self.helper)
        original_init(self, *args, **kwargs)

    @wraps(original_clean)
    def clean(self):
        if self.cleaned_data.get("of_member") is None:
            try:
                self.cleaned_data["of_member"] = self.fields["of_member"].clean(0)
            except ValidationError as error:
                self.add_error("of_member", error)
        return original_clean(self)

    clean._solila_blank_count_fix = True
    ShareOrderForm.__init__ = initialize
    ShareOrderForm.clean = clean
