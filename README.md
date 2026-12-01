# Importat information

**This project is archived and will not receive any more updates!**

**The new address of the Solila Juntagrico project is [here](https://github.com/solila-moehlin/juntagrico_solila)**

Juntagrico Heroku Template for cookiecutter
===========

This template sets up a project to be used with juntagrico.science as hosting.

# Local development

Install [uv](https://docs.astral.sh/uv/), then create the pinned Python 3.11 environment and install the locked dependencies:

```shell
uv sync
```

The application uses PostgreSQL by default. Use PostgreSQL 18 locally to match the hosted database:

```shell
docker run --name solila-db \
  -e POSTGRES_USER=solila \
  -e POSTGRES_PASSWORD=solila \
  -e POSTGRES_DB=juntagrico \
  -p 127.0.0.1:5432:5432 \
  -v solila-db-pg18:/var/lib/postgresql \
  -d postgres:18
```

On subsequent starts, use `docker start solila-db`. See [notes.md](notes.md) if you need to restore an existing database dump.

PostgreSQL 18 uses a version-specific data directory inside `/var/lib/postgresql`.
Use a new volume when changing major versions; migrate data using a database dump and restore.

Initialize Django and create a local administrator:

```shell
uv run manage.py migrate
uv run manage.py createsuperuser
uv run manage.py create_member_for_superusers
```

Optionally create test data:

```shell
uv run manage.py generate_testdata
# Or, for a larger data set:
uv run manage.py generate_testdata_advanced
```

Run the development server:

```shell
uv run manage.py runserver
```

The environment is managed by `pyproject.toml` and `uv.lock`; use `uv add <package>` when adding a dependency.

The PDF list links serve files generated ahead of time. After restoring only a database, generate
these files locally; the command below leaves pending depot changes untouched:

```shell
uv run manage.py generate_depot_list --force --no-future
```

# Juntagrico 1.7 upgrade

Before migrating the main database, back it up and restore the backup into a separate test database.
Apply and test the migrations there first:

```shell
JUNTAGRICO_DATABASE_NAME=juntagrico_restore_check uv run manage.py migrate --plan
JUNTAGRICO_DATABASE_NAME=juntagrico_restore_check uv run manage.py migrate
```

Review both depot descriptions and their linked location descriptions before deploying: these are
visible during signup in 1.7. Private contact and access information belongs in the depot's
`access_information` field.

The customized signup templates extend the packaged templates of the same name and override text
blocks, keeping Juntagrico's forms and share requirements. The vocabulary context processor in
`solila/settings.py` is required. Import/export extras retain Excel, OpenDocument, and YAML support.

Run the local regression tests against an isolated in-memory database:

```shell
JUNTAGRICO_DATABASE_ENGINE=django.db.backends.sqlite3 uv run --no-sync manage.py test solila --settings=solila.settings_test
```

# Juntagrico 2.0 upgrade

This branch targets Juntagrico 2.0 with Django 5.2 and retains Python 3.11 and
PostgreSQL 18. SoliLa's signup and share-selection overrides use the new upstream
template paths, while keeping the custom membership, trial and payment wording.

Existing timezone behavior is preserved explicitly with `USE_TZ = False` and
`TIME_ZONE = 'America/Chicago'`. A conversion to Europe/Zurich needs a separate
comparison and correction of existing job times.

Juntagrico now uses JSON sessions and its own email backend. Existing logins and
in-progress signup sessions may need to be restarted. The staging override still
discards outgoing email. Generated depot PDFs use Juntagrico's private
`internal_files` storage, which is excluded from Git.

Dependency/settings changes do not migrate the database. Run the upgraded app
against the restored `juntagrico_upgrade_20` copy only after reviewing and applying
its migrations in the separate migration step. Keep the working 1.7 database intact.

# Upgrade regression checks

Run the same suite against local PostgreSQL 18 before and after upgrading:

```shell
uv run --no-sync manage.py test solila --settings=solila.settings_test
```

The test settings create a disposable database named `test_solila_upgrade`, capture
email in memory, and use temporary media and internal-file storage. They do not
select either application database. Django removes the test database afterwards.
The tests use synthetic records and cover full regular/trial signup, co-members,
confirmation/login, share ordering, email filtering and staging configuration,
private depot information, coordinator access, job times, PDF generation/downloads,
and spreadsheet exports. The original template and export-format tests also run.

The suite retains the 1.7 business assertions using 2.0's bundles, coordinator
records, private PDF downloads and admin export form. It also covers accepting or
declining optional extras and the new confirmation requirement at login.
The timezone test intentionally inherits `USE_TZ`, so a changed Django default
cannot silently change the tested behavior.

The local share-selection view works around Juntagrico 2.0.14 treating a blank
share count as `None` during validation. Missing/blank values produce form errors
when shares are required, preserving both the main-member and combined minimums.

The site's data migration preserves the two bulk-email permissions for existing
users and groups with `can_send_mails`. Juntagrico 2.0.14 defines that transfer but
does not run it. The correction is idempotent and runs with the normal `migrate`
command after the upstream migrations; no manual production SQL is needed.

Plain-text descriptions decode stored HTML entities once before escaping and
linkifying text. This keeps ampersands, line breaks and links unchanged after
`sanitize_richtext`, without enabling HTML in plain-text descriptions. The site
app registers this renderer on Juntagrico's common template library; rich-text
mode continues to use the upstream renderer. Back up the target database before
running the cleanup command and verify a subsequent `--dry-run` reports no changes.

Capture the restored database separately, with output outside the repository:

```shell
JUNTAGRICO_DATABASE_NAME=juntagrico_upgrade_20 JUNTAGRICO_STAGING=1 \
  uv run --no-sync manage.py upgrade_baseline --output /path/outside/repository/before.json

# Use a new output filename when repeating or comparing after migration.
JUNTAGRICO_DATABASE_NAME=juntagrico_upgrade_20 JUNTAGRICO_STAGING=1 \
  uv run --no-sync manage.py upgrade_baseline --output /path/outside/repository/after.json \
  --compare /path/outside/repository/before.json
```

This command only accepts the local `juntagrico_upgrade_20` PostgreSQL database,
uses a repeatable-read, read-only transaction, and refuses to overwrite evidence.
Snapshots contain personal-field fingerprints, subscription configuration,
coordinator mappings, user/group permission grants, and every job's local and UTC
time. Files are created with private permissions. Product/category/bundle mappings
are normalized for the 1.7-to-2.0 transition; permission comparison checks the
documented new grants as well as preserved grants. A difference produces a failing
exit status and must be reviewed, including any intended rich-text/timezone change.
The 2.0 audit path must be verified against the actual migrated copy in step 6.

# Hosted staging app

The hosting platform sets `JUNTAGRICO_STAGING=1` for staging. In that mode, the app
accepts `solila-staging.juntagrico.science` and discards outgoing email using Django's
dummy email backend, even if SMTP credentials are configured. Without that flag,
the production hostname and email settings are unchanged.

The hosting platform supplies the staging database connection separately; this flag
does not select or copy a database. Once access to the staging overview is available,
confirm its generated hostname matches the one above, select the Git branch to test,
and Redeploy the staging app with this configuration included. See the
[hosting staging guide](https://juntagrico.org/staging-apps-im-juntagrico-hosting/).

# Heroku

you have to login to a heroku bash and setup the db and create the admin user as desbribed in the UNIX section
    
    




