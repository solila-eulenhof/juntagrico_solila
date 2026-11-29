"""Focused checks for the 2.1 compatibility changes, using synthetic data."""

from importlib import import_module
from types import SimpleNamespace

from django.apps import apps
from django.contrib.auth.models import Group, Permission, User
from django.core import mail
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from juntagrico.config import Config
from juntagrico.forms import HorizontalFormMixin, ShareOrderForm
from juntagrico.forms.membership import CreateMembershipWithSharesForm, MembershipForm, MembershipInvitationForm
from juntagrico.mailer import membernotification
from juntagrico.views.share import ShareInvitationForm

from solila.forms import patch_horizontal_form_helpers, patch_share_order_validation
from solila.membership import patch_membership_cancellation_withdrawals


class MembershipSaveGuard21Tests(SimpleTestCase):
    def test_repeated_registration_does_not_wrap_membership_save_again(self):
        registered = MembershipForm.save
        patch_membership_cancellation_withdrawals()
        self.assertIs(MembershipForm.save, registered)


class HorizontalHelper21Tests(SimpleTestCase):
    def test_invitation_helper_changes_do_not_escape_the_instance(self):
        earlier = MembershipForm(required=True)
        earlier_layout = earlier.helper.layout
        invitation = MembershipInvitationForm()
        later = MembershipForm(required=True)
        self.assertFalse(invitation.helper.form_tag)
        self.assertTrue(invitation.helper.disable_csrf)
        for form in (earlier, later):
            self.assertTrue(form.helper.form_tag)
            self.assertFalse(form.helper.disable_csrf)
            self.assertIsNot(form.helper, invitation.helper)
        self.assertIs(earlier.helper.layout, earlier_layout)
        self.assertIsNot(earlier.helper, later.helper)
        self.assertTrue(HorizontalFormMixin.helper.form_tag)
        self.assertFalse(HorizontalFormMixin.helper.disable_csrf)
        self.assertEqual(HorizontalFormMixin.helper.label_class, "col-md-3")

    def test_repeated_registration_does_not_wrap_initialization_again(self):
        registered = HorizontalFormMixin.__init__
        patch_horizontal_form_helpers()
        self.assertIs(HorizontalFormMixin.__init__, registered)


class ShareValidation21Tests(SimpleTestCase):
    def test_blank_required_count_produces_validation_error(self):
        form = ShareOrderForm(required=1, data={"of_member": ""})
        self.assertFalse(form.is_valid())
        self.assertIn("of_member", form.errors)

    def test_primary_and_combined_minimums_still_apply(self):
        required = {"total": 3, "for_primary": 1}
        for own, other, valid in (("", "3", False), ("1", "0", False), ("1", "2", True)):
            with self.subTest(own=own, other=other):
                form = ShareOrderForm(required=required, co_members=[("Invited", 0)],
                                      data={"of_member": own, "of_co_member[0]": other})
                self.assertEqual(form.is_valid(), valid)

    def test_existing_shares_allow_a_blank_additional_order(self):
        form = ShareOrderForm(required=1, existing=1, data={"of_member": ""})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["of_member"], 0)

    def test_invitation_form_uses_the_same_blank_count_fix(self):
        form = ShareInvitationForm(required=1, existing=1, data={"of_member": ""})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["of_member"], 0)

    def test_membership_form_uses_the_same_blank_count_fix(self):
        form_class = CreateMembershipWithSharesForm.create(1, 1)
        form = form_class(data={"of_member": "", "membership": "on"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["of_member"], 0)

    def test_repeated_registration_does_not_wrap_the_fix_again(self):
        registered = ShareOrderForm.clean
        patch_share_order_validation()
        self.assertIs(ShareOrderForm.clean, registered)

    def test_invitation_helper_cannot_disable_later_signup_csrf_or_form_tag(self):
        invitation = ShareInvitationForm(required=1)
        signup = ShareOrderForm(required=1)
        self.assertFalse(invitation.helper.form_tag)
        self.assertTrue(invitation.helper.disable_csrf)
        self.assertTrue(signup.helper.form_tag)
        self.assertFalse(signup.helper.disable_csrf)
        self.assertIsNot(invitation.helper, signup.helper)


class Document21Tests(SimpleTestCase):
    def test_statutes_appear_once_and_are_accepted_at_membership_step(self):
        for _ in range(3):
            self.assertEqual(len(Config.documents("account-signup")), 1)
            self.assertEqual(Config.documents("account-signup-accept"), [])
            self.assertEqual(len(Config.documents("membership-signup-accept")), 1)
        self.assertIn("Statuten_SoliLa_Genossenschaft.pdf", Config.documents("account-signup")[0][1])


@override_settings(EMAIL_BACKEND="juntagrico.backends.email.LocmemEmailBackend", DEBUG=False)
class WelcomeEmail21Tests(TestCase):
    def test_real_welcome_sender_keeps_address_and_confirmation_link(self):
        member = apps.get_model("juntagrico", "Member").objects.create(
            first_name="Welcome", last_name="Regression", email="welcome@example.invalid",
            addr_street="Teststrasse 1", addr_zipcode="4313", addr_location="Möhlin",
            phone="0000000000", confirmed=True,
        )
        mail.outbox.clear()
        token = member.get_hash()
        membernotification.welcome(member, "test-password")
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, [member.email])
        self.assertIn(member.email, message.body)
        self.assertIn(reverse("confirm", args=[token]), message.body)
        self.assertIn("info@solila-eulenhof.ch", message.body)
        self.assertIn("test-password", message.body)


class MembershipPermission21Tests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.direct = User.objects.create_user("direct")
        cls.group_user = User.objects.create_user("group")
        cls.unrelated = User.objects.create_user("unrelated")
        cls.group = Group.objects.create(name="Existing administrators")
        cls.group_user.groups.add(cls.group)

    def setUp(self):
        self.migration = import_module("solila.migrations.0002_preserve_membership_permissions")
        self.permissions = {
            permission.codename: permission for permission in Permission.objects.filter(
                content_type__app_label="juntagrico",
            )
        }

    def transfer(self):
        self.migration.preserve_membership_permissions(apps, SimpleNamespace(connection=connection))

    def test_direct_and_group_roles_receive_only_corresponding_membership_rights(self):
        for old_code, new_code in self.migration.PERMISSION_MAPPING.items():
            self.direct.user_permissions.add(self.permissions[old_code])
            self.group.permissions.add(self.permissions[old_code])
        self.transfer()
        for old_code, new_code in self.migration.PERMISSION_MAPPING.items():
            self.assertTrue(self.direct.user_permissions.filter(pk=self.permissions[old_code].pk).exists())
            self.assertTrue(self.direct.user_permissions.filter(pk=self.permissions[new_code].pk).exists())
            self.assertTrue(self.group.permissions.filter(pk=self.permissions[new_code].pk).exists())
            self.assertTrue(self.group_user.has_perm("juntagrico." + new_code))
        for code in ("can_email_all", "can_email_all_with_membership", "manage_job_messages"):
            self.assertFalse(self.direct.user_permissions.filter(pk=self.permissions[code].pk).exists())
            self.assertFalse(self.group.permissions.filter(pk=self.permissions[code].pk).exists())

    def test_transfer_does_not_grant_other_membership_responsibilities(self):
        self.direct.user_permissions.add(self.permissions["notified_on_member_creation"])
        self.transfer()
        self.assertTrue(self.direct.has_perm("juntagrico.notified_on_membership_creation"))
        self.assertFalse(self.direct.has_perm("juntagrico.change_membership"))
        self.assertFalse(self.unrelated.user_permissions.exists())

    def test_transfer_is_idempotent_and_preserves_preexisting_grants(self):
        self.direct.user_permissions.add(self.permissions["change_member"])
        self.unrelated.user_permissions.add(self.permissions["view_membership"])
        self.transfer()
        first = list(User.user_permissions.through.objects.order_by("user_id", "permission_id").values_list("user_id", "permission_id"))
        self.transfer()
        second = list(User.user_permissions.through.objects.order_by("user_id", "permission_id").values_list("user_id", "permission_id"))
        self.assertEqual(first, second)
        self.assertTrue(self.unrelated.user_permissions.filter(pk=self.permissions["view_membership"].pk).exists())
