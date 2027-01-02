"""Secure, time-limited email verification helper using Django's signing API.

No extra database token table is needed: tokens are cryptographically signed
with SECRET_KEY, expire after 24 hours, and bind to both user.pk and user.email.
Resend requests are rate-limited via Django's cache using hashed keys.
"""

import hashlib
import logging

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.urls import reverse

logger = logging.getLogger(__name__)

TOKEN_SALT = 'karmiq-email-verification'
TOKEN_MAX_AGE_SECONDS = 60 * 60 * 24  # 24 hours
RESEND_COOLDOWN_SECONDS = 60
RESEND_HOURLY_LIMIT = 5
RESEND_HOUR_SECONDS = 60 * 60


def generate_verification_token(user):
    """Create a unique, signed, time-limited token bound to user ID and email."""
    payload = {
        'uid': user.pk,
        'email': (user.email or '').strip().lower(),
    }
    return signing.dumps(payload, salt=TOKEN_SALT)


def verify_token(token):
    """Validate signature, expiry, and return (user_id, email) or None."""
    try:
        data = signing.loads(token, salt=TOKEN_SALT, max_age=TOKEN_MAX_AGE_SECONDS)
    except (signing.BadSignature, signing.SignatureExpired):
        return None
    if not isinstance(data, dict):
        return None
    uid = data.get('uid')
    email = data.get('email')
    if not isinstance(uid, int) or not isinstance(email, str) or not email:
        return None
    return uid, email.strip().lower()


def _rate_keys(email):
    email_hash = hashlib.sha256((email or '').strip().lower().encode('utf-8')).hexdigest()[:16]
    return f'karmiq_verify_cd_{email_hash}', f'karmiq_verify_hr_{email_hash}'


def can_send_verification_email(email):
    """Return (allowed: bool, message: str) enforcing cooldown and hourly caps."""
    cd_key, hr_key = _rate_keys(email)
    if cache.get(cd_key):
        return False, 'Please wait 60 seconds before requesting another verification email.'
    hourly_count = cache.get(hr_key, 0)
    if hourly_count >= RESEND_HOURLY_LIMIT:
        return False, 'Too many verification email requests. Please try again in an hour.'
    return True, ''


def record_verification_email_sent(email):
    cd_key, hr_key = _rate_keys(email)
    cache.set(cd_key, 1, RESEND_COOLDOWN_SECONDS)
    hourly_count = cache.get(hr_key, 0)
    cache.set(hr_key, hourly_count + 1, RESEND_HOUR_SECONDS)


def send_verification_email(request, user, enforce_limit=False):
    """Send a verification email link using Django's configured email backend.

    Returns (sent: bool, error_message: str).
    """
    if enforce_limit:
        allowed, reason = can_send_verification_email(user.email)
        if not allowed:
            return False, reason

    token = generate_verification_token(user)
    path = reverse('accounts:verify_email', kwargs={'token': token})
    verify_url = request.build_absolute_uri(path)

    profile = getattr(user, 'profile', None)
    full_name = profile.full_name if (profile and profile.full_name) else user.email

    context = {
        'full_name': full_name,
        'email': user.email,
        'verify_url': verify_url,
        'expiry_hours': TOKEN_MAX_AGE_SECONDS // 3600,
    }
    subject = 'Verify your KARMIQ email address'
    body = render_to_string('accounts/verification_email.txt', context)

    try:
        send_mail(
            subject=subject,
            message=body,
            from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'KARMIQ <noreply@karmiq.local>'),
            recipient_list=[user.email],
            fail_silently=False,
        )
    except Exception:
        logger.exception(
            'Failed to send verification email for user_id=%s using mailer backend=%s',
            user.pk,
            getattr(settings, 'MAILERS', {}).get('default', {}).get('BACKEND', 'unknown'),
        )
        return (
            False,
            'We could not send the verification email right now. Please try Resend Verification Email shortly.',
        )

    record_verification_email_sent(user.email)
    return True, ''
