"""Verify the 2.0-to-2.1 audit using synthetic historical migration data."""

from copy import deepcopy
from datetime import date, datetime
from importlib import import_module
import json
from types import SimpleNamespace

from django.apps import apps
from django.contrib.auth.models import Group
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase

from solila import test_upgrade as legacy
from solila.upgrade_baseline import capture_baseline, compare_baselines


Membership = apps.get_model("juntagrico", "Membership")
Share = apps.get_model("juntagrico", "Share")


def source_20(snapshot):
    """Model the old snapshot format, without fields only available in 2.1."""
    snapshot = deepcopy(snapshot)
    snapshot["format_version"] = 1
    snapshot["environment"]["juntagrico"] = "2.0.14"
    for key in ("memberships", "membership_settings", "new_21_models"):
        snapshot.pop(key)
    for subtype in snapshot["configuration"]["types"]:
        subtype.pop("requires_membership")
    return snapshot


def transfer_permissions():
    migration = import_module("solila.migrations.0002_preserve_membership_permissions")
    migration.preserve_membership_permissions(apps, SimpleNamespace(connection=connection))


class MembershipMigrationBaselineTests(legacy.UpgradeFixtures, TestCase):
    def test_reviewed_mapping_matches_real_historical_data_migration(self):
        accounts = {name: self.make_member(name) for name in ("Paid", "Unpaid", "Former", "Mixed")}
        for account in accounts.values():
            account.user.date_joined = datetime(2020, 1, 1, 10)
            account.user.save()
        Share.objects.create(member=accounts["Paid"], paid_date=date(2020, 2, 1))
        Share.objects.create(member=accounts["Unpaid"])
        Share.objects.create(member=accounts["Former"], paid_date=date(2020, 2, 1),
            cancelled_date=date(2021, 1, 1), termination_date=date(2022, 1, 1))
        Share.objects.create(member=accounts["Former"], paid_date=date(2020, 2, 1),
            cancelled_date=date(2022, 1, 1), termination_date=date(2023, 1, 1))
        Share.objects.create(member=accounts["Mixed"], paid_date=date(2020, 2, 1),
            cancelled_date=date(2021, 1, 1), termination_date=date(2022, 1, 1))
        Share.objects.create(member=accounts["Mixed"])
        self.grant(self.coordinator, "change_member", "notified_on_member_creation")
        before = source_20(capture_baseline())
        expected = [{
            "account_id": account.pk, "activation_date": "2020-01-01",
            "cancellation_date": "2022-01-01" if name == "Former" else None,
            "deactivation_date": "2023-01-01" if name == "Former" else None,
        } for name, account in accounts.items()]
        executor = MigrationExecutor(connection)
        historical = executor.loader.project_state([
            ("juntagrico", "0052_alter_member_options_alter_membercontact_options_and_more"),
        ]).apps
        migration = import_module("juntagrico.migrations.0053_data_580")
        migration.initialize_membership(historical, SimpleNamespace(connection=connection))
        transfer_permissions()
        after = capture_baseline()
        self.assertEqual(Membership.objects.count(), 4)
        self.assertFalse(self.outsider.memberships.exists())  # no share records
        self.assertEqual(compare_baselines(before, after, expected_memberships=expected), [])
        changed = deepcopy(after)
        changed["memberships"][0]["activation_date"] = "2020-01-02"
        self.assertIn("memberships", compare_baselines(before, changed, expected_memberships=expected))

    def test_same_version_comparison_detects_membership_state_changes(self):
        membership = Membership.objects.create(account=self.outsider)
        before = capture_baseline()
        membership.activate()
        self.assertIn("memberships", compare_baselines(before, capture_baseline()))

    def test_membership_notes_are_hashed_in_the_private_snapshot(self):
        Membership.objects.create(account=self.outsider, notes="Sensitive membership note")
        snapshot = capture_baseline()
        self.assertNotIn("Sensitive membership note", json.dumps(snapshot))
        self.assertIn("notes_sha256", snapshot["memberships"][0])


class Comparison21Tests(legacy.UpgradeFixtures, TestCase):
    def test_comparison_requires_the_precomputed_membership_mapping(self):
        after = capture_baseline()
        self.assertIn("memberships.expected_mapping_missing", compare_baselines(source_20(after), after))

    def test_missing_membership_grants_are_detected(self):
        self.grant(self.coordinator, "change_member")
        after = capture_baseline()
        self.assertIn("permissions", compare_baselines(source_20(after), after, expected_memberships=[]))

    def test_approved_direct_and_group_grants_pass_but_new_mass_email_rights_do_not(self):
        self.grant(self.coordinator, "change_member", "view_member")
        group = Group.objects.create(name="Existing membership notifications")
        permission = apps.get_model("auth", "Permission").objects.get(
            content_type__app_label="juntagrico", codename="notified_on_member_creation")
        group.permissions.add(permission)
        self.outsider.user.groups.add(group)
        before = source_20(capture_baseline())
        transfer_permissions()
        self.assertEqual(compare_baselines(before, capture_baseline(), expected_memberships=[]), [])
        self.grant(self.outsider, "can_email_all")
        self.assertIn("permissions", compare_baselines(before, capture_baseline(), expected_memberships=[]))

    def test_changed_trial_membership_requirement_is_detected(self):
        after = capture_baseline()
        before = source_20(after)
        next(row for row in after["configuration"]["types"] if row["id"] == self.trial.pk)["requires_membership"] = False
        self.assertIn("configuration", compare_baselines(before, after, expected_memberships=[]))

    def test_timezone_setting_changes_are_detected_even_without_jobs(self):
        before = capture_baseline()
        after = deepcopy(before)
        after["environment"]["time_zone"] = "Europe/Zurich"
        self.assertIn("environment.time_zone", compare_baselines(before, after))

    def test_membership_policy_change_is_detected(self):
        after = capture_baseline()
        before = source_20(after)
        after["membership_settings"]["sync_shares"] = True
        self.assertIn("membership_settings", compare_baselines(before, after, expected_memberships=[]))

    def test_new_workflow_records_during_initial_migration_are_detected(self):
        after = capture_baseline()
        before = source_20(after)
        after["new_21_models"]["Invitee"]["count"] = 1
        self.assertIn("new_21_models", compare_baselines(before, after, expected_memberships=[]))
