from django.contrib.auth.management import create_permissions
from django.db import migrations


BULK_EMAIL_PERMISSIONS = ("can_email_all_with_share", "can_email_all_with_sub")


def preserve_bulk_email_permissions(apps, schema_editor):
    """Preserve existing mailing rights for both direct and group-based grants.

    Juntagrico 2.0.14 defines this transfer but does not run it. Permissions
    normally appear at post_migrate, so create them before copying grants.
    """
    alias = schema_editor.connection.alias
    app_config = apps.get_app_config("juntagrico")
    had_models_module = hasattr(app_config, "models_module")
    original_models_module = getattr(app_config, "models_module", None)
    try:
        # Historical AppConfigs have no models module, but create_permissions
        # needs this flag to process their models.
        app_config.models_module = True
        create_permissions(app_config, verbosity=0, using=alias, apps=apps)
    finally:
        if had_models_module:
            app_config.models_module = original_models_module
        else:
            del app_config.models_module

    permission_model = apps.get_model("auth", "Permission")
    permissions = permission_model.objects.using(alias)
    old_permission = permissions.get(content_type__app_label="juntagrico", codename="can_send_mails")
    new_permissions = list(permissions.filter(
        content_type__app_label="juntagrico", codename__in=BULK_EMAIL_PERMISSIONS,
    ))
    if len(new_permissions) != len(BULK_EMAIL_PERMISSIONS):
        raise RuntimeError("Expected both Juntagrico bulk-email permissions before copying grants")

    user_model = apps.get_model("auth", "User")
    group_model = apps.get_model("auth", "Group")
    user_ids = list(user_model.objects.using(alias).filter(user_permissions=old_permission).values_list("pk", flat=True))
    group_ids = list(group_model.objects.using(alias).filter(permissions=old_permission).values_list("pk", flat=True))
    user_grants = user_model.user_permissions.through
    group_grants = group_model.permissions.through
    user_grants.objects.using(alias).bulk_create([
        user_grants(user_id=user_id, permission_id=permission.pk)
        for user_id in user_ids for permission in new_permissions
    ], ignore_conflicts=True)
    group_grants.objects.using(alias).bulk_create([
        group_grants(group_id=group_id, permission_id=permission.pk)
        for group_id in group_ids for permission in new_permissions
    ], ignore_conflicts=True)


class Migration(migrations.Migration):
    initial = True
    dependencies = [("juntagrico", "0052_migrate_subscriptionsize_permission")]
    operations = [
        # Do not revoke pre-existing permissions when reversing this data step.
        # Rolling back the complete 2.0 upgrade requires restoring its backup.
        migrations.RunPython(preserve_bulk_email_permissions, migrations.RunPython.noop),
    ]
