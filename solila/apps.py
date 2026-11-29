from django.apps import AppConfig


class SolilaConfig(AppConfig):
    name = "solila"

    def ready(self):
        from juntagrico.templatetags.juntagrico.common import register
        from solila.forms import patch_horizontal_form_helpers, patch_share_order_validation
        from solila.membership import patch_membership_cancellation_withdrawals, patch_share_refunds
        from solila.templatetags.solila_common import richtext

        # Apply the site renderer to every upstream use of the common library.
        register.filter("richtext", richtext)
        patch_horizontal_form_helpers()
        patch_share_order_validation()
        patch_share_refunds()
        patch_membership_cancellation_withdrawals()
