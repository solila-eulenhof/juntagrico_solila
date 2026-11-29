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


class ExistingAccountSignup21Tests(legacy.UpgradeFixtures, TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.login_as(self.outsider)

    def post(self, route, data):
        return self.client.post(reverse(route), {
            **data, "csrfmiddlewaretoken": self.client.cookies["csrftoken"].value,
        })

    def select_regular_subscription(self):
        response = self.client.get(reverse("cs-subscription"))
        self.assertEqual(response.status_code, 200)
        data = {key: "0" for key in response.context["form"].fields if key.startswith("amount[")}
        data[f"amount[{self.standard.pk}]"] = "1"
        self.assertRedirects(self.post("cs-subscription", data), reverse("cs-depot"), fetch_redirect_response=False)
        self.client.get(reverse("cs-depot"))
        self.assertRedirects(self.post("cs-depot", {"depot": self.depot.pk}), reverse("cs-start"), fetch_redirect_response=False)
        response = self.client.get(reverse("cs-start"))
        start = response.context["subscriptionform"].initial["start_date"].isoformat()
        self.assertRedirects(self.post("cs-start", {"start_date": start}), reverse("cs-co-members"), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("cs-co-members")).status_code, 200)
        return self.client.get(reverse("cs-co-members") + "?next")

    def request_membership(self, response):
        self.assertRedirects(response, reverse("cs-membership"), fetch_redirect_response=False)
        response = self.client.get(reverse("cs-membership"))
        self.assertIsNotNone(legacy.post_form_containing(response, "membership"))
        self.assertEqual(self.post("cs-membership", {}).status_code, 200)
        self.assertRedirects(self.client.get(reverse("cs-summary")), reverse("cs-membership"), fetch_redirect_response=False)
        self.assertFalse(legacy.Subscription.objects.filter(primary_member=self.outsider).exists())
        self.assertRedirects(self.post("cs-membership", {"membership": "on"}), reverse("cs-shares"), fetch_redirect_response=False)

    def finish_order(self):
        self.assertEqual(self.client.get(reverse("cs-shares")).status_code, 200)
        self.assertRedirects(self.post("cs-shares", {"of_member": "1"}), reverse("cs-summary"), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse("cs-summary")).status_code, 200)
        self.assertEqual(self.post("cs-summary", {"comment": "Membership regression"}).status_code, 302)
        subscription = legacy.Subscription.objects.get(primary_member=self.outsider)
        self.assertEqual(subscription.parts.get().type_id, self.standard.pk)

    def test_ended_membership_requires_a_new_request_before_ordering(self):
        former = Membership.objects.create(account=self.outsider,
            activation_date=date.today() - timedelta(days=100),
            cancellation_date=date.today() - timedelta(days=30),
            deactivation_date=date.today() - timedelta(days=10))
        self.request_membership(self.select_regular_subscription())
        self.finish_order()
        former.refresh_from_db()
        self.assertEqual(former.deactivation_date, date.today() - timedelta(days=10))
        requested = self.outsider.memberships.exclude(pk=former.pk).get()
        self.assertIsNone(requested.activation_date)
        self.assertIsNone(requested.cancellation_date)

    def test_active_membership_skips_reapplication_and_is_unchanged(self):
        membership = Membership.objects.create(account=self.outsider, activation_date=date.today() - timedelta(days=10))
        self.assertRedirects(self.select_regular_subscription(), reverse("cs-shares"), fetch_redirect_response=False)
        self.finish_order()
        self.assertEqual(self.outsider.memberships.count(), 1)
        membership.refresh_from_db()
        self.assertEqual(membership.activation_date, date.today() - timedelta(days=10))
        self.assertIsNone(membership.cancellation_date)

    def test_pending_membership_is_not_requested_again(self):
        membership = Membership.objects.create(account=self.outsider)
        self.assertRedirects(self.select_regular_subscription(), reverse("cs-shares"), fetch_redirect_response=False)
        self.finish_order()
        self.assertEqual(self.outsider.memberships.count(), 1)
        membership.refresh_from_db()
        self.assertIsNone(membership.activation_date)

    def test_canceled_current_membership_requires_staff_review(self):
        membership = Membership.objects.create(account=self.outsider,
            activation_date=date.today() - timedelta(days=30), cancellation_date=date.today())
        self.assertRedirects(self.select_regular_subscription(), reverse("cs-membership"), fetch_redirect_response=False)
        for response in (self.client.get(reverse("cs-membership")),
                         self.post("cs-membership", {"membership": "on"})):
            self.assertContains(response, "Mitgliederverwaltung kontaktieren")
        self.assertFalse(legacy.Subscription.objects.filter(primary_member=self.outsider).exists())
        self.assertEqual(self.outsider.memberships.count(), 1)
        membership.refresh_from_db()
        self.assertEqual(membership.cancellation_date, date.today())

    def test_account_without_membership_must_request_one(self):
        self.request_membership(self.select_regular_subscription())
        self.finish_order()
        self.assertIsNone(self.outsider.memberships.get().activation_date)

    def test_account_with_historical_and_current_membership_uses_current_one(self):
        Membership.objects.create(account=self.outsider,
            activation_date=date.today() - timedelta(days=100), cancellation_date=date.today() - timedelta(days=30),
            deactivation_date=date.today() - timedelta(days=10))
        current = Membership.objects.create(account=self.outsider, activation_date=date.today() - timedelta(days=5))
        self.assertRedirects(self.select_regular_subscription(), reverse("cs-shares"), fetch_redirect_response=False)
        self.finish_order()
        self.assertEqual(self.outsider.memberships.count(), 2)
        current.refresh_from_db()
        self.assertEqual(current.activation_date, date.today() - timedelta(days=5))


class CancellationWithdrawal21Tests(legacy.UpgradeFixtures, TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)
        self.grant(self.coordinator, "notified_on_membership_creation")

    def make_canceled_membership(self, end):
        return Membership.objects.create(account=self.outsider,
            activation_date=date.today() - timedelta(days=100),
            cancellation_date=date.today() - timedelta(days=30), deactivation_date=end)

    def post(self, url, data):
        return self.client.post(url, {**data,
            "csrfmiddlewaretoken": self.client.cookies["csrftoken"].value})

    def assert_contact_staff(self, response):
        self.assertContains(response, "Mitgliederverwaltung kontaktieren")
        self.assertContains(response, "mailto:info@solila-eulenhof.ch")

    def test_cancellations_ending_today_later_or_without_end_need_staff_with_paid_or_unpaid_share(self):
        for offset in (0, 7, None):
            for paid in (False, True):
                with self.subTest(end_in_days=offset, paid_share=paid):
                    account = self.make_member(f"Rejoin{offset}{paid}")
                    end = date.today() + timedelta(days=offset) if offset is not None else None
                    membership = Membership.objects.create(account=account,
                        activation_date=date.today() - timedelta(days=100),
                        cancellation_date=date.today() - timedelta(days=30), deactivation_date=end)
                    share = Share.objects.create(member=account, paid_date=date.today() if paid else None)
                    before = Membership.objects.filter(pk=membership.pk).values().get()
                    self.login_as(account)
                    profile = self.client.get(reverse("profile"))
                    self.assertNotContains(profile, "Kündigung zurückziehen")
                    self.assertContains(profile, "Mitgliederverwaltung kontaktieren")
                    mail.outbox.clear()
                    url = reverse("membership-create")
                    self.assert_contact_staff(self.client.get(url))
                    self.assert_contact_staff(self.post(url, {"membership": "on", "of_member": "2"}))
                    self.assertEqual(Membership.objects.filter(pk=membership.pk).values().get(), before)
                    self.assertEqual(account.memberships.count(), 1)
                    self.assertEqual(account.share_set.count(), 1)
                    share.refresh_from_db()
                    self.assertEqual(share.paid_date, date.today() if paid else None)
                    self.assertEqual(mail.outbox, [])

    def test_past_membership_can_request_new_membership_visible_for_staff_approval(self):
        former = self.make_canceled_membership(date.today() - timedelta(days=1))
        before = Membership.objects.filter(pk=former.pk).values().get()
        Share.objects.create(member=self.outsider)
        self.login_as(self.outsider)
        url = reverse("membership-create")
        self.assertEqual(self.client.get(url).status_code, 200)
        mail.outbox.clear()
        self.assertEqual(self.post(url, {"membership": "on", "of_member": ""}).status_code, 302)
        requested = self.outsider.memberships.exclude(pk=former.pk).get()
        self.assertIsNone(requested.activation_date)
        self.assertEqual(Membership.objects.filter(pk=former.pk).values().get(), before)
        self.assertTrue(any(self.coordinator.email in m.to and "beantragt" in m.subject for m in mail.outbox))
        self.login_as(self.admin)
        response = self.client.get(reverse("manage-membership-requested"))
        self.assertContains(response, self.outsider.email)
        self.assertEqual(self.post(reverse("manage-membership-activate"), {"membership_ids": str(requested.pk)}).status_code, 302)
        requested.refresh_from_db()
        self.assertEqual(requested.activation_date, date.today())
        self.assertEqual(Membership.objects.filter(pk=former.pk).values().get(), before)

    def test_invitation_cannot_withdraw_cancellation_or_create_shares(self):
        membership = self.make_canceled_membership(date.today() + timedelta(days=7))
        before = Membership.objects.filter(pk=membership.pk).values().get()
        invitation = Invitee.objects.create(first_name="Reader", last_name="Regression",
            email=self.outsider.email, invited_by=self.insider, subscription=self.subscription, shares=1)
        self.login_as(self.outsider)
        self.client.get(reverse("profile"))
        mail.outbox.clear()
        url = reverse("invitation-existing", args=[invitation.key])
        self.assert_contact_staff(self.client.get(url))
        self.assert_contact_staff(self.post(url, {"membership": "on", "of_member": "1"}))
        self.assertEqual(Membership.objects.filter(pk=membership.pk).values().get(), before)
        self.assertTrue(Invitee.objects.filter(pk=invitation.pk).exists())
        self.assertFalse(self.outsider.subscriptions.exists())
        self.assertFalse(self.outsider.share_set.exists())
        self.assertEqual(mail.outbox, [])

    def test_prepared_signup_summary_cannot_withdraw_cancellation(self):
        membership = self.make_canceled_membership(date.today())
        before = Membership.objects.filter(pk=membership.pk).values().get()
        self.login_as(self.outsider)
        self.client.get(reverse("profile"))
        session = self.client.session
        session["signup"] = {"subscriptions": {str(self.standard.pk): 1},
            "depot": self.depot.pk, "start_date": date.today().isoformat(),
            "co_members_done": True, "membership": True, "shares": {"of_member": 1}}
        session.save()
        mail.outbox.clear()
        url = reverse("cs-summary")
        self.assert_contact_staff(self.client.get(url))
        self.assert_contact_staff(self.post(url, {"comment": "Cannot bypass staff"}))
        self.assertEqual(Membership.objects.filter(pk=membership.pk).values().get(), before)
        self.assertFalse(self.outsider.subscriptions.exists())
        self.assertFalse(self.outsider.share_set.exists())
        self.assertEqual(mail.outbox, [])

    def test_membership_form_itself_refuses_to_clear_cancellation(self):
        from juntagrico.forms.membership import CreateMembershipForm
        membership = self.make_canceled_membership(date.today())
        form = CreateMembershipForm(data={"membership": "on"})
        self.assertTrue(form.is_valid())
        # No application view is involved: the shared save method is guarded too.
        from django.core.exceptions import PermissionDenied
        with self.assertRaises(PermissionDenied):
            form.save(self.outsider)
        membership.refresh_from_db()
        self.assertEqual(membership.deactivation_date, date.today())

    def test_upstream_cancellation_withdrawal_remains_available_when_sync_enabled(self):
        membership = self.make_canceled_membership(date.today() + timedelta(days=7))
        Share.objects.create(member=self.outsider, paid_date=date.today())
        self.login_as(self.outsider)
        with override_settings(MEMBERSHIP={"enable": True, "required_shares": 1, "sync_shares": True}):
            url = reverse("membership-create")
            self.assertEqual(self.client.get(url).status_code, 200)
            self.assertEqual(self.post(url, {"membership": "on", "of_member": ""}).status_code, 302)
        membership.refresh_from_db()
        self.assertIsNone(membership.cancellation_date)
        self.assertIsNone(membership.deactivation_date)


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
