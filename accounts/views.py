from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from services.models import ServiceRequest
from services.views import SERVICE_CATEGORIES
from workers.models import WorkerProfile

from .decorators import (
    customer_required,
    get_dashboard_url_for_user,
    worker_required,
)
from .forms import LoginForm, RegistrationForm
from .models import UserProfile


def register_page(request):
    """Handle registration for both Worker and Customer accounts."""
    if request.user.is_authenticated:
        return redirect(get_dashboard_url_for_user(request.user))

    if request.method == 'POST':
        form = RegistrationForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                'Your KARMIQ account has been created. Please log in with your email and password.',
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


def login_page(request):
    """Authenticate users by email and password and redirect by account type."""
    if request.user.is_authenticated:
        return redirect(get_dashboard_url_for_user(request.user))

    if request.method == 'POST':
        form = LoginForm(request=request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            profile = getattr(user, 'profile', None)
            if profile is not None:
                messages.success(request, f'Welcome back, {profile.full_name}!')
                return redirect(get_dashboard_url_for_user(user))
            messages.info(
                request,
                'You are logged in, but this account does not have a Worker or Customer profile.',
            )
            return redirect('services:home')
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
    context = {
        'profile': request.user.profile,
        'email': request.user.email,
        'worker_profile': worker_profile,
        'completion': worker_profile.completion_details,
        'portfolio_projects': portfolio_projects,
        'open_jobs_count': open_jobs_count,
    }
    return render(request, 'accounts/worker_dashboard.html', context)


@customer_required
def customer_dashboard(request):
    """Customer-only dashboard."""
    all_requests = ServiceRequest.objects.filter(customer=request.user)
    request_stats = {
        'total': all_requests.count(),
        'open': all_requests.filter(status=ServiceRequest.Status.OPEN).count(),
    }
    context = {
        'profile': request.user.profile,
        'email': request.user.email,
        'service_categories': SERVICE_CATEGORIES,
        'recent_requests': all_requests[:3],
        'request_stats': request_stats,
    }
    return render(request, 'accounts/customer_dashboard.html', context)
