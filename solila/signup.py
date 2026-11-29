from juntagrico.config import Config
from juntagrico.util.sessions import SignupManager as UpstreamSignupManager


class SignupManager(UpstreamSignupManager):
    def membership_ok(self):
        """Only skip reapplication for an uncanceled current/pending membership.

        Juntagrico 2.1.1 checks for canceled memberships instead, allowing former
        members to bypass this step while asking current members to reapply.
        Keep upstream's session-consent and optional-membership rules intact.
        """
        return (
            (
                self.request.user.is_authenticated
                and self.request.user.member.memberships.active_or_requested().not_canceled().exists()
            )
            or self.get('membership') is not None
            or (self.requires_membership() == '' and Config.membership('skip_if_optional'))
        )
