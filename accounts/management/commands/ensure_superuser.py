"""One-time, environment-driven superuser creation command for hosts without Shell.

Usage (runs safely during Render Build Command):
    python manage.py ensure_superuser

Environment variables required to activate:
    DJANGO_SUPERUSER_EMAIL     (normalized lowercase, also used as username)
    DJANGO_SUPERUSER_PASSWORD  (validated with Django's AUTH_PASSWORD_VALIDATORS)

Security guarantees:
- Does nothing when either environment variable is missing or empty.
- Never prints or logs passwords.
- Never modifies or elevates any existing customer, worker, or admin account.
- No public HTTP endpoint is exposed.
- Remove both environment variables on Render right after the superuser is created.
"""

import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand
from django.core.validators import validate_email


class Command(BaseCommand):
    help = 'Create a Django superuser from env vars only if it does not already exist.'

    def handle(self, *args, **options):
        email = (os.environ.get('DJANGO_SUPERUSER_EMAIL') or '').strip().lower()
        password = os.environ.get('DJANGO_SUPERUSER_PASSWORD') or ''

        # Inactive by default so normal builds are completely unaffected.
        if not email or not password:
            return

        try:
            validate_email(email)
        except ValidationError:
            self.stderr.write(
                self.style.ERROR('Invalid DJANGO_SUPERUSER_EMAIL format; skipping superuser creation.')
            )
            return

        User = get_user_model()

        # Never modify, overwrite, or elevate any existing account (customer/worker/admin).
        if User.objects.filter(email__iexact=email).exists() or User.objects.filter(username__iexact=email).exists():
            self.stdout.write('An account with that email already exists; skipping superuser creation.')
            return

        # Validate password strength using Django's configured validators without logging the password.
        preview_user = User(username=email, email=email)
        try:
            validate_password(password, user=preview_user)
        except ValidationError:
            self.stderr.write(
                self.style.ERROR(
                    'DJANGO_SUPERUSER_PASSWORD did not meet Django password strength requirements; skipping.'
                )
            )
            return

        User.objects.create_superuser(
            username=email,
            email=email,
            password=password,
        )
        self.stdout.write(self.style.SUCCESS('Superuser account created successfully.'))
