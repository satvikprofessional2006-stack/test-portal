"""
Local SQLite override — development only.
Import after the main settings to switch the database to SQLite,
so local development doesn't require a running PostgreSQL or Redis server.

Usage:
  DJANGO_SETTINGS_MODULE=config.settings_local python manage.py ...
"""

from .settings import *  # noqa: F401 F403

DEBUG = True
ALLOWED_HOSTS = ["*"]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
        "OPTIONS": {
            "timeout": 30,
        },
        "TEST": {
            "NAME": BASE_DIR / "test_db.sqlite3",
        },
    }
}

# In SQLite, default DEFERRED transactions cause immediate deadlocks when two threads
# perform read-then-write transactions. Enabling IMMEDIATE transactions allows SQLite
# to properly queue concurrent threads during multi-worker / multi-threaded tests.
from django.db.backends.signals import connection_created
from django.dispatch import receiver

@receiver(connection_created)
def configure_sqlite_connection(sender, connection, **kwargs):
    if connection.vendor == "sqlite":
        with connection.cursor() as cursor:
            cursor.execute("PRAGMA busy_timeout = 30000;")

from django.db.backends.sqlite3.base import DatabaseWrapper

if not getattr(DatabaseWrapper, "_is_immediate_patched", False):
    def _immediate_start(self):
        self.cursor().execute("BEGIN IMMEDIATE")
    DatabaseWrapper._start_transaction_under_autocommit = _immediate_start
    DatabaseWrapper._is_immediate_patched = True


# Disable Redis cache for local development
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    }
}

# Execute Celery tasks synchronously in development by default (configurable via env)
CELERY_TASK_ALWAYS_EAGER = config("CELERY_TASK_ALWAYS_EAGER", default=True, cast=bool)
CELERY_TASK_EAGER_PROPAGATES = config("CELERY_TASK_EAGER_PROPAGATES", default=True, cast=bool)
CELERY_BROKER_URL = config("CELERY_BROKER_URL", default="memory://")
CELERY_RESULT_BACKEND = config("CELERY_RESULT_BACKEND", default="cache+memory://")

# CORS settings for frontend running on localhost:3000
CORS_ALLOW_ALL_ORIGINS = True
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOWED_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]
