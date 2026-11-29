"""Read-only upgrade evidence. Snapshots belong outside the repository.

Represent 1.7 sizes/products using the expected 2.0 bundle/category relationships.
Compare 2.1 memberships against the reviewed pre-upgrade mapping and permission
transfer. Hash personal fields; retain IDs, configuration and job times.
"""

from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
from importlib.metadata import version
import json

from django.apps import apps
from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from juntagrico.config import Config


def digest(value):
    data = json.dumps(value, cls=DjangoJSONEncoder, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def model_snapshot(model, exclude=()):
    fields = sorted(f.attname for f in model._meta.fields if f.attname not in exclude)
    rows = list(model._base_manager.order_by("pk").values("pk", *fields))
    return {
        "count": len(rows),
        "fields": {field: digest([[row["pk"], row[field]] for row in rows]) for field in fields},
    }


def number(value):
    return format(Decimal(str(value)).normalize(), "f")


def permission_labels(queryset):
    return sorted(f"{app}.{code}" for app, code in queryset.values_list("content_type__app_label", "codename"))


def capture_baseline():
    """Only SELECTs. The management command wraps these in a read-only snapshot."""
    model = lambda name: apps.get_model("juntagrico", name)
    modern = version("juntagrico").startswith("2.")
    core = {}
    for name in (
        "Member", "Subscription", "SubscriptionMembership", "SubscriptionPart", "Share",
        "Job", "Assignment", "Location", "MailTemplate", "JobType", "RecuringJob",
        "OneTimeJob", "Depot", "Tour", "ActivityArea",
    ):
        core[name] = model_snapshot(model(name), exclude=("polymorphic_ctype_id", "contact_id", "coordinator_id"))
    core["ActivityAreaMembers"] = model_snapshot(model("ActivityArea").members.through)
    core["User"] = model_snapshot(apps.get_model("auth", "User"))

    products = list(model("SubscriptionProduct").objects.order_by("pk").values("id", "name", "description", "sort_order"))
    if modern:
        categories = list(model("SubscriptionCategory").objects.order_by("name").values("name", "description", "sort_order"))
        bundles = [{
            "id": bundle.pk, "long_name": bundle.long_name, "description": bundle.description,
            "category": bundle.category.name if bundle.category_id else None,
            "products": sorted([
                {"product_id": size.product_id, "name": size.name, "units": number(size.units),
                 "show_on_depot_list": size.show_on_depot_list}
                for size in bundle.product_sizes.all()
            ], key=lambda row: (row["product_id"], row["name"])),
        } for bundle in model("SubscriptionBundle").objects.order_by("pk")]
    else:
        categories = sorted([{key: row[key] for key in ("name", "description", "sort_order")} for row in products], key=lambda row: row["name"])
        bundles = [{
            "id": size.pk, "long_name": size.long_name, "description": size.description,
            "category": size.product.name if size.visible else None,
            "products": [{"product_id": size.product_id, "name": size.name, "units": number(size.units),
                          "show_on_depot_list": True}] if size.depot_list else [],
        } for size in model("SubscriptionSize").objects.order_by("pk")]
    types = []
    for subtype in model("SubscriptionType").objects.order_by("pk"):
        row = {field: getattr(subtype, field) for field in (
            "id", "name", "long_name", "shares", "visible", "trial", "trial_days", "description", "sort_order", "interval", "offset",
        )}
        row.update({field: number(getattr(subtype, field)) for field in ("price", "required_assignments", "required_core_assignments")})
        row["bundle_id"] = subtype.bundle_id if modern else subtype.size_id
        row["is_extra"] = subtype.is_extra if modern else subtype.size.product.is_extra
        if hasattr(subtype, "requires_membership"):
            row["requires_membership"] = subtype.requires_membership
        types.append(row)

    users = []
    for user in apps.get_model("auth", "User").objects.order_by("pk"):
        direct = permission_labels(user.user_permissions)
        explicit = sorted(set(direct) | {label for group in user.groups.all() for label in permission_labels(group.permissions)})
        users.append({"id": user.pk, "is_superuser": user.is_superuser,
                      "groups": sorted(user.groups.values_list("pk", flat=True)),
                      "direct": direct, "explicit": explicit})
    groups = [{"id": group.pk, "permissions": permission_labels(group.permissions)}
              for group in apps.get_model("auth", "Group").objects.order_by("pk")]
    explicit_by_user = {row["id"]: set(row["explicit"]) for row in users}

    def has(member, code):
        # Match the upstream data migration: explicit grants, without a
        # superuser's implicit access to every permission.
        return "juntagrico." + code in explicit_by_user[member.user_id]

    if modern:
        area_coordinators = list(model("AreaCoordinator").objects.order_by("area_id", "member_id").values(
            "area_id", "member_id", "can_modify_area", "can_view_member", "can_contact_member",
            "can_remove_member", "can_modify_jobs", "can_modify_assignments",
        ))
        depot_coordinators = list(model("DepotCoordinator").objects.order_by("depot_id", "member_id").values(
            "depot_id", "member_id", "can_modify_depot", "can_view_member", "can_contact_member",
        ))
    else:
        area_coordinators = []
        for area in model("ActivityArea").objects.order_by("pk"):
            member = area.coordinator
            area_admin = has(member, "is_area_admin")
            area_coordinators.append({
                "area_id": area.pk, "member_id": member.pk,
                "can_modify_area": has(member, "change_activityarea"),
                "can_view_member": area_admin, "can_contact_member": area_admin,
                "can_remove_member": has(member, "change_activityarea"),
                "can_modify_jobs": area_admin and (has(member, "change_recuringjob") or has(member, "change_onetimejob")),
                "can_modify_assignments": area_admin and has(member, "change_assignment"),
            })
        depot_coordinators = [{
            "depot_id": depot.pk, "member_id": depot.contact_id,
            "can_modify_depot": has(depot.contact, "change_depot"),
            "can_view_member": has(depot.contact, "is_depot_admin"),
            "can_contact_member": has(depot.contact, "is_depot_admin"),
        } for depot in model("Depot").objects.order_by("pk")]

    jobs = []
    utc_times = {}
    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SELECT id, time AT TIME ZONE 'UTC' FROM juntagrico_job ORDER BY id")
            utc_times = {pk: instant.replace(tzinfo=timezone.utc).isoformat() for pk, instant in cursor.fetchall()}
    for job in model("Job").objects.order_by("pk"):
        local = job.time
        if local.tzinfo is not None:
            from zoneinfo import ZoneInfo
            local = local.astimezone(ZoneInfo(settings.TIME_ZONE)).replace(tzinfo=None)
        jobs.append({"id": job.pk, "local_time": local.isoformat(), "utc_time": utc_times.get(job.pk)})

    templates = []
    for template in model("MailTemplate").objects.order_by("pk"):
        try:
            compile(template.code or "", f"saved-template-{template.pk}", "exec")
            valid = True
        except SyntaxError:
            valid = False
        templates.append({"id": template.pk, "code_sha256": digest(template.code), "code_compiles": valid})
    executor = MigrationExecutor(connection)
    snapshot = {
        "format_version": 2,
        "environment": {"captured_at": datetime.now(timezone.utc).isoformat(), "juntagrico": version("juntagrico"),
                        "django": version("Django"), "database": connection.settings_dict["NAME"],
                        "use_tz": settings.USE_TZ, "time_zone": settings.TIME_ZONE},
        "core": core,
        "configuration": {"products": products, "categories": categories, "bundles": bundles, "types": types},
        "coordinators": {"areas": area_coordinators, "depots": depot_coordinators},
        "permissions": {"users": users, "groups": groups},
        "jobs": jobs,
        "diagnostics": {"saved_templates": templates, "unconfirmed_members": model("Member").objects.filter(confirmed=False).count(),
                        "pending_migrations": [f"{migration.app_label}.{migration.name}" for migration, _ in executor.migration_plan(executor.loader.graph.leaf_nodes())]},
    }
    try:
        membership_model = model("Membership")
    except LookupError:
        pass
    else:
        snapshot["memberships"] = [{
            **{key: value.isoformat() if hasattr(value, "isoformat") else value
               for key, value in row.items() if key != "notes"},
            "notes_sha256": digest(row["notes"]),
        } for row in membership_model.objects.order_by("pk").values(
            "id", "account_id", "creation_date", "activation_date", "cancellation_date",
            "deactivation_date", "number", "notes",
        )]
        snapshot["membership_settings"] = {
            key: Config.membership(key) for key in (
                "enable", "required_shares", "cumulative_shares", "required_on_signup",
                "fee", "sync_shares", "skip_if_optional",
            )
        }
        snapshot["new_21_models"] = {name: model_snapshot(model(name)) for name in (
            "JobMessage", "SubscriptionSurcharge", "SubscriptionAbsence", "Invitee",
        )}
    return snapshot


def compare_baselines(before, after, expected_memberships=None):
    """Describe changed business data; ignore capture dates and added model fields."""
    differences = []
    old_release = tuple(before["environment"]["juntagrico"].split(".")[:2])
    new_release = tuple(after["environment"]["juntagrico"].split(".")[:2])
    upgrading_21 = old_release == ("2", "0") and new_release == ("2", "1")
    for key in ("use_tz", "time_zone"):
        if before["environment"][key] != after["environment"][key]:
            differences.append("environment." + key)
    for name, previous in before["core"].items():
        current = after["core"].get(name, {})
        if previous["count"] != current.get("count"):
            differences.append(f"core.{name}.count")
        for field, fingerprint in previous["fields"].items():
            if fingerprint != current.get("fields", {}).get(field):
                differences.append(f"core.{name}.{field}")
    expected_configuration = deepcopy(before["configuration"])
    if upgrading_21:
        for subtype in expected_configuration["types"]:
            subtype.setdefault("requires_membership", True)
    if expected_configuration != after["configuration"]:
        differences.append("configuration")
    for section in ("coordinators", "jobs"):
        if before[section] != after[section]:
            differences.append(section)
    if upgrading_21:
        # These are the only new grants made by SoliLa's 0002 data migration.
        mapping = {
            "view_member": "view_membership", "change_member": "change_membership",
            "notified_on_member_creation": "notified_on_membership_creation",
            "notified_on_member_cancellation": "notified_on_membership_cancellation",
        }
        expected_permissions = deepcopy(before["permissions"])
        for kind, fields in (("users", ("direct", "explicit")), ("groups", ("permissions",))):
            for row in expected_permissions[kind]:
                for field in fields:
                    grants = set(row[field])
                    grants.update("juntagrico." + new for old, new in mapping.items()
                                  if "juntagrico." + old in row[field])
                    row[field] = sorted(grants)
        if expected_permissions != after["permissions"]:
            differences.append("permissions")
    elif old_release[0] == new_release[0]:
        if before["permissions"] != after["permissions"]:
            differences.append("permissions")
    else:
        # Check preserved grants and the documented additions, per user/group.
        retired = {"juntagrico.is_area_admin", "juntagrico.is_depot_admin"}
        def migrated(grants):
            result = {label.replace("_subscriptionsize", "_subscriptionbundle") for label in grants} - retired
            if "juntagrico.can_send_mails" in grants:
                result.update({"juntagrico.can_email_all_with_share", "juntagrico.can_email_all_with_sub"})
            if set(grants) & {"juntagrico.is_area_admin", "juntagrico.is_operations_group"}:
                result.add("juntagrico.can_email_attachments")
            return result
        for kind, field in (("users", "direct"), ("groups", "permissions")):
            current = {row["id"]: row for row in after["permissions"][kind]}
            for old in before["permissions"][kind]:
                row = current.get(old["id"])
                if row is None or not migrated(old[field]).issubset(set(row[field])):
                    differences.append(f"permissions.{kind}.{old['id']}")
                elif kind == "users" and (old["groups"] != row["groups"] or old["is_superuser"] != row["is_superuser"]):
                    differences.append(f"permissions.users.{old['id']}.membership")
    if upgrading_21:
        if expected_memberships is None:
            differences.append("memberships.expected_mapping_missing")
        else:
            fields = ("account_id", "activation_date", "cancellation_date", "deactivation_date")
            expected = sorted([{key: row[key] for key in fields} for row in expected_memberships],
                              key=lambda row: row["account_id"])
            actual = sorted([{key: row[key] for key in fields} for row in after.get("memberships", [])],
                            key=lambda row: row["account_id"])
            if "memberships" not in after or expected != actual:
                differences.append("memberships")
            if any(row["number"] is not None or row["notes_sha256"] != digest("")
                   for row in after.get("memberships", [])):
                differences.append("memberships.initial_metadata")
        if (set(after.get("new_21_models", {})) != {"JobMessage", "SubscriptionSurcharge", "SubscriptionAbsence", "Invitee"}
                or any(item["count"] for item in after.get("new_21_models", {}).values())):
            differences.append("new_21_models")
        if after.get("membership_settings") != {
            "enable": True, "required_shares": 1, "cumulative_shares": False,
            "required_on_signup": "if_no_sub", "fee": 0, "sync_shares": False,
            "skip_if_optional": False,
        }:
            differences.append("membership_settings")
    else:
        for section in ("memberships", "membership_settings", "new_21_models"):
            if section in before and before[section] != after.get(section):
                differences.append(section)
    return differences
