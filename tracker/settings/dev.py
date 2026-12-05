"""
Development settings.

Uses PostgreSQL when DATABASE_URL or POSTGRES_DB is set, otherwise falls back
to a local SQLite database for quick local development and testing.
"""

import os

from .common import *  # noqa: F401, F403
from .common import BASE_DIR, build_postgres_db_config, env_bool

DEBUG = env_bool('DEBUG', True)

SECRET_KEY = os.environ.get(
    'SECRET_KEY',
    'django-insecure-local-dev-only-change-in-production',
)

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')
    if host.strip()
]

DATABASES = {
    'default': build_postgres_db_config(ssl_require=False)
    or {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}
