"""Production Django settings for KARMIQ (Ubuntu EC2 + Gunicorn + Nginx).

Usage:
    DJANGO_SETTINGS_MODULE=config.settings_prod
All secrets must be supplied through environment variables (or a non-committed
`.env` file on the server).
"""

import os

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F401, F403

DEBUG = False

# Refuse to start without an explicit, non-insecure SECRET_KEY.
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', '').strip()
if not SECRET_KEY or SECRET_KEY.startswith('django-insecure-') or len(SECRET_KEY) < 50:
    raise ImproperlyConfigured(
        'Production requires a strong DJANGO_SECRET_KEY (50+ characters, not django-insecure-).'
    )

# Require explicit ALLOWED_HOSTS in production.
ALLOWED_HOSTS = [
    h.strip() for h in os.environ.get('DJANGO_ALLOWED_HOSTS', '').split(',') if h.strip()
]
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured(
        'Production requires DJANGO_ALLOWED_HOSTS (comma-separated domain/IP list).'
    )

CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in os.environ.get('DJANGO_CSRF_TRUSTED_ORIGINS', '').split(',') if o.strip()
]

# Behind Nginx terminating HTTPS
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
HTTPS_ENABLED = os.environ.get('DJANGO_HTTPS_ENABLED', 'True').strip().lower() in {
    '1', 'true', 'yes', 'on'
}
SECURE_SSL_REDIRECT = HTTPS_ENABLED
SESSION_COOKIE_SECURE = HTTPS_ENABLED
CSRF_COOKIE_SECURE = HTTPS_ENABLED
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = 'DENY'
REFERRER_POLICY = 'same-origin'

if HTTPS_ENABLED:
    SECURE_HSTS_SECONDS = 31536000  # 1 year
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True

# Production email configuration (defaults to SMTP; set real provider env vars).
MAILERS = {
    'default': {
        'BACKEND': os.environ.get(
            'DJANGO_EMAIL_BACKEND',
            'django.core.mail.backends.smtp.EmailBackend',
        ),
        'HOST': os.environ.get('DJANGO_EMAIL_HOST', ''),
        'PORT': int(os.environ.get('DJANGO_EMAIL_PORT', '587')),
        'USE_TLS': os.environ.get('DJANGO_EMAIL_USE_TLS', 'True').strip().lower() in {
            '1', 'true', 'yes', 'on'
        },
        'USERNAME': os.environ.get('DJANGO_EMAIL_USER', ''),
        'PASSWORD': os.environ.get('DJANGO_EMAIL_PASSWORD', ''),
    },
}

# Optional Redis cache for shared brute-force login rate limiting across workers.
_redis_url = os.environ.get('DJANGO_REDIS_URL', '').strip()
if _redis_url:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.redis.RedisCache',
            'LOCATION': _redis_url,
        }
    }

# Log warnings/errors to stdout/stderr so journalctl captures them cleanly.
LOGGING = {
    'version': 1,
    'disable_existing_handlers': False,
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': os.environ.get('DJANGO_LOG_LEVEL', 'WARNING'),
    },
}
