import re

from django import forms
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from workers.models import WorkerProfile

from .models import UserProfile

User = get_user_model()

PHONE_ALLOWED_RE = re.compile(r'^[0-9+\-\s()]+$')


class RegistrationForm(forms.Form):
    """Server-side validated registration form for Workers and Customers."""

    full_name = forms.CharField(
        label='Full Name',
        max_length=150,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter your full name',
            'autocomplete': 'name',
        }),
    )
    email = forms.EmailField(
        label='Email Address',
        max_length=254,
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'you@example.com',
            'autocomplete': 'email',
        }),
    )
    phone_number = forms.CharField(
        label='Phone Number',
        max_length=20,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '+91 98765 43210',
            'autocomplete': 'tel',
        }),
    )
    account_type = forms.ChoiceField(
        label='Account Type',
        choices=UserProfile.AccountType.choices,
        widget=forms.RadioSelect(attrs={
            'class': 'form-check-input',
        }),
    )
    password = forms.CharField(
        label='Password',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Create a strong password',
            'autocomplete': 'new-password',
        }),
    )
    confirm_password = forms.CharField(
        label='Confirm Password',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Re-enter your password',
            'autocomplete': 'new-password',
        }),
    )

    def clean_full_name(self):
        full_name = ' '.join(self.cleaned_data['full_name'].split())
        if len(full_name) < 2:
            raise ValidationError('Please enter your full name (at least 2 characters).')
        return full_name

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if (
            User.objects.filter(email__iexact=email).exists()
            or User.objects.filter(username__iexact=email).exists()
        ):
            raise ValidationError('An account with this email address already exists.')
        return email

    def clean_phone_number(self):
        phone = self.cleaned_data['phone_number'].strip()
        if not PHONE_ALLOWED_RE.match(phone):
            raise ValidationError('Phone number can only contain digits, spaces, +, -, and parentheses.')
        digits_only = re.sub(r'\D', '', phone)
        if not (7 <= len(digits_only) <= 15):
            raise ValidationError('Please enter a valid phone number (7 to 15 digits).')
        return phone

    def clean(self):
        cleaned_data = super().clean()
        password = cleaned_data.get('password')
        confirm_password = cleaned_data.get('confirm_password')
        email = cleaned_data.get('email') or ''
        full_name = cleaned_data.get('full_name') or ''

        if password:
            # Run Django's built-in password validators against a preview User object
            preview_user = User(username=email, email=email, first_name=full_name)
            try:
                validate_password(password, user=preview_user)
            except ValidationError as error:
                self.add_error('password', error)

        if password and confirm_password and password != confirm_password:
            self.add_error('confirm_password', 'Passwords do not match.')

        return cleaned_data

    def save(self):
        """Create the User (with hashed password) and UserProfile atomically."""
        cleaned = self.cleaned_data
        full_name = cleaned['full_name']
        email = cleaned['email']
        password = cleaned['password']
        phone_number = cleaned['phone_number']
        account_type = cleaned['account_type']

        name_parts = full_name.split(' ', 1)
        first_name = name_parts[0][:150]
        last_name = name_parts[1][:150] if len(name_parts) > 1 else ''

        with transaction.atomic():
            # create_user hashes the password using Django's configured password hasher.
            user = User.objects.create_user(
                username=email,
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name,
            )
            UserProfile.objects.create(
                user=user,
                full_name=full_name,
                phone_number=phone_number,
                account_type=account_type,
                email_verified=False,
                email_verified_at=None,
            )
            if account_type == UserProfile.AccountType.WORKER:
                WorkerProfile.objects.create(user=user)

        return user


class LoginForm(forms.Form):
    """Authenticates a user securely using email and password."""

    email = forms.EmailField(
        label='Email Address',
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'you@example.com',
            'autocomplete': 'email',
        }),
    )
    password = forms.CharField(
        label='Password',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter your password',
            'autocomplete': 'current-password',
        }),
    )

    def __init__(self, request=None, *args, **kwargs):
        self.request = request
        self.user_cache = None
        super().__init__(*args, **kwargs)

    def clean_email(self):
        return self.cleaned_data['email'].strip().lower()

    def clean(self):
        cleaned_data = super().clean()
        email = cleaned_data.get('email')
        password = cleaned_data.get('password')

        if email and password:
            candidate = (
                User.objects.filter(email__iexact=email).first()
                or User.objects.filter(username__iexact=email).first()
            )
            if candidate is None:
                raise ValidationError('Invalid email or password.')

            user = authenticate(
                self.request,
                username=candidate.username,
                password=password,
            )
            if user is None:
                raise ValidationError('Invalid email or password.')
            if not user.is_active:
                raise ValidationError('This account is inactive.')

            self.user_cache = user

        return cleaned_data

    def get_user(self):
        return self.user_cache


class CustomerProfileForm(forms.Form):
    """Server-side validated form allowing a customer to edit their own profile."""

    full_name = forms.CharField(
        label='Full Name',
        max_length=150,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter your full name',
            'autocomplete': 'name',
        }),
    )
    email = forms.EmailField(
        label='Email Address',
        max_length=254,
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'you@example.com',
            'autocomplete': 'email',
        }),
    )
    phone_number = forms.CharField(
        label='Phone Number',
        max_length=20,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '+91 98765 43210',
            'autocomplete': 'tel',
        }),
    )
    city = forms.CharField(
        label='City',
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g., Hyderabad',
            'autocomplete': 'address-level2',
        }),
    )
    area_locality = forms.CharField(
        label='Area / Locality',
        max_length=150,
        required=False,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g., Banjara Hills',
        }),
    )
    address = forms.CharField(
        label='Address',
        max_length=500,
        required=False,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'House/Flat no., street, landmark...',
            'autocomplete': 'street-address',
        }),
    )

    def __init__(self, *args, user=None, profile=None, **kwargs):
        self.user = user
        self.profile = profile
        if not kwargs.get('data') and not args and user is not None and profile is not None:
            kwargs.setdefault('initial', {
                'full_name': profile.full_name,
                'email': user.email,
                'phone_number': profile.phone_number,
                'city': profile.city,
                'area_locality': profile.area_locality,
                'address': profile.address,
            })
        super().__init__(*args, **kwargs)

    def clean_full_name(self):
        full_name = ' '.join(self.cleaned_data['full_name'].split())
        if len(full_name) < 2:
            raise ValidationError('Please enter your full name (at least 2 characters).')
        return full_name

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        existing_email = User.objects.filter(email__iexact=email)
        existing_username = User.objects.filter(username__iexact=email)
        if self.user is not None:
            existing_email = existing_email.exclude(pk=self.user.pk)
            existing_username = existing_username.exclude(pk=self.user.pk)
        if existing_email.exists() or existing_username.exists():
            raise ValidationError('An account with this email address already exists.')
        return email

    def clean_phone_number(self):
        phone = self.cleaned_data['phone_number'].strip()
        if not PHONE_ALLOWED_RE.match(phone):
            raise ValidationError('Phone number can only contain digits, spaces, +, -, and parentheses.')
        digits_only = re.sub(r'\D', '', phone)
        if not (7 <= len(digits_only) <= 15):
            raise ValidationError('Please enter a valid phone number (7 to 15 digits).')
        return phone

    def clean_city(self):
        return ' '.join((self.cleaned_data.get('city') or '').split())

    def clean_area_locality(self):
        return ' '.join((self.cleaned_data.get('area_locality') or '').split())

    def clean_address(self):
        return (self.cleaned_data.get('address') or '').strip()

    def save(self):
        """Update User and UserProfile atomically (never changes account_type)."""
        cleaned = self.cleaned_data
        full_name = cleaned['full_name']
        email = cleaned['email']
        name_parts = full_name.split(' ', 1)
        first_name = name_parts[0][:150]
        last_name = name_parts[1][:150] if len(name_parts) > 1 else ''

        with transaction.atomic():
            email_changed = (self.user.email or '').strip().lower() != email
            self.user.username = email
            self.user.email = email
            self.user.first_name = first_name
            self.user.last_name = last_name
            self.user.save(update_fields=['username', 'email', 'first_name', 'last_name'])

            self.profile.full_name = full_name
            self.profile.phone_number = cleaned['phone_number']
            self.profile.city = cleaned['city']
            self.profile.area_locality = cleaned['area_locality']
            self.profile.address = cleaned['address']
            update_fields = [
                'full_name',
                'phone_number',
                'city',
                'area_locality',
                'address',
                'updated_at',
            ]
            if email_changed:
                self.profile.email_verified = False
                self.profile.email_verified_at = None
                update_fields.extend(['email_verified', 'email_verified_at'])
            self.profile.save(update_fields=update_fields)
        return self.profile, email_changed


class KarmiqPasswordResetForm(PasswordResetForm):
    """Bootstrap-styled wrapper around Django's built-in PasswordResetForm."""

    email = forms.EmailField(
        label='Registered Email Address',
        max_length=254,
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'you@example.com',
            'autocomplete': 'email',
        }),
    )


class KarmiqSetPasswordForm(SetPasswordForm):
    """Bootstrap-styled wrapper around Django's built-in SetPasswordForm."""

    new_password1 = forms.CharField(
        label='New Password',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Create a strong new password',
            'autocomplete': 'new-password',
        }),
    )
    new_password2 = forms.CharField(
        label='Confirm New Password',
        strip=False,
        widget=forms.PasswordInput(attrs={
            'class': 'form-control',
            'placeholder': 'Re-enter your new password',
            'autocomplete': 'new-password',
        }),
    )
