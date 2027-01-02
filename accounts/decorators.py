from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import redirect, render
from django.urls import reverse

from .models import UserProfile


def get_dashboard_url_for_user(user):
    """Return the correct dashboard URL for an authenticated user."""
    if user.is_authenticated and (user.is_staff or user.is_superuser):
        return reverse('accounts:admin_dashboard')
    profile = getattr(user, 'profile', None)
    if profile is not None:
        if getattr(settings, 'REQUIRE_EMAIL_VERIFICATION', False) and not profile.email_verified:
            return reverse('accounts:verification_pending')
        if profile.account_type == UserProfile.AccountType.WORKER:
            return reverse('accounts:worker_dashboard')
        if profile.account_type == UserProfile.AccountType.CUSTOMER:
            return reverse('accounts:customer_dashboard')
    return reverse('services:home')


def role_required(required_role):
    """Allow access only to authenticated users with the matching role."""

    def decorator(view_func):
        @wraps(view_func)
        def wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path(), reverse('accounts:login'))

            profile = getattr(request.user, 'profile', None)
            if profile is None or profile.account_type != required_role:
                context = {
                    'required_role_label': dict(UserProfile.AccountType.choices).get(
                        required_role, required_role.title()
                    ),
                    'user_dashboard_url': get_dashboard_url_for_user(request.user),
                    'has_profile': profile is not None,
                    'user_role_label': profile.get_account_type_display() if profile else None,
                }
                return render(request, 'accounts/access_denied.html', context, status=403)

            if getattr(settings, 'REQUIRE_EMAIL_VERIFICATION', False) and not profile.email_verified:
                messages.warning(
                    request,
                    'Please verify your email address before accessing this feature.',
                )
                return redirect('accounts:verification_pending')

            return view_func(request, *args, **kwargs)

        return wrapped_view

    return decorator


worker_required = role_required(UserProfile.AccountType.WORKER)
customer_required = role_required(UserProfile.AccountType.CUSTOMER)


def admin_required(view_func):
    """Allow access strictly to authenticated Django staff or superusers."""

    @wraps(view_func)
    def wrapped_view(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), reverse('accounts:login'))

        if not (request.user.is_staff or request.user.is_superuser):
            profile = getattr(request.user, 'profile', None)
            context = {
                'required_role_label': 'Administrator (Staff / Superuser)',
                'user_dashboard_url': get_dashboard_url_for_user(request.user),
                'has_profile': profile is not None,
                'user_role_label': profile.get_account_type_display() if profile else None,
                'custom_message': 'Only authorized KARMIQ administrators can access the management dashboard.',
            }
            return render(request, 'accounts/access_denied.html', context, status=403)

        return view_func(request, *args, **kwargs)

    return wrapped_view
