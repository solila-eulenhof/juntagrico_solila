import datetime
from functools import wraps

from django.core.exceptions import PermissionDenied
from juntagrico.config import Config
from juntagrico.entity.share import Share
from juntagrico.forms.membership import MembershipForm


class MembershipStaffReviewRequired(PermissionDenied):
    """A member cannot undo a cancellation under manual staff approval."""


def membership_requires_staff_review(account):
    return (
        Config.enable_membership()
        and not Config.membership('sync_shares')
        and account.memberships.active_or_requested().canceled().exists()
    )


def patch_membership_cancellation_withdrawals():
    """Preserve canceled membership history until staff explicitly reviews it."""
    original_save = MembershipForm.save
    if getattr(original_save, '_solila_staff_review_fix', False):
        return

    @wraps(original_save)
    def save(self, account, comment=None):
        if self.cleaned_data.get('membership') and membership_requires_staff_review(account):
            raise MembershipStaffReviewRequired
        return original_save(self, account, comment)

    save._solila_staff_review_fix = True
    MembershipForm.save = save


def patch_share_refunds():
    """Honor manual membership handling when recording a share refund.

    Upstream 2.1.1's payback method deactivates a canceled membership regardless
    of sync_shares. Preserve that behavior only when synchronization is enabled.
    """
    original_payback = Share.payback
    if getattr(original_payback, '_solila_manual_membership_fix', False):
        return

    @wraps(original_payback)
    def payback(self, date=None):
        if Config.membership('sync_shares'):
            return original_payback(self, date)
        self.payback_date = date or datetime.date.today()
        self.save()

    payback._solila_manual_membership_fix = True
    Share.payback = payback
