"""
Production settings.

Requires SECRET_KEY, ALLOWED_HOSTS, and PostgreSQL configuration via
DATABASE_URL or POSTGRES_* environment variables.
"""

import os

from django.core.exceptions import ImproperlyConfigured

from .common import *  # noqa: F401, F403
from .common import build_postgres_db_config, env_bool

DEBUG = False

SECRET_KEY = os.environ.get('SECRET_KEY', '').strip()
if not SECRET_KEY:
    raise ImproperlyConfigured('SECRET_KEY environment variable is required in production.')

ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get('ALLOWED_HOSTS', '').split(',')
    if host.strip()
]
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured('ALLOWED_HOSTS environment variable must be set in production.')

_pg_config = build_postgres_db_config(ssl_require=env_bool('DB_SSL_REQUIRE', True))
if not _pg_config:
    raise ImproperlyConfigured(
        'PostgreSQL configuration is required in production (set DATABASE_URL or POSTGRES_DB).'
    )

DATABASES = {
    'default': _pg_config,
}

# Security settings
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SECURE_SSL_REDIRECT = env_bool('SECURE_SSL_REDIRECT', True)
SESSION_COOKIE_SECURE = env_bool('SESSION_COOKIE_SECURE', True)
CSRF_COOKIE_SECURE = env_bool('CSRF_COOKIE_SECURE', True)
SECURE_HSTS_SECONDS = int(os.environ.get('SECURE_HSTS_SECONDS', '31536000'))
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'
