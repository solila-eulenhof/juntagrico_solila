"""Impersonation access checks with synthetic staff and member accounts."""

from django.conf import settings
from django.test import TestCase, override_settings
from django.urls import reverse

from solila import test_upgrade as legacy


class ImpersonationAccessTests(legacy.UpgradeFixtures, TestCase):
    def setUp(self):
        self.coordinator.user.is_staff = True
        self.coordinator.user.save()
        self.start_url = reverse("impersonate-start", args=[self.outsider.user_id])

    def assert_impersonation_denied(self, member):
        for url in (self.start_url, reverse("impersonate-list"), reverse("impersonate-search")):
            with self.subTest(url=url):
                self.client.logout()
                self.login_as(member)
                self.assertRedirects(self.client.get(url), reverse("profile"), fetch_redirect_response=False)
                self.assertNotIn("_impersonate", self.client.session)
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.wsgi_request.user.pk, member.user_id)
        self.assertFalse(response.wsgi_request.user.is_impersonate)

    def test_staff_without_permissions_cannot_impersonate(self):
        self.assertFalse(self.coordinator.user.is_superuser)
        self.assertEqual(self.coordinator.user.get_all_permissions(), set())
        self.assert_impersonation_denied(self.coordinator)

    def test_staff_with_member_permissions_still_cannot_impersonate(self):
        self.grant(self.coordinator, "view_member", "change_member")
        self.assert_impersonation_denied(self.coordinator)

    def test_regular_member_cannot_impersonate(self):
        self.assert_impersonation_denied(self.insider)

    def test_superuser_can_impersonate_and_stop(self):
        self.login_as(self.admin)
        self.assertRedirects(self.client.get(self.start_url), reverse("profile"), fetch_redirect_response=False)
        self.assertEqual(self.client.session["_impersonate"], self.outsider.user_id)
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.wsgi_request.user.pk, self.outsider.user_id)
        self.assertTrue(response.wsgi_request.user.is_impersonate)
        self.assertEqual(response.wsgi_request.impersonator.pk, self.admin.user_id)
        self.assertRedirects(self.client.get(reverse("impersonate-stop")), reverse("profile"), fetch_redirect_response=False)
        self.assertNotIn("_impersonate", self.client.session)
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.wsgi_request.user.pk, self.admin.user_id)
        self.assertFalse(response.wsgi_request.user.is_impersonate)

    def test_existing_staff_impersonation_session_is_no_longer_honored(self):
        self.login_as(self.coordinator)
        # Start under the old policy, then apply the actual site configuration.
        with override_settings(IMPERSONATE={**settings.IMPERSONATE, "REQUIRE_SUPERUSER": False}):
            self.client.get(self.start_url)
            response = self.client.get(reverse("profile"))
            self.assertEqual(response.wsgi_request.user.pk, self.outsider.user_id)
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.wsgi_request.user.pk, self.coordinator.user_id)
        self.assertFalse(response.wsgi_request.user.is_impersonate)
