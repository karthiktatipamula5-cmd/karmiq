from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.decorators import customer_required, get_dashboard_url_for_user, worker_required
from accounts.models import UserProfile
from workers.models import WorkerProfile

from .forms import AvailableJobsFilterForm, ServiceRequestForm
from .models import ServiceRequest, ServiceRequestImage

JOBS_PER_PAGE = 9

# Starter category data for the MVP homepage.
# In a later phase, this can be moved into a database model.
SERVICE_CATEGORIES = [
    {
        'name': 'Electricians',
        'icon': 'bi-lightning-charge',
        'description': 'Wiring, lighting installations, switchboard repairs, and safety checks.',
        'accent': 'blue',
    },
    {
        'name': 'Plumbers',
        'icon': 'bi-droplet',
        'description': 'Pipe fitting, leak repairs, tap replacements, and bathroom fixtures.',
        'accent': 'teal',
    },
    {
        'name': 'Carpenters',
        'icon': 'bi-hammer',
        'description': 'Furniture making, repairs, doors, shelves, and custom woodwork.',
        'accent': 'amber',
    },
    {
        'name': 'Painters',
        'icon': 'bi-brush',
        'description': 'Interior and exterior painting, wall finishing, and clean repainting.',
        'accent': 'indigo',
    },
    {
        'name': 'AC Technicians',
        'icon': 'bi-snow',
        'description': 'AC installation, regular servicing, cooling issues, and gas refilling.',
        'accent': 'cyan',
    },
    {
        'name': 'Interior Designers',
        'icon': 'bi-palette',
        'description': 'Space planning, modern layouts, lighting concepts, and room styling.',
        'accent': 'slate',
    },
]

HOW_IT_WORKS_STEPS = [
    {
        'number': '01',
        'icon': 'bi-grid',
        'title': 'Choose a Service',
        'description': 'Select the trade you need—from quick electrical fixes to full interior design.',
    },
    {
        'number': '02',
        'icon': 'bi-person-check',
        'title': 'Find Skilled Workers',
        'description': 'Browse skilled professionals by trade and pick the right match for your job.',
    },
    {
        'number': '03',
        'icon': 'bi-check2-circle',
        'title': 'Get the Work Done',
        'description': 'Connect directly, agree on details, and complete your work smoothly.',
    },
]

VALID_PROFESSIONS = {choice for choice, _ in WorkerProfile.Profession.choices}
PROFESSION_LABELS = dict(WorkerProfile.Profession.choices)


def _normalize_text(value, max_length=None):
    cleaned = ' '.join((value or '').split())
    if max_length is not None:
        return cleaned[:max_length]
    return cleaned


def _unique_sorted_values(values):
    seen = {}
    for raw in values:
        cleaned = _normalize_text(raw)
        if cleaned:
            seen.setdefault(cleaned.lower(), cleaned)
    return [seen[key] for key in sorted(seen)]


def _forbidden_response(request, message, required_role_label='Customer'):
    profile = getattr(request.user, 'profile', None)
    context = {
        'required_role_label': required_role_label,
        'user_dashboard_url': get_dashboard_url_for_user(request.user),
        'has_profile': profile is not None,
        'user_role_label': profile.get_account_type_display() if profile else None,
        'custom_message': message,
    }
    return render(request, 'accounts/access_denied.html', context, status=403)


def _check_request_owner(request, service_request):
    """Ensure only the owning customer can edit/delete their service request."""
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), reverse('accounts:login'))

    account_profile = getattr(request.user, 'profile', None)
    if account_profile is None or account_profile.account_type != UserProfile.AccountType.CUSTOMER:
        return _forbidden_response(
            request,
            'Only the customer who posted this request can modify or delete it.',
            required_role_label='Customer (Request Owner)',
        )

    if service_request.customer_id != request.user.id:
        return _forbidden_response(
            request,
            'You can only manage your own service requests.',
            required_role_label='Customer (Request Owner)',
        )

    return None


def home(request):
    """Render the main KARMIQ homepage."""
    context = {
        'service_categories': SERVICE_CATEGORIES,
        'how_it_works_steps': HOW_IT_WORKS_STEPS,
    }
    return render(request, 'services/home.html', context)


@customer_required
def customer_requests(request):
    """Customer Request Dashboard displaying all own service requests and stats."""
    all_requests = ServiceRequest.objects.filter(customer=request.user).prefetch_related('images')
    status_filter = request.GET.get('status', '').strip()
    valid_statuses = {choice for choice, _ in ServiceRequest.Status.choices}

    filtered_requests = all_requests
    if status_filter in valid_statuses:
        filtered_requests = all_requests.filter(status=status_filter)
    else:
        status_filter = ''

    stats = {
        'total': all_requests.count(),
        'open': all_requests.filter(status=ServiceRequest.Status.OPEN).count(),
        'in_progress': all_requests.filter(
            status__in=[ServiceRequest.Status.WORKER_SELECTED, ServiceRequest.Status.IN_PROGRESS]
        ).count(),
        'completed': all_requests.filter(status=ServiceRequest.Status.COMPLETED).count(),
    }

    context = {
        'service_requests': filtered_requests,
        'stats': stats,
        'status_choices': ServiceRequest.Status.choices,
        'selected_status': status_filter,
    }
    return render(request, 'services/request_dashboard.html', context)


@customer_required
def request_create(request):
    """Post a Service Request (customers only)."""
    if request.method == 'POST':
        form = ServiceRequestForm(request.POST, request.FILES)
        if form.is_valid():
            service_request = form.save(customer=request.user)
            messages.success(
                request,
                f'Service request "{service_request.title}" has been posted.',
            )
            return redirect('services:request_detail', pk=service_request.pk)
    else:
        form = ServiceRequestForm()

    context = {
        'form': form,
        'is_edit': False,
    }
    return render(request, 'services/request_form.html', context)


def request_detail(request, pk):
    """Detailed view of a single service request with strict role-based privacy."""
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), reverse('accounts:login'))

    service_request = get_object_or_404(
        ServiceRequest.objects.select_related(
            'customer',
            'customer__profile',
            'selected_worker',
            'selected_worker__user',
            'selected_worker__user__profile',
        ).prefetch_related('images'),
        pk=pk,
    )

    account_profile = getattr(request.user, 'profile', None)
    is_owner = service_request.customer_id == request.user.id
    is_worker = account_profile is not None and account_profile.is_worker
    is_assigned_worker = (
        is_worker
        and service_request.selected_worker is not None
        and service_request.selected_worker.user_id == request.user.id
    )

    # Customers may only view their own requests.
    if not is_owner and not is_worker:
        return _forbidden_response(
            request,
            'You do not have permission to view another customer\'s service request.',
            required_role_label='Request Owner or Worker',
        )

    # Workers may only view requests open for quotation (or assigned to them).
    if is_worker and not is_assigned_worker and not service_request.is_available_for_quotation:
        return _forbidden_response(
            request,
            'This service request is no longer available for workers.',
            required_role_label='Request Owner',
        )

    # Only the owning customer or the assigned worker sees the exact street address.
    can_view_full_address = is_owner or is_assigned_worker

    context = {
        'service_request': service_request,
        'reference_images': service_request.images.all(),
        'is_owner': is_owner,
        'is_worker': is_worker,
        'can_view_full_address': can_view_full_address,
    }
    return render(request, 'services/request_detail.html', context)


def request_edit(request, pk):
    """Allow the owning customer to edit their request while its status is Open."""
    service_request = get_object_or_404(
        ServiceRequest.objects.prefetch_related('images'),
        pk=pk,
    )
    denied = _check_request_owner(request, service_request)
    if denied is not None:
        return denied

    if not service_request.can_edit:
        messages.warning(
            request,
            'Only open service requests can be edited.',
        )
        return redirect('services:request_detail', pk=service_request.pk)

    if request.method == 'POST':
        form = ServiceRequestForm(request.POST, request.FILES, instance=service_request)
        if form.is_valid():
            form.save()
            messages.success(request, f'Service request "{service_request.title}" has been updated.')
            return redirect('services:request_detail', pk=service_request.pk)
    else:
        form = ServiceRequestForm(instance=service_request)

    context = {
        'form': form,
        'service_request': service_request,
        'reference_images': service_request.images.all(),
        'is_edit': True,
    }
    return render(request, 'services/request_form.html', context)


def request_delete(request, pk):
    """Show delete confirmation (GET) and delete request (POST) for the owner only."""
    service_request = get_object_or_404(ServiceRequest, pk=pk)
    denied = _check_request_owner(request, service_request)
    if denied is not None:
        return denied

    if not service_request.can_delete:
        messages.warning(
            request,
            'Requests that are already selected, in progress, or completed cannot be deleted.',
        )
        return redirect('services:request_detail', pk=service_request.pk)

    if request.method == 'POST':
        title = service_request.title
        service_request.delete()
        messages.success(request, f'Service request "{title}" has been deleted.')
        return redirect('services:request_list')

    context = {
        'service_request': service_request,
    }
    return render(request, 'services/request_confirm_delete.html', context)


@require_POST
def request_image_delete(request, pk, image_pk):
    """Allow the owning customer to remove a single reference image while Open."""
    service_request = get_object_or_404(ServiceRequest, pk=pk)
    denied = _check_request_owner(request, service_request)
    if denied is not None:
        return denied

    if not service_request.can_edit:
        messages.warning(request, 'Only open service requests can be edited.')
        return redirect('services:request_detail', pk=service_request.pk)

    image = get_object_or_404(ServiceRequestImage, pk=image_pk, service_request=service_request)
    image.delete()
    messages.success(request, 'Reference photograph removed.')
    return redirect('services:request_edit', pk=service_request.pk)


@worker_required
def available_jobs(request):
    """Available Jobs page for workers to discover requests open for quotation."""
    selected_profession = _normalize_text(request.GET.get('profession', ''), max_length=50).lower()
    if selected_profession not in VALID_PROFESSIONS:
        selected_profession = ''
    selected_city = _normalize_text(request.GET.get('city', ''), max_length=100)
    selected_locality = _normalize_text(request.GET.get('locality', ''), max_length=150)

    base_jobs = ServiceRequest.objects.filter(
        status__in=ServiceRequest.DISCOVERABLE_STATUSES,
        customer__is_active=True,
        customer__profile__account_type=UserProfile.AccountType.CUSTOMER,
    ).select_related('customer', 'customer__profile').prefetch_related('images')

    available_cities = _unique_sorted_values(base_jobs.values_list('city', flat=True))
    locality_qs = base_jobs.filter(city__icontains=selected_city) if selected_city else base_jobs
    available_localities = _unique_sorted_values(locality_qs.values_list('locality', flat=True))

    jobs = base_jobs
    if selected_profession:
        jobs = jobs.filter(profession_required=selected_profession)
    if selected_city:
        jobs = jobs.filter(city__icontains=selected_city)
    if selected_locality:
        jobs = jobs.filter(locality__icontains=selected_locality)

    params = {}
    if selected_profession:
        params['profession'] = selected_profession
    if selected_city:
        params['city'] = selected_city
    if selected_locality:
        params['locality'] = selected_locality
    filter_query_string = urlencode(params)

    base_url = reverse('services:available_jobs')
    profession_pills = [
        {
            'label': 'All',
            'active': not selected_profession,
            'url': _jobs_filter_url(base_url, params, remove_keys=('profession',)),
        }
    ]
    for value, label in WorkerProfile.Profession.choices:
        profession_pills.append({
            'label': label,
            'active': selected_profession == value,
            'url': _jobs_filter_url(base_url, params, updates={'profession': value}),
        })

    filter_form = AvailableJobsFilterForm(initial={
        'profession': selected_profession,
        'city': selected_city,
        'locality': selected_locality,
    })

    paginator = Paginator(jobs, JOBS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get('page'))

    context = {
        'filter_form': filter_form,
        'jobs': page_obj,
        'page_obj': page_obj,
        'total_count': paginator.count,
        'filter_query_string': filter_query_string,
        'selected_profession': selected_profession,
        'selected_profession_label': PROFESSION_LABELS.get(selected_profession, ''),
        'selected_city': selected_city,
        'selected_locality': selected_locality,
        'available_cities': available_cities,
        'available_localities': available_localities,
        'profession_pills': profession_pills,
        'has_active_filters': bool(selected_profession or selected_city or selected_locality),
    }
    return render(request, 'services/available_jobs.html', context)


def _jobs_filter_url(base_url, params, remove_keys=(), updates=None):
    next_params = {k: v for k, v in params.items() if v}
    for key in remove_keys:
        next_params.pop(key, None)
    if updates:
        for key, value in updates.items():
            if value:
                next_params[key] = value
            else:
                next_params.pop(key, None)
    query = urlencode(next_params)
    return f'{base_url}?{query}' if query else base_url
