"""Behavioral upgrade checks, using synthetic records and isolated test settings.

Keep business assertions when upstream APIs change. The fixture construction,
share field names, mail transport adapter, and unconfirmed-login expectation are
the 1.7-specific parts to revisit during the 2.0 implementation.
"""

from copy import deepcopy
from datetime import date, datetime
from io import BytesIO, StringIO
import json
import os
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

from django.apps import apps
from django.conf import settings
from django.contrib.auth.models import Permission
from django.core import mail
from django.core.files.storage import default_storage
from django.core.management import call_command
from django.core.management.base import CommandError
from django.template.loader import render_to_string
from django.test import Client, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from juntagrico.mailer import EmailSender
from openpyxl import load_workbook
from pypdf import PdfReader

from solila.management.commands.upgrade_baseline import validate_target
from solila.upgrade_baseline import capture_baseline, compare_baselines


(ActivityArea, Depot, JobType, Location, MailTemplate, Member, RecuringJob,
 Subscription, SubscriptionMembership, SubscriptionPart, SubscriptionProduct,
 SubscriptionSize, SubscriptionType, Tour) = (
    apps.get_model("juntagrico", name) for name in (
        "ActivityArea", "Depot", "JobType", "Location", "MailTemplate", "Member", "RecuringJob",
        "Subscription", "SubscriptionMembership", "SubscriptionPart", "SubscriptionProduct",
        "SubscriptionSize", "SubscriptionType", "Tour",
    )
)


class UpgradeFixtures:
    @staticmethod
    def make_member(name, **kwargs):
        return Member.objects.create(
            first_name=name, last_name="Regression", email=f"{name.lower()}@example.invalid",
            addr_street="Teststrasse 1", addr_zipcode="4313", addr_location="Möhlin",
            phone="0000000000", confirmed=True, **kwargs,
        )

    @classmethod
    def setUpTestData(cls):
        cls.coordinator = cls.make_member("Coordinator")
        cls.insider = cls.make_member("Subscriber")
        cls.outsider = cls.make_member("Reader")
        cls.admin = cls.make_member("Admin")
        cls.admin.user.is_staff = cls.admin.user.is_superuser = True
        cls.admin.user.save()
        cls.location = Location.objects.create(
            name="Test location", addr_street="Teststrasse 1", addr_zipcode="4313",
            addr_location="Möhlin", description="Public location instructions",
            latitude="47.56", longitude="7.85",
        )
        cls.depot = Depot.objects.create(
            name="Test depot", contact=cls.coordinator, weekday=2, location=cls.location,
            description="Public depot instructions", access_information="PRIVATE ACCESS 0042",
            tour=Tour.objects.create(name="Test tour"),
        )
        cls.area = ActivityArea.objects.create(name="Test garden", coordinator=cls.coordinator)
        cls.area.members.add(cls.insider)
        cls.product = SubscriptionProduct.objects.create(name="Test vegetables")
        cls.size = SubscriptionSize.objects.create(
            product=cls.product, name="Small basket", long_name="Small basket", units=1,
        )
        cls.standard = SubscriptionType.objects.create(
            size=cls.size, name="Regular season", shares=1, price="750.00", required_assignments=16,
        )
        cls.trial = SubscriptionType.objects.create(
            size=cls.size, name="Probemonat", shares=0, price="63.00",
            required_assignments=0, trial=True, trial_days=28,
        )
        hidden_size = SubscriptionSize.objects.create(
            product=cls.product, name="Hidden basket", long_name="Hidden basket", units=2,
            visible=False, depot_list=False,
        )
        cls.hidden_type = SubscriptionType.objects.create(
            size=hidden_size, name="Hidden offer", shares=1, price="100.00", required_assignments=0,
        )
        cls.subscription = Subscription.objects.create(
            depot=cls.depot, start_date=date.today(),
        )
        SubscriptionMembership.objects.create(
            subscription=cls.subscription, member=cls.insider,
        )
        SubscriptionPart.objects.create(
            subscription=cls.subscription, type=cls.standard,
        )
        cls.subscription.primary_member = cls.insider
        cls.subscription.activation_date = date.today()
        cls.subscription.save()
        cls.job_type = JobType.objects.create(
            name="Garden work", activityarea=cls.area, location=cls.location, default_duration=2,
        )

    def login_as(self, member):
        self.client.force_login(member.user)

    def grant(self, member, *codenames):
        member.user.user_permissions.add(*Permission.objects.filter(
            content_type__app_label="juntagrico", codename__in=codenames,
        ))
        self.assertEqual(Permission.objects.filter(
            content_type__app_label="juntagrico", codename__in=codenames,
        ).count(), len(codenames))


class SignupFlowTests(UpgradeFixtures, TestCase):
    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

    @staticmethod
    def member_data(email, first_name="Signup"):
        return {
            "first_name": first_name, "last_name": "Regression", "email": email,
            "addr_street": "Teststrasse 1", "addr_zipcode": "4313", "addr_location": "Möhlin",
            "phone": "0000000000", "mobile_phone": "", "birthday": "", "agb": "on",
        }

    def post(self, route, data):
        return self.client.post(reverse(route), {
            **data, "csrfmiddlewaretoken": self.client.cookies["csrftoken"].value,
        })

    def redirects_to(self, response, route):
        self.assertRedirects(response, reverse(route), fetch_redirect_response=False)

    def reach_share_selection(self, subtype, co_member=False):
        self.assertEqual(self.client.get(reverse("signup")).status_code, 200)
        self.email = "signup@example.invalid"
        self.redirects_to(self.post("signup", self.member_data(self.email)), "cs-subscription")
        response = self.client.get(reverse("cs-subscription"))
        form = response.context["form"]
        self.assertIn(f"amount[{subtype.pk}]", form.fields)
        self.assertNotIn(f"amount[{self.hidden_type.pk}]", form.fields)
        data = {key: "0" for key in form.fields if key.startswith("amount[")}
        data[f"amount[{subtype.pk}]"] = "2" if co_member else "1"
        self.redirects_to(self.post("cs-subscription", data), "cs-depot")
        response = self.client.get(reverse("cs-depot"))
        self.assertContains(response, "Public depot instructions")
        self.assertNotContains(response, "PRIVATE ACCESS 0042")
        self.redirects_to(self.post("cs-depot", {"depot": self.depot.pk}), "cs-start")
        response = self.client.get(reverse("cs-start"))
        self.start_date = response.context["subscriptionform"].initial["start_date"]
        self.redirects_to(self.post("cs-start", {"start_date": self.start_date.isoformat()}), "cs-co-members")
        self.assertEqual(self.client.get(reverse("cs-co-members")).status_code, 200)
        if co_member:
            response = self.post("cs-co-members", self.member_data("comember@example.invalid", "CoMember"))
            self.assertEqual(response.status_code, 302)
        self.redirects_to(self.client.get(reverse("cs-co-members") + "?next"), "cs-shares")
        self.assertContains(self.client.get(reverse("cs-shares")), "Für einen Probemonat ist die Einzahlung")

    def finish_signup(self, subtype, co_member=False):
        self.reach_share_selection(subtype, co_member)
        shares = {"shares_mainmember": "1"}
        if co_member:
            shares["comember@example.invalid"] = "1"
        self.redirects_to(self.post("cs-shares", shares), "cs-summary")
        self.assertEqual(self.client.get(reverse("cs-summary")).status_code, 200)
        response = self.post("cs-summary", {"comment": "Regression signup note"})
        self.redirects_to(response, "welcome-with-sub")
        self.assertContains(self.client.get(response.url), "Herzlich willkommen bei der SoliLa!")
        member = Member.objects.get(email=self.email)
        subscription = Subscription.objects.get(primary_member=member)
        self.assertEqual(member.signup_comment, "Regression signup note")
        self.assertEqual(subscription.depot_id, self.depot.pk)
        self.assertEqual(subscription.start_date, self.start_date)
        self.assertEqual(subscription.parts.filter(type=subtype).count(), 2 if co_member else 1)
        self.assertEqual(member.share_set.count(), 1)
        self.assertIsNone(member.share_set.get().paid_date)
        return member, subscription

    def test_regular_signup_confirmation_and_password_login(self):
        member, _ = self.finish_signup(self.standard)
        welcome = next(message for message in mail.outbox
                       if self.email in message.to and "Bestätigungslink" in message.body)
        self.assertIn("info@solila-eulenhof.ch", welcome.body)
        password = re.search(r"Passwort:\s*(\S+)", welcome.body).group(1)
        self.assertFalse(member.confirmed)
        self.assertEqual(self.client.get(reverse("confirm", args=[member.get_hash()])).status_code, 302)
        member.refresh_from_db()
        self.assertTrue(member.confirmed)
        self.client.get(reverse("login"))
        self.assertEqual(self.post("login", {"username": self.email.upper(), "password": password}).status_code, 302)
        self.assertEqual(str(self.client.session["_auth_user_id"]), str(member.user_id))
        self.assertEqual(self.client.get(reverse("profile")).status_code, 200)

    def test_trial_signup_creates_an_unpaid_share_and_28_day_trial(self):
        _, subscription = self.finish_signup(self.trial)
        part = subscription.parts.get()
        self.assertEqual(part.type.trial_days, 28)
        self.assertEqual(part.type.shares, 0)
        self.assertEqual(str(part.type.price), "63.00")

    def test_co_member_signup_keeps_membership_and_share_allocation(self):
        _, subscription = self.finish_signup(self.standard, co_member=True)
        co_member = Member.objects.get(email="comember@example.invalid")
        self.assertTrue(SubscriptionMembership.objects.filter(member=co_member, subscription=subscription).exists())
        self.assertEqual(co_member.share_set.count(), 1)
        self.assertIsNone(co_member.share_set.get().paid_date)

    def test_missing_or_zero_shares_cannot_complete_trial_signup(self):
        # SoliLa's wording waives payment for a trial; it does not waive ordering
        # the global minimum share. Record the actual pre-upgrade behavior.
        self.reach_share_selection(self.trial)
        for data in ({}, {"shares_mainmember": "0"}):
            with self.subTest(data=data):
                self.assertEqual(self.post("cs-shares", data).status_code, 200)
                self.assertFalse(Member.objects.filter(email=self.email).exists())

    def test_insufficient_combined_shares_cannot_complete_co_member_signup(self):
        self.reach_share_selection(self.standard, co_member=True)
        response = self.post("cs-shares", {"shares_mainmember": "1", "comember@example.invalid": "0"})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Member.objects.filter(email=self.email).exists())

    def test_signup_rejects_duplicate_email_ignoring_case(self):
        self.client.get(reverse("signup"))
        response = self.post("signup", self.member_data(self.outsider.email.upper()))
        self.assertEqual(response.status_code, 200)
        self.assertIn("email", response.context["form"].errors)

    def test_signup_requires_csrf_token(self):
        self.client.get(reverse("signup"))
        response = self.client.post(reverse("signup"), self.member_data("csrf@example.invalid"))
        self.assertEqual(response.status_code, 403)

    def test_skipping_signup_steps_returns_to_signup(self):
        self.redirects_to(self.client.get(reverse("cs-summary")), "signup")


class LoginTests(UpgradeFixtures, TestCase):
    def setUp(self):
        self.outsider.user.set_password("test-password")
        self.outsider.user.save()

    def test_wrong_password_does_not_authenticate(self):
        response = self.client.post(reverse("login"), {"username": self.outsider.email, "password": "wrong"})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_unconfirmed_login_1_7_baseline(self):
        # Intentional 2.0 change: replace this expectation with the confirmation
        # prompt, while keeping the confirmed-user login test above.
        self.outsider.confirmed = False
        self.outsider.save()
        response = self.client.post(reverse("login"), {"username": self.outsider.email, "password": "test-password"})
        self.assertRedirects(response, "/", fetch_redirect_response=False)
        self.assertEqual(str(self.client.session["_auth_user_id"]), str(self.outsider.user_id))

    def test_invalid_confirmation_token_does_not_confirm_member(self):
        self.outsider.confirmed = False
        self.outsider.save()
        self.client.get(reverse("confirm", args=["invalid-token"]))
        self.outsider.refresh_from_db()
        self.assertFalse(self.outsider.confirmed)


class DepotPrivacyAndAccessTests(UpgradeFixtures, TestCase):
    def test_depot_member_sees_private_access_instructions(self):
        self.login_as(self.insider)
        self.assertContains(self.client.get(reverse("depot", args=[self.depot.pk])), "PRIVATE ACCESS 0042")

    def test_other_member_cannot_see_private_access_instructions(self):
        self.login_as(self.outsider)
        response = self.client.get(reverse("depot", args=[self.depot.pk]))
        self.assertContains(response, "Public depot instructions")
        self.assertNotContains(response, "PRIVATE ACCESS 0042")

    def test_anonymous_depot_request_requires_login(self):
        response = self.client.get(reverse("depot", args=[self.depot.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response.url)

    def test_area_coordinator_can_list_members_in_own_area(self):
        self.grant(self.coordinator, "is_area_admin")
        self.login_as(self.coordinator)
        self.assertEqual(self.client.get(reverse("manage-area-member", args=[self.area.pk])).status_code, 200)

    def test_ordinary_member_cannot_list_area_members(self):
        self.login_as(self.outsider)
        self.assertEqual(self.client.get(reverse("manage-area-member", args=[self.area.pk])).status_code, 403)

    def test_area_coordinator_cannot_list_another_areas_members(self):
        other = ActivityArea.objects.create(name="Other garden", coordinator=self.outsider)
        self.grant(self.coordinator, "is_area_admin")
        self.login_as(self.coordinator)
        self.assertIn(self.client.get(reverse("manage-area-member", args=[other.pk])).status_code, (403, 404))

    def test_depot_coordinator_can_list_own_subscriptions(self):
        self.grant(self.coordinator, "is_depot_admin")
        self.login_as(self.coordinator)
        self.assertEqual(self.client.get(reverse("manage-depot-subs", args=[self.depot.pk])).status_code, 200)

    def test_ordinary_member_cannot_list_depot_subscriptions(self):
        self.login_as(self.outsider)
        self.assertEqual(self.client.get(reverse("manage-depot-subs", args=[self.depot.pk])).status_code, 403)

    def test_depot_coordinator_cannot_list_another_depots_subscriptions(self):
        other = Depot.objects.create(name="Other depot", contact=self.outsider, weekday=2, location=self.location)
        self.grant(self.coordinator, "is_depot_admin")
        self.login_as(self.coordinator)
        self.assertIn(self.client.get(reverse("manage-depot-subs", args=[other.pk])).status_code, (403, 404))


class JobTimeTests(UpgradeFixtures, TestCase):
    def test_existing_naive_time_behavior_is_preserved(self):
        # Do not override USE_TZ: an accidental Django-default change must fail.
        self.assertFalse(settings.USE_TZ, "Timezone conversion needs its own reviewed migration")
        self.login_as(self.outsider)
        for day in ("2027-01-15", "2027-07-15", "2027-03-14", "2027-03-28", "2027-10-31", "2027-11-07"):
            with self.subTest(day=day):
                local_time = datetime.fromisoformat(day + "T09:15:00")
                job = RecuringJob.objects.create(type=self.job_type, slots=4, time=local_time)
                job.refresh_from_db()
                self.assertEqual(job.time, local_time)
                response = self.client.get(reverse("job", args=[job.pk]))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["job"].time, local_time)
                self.assertContains(response, "09:15")


class EmailBehaviorTests(SimpleTestCase):
    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", DEBUG=False)
    def test_sender_filter_keeps_reply_address(self):
        with override_settings(FROM_FILTER={"filter_expression": r"^mailbox@example\.invalid$", "replacement_from": "mailbox@example.invalid"}):
            EmailSender.get_sender(subject="Sender check", body="Message", from_email="member@example.invalid", to=["recipient@example.invalid"]).send()
        message = mail.outbox[0]
        self.assertEqual(message.from_email, "mailbox@example.invalid")
        self.assertEqual(message.reply_to, ["member@example.invalid"])

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", DEBUG=True, WHITELIST_EMAILS=[r"^allowed@example\.invalid$"])
    def test_debug_whitelist_filters_to_cc_and_bcc(self):
        EmailSender.get_sender(subject="Whitelist", body="Message", to=["allowed@example.invalid", "blocked@example.invalid"], cc=["blocked@example.invalid"], bcc=["allowed@example.invalid", "blocked@example.invalid"]).send()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["allowed@example.invalid"])
        self.assertEqual(mail.outbox[0].cc, [])
        self.assertEqual(mail.outbox[0].bcc, ["allowed@example.invalid"])

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", DEBUG=True, WHITELIST_EMAILS=[])
    def test_empty_debug_whitelist_sends_nothing(self):
        EmailSender.get_sender(subject="Blocked", body="Message", to=["blocked@example.invalid"]).send()
        self.assertEqual(mail.outbox, [])

    def test_share_email_preserves_payment_instructions(self):
        from types import SimpleNamespace
        body = render_to_string("mails/member/share_created.txt", {"shares": [SimpleNamespace(id=42)]})
        for expected in ("CHF 200", settings.ORGANISATION_BANK_CONNECTION["IBAN"], "Systemnummer 42", "nur 1 Anteilschein auf einmal", "SoliLa-Betriebsgruppe"):
            self.assertIn(expected, body)

    def test_hosted_staging_uses_dummy_backend_even_with_smtp_credentials(self):
        # Import real application settings in a fresh process; overriding settings
        # inside the test would only test the override, not the staging guard.
        code = """
import json
from unittest.mock import patch
from django.conf import settings
from django.core.mail import send_mail
with patch('smtplib.SMTP', side_effect=AssertionError('SMTP attempted')), patch('smtplib.SMTP_SSL', side_effect=AssertionError('SMTP SSL attempted')):
    assert settings.EMAIL_BACKEND == 'django.core.mail.backends.dummy.EmailBackend'
    assert 'solila-staging.juntagrico.science' in settings.ALLOWED_HOSTS
    send_mail('Staging safety check', 'Message', 'sender@example.invalid', ['recipient@example.invalid'])
print(json.dumps({'backend': settings.EMAIL_BACKEND}))
"""
        result = subprocess.run([sys.executable, "-c", code], cwd=settings.BASE_DIR, env={
            **os.environ, "DJANGO_SETTINGS_MODULE": "solila.settings", "JUNTAGRICO_STAGING": "1",
            "JUNTAGRICO_EMAIL_HOST": "smtp.example.invalid", "JUNTAGRICO_EMAIL_USER": "staging@example.invalid",
            "JUNTAGRICO_EMAIL_PASSWORD": "test-only",
        }, text=True, capture_output=True, check=True, timeout=20)
        self.assertEqual(json.loads(result.stdout)["backend"], "django.core.mail.backends.dummy.EmailBackend")

    def test_staging_configuration_does_not_disable_production_email(self):
        code = """
from django.conf import settings
assert settings.EMAIL_BACKEND != 'django.core.mail.backends.dummy.EmailBackend'
assert 'solila-staging.juntagrico.science' not in settings.ALLOWED_HOSTS
"""
        subprocess.run([sys.executable, "-c", code], cwd=settings.BASE_DIR, env={
            **os.environ, "DJANGO_SETTINGS_MODULE": "solila.settings", "JUNTAGRICO_STAGING": "0",
        }, text=True, capture_output=True, check=True, timeout=20)


class SavedEmailTemplateTests(UpgradeFixtures, TestCase):
    def setUp(self):
        self.template = MailTemplate.objects.create(name="Saved example", code="pass", template="Hallo SoliLa")

    def test_fixed_saved_template_loads_for_administrator(self):
        self.login_as(self.admin)
        self.assertContains(self.client.get(reverse("mail-template", args=[self.template.pk])), "Hallo SoliLa")

    def test_saved_template_is_not_available_to_ordinary_member(self):
        self.login_as(self.outsider)
        self.assertEqual(self.client.get(reverse("mail-template", args=[self.template.pk])).status_code, 302)


class DepotPdfTests(UpgradeFixtures, TestCase):
    def test_generation_and_download_of_all_depot_pdfs(self):
        with TemporaryDirectory(prefix="solila-pdf-test-") as directory, override_settings(MEDIA_ROOT=directory):
            # --no-future must not apply a queued depot change during generation.
            pending = Depot.objects.create(name="Pending depot", contact=self.coordinator, weekday=2, location=self.location)
            self.subscription.future_depot = pending
            self.subscription.save()
            call_command("generate_depot_list", force=True, no_future=True, stdout=StringIO())
            self.subscription.refresh_from_db()
            self.assertEqual(self.subscription.depot_id, self.depot.pk)
            self.assertEqual(self.subscription.future_depot_id, pending.pk)
            self.login_as(self.admin)
            for route, filename in (
                ("lists-depotlist", "depotlist.pdf"),
                ("lists-depot-overview", "depot_overview.pdf"),
                ("lists-depot-amountoverview", "amount_overview.pdf"),
            ):
                with self.subTest(route=route):
                    self.assertTrue(default_storage.exists(filename))
                    response = self.client.get(reverse(route))
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response["Content-Type"], "application/pdf")
                    reader = PdfReader(BytesIO(response.content))
                    self.assertGreater(len(reader.pages), 0)
                    text = "\n".join(page.extract_text() for page in reader.pages)
                    self.assertIn("Test tour" if route == "lists-depot-amountoverview" else "Test depot", text)
                    self.assertIn("Small basket", text)
                    if route == "lists-depotlist":
                        self.assertIn("Subscriber", text)

    def test_pdf_download_requires_list_permission(self):
        self.login_as(self.outsider)
        for route in ("lists-depotlist", "lists-depot-overview", "lists-depot-amountoverview"):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(reverse(route)).status_code, 302)


class MemberExportTests(UpgradeFixtures, TestCase):
    def test_administrator_can_download_real_member_workbook(self):
        self.login_as(self.admin)
        response = self.client.get(reverse("export-members"))
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        try:
            values = [str(value) for row in workbook.active.iter_rows(values_only=True) for value in row]
            self.assertIn(self.insider.first_name, values)
            self.assertIn(self.insider.email, values)
        finally:
            workbook.close()

    def test_ordinary_member_cannot_download_member_workbook(self):
        self.login_as(self.outsider)
        self.assertEqual(self.client.get(reverse("export-members")).status_code, 302)


class UpgradeBaselineTests(UpgradeFixtures, TestCase):
    def test_repeat_capture_ignores_only_capture_time(self):
        self.assertEqual(compare_baselines(capture_baseline(), capture_baseline()), [])

    def test_price_change_is_detected(self):
        before = capture_baseline()
        self.standard.price = "751.00"
        self.standard.save()
        self.assertIn("configuration", compare_baselines(before, capture_baseline()))

    def test_job_time_change_is_detected(self):
        job = RecuringJob.objects.create(type=self.job_type, slots=4, time=datetime(2027, 1, 15, 9, 15))
        before = capture_baseline()
        job.time = datetime(2027, 1, 15, 10, 15)
        job.save()
        differences = compare_baselines(before, capture_baseline())
        self.assertIn("core.Job.time", differences)
        self.assertIn("jobs", differences)

    def test_coordinator_change_is_detected(self):
        before = capture_baseline()
        self.depot.contact = self.outsider
        self.depot.save()
        self.assertIn("coordinators", compare_baselines(before, capture_baseline()))

    def test_permission_change_is_detected(self):
        before = capture_baseline()
        self.grant(self.outsider, "can_send_mails")
        self.assertIn("permissions", compare_baselines(before, capture_baseline()))

    def test_missing_documented_2_0_bulk_mail_grants_are_detected(self):
        self.grant(self.coordinator, "can_send_mails")
        before = capture_baseline()
        after = deepcopy(before)
        after["environment"]["juntagrico"] = "2.0.14"
        self.assertIn(f"permissions.users.{self.coordinator.user_id}", compare_baselines(before, after))

    def test_documented_2_0_bulk_mail_grants_satisfy_permission_comparison(self):
        self.grant(self.coordinator, "can_send_mails")
        before = capture_baseline()
        after = deepcopy(before)
        after["environment"]["juntagrico"] = "2.0.14"
        row = next(row for row in after["permissions"]["users"] if row["id"] == self.coordinator.user_id)
        row["direct"] += ["juntagrico.can_email_all_with_share", "juntagrico.can_email_all_with_sub"]
        self.assertEqual(compare_baselines(before, after), [])

    def test_audit_rejects_working_database_and_remote_hosts(self):
        config = {"ENGINE": "django.db.backends.postgresql", "NAME": "juntagrico_upgrade_20", "HOST": "localhost"}
        validate_target(config)
        for change in ({"NAME": "juntagrico"}, {"HOST": "production.example.invalid"}, {"ENGINE": "django.db.backends.sqlite3"}):
            with self.subTest(change=change), self.assertRaises(CommandError):
                validate_target({**config, **change})
