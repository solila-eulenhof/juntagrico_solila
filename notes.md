# Restoring database backups locally

Start the PostgreSQL 18 container described in [README.md](README.md). It uses the
`solila-db-pg18` volume mounted at `/var/lib/postgresql` and listens on localhost:5432.
The application connects to database `juntagrico` as user `solila` by default.

Always restore into a new, empty database first. Choose an unused name; the examples use
`juntagrico_restore_check`:

```shell
docker exec solila-db createdb -U solila -T template0 juntagrico_restore_check
```

For a plain SQL backup from the hosting admin's **exportieren als SQL** button,
roles named in the dump must exist before restoration. The hosted dump uses
`solila` and `postgres` as object owners. The Docker setup already creates `solila`;
if the `postgres` role is absent, create it once before restoring:

```shell
docker exec solila-db psql -X -U solila -d postgres -c 'CREATE ROLE postgres NOLOGIN;'
```

Then restore the SQL backup:

```shell
docker exec -i solila-db psql -X -U solila -d juntagrico_restore_check \
  -v ON_ERROR_STOP=1 --single-transaction < /path/to/backup.sql
```

For a custom-format backup created with `pg_dump --format=custom`:

```shell
docker exec -i solila-db pg_restore -U solila -d juntagrico_restore_check \
  --exit-on-error --single-transaction --no-owner --no-privileges < /path/to/backup.dump
```

Check the restored data and apply migrations to the restored database before using it:

```shell
JUNTAGRICO_DATABASE_NAME=juntagrico_restore_check uv run manage.py migrate --plan
JUNTAGRICO_DATABASE_NAME=juntagrico_restore_check uv run manage.py migrate
JUNTAGRICO_DATABASE_NAME=juntagrico_restore_check uv run manage.py check --database default
```

When changing PostgreSQL major versions, keep the old volume and a verified backup
until the restored data and application have been checked. PostgreSQL 15 data files
must not be mounted directly into a PostgreSQL 18 container. A database dump does not
include generated PDF lists or other media files; generate the local PDF lists as
described in the README.
