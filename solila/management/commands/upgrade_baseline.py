import json
import os
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import connection, transaction

from solila.upgrade_baseline import capture_baseline, compare_baselines


def validate_target(config):
    if (config["ENGINE"] != "django.db.backends.postgresql"
            or config["NAME"] != "juntagrico_upgrade_20"
            or config["HOST"] not in ("localhost", "127.0.0.1", "::1")):
        raise CommandError("This audit only accepts the local juntagrico_upgrade_20 PostgreSQL database.")


class Command(BaseCommand):
    help = "Capture/compare the local upgrade database in a read-only PostgreSQL transaction."

    def add_arguments(self, parser):
        parser.add_argument("--output", required=True, type=Path)
        parser.add_argument("--compare", type=Path)

    def handle(self, *args, **options):
        validate_target(connection.settings_dict)
        output = options["output"].resolve()
        if output.is_relative_to(Path(settings.BASE_DIR).resolve()):
            raise CommandError("Store database evidence outside the repository.")
        if output.exists():
            raise CommandError("Refusing to overwrite an existing baseline.")
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                cursor.execute("SHOW transaction_read_only")
                if cursor.fetchone()[0] != "on":
                    raise CommandError("Read-only transaction was not enabled.")
            snapshot = capture_baseline()
        with os.fdopen(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as report:
            json.dump(snapshot, report, cls=DjangoJSONEncoder, ensure_ascii=False, indent=2)
            report.write("\n")
        self.stdout.write(f"Saved {len(snapshot['jobs'])} job times and {len(snapshot['core'])} model fingerprints to {output}")
        if options["compare"]:
            previous = json.loads(options["compare"].read_text())
            differences = compare_baselines(previous, snapshot)
            if differences:
                raise CommandError("Baseline differences: " + ", ".join(differences))
            self.stdout.write(self.style.SUCCESS("Business data matches the previous baseline."))
