from types import SimpleNamespace

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.core import mail
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import resolve, reverse
from import_export.formats.base_formats import ODS, XLS, XLSX, YAML
from juntagrico.mailer import EmailSender
from juntagrico.forms import ShareOrderForm
from juntagrico.config import Config
from tablib import Dataset


@override_settings(
    STORAGES={
        **settings.STORAGES,
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    }
)
class SignupTemplateTests(TestCase):
    def render_page(self, template, **context):
        request = RequestFactory().get(reverse("signup"))
        request.user = AnonymousUser()
        request.resolver_match = resolve(request.path)
        return render_to_string(template, context, request=request)

    def test_signup_keeps_solila_text_and_upstream_form(self):
        response = self.client.get(reverse("signup"))

        self.assertContains(response, "Neuanmeldung")
        self.assertContains(response, "Interessiert an der SoliLa?")
        self.assertContains(response, "oder für einen Probemonat")
        self.assertContains(response, Config.documents("account-signup")[0][1])
        self.assertNotContains(response, 'name="membership"')
        self.assertContains(response, 'name="email"')
        self.assertContains(response, 'name="csrfmiddlewaretoken"')

    @override_settings(REQUIRED_SHARES=2)
    def test_share_form_uses_upstream_minimum_and_keeps_trial_text(self):
        html = self.render_page(
            "juntagrico/subscription/create/select_shares.html",
            form=ShareOrderForm(required=2),
            required_shares={"for_membership": 1, "for_subscription": 2, "for_signup": 2},
        )

        self.assertRegex(html, r'name="of_member"[^>]*min="2"')
        self.assertIn("Für einen Probemonat ist die Einzahlung", html)
        self.assertEqual(html.count("Für einen Probemonat ist die Einzahlung"), 1)
        self.assertIn("CHF 200", html)
        self.assertIn("bootstrap-input-spinner.js", html)
        self.assertIn('name="csrfmiddlewaretoken"', html)

    def test_welcome_keeps_solila_instructions(self):
        html = self.render_page("welcome.html")

        self.assertIn("Herzlich willkommen bei der SoliLa!", html)
        self.assertIn("separaten E-Mail", html)
        self.assertIn("Betriebsgruppe", html)


class WelcomeEmailTests(SimpleTestCase):
    def test_welcome_email_uses_member_contact(self):
        body = render_to_string(
            "mails/member/member_welcome.txt",
            {
                "recipient": SimpleNamespace(
                    email="member@example.com", get_hash=lambda: "confirmation-token"
                ),
                "server_url": "http://localhost:8000",
            },
        )

        self.assertIn("info@solila-eulenhof.ch", body)
        self.assertNotIn("info@juntagrico.juntagrico", body)
        self.assertIn("confirmation-token", body)

    @override_settings(
        EMAIL_BACKEND="juntagrico.backends.email.LocmemEmailBackend",
        DEBUG=False,
    )
    def test_mail_sender_works_without_smtp_user(self):
        # Exercise the configured sender filter; all mail stays in memory.
        EmailSender.get_sender(
            subject="Local upgrade check",
            body="Test message",
            to=["member@example.com"],
        ).send()

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["member@example.com"])


class ExportFormatTests(SimpleTestCase):
    def test_existing_export_formats_round_trip(self):
        data = Dataset(headers=["Name", "Anzahl"])
        data.append(["Möhlin", 2])

        for format_class in (XLS, XLSX, ODS, YAML):
            with self.subTest(format=format_class.__name__):
                format = format_class()
                restored = format.create_dataset(format.export_data(data))

                self.assertCountEqual(restored.headers, data.headers)
                self.assertEqual(restored.dict, data.dict)
