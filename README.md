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
JUNTAGRICO_DATABASE_ENGINE=django.db.backends.sqlite3 JUNTAGRICO_DATABASE_NAME=:memory: uv run manage.py test solila
```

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
    
    




