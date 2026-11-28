from datetime import datetime
from html import escape
from importlib.metadata import version

from django.template import Context, Template
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils.safestring import mark_safe
from juntagrico import defaults
from lxml import html

from solila.test_upgrade import RecuringJob, UpgradeFixtures


def render_description(value):
    return Template("{% load juntagrico.common %}{{ value|richtext|safe }}").render(Context({"value": value}))


class PlainTextRenderingTests(SimpleTestCase):
    def test_cleanup_preserves_ampersands_and_linebreaks(self):
        original = "Gemüse & Obst\r\nNächste Zeile"
        rendered = render_description(defaults.sanitize_html(original))
        self.assertEqual(rendered, render_description(original))
        self.assertIn("Gemüse &amp; Obst", rendered)
        self.assertNotIn("&amp;amp;", rendered)
        self.assertIn("<br>", rendered)

    def test_cleanup_preserves_link_query_parameters(self):
        original = "Infos: https://example.invalid/abholen?a=1&b=2"
        rendered = render_description(defaults.sanitize_html(original))
        self.assertEqual(rendered, render_description(original))
        self.assertEqual(html.fragment_fromstring(rendered, create_parent="div").xpath(".//a/@href"),
                         ["https://example.invalid/abholen?a=1&b=2"])

    def test_plain_text_markup_remains_escaped(self):
        markup = '<img src="x" onerror="alert(1)"><script>alert(2)</script>'
        for value in (markup, escape(markup), mark_safe(markup), '<b>Plain text</b> & stuff'):
            with self.subTest(value=value):
                document = html.fragment_fromstring(render_description(value), create_parent="div")
                self.assertEqual(document.xpath(".//img | .//script | .//b"), [])

    @override_settings(DJRICHTEXTFIELD_CONFIG=defaults.richtextfield_config("de", use_in_admin=True))
    def test_rich_text_mode_keeps_sanitized_formatting(self):
        cleaned = defaults.sanitize_html("<p>Gemüse & Obst <strong>wichtig</strong><script>alert(1)</script></p>")
        rendered = render_description(cleaned)
        self.assertEqual(rendered, cleaned)
        self.assertIn("<strong>wichtig</strong>", rendered)
        self.assertNotIn("<script", rendered)

    def test_common_template_library_keeps_other_tags(self):
        self.assertEqual(Template("{% load juntagrico.common %}{% get_version %}").render(Context()), version("juntagrico"))


class RichTextJobPageTests(UpgradeFixtures, TestCase):
    def test_job_description_displays_cleaned_ampersand_once(self):
        self.job_type.description = defaults.sanitize_html("Gemüse & Obst\r\nZweite Zeile")
        self.job_type.save()
        job = RecuringJob.objects.create(type=self.job_type, slots=4, time=datetime(2027, 1, 15, 9, 15))
        self.login_as(self.insider)
        response = self.client.get(reverse("job", args=[job.pk]))
        self.assertContains(response, "Gemüse &amp; Obst")
        self.assertNotContains(response, "&amp;amp;")
        self.assertContains(response, "Zweite Zeile")
