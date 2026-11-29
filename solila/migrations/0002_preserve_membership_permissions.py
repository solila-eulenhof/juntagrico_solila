from django.contrib.auth.management import create_permissions
from django.db import migrations


# Membership responsibilities follow the existing account administration roles.
# New bulk-mail and job-message rights are deliberately outside this mapping.
PERMISSION_MAPPING = {
    "view_member": "view_membership",
    "change_member": "change_membership",
    "notified_on_member_creation": "notified_on_membership_creation",
    "notified_on_member_cancellation": "notified_on_membership_cancellation",
}


def preserve_membership_permissions(apps, schema_editor):
    alias = schema_editor.connection.alias
    app_config = apps.get_app_config("juntagrico")
    had_models_module = hasattr(app_config, "models_module")
    original_models_module = getattr(app_config, "models_module", None)
    try:
        # Permissions normally appear at post_migrate; make them available now.
        app_config.models_module = True
        create_permissions(app_config, verbosity=0, using=alias, apps=apps)
    finally:
        if had_models_module:
            app_config.models_module = original_models_module
        else:
            del app_config.models_module

    permission_model = apps.get_model("auth", "Permission")
    permissions = permission_model.objects.using(alias)
    user_model = apps.get_model("auth", "User")
    group_model = apps.get_model("auth", "Group")
    user_grants = user_model.user_permissions.through
    group_grants = group_model.permissions.through

    for old_code, new_code in PERMISSION_MAPPING.items():
        old_permission = permissions.get(content_type__app_label="juntagrico", codename=old_code)
        new_permission = permissions.get(content_type__app_label="juntagrico", codename=new_code)
        user_ids = user_model.objects.using(alias).filter(
            user_permissions=old_permission,
        ).values_list("pk", flat=True)
        group_ids = group_model.objects.using(alias).filter(
            permissions=old_permission,
        ).values_list("pk", flat=True)
        user_grants.objects.using(alias).bulk_create([
            user_grants(user_id=user_id, permission_id=new_permission.pk)
            for user_id in user_ids
        ], ignore_conflicts=True)
        group_grants.objects.using(alias).bulk_create([
            group_grants(group_id=group_id, permission_id=new_permission.pk)
            for group_id in group_ids
        ], ignore_conflicts=True)


class Migration(migrations.Migration):
    dependencies = [
        ("solila", "0001_preserve_bulk_email_permissions"),
        ("juntagrico", "0064_alter_specialroles_options"),
    ]
    operations = [
        # A full downgrade needs the pre-upgrade backup. Keep pre-existing grants.
        migrations.RunPython(preserve_membership_permissions, migrations.RunPython.noop),
    ]
