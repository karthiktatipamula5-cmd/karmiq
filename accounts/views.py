import hashlib

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .email_verification import (
    can_send_verification_email,
    send_verification_email,
    verify_token,
)

User = get_user_model()

LOGIN_MAX_ATTEMPTS = 5
LOGIN_IP_MAX_ATTEMPTS = 15
LOGIN_WINDOW_SECONDS = 15 * 60  # 15 minutes

from services.models import Project, Quotation, Review, ServiceRequest
from services.views import SERVICE_CATEGORIES
from workers.models import WorkerProfile

from .decorators import (
    customer_required,
    get_dashboard_url_for_user,
    worker_required,
)
from .forms import CustomerProfileForm, LoginForm, RegistrationForm
from .models import Notification, UserProfile


def register_page(request):
    """Handle registration for both Worker and Customer accounts."""
    if request.user.is_authenticated:
        return redirect(get_dashboard_url_for_user(request.user))

    if request.method == 'POST':
        form = RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            if getattr(settings, 'REQUIRE_EMAIL_VERIFICATION', False):
                request.session['pending_verification_email'] = user.email
                sent, err = send_verification_email(request, user, enforce_limit=False)
                if sent:
                    messages.success(
                        request,
                        'Account created! Please check your email and click the verification link to activate your account.',
                    )
                else:
                    messages.warning(
                        request,
                        f'Account created, but {err[0].lower() + err[1:] if err else "we could not send the verification email right now."}',
                    )
                return redirect('accounts:verification_pending')
            messages.success(
                request,
                'Your KARMIQ account has been created. You can log in now.',
            )
            return redirect('accounts:login')
    else:
        initial = {}
        requested_role = request.GET.get('role', '').strip().lower()
        valid_roles = {choice for choice, _ in UserProfile.AccountType.choices}
        if requested_role in valid_roles:
            initial['account_type'] = requested_role
        form = RegistrationForm(initial=initial)

    return render(request, 'accounts/register.html', {'form': form})


def _client_ip(request):
    return (request.META.get('REMOTE_ADDR') or 'unknown').strip()


def _login_rate_keys(request, email):
    ip_hash = hashlib.sha256(_client_ip(request).encode('utf-8')).hexdigest()[:16]
    email_hash = hashlib.sha256((email or '').strip().lower().encode('utf-8')).hexdigest()[:16]
    return f'karmiq_login_ip_{ip_hash}', f'karmiq_login_pair_{ip_hash}_{email_hash}'


def login_page(request):
    """Authenticate users by email and password with brute-force rate limiting."""
    if request.user.is_authenticated:
        return redirect(get_dashboard_url_for_user(request.user))

    if request.method == 'POST':
        email_attempt = (request.POST.get('email') or '').strip().lower()
        ip_key, pair_key = _login_rate_keys(request, email_attempt)
        ip_attempts = cache.get(ip_key, 0)
        pair_attempts = cache.get(pair_key, 0)

        if ip_attempts >= LOGIN_IP_MAX_ATTEMPTS or pair_attempts >= LOGIN_MAX_ATTEMPTS:
            form = LoginForm(request=request, data=request.POST)
            form.add_error(
                None,
                'Too many failed login attempts. Please wait 15 minutes before trying again.',
            )
            return render(request, 'accounts/login.html', {'form': form}, status=429)

        form = LoginForm(request=request, data=request.POST)
        if form.is_valid():
            cache.delete(pair_key)
            user = form.get_user()
            login(request, user)
            if user.is_staff or user.is_superuser:
                messages.success(request, 'Welcome back, Administrator!')
                return redirect(get_dashboard_url_for_user(user))
            profile = getattr(user, 'profile', None)
            if profile is not None:
                if getattr(settings, 'REQUIRE_EMAIL_VERIFICATION', False) and not profile.email_verified:
                    request.session['pending_verification_email'] = user.email
                    messages.warning(
                        request,
                        'Please verify your email address before accessing your dashboard.',
                    )
                    return redirect('accounts:verification_pending')
                messages.success(request, f'Welcome back, {profile.full_name}!')
                return redirect(get_dashboard_url_for_user(user))
            messages.info(
                request,
                'You are logged in, but this account does not have a Worker or Customer profile.',
            )
            return redirect('services:home')
        else:
            cache.set(ip_key, ip_attempts + 1, LOGIN_WINDOW_SECONDS)
            cache.set(pair_key, pair_attempts + 1, LOGIN_WINDOW_SECONDS)
    else:
        form = LoginForm(request=request)

    return render(request, 'accounts/login.html', {'form': form})


@require_POST
def logout_view(request):
    """Log the user out safely via POST (CSRF-protected)."""
    logout(request)
    messages.info(request, 'You have been logged out.')
    return redirect('services:home')


@login_required
def dashboard_redirect(request):
    """Send logged-in users to the dashboard matching their account type."""
    return redirect(get_dashboard_url_for_user(request.user))


@worker_required
def worker_dashboard(request):
    """Worker-only dashboard."""
    worker_profile, _ = WorkerProfile.objects.get_or_create(user=request.user)
    portfolio_projects = worker_profile.portfolio_projects.prefetch_related('images')
    open_jobs_count = ServiceRequest.objects.filter(
        status__in=ServiceRequest.DISCOVERABLE_STATUSES,
        customer__is_active=True,
        customer__profile__account_type=UserProfile.AccountType.CUSTOMER,
    ).count()
    quotations_qs = Quotation.objects.filter(worker=request.user).select_related(
        'service_request'
    )
    quotation_stats = {
        'total': quotations_qs.count(),
        'pending': quotations_qs.filter(status=Quotation.Status.PENDING).count(),
        'accepted': quotations_qs.filter(status=Quotation.Status.ACCEPTED).count(),
        'rejected': quotations_qs.filter(status=Quotation.Status.REJECTED).count(),
        'withdrawn': quotations_qs.filter(status=Quotation.Status.WITHDRAWN).count(),
    }
    recent_quotations = quotations_qs.order_by('-created_at')[:5]
    worker_projects_qs = Project.objects.filter(worker=request.user)
    project_stats = {
        'total': worker_projects_qs.count(),
        'active': worker_projects_qs.filter(status__in=Project.ACTIVE_STATUSES).count(),
        'completed': worker_projects_qs.filter(status=Project.Status.COMPLETED).count(),
    }
    recent_projects = worker_projects_qs.select_related('service_request')[:3]
    worker_reviews = worker_profile.reviews.filter(is_hidden=False).select_related(
        'customer', 'customer__profile', 'project'
    )
    rating_summary = worker_profile.rating_summary
    context = {
        'profile': request.user.profile,
        'email': request.user.email,
        'worker_profile': worker_profile,
        'completion': worker_profile.completion_details,
        'portfolio_projects': portfolio_projects,
        'open_jobs_count': open_jobs_count,
        'quotation_stats': quotation_stats,
        'recent_quotations': recent_quotations,
        'project_stats': project_stats,
        'recent_projects': recent_projects,
        'rating_summary': rating_summary,
        'recent_reviews': worker_reviews[:5],
        'recent_notifications': request.user.notifications.all()[:3],
    }
    return render(request, 'accounts/worker_dashboard.html', context)


@customer_required
def customer_dashboard(request):
    """Customer-only dashboard."""
    all_requests = ServiceRequest.objects.filter(customer=request.user).prefetch_related('quotations')
    received_quotations = (
        Quotation.objects.filter(service_request__customer=request.user)
        .exclude(status=Quotation.Status.WITHDRAWN)
        .select_related(
            'service_request',
            'worker',
            'worker_profile',
            'worker_profile__user',
            'worker_profile__user__profile',
        )
        .order_by('-created_at')
    )
    accepted_quotations = received_quotations.filter(status=Quotation.Status.ACCEPTED)
    customer_projects_qs = Project.objects.filter(customer=request.user).select_related(
        'worker_profile', 'worker_profile__user', 'worker_profile__user__profile'
    )
    project_stats = {
        'total': customer_projects_qs.count(),
        'active': customer_projects_qs.filter(status__in=Project.ACTIVE_STATUSES).count(),
        'review': customer_projects_qs.filter(status=Project.Status.READY_FOR_REVIEW).count(),
    }
    request_stats = {
        'total': all_requests.count(),
        'open': all_requests.filter(status=ServiceRequest.Status.OPEN).count(),
    }
    submitted_reviews = Review.objects.filter(customer=request.user).select_related(
        'project',
        'worker_profile',
        'worker_profile__user',
        'worker_profile__user__profile',
    )
    projects_to_review = (
        Project.objects.filter(
            customer=request.user,
            status=Project.Status.COMPLETED,
            review__isnull=True,
        )
        .select_related('worker_profile', 'worker_profile__user', 'worker_profile__user__profile')
    )
    context = {
        'profile': request.user.profile,
        'email': request.user.email,
        'service_categories': SERVICE_CATEGORIES,
        'recent_requests': all_requests[:3],
        'request_stats': request_stats,
        'received_quotations': received_quotations,
        'accepted_quotations': accepted_quotations,
        'pending_quotations_count': received_quotations.filter(
            status=Quotation.Status.PENDING
        ).count(),
        'project_stats': project_stats,
        'recent_projects': customer_projects_qs[:3],
        'submitted_reviews': submitted_reviews,
        'projects_to_review': projects_to_review,
        'recent_notifications': request.user.notifications.all()[:3],
    }
    return render(request, 'accounts/customer_dashboard.html', context)


@customer_required
def customer_profile(request):
    """Display the logged-in customer's own profile page."""
    profile = request.user.profile
    context = {
        'profile': profile,
        'email': request.user.email,
    }
    return render(request, 'accounts/customer_profile.html', context)


@customer_required
def customer_profile_edit(request):
    """Allow a logged-in customer to edit strictly their own profile."""
    profile = request.user.profile
    if request.method == 'POST':
        form = CustomerProfileForm(request.POST, user=request.user, profile=profile)
        if form.is_valid():
            _, email_changed = form.save()
            if email_changed and getattr(settings, 'REQUIRE_EMAIL_VERIFICATION', False):
                request.session['pending_verification_email'] = request.user.email
                sent, err = send_verification_email(request, request.user, enforce_limit=False)
                if sent:
                    messages.warning(
                        request,
                        'Profile saved. Because you changed your email address, please verify your new email to continue.',
                    )
                else:
                    messages.warning(
                        request,
                        f'Profile saved. Because you changed your email address, verification is required — {err}',
                    )
                return redirect('accounts:verification_pending')
            messages.success(request, 'Your profile has been updated successfully.')
            return redirect('accounts:customer_profile')
        messages.error(request, 'Please correct the errors below and try again.')
    else:
        form = CustomerProfileForm(user=request.user, profile=profile)

    context = {
        'form': form,
        'profile': profile,
    }
    return render(request, 'accounts/customer_profile_edit.html', context)


def verification_pending(request):
    """Inform newly registered or unverified users to verify their email address."""
    pending_email = ''
    if request.user.is_authenticated:
        profile = getattr(request.user, 'profile', None)
        if profile is not None and profile.email_verified:
            return redirect(get_dashboard_url_for_user(request.user))
        pending_email = request.user.email
    else:
        pending_email = request.session.get('pending_verification_email', '')

    return render(request, 'accounts/verification_pending.html', {
        'pending_email': pending_email,
    })


def verify_email(request, token):
    """Verify a user's email address from a signed, time-limited link."""
    parsed = verify_token(token)
    if parsed is None:
        messages.error(
            request,
            'This verification link is invalid or has expired. Please request a new one.',
        )
        return redirect('accounts:resend_verification')

    uid, token_email = parsed
    user = User.objects.select_related('profile').filter(pk=uid).first()
    if user is None or (user.email or '').strip().lower() != token_email:
        messages.error(
            request,
            'This verification link is no longer valid for this account. Please request a new one.',
        )
        return redirect('accounts:resend_verification')

    profile = getattr(user, 'profile', None)
    if profile is None:
        messages.error(request, 'No KARMIQ profile found for this account.')
        return redirect('accounts:login')

    if profile.email_verified:
        messages.info(request, 'Your email address is already verified. You can use KARMIQ normally.')
    else:
        profile.email_verified = True
        profile.email_verified_at = timezone.now()
        profile.save(update_fields=['email_verified', 'email_verified_at', 'updated_at'])
        request.session.pop('pending_verification_email', None)
        messages.success(request, 'Your email address has been verified! Welcome to KARMIQ.')

    if request.user.is_authenticated and request.user.pk == user.pk:
        return redirect(get_dashboard_url_for_user(request.user))
    return redirect('accounts:login')


def resend_verification(request):
    """Rate-limited resend endpoint for verification emails (no account enumeration)."""
    if request.method == 'POST':
        if request.user.is_authenticated:
            profile = getattr(request.user, 'profile', None)
            if profile is not None and profile.email_verified:
                messages.info(request, 'Your email address is already verified.')
                return redirect(get_dashboard_url_for_user(request.user))
            sent, err = send_verification_email(request, request.user, enforce_limit=True)
            if sent:
                messages.success(request, 'A new verification email has been sent. Please check your inbox.')
            else:
                messages.warning(request, err)
            return redirect('accounts:verification_pending')

        raw_email = (request.POST.get('email') or '').strip().lower()
        if not raw_email or '@' not in raw_email:
            messages.error(request, 'Please enter a valid email address.')
            return render(request, 'accounts/resend_verification.html', {'email_value': raw_email})

        candidate = User.objects.select_related('profile').filter(email__iexact=raw_email).first()
        if candidate is not None:
            profile = getattr(candidate, 'profile', None)
            if profile is not None and not profile.email_verified:
                allowed, limit_err = can_send_verification_email(candidate.email)
                if not allowed:
                    messages.warning(request, limit_err)
                    return render(
                        request,
                        'accounts/resend_verification.html',
                        {'email_value': raw_email},
                        status=429,
                    )
                sent, err = send_verification_email(request, candidate, enforce_limit=False)
                if not sent:
                    request.session['pending_verification_email'] = raw_email
                    messages.warning(request, err)
                    return redirect('accounts:verification_pending')

        request.session['pending_verification_email'] = raw_email
        messages.success(
            request,
            'If an unverified account exists for that email, a new verification link has been sent.',
        )
        return redirect('accounts:verification_pending')

    initial_email = (
        request.user.email
        if request.user.is_authenticated
        else request.session.get('pending_verification_email', '')
    )
    return render(request, 'accounts/resend_verification.html', {'email_value': initial_email})


def _is_safe_internal_url(url, request=None):
    if not url:
        return False
    allowed_hosts = {request.get_host()} if request is not None else set()
    return url_has_allowed_host_and_scheme(
        url=url,
        allowed_hosts=allowed_hosts,
        require_https=bool(request and request.is_secure()),
    ) and url.startswith('/') and not url.startswith('//')


@login_required
def notifications_list(request):
    """Show the logged-in user's in-app notifications with optional Unread filter."""
    all_notifications = request.user.notifications.all()
    unread_count = all_notifications.filter(is_read=False).count()
    filter_mode = request.GET.get('filter', '').strip().lower()
    if filter_mode == 'unread':
        shown_notifications = all_notifications.filter(is_read=False)
    else:
        filter_mode = 'all'
        shown_notifications = all_notifications

    context = {
        'notifications': shown_notifications,
        'unread_count': unread_count,
        'total_count': all_notifications.count(),
        'filter_mode': filter_mode,
    }
    return render(request, 'accounts/notifications.html', context)


@login_required
def notification_open(request, pk):
    """Mark the user's notification as read and safely redirect to its target page."""
    notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
    if not notification.is_read:
        notification.is_read = True
        notification.save(update_fields=['is_read'])
    if _is_safe_internal_url(notification.link, request):
        return redirect(notification.link)
    return redirect('accounts:notifications')


@login_required
@require_POST
def notification_mark_read(request, pk):
    """Mark a single notification belonging to the logged-in user as read."""
    notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
    if not notification.is_read:
        notification.is_read = True
        notification.save(update_fields=['is_read'])
    next_url = request.POST.get('next', '').strip()
    if _is_safe_internal_url(next_url, request):
        return redirect(next_url)
    return redirect('accounts:notifications')


@login_required
@require_POST
def notifications_mark_all_read(request):
    """Mark all unread notifications for the logged-in user as read."""
    request.user.notifications.filter(is_read=False).update(is_read=True)
    messages.success(request, 'All notifications marked as read.')
    next_url = request.POST.get('next', '').strip()
    if _is_safe_internal_url(next_url, request):
        return redirect(next_url)
    return redirect('accounts:notifications')


@login_required
@require_POST
def notification_delete(request, pk):
    """Allow a user to delete only their own notification."""
    notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
    notification.delete()
    messages.info(request, 'Notification deleted.')
    next_url = request.POST.get('next', '').strip()
    if _is_safe_internal_url(next_url, request):
        return redirect(next_url)
    return redirect('accounts:notifications')
