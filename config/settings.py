"""
Django settings for KARMIQ (config project).

Reads sensitive configuration from environment variables (and an optional local
`.env` file that is excluded from Git via `.gitignore`). Production deployments
must set DJANGO_DEBUG=False, a strong DJANGO_SECRET_KEY, explicit
DJANGO_ALLOWED_HOSTS, and DJANGO_HTTPS_ENABLED=True.
"""

import os
from pathlib import Path

from django.contrib.messages import constants as message_constants
from django.core.exceptions import ImproperlyConfigured

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(env_path):
    """Lightweight .env reader (does not override existing environment variables)."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding='utf-8').splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


_load_dotenv(BASE_DIR / '.env')


def _env_bool(name, default=False):
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {'1', 'true', 'yes', 'on'}


def _env_list(name, default=None):
    raw = os.environ.get(name)
    if not raw:
        return list(default or [])
    return [item.strip() for item in raw.split(',') if item.strip()]


# Environment-driven debug & secret key configuration.
DEBUG = _env_bool('DJANGO_DEBUG', default=True)

_env_secret_key = os.environ.get('DJANGO_SECRET_KEY', '').strip()
if _env_secret_key:
    SECRET_KEY = _env_secret_key
elif DEBUG:
    # Development-only fallback; never allowed when DJANGO_DEBUG=False.
    SECRET_KEY = 'django-insecure-local-dev-only-change-me-in-production'
else:
    raise ImproperlyConfigured(
        'DJANGO_SECRET_KEY environment variable must be set when DJANGO_DEBUG=False.'
    )

ALLOWED_HOSTS = _env_list(
    'DJANGO_ALLOWED_HOSTS',
    default=['localhost', '127.0.0.1'] if DEBUG else [],
)
CSRF_TRUSTED_ORIGINS = _env_list('DJANGO_CSRF_TRUSTED_ORIGINS', default=[])


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Local KARMIQ apps
    'accounts',
    'workers',
    'services',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'accounts.context_processors.unread_notifications_count',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Database (SQLite locally; override with env vars for production PostgreSQL)
DATABASES = {
    'default': {
        'ENGINE': os.environ.get('DJANGO_DB_ENGINE', 'django.db.backends.sqlite3'),
        'NAME': os.environ.get('DJANGO_DB_NAME', str(BASE_DIR / 'db.sqlite3')),
        'USER': os.environ.get('DJANGO_DB_USER', ''),
        'PASSWORD': os.environ.get('DJANGO_DB_PASSWORD', ''),
        'HOST': os.environ.get('DJANGO_DB_HOST', ''),
        'PORT': os.environ.get('DJANGO_DB_PORT', ''),
    }
}

# Cache (used for login brute-force rate limiting; switch to Redis in production)
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'karmiq-security-cache',
    }
}


# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 8},
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True


# Static & Media files
STATIC_URL = '/static/'
STATICFILES_DIRS = [
    BASE_DIR / 'static',
]
STATIC_ROOT = BASE_DIR / 'staticfiles'

MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Request / Upload Size Limits
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024  # 10 MB
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024   # 5 MB

# Authentication & Messages
LOGIN_URL = 'accounts:login'

# Feature flag: require email verification before login/dashboard access.
# Set REQUIRE_EMAIL_VERIFICATION=True in env once real email delivery is configured.
REQUIRE_EMAIL_VERIFICATION = _env_bool('REQUIRE_EMAIL_VERIFICATION', default=False)

MESSAGE_TAGS = {
    message_constants.ERROR: 'danger',
}

# Session & Cookie Security
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_AGE = 60 * 60 * 24  # 24 hours
CSRF_COOKIE_SAMESITE = 'Lax'

# HTTP Security Headers
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'
REFERRER_POLICY = 'same-origin'

# HTTPS Production Hardening (enable when serving behind HTTPS)
HTTPS_ENABLED = _env_bool('DJANGO_HTTPS_ENABLED', default=not DEBUG)
SECURE_SSL_REDIRECT = HTTPS_ENABLED
SESSION_COOKIE_SECURE = HTTPS_ENABLED
CSRF_COOKIE_SECURE = HTTPS_ENABLED
if HTTPS_ENABLED:
    SECURE_HSTS_SECONDS = 31536000  # 1 year
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True

# Email & Password Reset (Django 6.1 MAILERS format)
PASSWORD_RESET_TIMEOUT = 60 * 60  # Reset links expire after 1 hour

_email_host_user = (
    os.environ.get('EMAIL_HOST_USER') or os.environ.get('DJANGO_EMAIL_USER') or ''
).strip()
_email_host_password = (
    os.environ.get('EMAIL_HOST_PASSWORD') or os.environ.get('DJANGO_EMAIL_PASSWORD') or ''
).strip()
_email_host = (
    os.environ.get('EMAIL_HOST') or os.environ.get('DJANGO_EMAIL_HOST') or 'smtp.gmail.com'
).strip()
_email_port = int(os.environ.get('EMAIL_PORT') or os.environ.get('DJANGO_EMAIL_PORT') or '587')
_email_use_tls = (
    os.environ.get('EMAIL_USE_TLS', os.environ.get('DJANGO_EMAIL_USE_TLS', 'True'))
    .strip()
    .lower()
    in {'1', 'true', 'yes', 'on'}
)

_explicit_email_backend = (
    os.environ.get('EMAIL_BACKEND') or os.environ.get('DJANGO_EMAIL_BACKEND') or ''
).strip()
if _explicit_email_backend:
    if (
        _explicit_email_backend == 'django.core.mail.backends.smtp.EmailBackend'
        and not (_email_host_user and _email_host_password)
    ):
        _email_backend = 'django.core.mail.backends.console.EmailBackend'
    else:
        _email_backend = _explicit_email_backend
elif _email_host_user and _email_host_password:
    _email_backend = 'django.core.mail.backends.smtp.EmailBackend'
else:
    _email_backend = 'django.core.mail.backends.console.EmailBackend'

DEFAULT_FROM_EMAIL = (
    os.environ.get('DEFAULT_FROM_EMAIL')
    or os.environ.get('DJANGO_DEFAULT_FROM_EMAIL')
    or (_email_host_user if (_email_backend.endswith('smtp.EmailBackend') and _email_host_user) else 'KARMIQ <noreply@karmiq.local>')
).strip()

if _email_backend == 'django.core.mail.backends.smtp.EmailBackend':
    MAILERS = {
        'default': {
            'BACKEND': _email_backend,
            'OPTIONS': {
                'host': _email_host,
                'port': _email_port,
                'use_tls': _email_use_tls,
                'username': _email_host_user,
                'password': _email_host_password,
                'timeout': 10,
            },
        },
    }
else:
    MAILERS = {
        'default': {
            'BACKEND': _email_backend,
        },
    }
