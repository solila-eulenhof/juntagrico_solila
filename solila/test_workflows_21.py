"""End-to-end 2.1 workflows with synthetic accounts and captured email."""

from datetime import date, timedelta
from importlib import import_module
from types import SimpleNamespace
import uuid

from django.apps import apps
from django.core import mail
from django.db import connection
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from juntagrico.mailer import membernotification

from solila import test_upgrade as legacy


Membership = apps.get_model("juntagrico", "Membership")
Invitee = apps.get_model("juntagrico", "Invitee")
Share = apps.get_model("juntagrico", "Share")


class InvitationWorkflowTests(legacy.UpgradeFixtures, TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.invitation = Invitee.objects.create(
            first_name="Invited", last_name="Regression", email="invited@example.invalid",
            invited_by=self.insider, subscription=self.subscription, shares=1,
        )

    def post(self, url, data):
        return self.client.post(url, {**data, "csrfmiddlewaretoken": self.client.cookies["csrftoken"].value})

    def test_new_account_acceptance_creates_requested_membership_and_unpaid_share(self):
        url = reverse("invitation-new", args=[self.invitation.key])
        self.assertEqual(self.client.get(url).status_code, 200)
        data = legacy.SignupFlowTests.member_data(self.invitation.email, "Invited")
        data.update(membership="on", of_member="1")
        self.assertRedirects(self.post(url, data), reverse("welcome"), fetch_redirect_response=False)
        account = legacy.Member.objects.get(email=self.invitation.email)
        self.assertTrue(account.subscriptions.filter(pk=self.subscription.pk).exists())
        self.assertIsNone(account.memberships.get().activation_date)
        self.assertIsNone(account.share_set.get().paid_date)
        self.assertFalse(Invitee.objects.filter(pk=self.invitation.pk).exists())
        self.assertTrue(any(account.email in message.to and "Bestätigungslink" in message.body for message in mail.outbox))
        self.assertTrue(any(self.insider.email in message.to and "angenommen" in message.subject for message in mail.outbox))
        count = legacy.Member.objects.count()
        self.client.get(url)
        self.assertEqual(legacy.Member.objects.count(), count)

    def test_existing_account_accepts_without_duplicate_account_or_share(self):
        Membership.objects.create(account=self.outsider, activation_date=date.today() - timedelta(days=10))
        Share.objects.create(member=self.outsider, paid_date=date.today())
        self.login_as(self.outsider)
        url = reverse("invitation-existing", args=[self.invitation.key])
        self.assertEqual(self.client.get(url).status_code, 200)
        count = legacy.Member.objects.count()
        self.assertRedirects(self.post(url, {}), reverse("subscription-landing"), fetch_redirect_response=False)
        self.assertEqual(legacy.Member.objects.count(), count)
        self.assertEqual(self.outsider.share_set.count(), 1)
        self.assertEqual(self.outsider.memberships.count(), 1)
        self.assertTrue(self.outsider.subscriptions.filter(pk=self.subscription.pk).exists())
        self.assertFalse(Invitee.objects.filter(pk=self.invitation.pk).exists())

    def test_rejection_notifies_inviter_without_creating_an_account(self):
        self.client.get(reverse("invitation", args=[self.invitation.key]))
        response = self.post(reverse("invitation-reject"), {"key": str(self.invitation.key)})
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Invitee.objects.filter(pk=self.invitation.pk).exists())
        self.assertFalse(legacy.Member.objects.filter(email=self.invitation.email).exists())
        self.assertTrue(any(self.insider.email in message.to and "abgelehnt" in message.subject for message in mail.outbox))

    def test_invalid_invitation_creates_no_records(self):
        count = legacy.Member.objects.count()
        response = self.client.get(reverse("invitation-new", args=[uuid.uuid4()]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(legacy.Member.objects.count(), count)

    def test_rejection_requires_csrf_token(self):
        response = self.client.post(reverse("invitation-reject"), {"key": str(self.invitation.key)})
        self.assertEqual(response.status_code, 403)
        self.assertTrue(Invitee.objects.filter(pk=self.invitation.pk).exists())

    def test_another_visitors_invitation_does_not_break_subscription_handoff(self):
        visitor = Client(enforce_csrf_checks=True)
        self.assertEqual(visitor.get(reverse("invitation-new", args=[self.invitation.key])).status_code, 200)
        Membership.objects.create(account=self.outsider, activation_date=date.today())
        legacy.SubscriptionMembership.objects.create(
            subscription=self.subscription, member=self.outsider, join_date=date.today(),
        )
        self.login_as(self.insider)
        url = reverse("primary-change", args=[self.subscription.pk])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        handoff_form = legacy.post_form_containing(response, "primary_member")
        self.assertIsNotNone(handoff_form, "Handoff selection must be inside a POST form")
        self.assertTrue({"csrfmiddlewaretoken", "submit"} <= handoff_form["fields"])
        self.assertEqual(self.client.post(url, {"primary_member": self.outsider.pk}).status_code, 403)
        self.assertEqual(self.post(url, {"primary_member": self.outsider.pk}).status_code, 302)
        self.subscription.refresh_from_db()
        self.assertEqual(self.subscription.primary_member_id, self.outsider.pk)

    def test_insufficient_invited_share_order_creates_no_account(self):
        url = reverse("invitation-new", args=[self.invitation.key])
        self.client.get(url)
        data = legacy.SignupFlowTests.member_data(self.invitation.email, "Invited")
        data.update(membership="on", of_member="")
        response = self.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertIn("of_member", response.context["share_form"].errors)
        self.assertFalse(legacy.Member.objects.filter(email=self.invitation.email).exists())


class ManualMembershipWorkflowTests(legacy.UpgradeFixtures, TestCase):
    def grant_membership_responsibilities(self):
        self.grant(self.coordinator, "view_member", "change_member", "notified_on_member_creation")
        migration = import_module("solila.migrations.0002_preserve_membership_permissions")
        migration.preserve_membership_permissions(apps, SimpleNamespace(connection=connection))

    def test_existing_share_holder_requests_membership_without_another_share(self):
        self.grant_membership_responsibilities()
        Share.objects.create(member=self.outsider, paid_date=date.today())
        self.login_as(self.outsider)
        response = self.client.post(reverse("membership-create"), {"membership": "on", "of_member": ""})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.outsider.share_set.count(), 1)
        self.assertIsNone(self.outsider.memberships.get().activation_date)
        self.assertTrue(any(self.coordinator.email in message.to for message in mail.outbox))

    def test_payment_does_not_approve_a_requested_membership(self):
        membership = Membership.objects.create(account=self.outsider)
        share = Share.objects.create(member=self.outsider)
        share.paid_date = date.today()
        share.save()
        membership.refresh_from_db()
        self.assertIsNone(membership.activation_date)

    def test_refund_does_not_confirm_a_pending_membership_departure(self):
        yesterday = date.today() - timedelta(days=1)
        membership = Membership.objects.create(account=self.outsider,
            activation_date=yesterday, cancellation_date=yesterday)
        share = Share.objects.create(member=self.outsider, paid_date=yesterday,
            cancelled_date=yesterday, termination_date=yesterday)
        self.login_as(self.admin)
        self.assertEqual(self.client.post(reverse("manage-share-payout-single", args=[share.pk])).status_code, 302)
        share.refresh_from_db()
        membership.refresh_from_db()
        self.assertEqual(share.payback_date, date.today())
        self.assertIsNone(membership.deactivation_date)

    def test_authorized_staff_explicitly_activates_and_deactivates_without_new_emails(self):
        self.grant_membership_responsibilities()
        membership = Membership.objects.create(account=self.outsider)
        self.login_as(self.coordinator)
        self.assertEqual(self.client.get(reverse("manage-membership-requested")).status_code, 200)
        mail.outbox.clear()
        data = {"membership_ids": str(membership.pk)}
        self.assertEqual(self.client.post(reverse("manage-membership-activate"), data).status_code, 302)
        membership.refresh_from_db()
        self.assertEqual(membership.activation_date, date.today())
        self.assertEqual(self.client.post(reverse("manage-membership-deactivate"), data).status_code, 302)
        membership.refresh_from_db()
        self.assertEqual(membership.deactivation_date, date.today())
        self.assertEqual(mail.outbox, [])

    def test_upstream_automatic_refund_behavior_remains_available_when_enabled(self):
        yesterday = date.today() - timedelta(days=1)
        membership = Membership.objects.create(account=self.outsider,
            activation_date=yesterday, cancellation_date=yesterday)
        share = Share.objects.create(member=self.outsider, paid_date=yesterday,
            cancelled_date=yesterday, termination_date=yesterday)
        with override_settings(MEMBERSHIP={"sync_shares": True}):
            share.payback()
        membership.refresh_from_db()
        self.assertEqual(membership.deactivation_date, date.today())

    def test_ordinary_account_cannot_approve_its_own_membership(self):
        membership = Membership.objects.create(account=self.outsider)
        self.login_as(self.outsider)
        self.assertEqual(self.client.post(reverse("manage-membership-activate"),
            {"membership_ids": str(membership.pk)}).status_code, 302)
        membership.refresh_from_db()
        self.assertIsNone(membership.activation_date)

    def test_membership_cancellation_remains_pending_staff_confirmation(self):
        membership = Membership.objects.create(account=self.outsider, activation_date=date.today())
        share = Share.objects.create(member=self.outsider, paid_date=date.today())
        self.login_as(self.outsider)
        response = self.client.post(reverse("cancel"), {
            "membership": "False", "account": "True", "shares": "0",
            "addr_street": self.outsider.addr_street, "addr_zipcode": self.outsider.addr_zipcode,
            "addr_location": self.outsider.addr_location,
        })
        self.assertEqual(response.status_code, 302,
                         response.context["form"].errors if response.context else "Expected successful cancellation")
        membership.refresh_from_db()
        share.refresh_from_db()
        self.assertEqual(membership.cancellation_date, date.today())
        self.assertIsNone(membership.deactivation_date)
        self.assertIsNone(share.cancelled_date)

    def test_new_notifications_are_disabled_while_sender_works_when_enabled(self):
        membership = Membership.objects.create(account=self.outsider, activation_date=date.today())
        parts = list(self.subscription.parts.all())
        def notifications():
            membernotification.membership_activated(membership)
            membernotification.membership_deactivated(membership)
            membernotification.subscription_activated(parts)
            membernotification.subscription_deactivated(parts)
        mail.outbox.clear()
        notifications()
        self.assertEqual(mail.outbox, [])
        with override_settings(DISABLE_NOTIFICATIONS=[]):
            notifications()
        self.assertEqual(len(mail.outbox), 4)
