"""Production Django settings for KARMIQ (Render Free demo & Ubuntu/Gunicorn).

Usage:
    DJANGO_SETTINGS_MODULE=config.settings_prod
All secrets must be supplied through environment variables. Never commit secrets.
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

# Build ALLOWED_HOSTS & CSRF_TRUSTED_ORIGINS from env vars + Render's automatic hostname.
ALLOWED_HOSTS = [
    h.strip() for h in os.environ.get('DJANGO_ALLOWED_HOSTS', '').split(',') if h.strip()
]
CSRF_TRUSTED_ORIGINS = [
    o.strip() for o in os.environ.get('DJANGO_CSRF_TRUSTED_ORIGINS', '').split(',') if o.strip()
]

_render_host = os.environ.get('RENDER_EXTERNAL_HOSTNAME', '').strip()
if _render_host:
    if _render_host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_render_host)
    _render_origin = f'https://{_render_host}'
    if _render_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_render_origin)

if not ALLOWED_HOSTS:
    raise ImproperlyConfigured(
        'Production requires DJANGO_ALLOWED_HOSTS or RENDER_EXTERNAL_HOSTNAME.'
    )

# WhiteNoise static file serving (inserted immediately after SecurityMiddleware).
MIDDLEWARE = list(MIDDLEWARE)  # noqa: F405
_sec_idx = MIDDLEWARE.index('django.middleware.security.SecurityMiddleware')
if 'whitenoise.middleware.WhiteNoiseMiddleware' not in MIDDLEWARE:
    MIDDLEWARE.insert(_sec_idx + 1, 'whitenoise.middleware.WhiteNoiseMiddleware')

STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
    },
}

# Temporary demo flag: serve uploaded media from local ephemeral disk on Render Free.
# WARNING: Render Free wipes local disk on every restart/redeploy. Set to False once
# external object storage (Cloudinary / AWS S3) is configured.
SERVE_MEDIA_LOCALLY = os.environ.get('DJANGO_SERVE_MEDIA_LOCALLY', 'True').strip().lower() in {
    '1', 'true', 'yes', 'on'
}

# Behind Render / Nginx TLS termination proxy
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

# Email configuration:
# Uses console backend for initial Render Free demo (verification/reset links appear in Render logs)
# unless DJANGO_EMAIL_BACKEND or DJANGO_EMAIL_HOST is explicitly configured.
_email_host = os.environ.get('DJANGO_EMAIL_HOST', '').strip()
_default_email_backend = (
    'django.core.mail.backends.smtp.EmailBackend'
    if _email_host
    else 'django.core.mail.backends.console.EmailBackend'
)
MAILERS = {
    'default': {
        'BACKEND': os.environ.get('DJANGO_EMAIL_BACKEND', _default_email_backend),
        'HOST': _email_host,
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

# Log warnings/errors (and console emails) cleanly to stdout/stderr on Render.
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
        'level': os.environ.get('DJANGO_LOG_LEVEL', 'INFO'),
    },
}
