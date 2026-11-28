"""Isolated test-runner settings; never select an application database or SMTP."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from .settings import *  # noqa: F403


_files = TemporaryDirectory(prefix="solila-tests-")
MEDIA_ROOT = str(Path(_files.name) / "media")
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    "internal": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": str(Path(_files.name) / "internal")},
    },
}
DATABASES = deepcopy(DATABASES)  # noqa: F405
DATABASES["default"]["NAME"] = "solila_test_runner_only"
DATABASES["default"]["TEST"] = {  # noqa: F405
    "NAME": ":memory:" if DATABASES["default"]["ENGINE"].endswith("sqlite3") else "test_solila_upgrade",  # noqa: F405
}
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]
