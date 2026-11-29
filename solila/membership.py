import datetime
from functools import wraps

from juntagrico.config import Config
from juntagrico.entity.share import Share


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
