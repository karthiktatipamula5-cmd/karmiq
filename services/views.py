from datetime import timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts.decorators import customer_required, get_dashboard_url_for_user, worker_required
from accounts.models import Notification, UserProfile
from workers.models import WorkerProfile

import json
from decimal import Decimal, InvalidOperation

from django.http import JsonResponse

from .forms import (
    AvailableJobsFilterForm,
    ElectricalEstimatorForm,
    FlooringEstimatorForm,
    MessageForm,
    PaintingEstimatorForm,
    PlumbingEstimatorForm,
    ProjectUpdateForm,
    QuotationAssistantForm,
    QuotationForm,
    ReviewForm,
    ServiceRequestForm,
)
from .material_estimator import (
    SERVICE_ESTIMATOR_CHOICES,
    estimate_electrical_materials,
    estimate_flooring_materials,
    estimate_painting_materials,
    estimate_plumbing_materials,
)
from .quotation_assistant import (
    calculate_quotation_estimate,
    get_historical_price_range,
)
from .voice_assistant import (
    MAX_COMMAND_LENGTH,
    SUPPORTED_LANGUAGES,
    interpret_voice_command,
    normalize_language,
)
from .models import (
    Conversation,
    Message,
    Project,
    ProjectUpdate,
    Quotation,
    Review,
    ServiceRequest,
    ServiceRequestImage,
)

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


def _check_quotation_owner(request, quotation):
    """Ensure only the owning worker can edit/withdraw their quotation."""
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), reverse('accounts:login'))

    account_profile = getattr(request.user, 'profile', None)
    if account_profile is None or account_profile.account_type != UserProfile.AccountType.WORKER:
        return _forbidden_response(
            request,
            'Only workers can manage their own quotations.',
            required_role_label='Worker (Quotation Owner)',
        )

    if quotation.worker_id != request.user.id:
        return _forbidden_response(
            request,
            'You can only manage your own quotations.',
            required_role_label='Worker (Quotation Owner)',
        )

    return None


def _sync_request_status_after_quotation_change(service_request):
    """Keep ServiceRequest status in sync when quotations are submitted or withdrawn."""
    has_non_withdrawn = service_request.quotations.exclude(
        status=Quotation.Status.WITHDRAWN
    ).exists()
    if service_request.status == ServiceRequest.Status.OPEN and has_non_withdrawn:
        service_request.status = ServiceRequest.Status.QUOTATIONS_RECEIVED
        service_request.save(update_fields=['status', 'updated_at'])
    elif (
        service_request.status == ServiceRequest.Status.QUOTATIONS_RECEIVED
        and not has_non_withdrawn
    ):
        service_request.status = ServiceRequest.Status.OPEN
        service_request.save(update_fields=['status', 'updated_at'])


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
    all_requests = ServiceRequest.objects.filter(customer=request.user).prefetch_related(
        'images', 'quotations'
    )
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
            # Notify active workers whose profession matches the requested category.
            matching_workers = (
                WorkerProfile.objects.filter(
                    profession=service_request.profession_required,
                    user__is_active=True,
                    user__profile__account_type=UserProfile.AccountType.WORKER,
                )
                .exclude(user=request.user)
                .select_related('user')
            )
            request_link = reverse('services:request_detail', args=[service_request.pk])
            prof_label = service_request.get_profession_required_display()
            new_notifications = [
                Notification(
                    recipient=wp.user,
                    title='New Matching Service Request',
                    message=(
                        f'New {prof_label} request in {service_request.locality}, '
                        f'{service_request.city}: "{service_request.title}".'
                    ),
                    link=request_link,
                    notification_type=Notification.Type.INFO,
                    category=Notification.Category.REQUEST,
                )
                for wp in matching_workers
            ]
            if new_notifications:
                Notification.objects.bulk_create(new_notifications)
            messages.success(
                request,
                f'Service request "{service_request.title}" has been posted.',
            )
            return redirect('services:request_detail', pk=service_request.pk)
    else:
        initial = {}
        profession = request.GET.get('profession', '').strip()
        if profession in VALID_PROFESSIONS:
            initial['profession_required'] = profession
        description = request.GET.get('description', '').strip()
        if description:
            initial['description'] = description[:2000]
        city = request.GET.get('city', '').strip()
        if city:
            initial['city'] = city[:100]
        locality = request.GET.get('locality', '').strip()
        if locality:
            initial['locality'] = locality[:150]
        budget = request.GET.get('budget', '').strip()
        if budget:
            initial['estimated_budget'] = budget
        form = ServiceRequestForm(initial=initial)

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
    my_quotation = None
    if is_worker:
        my_quotation = (
            Quotation.objects.filter(service_request=service_request, worker=request.user)
            .exclude(status=Quotation.Status.WITHDRAWN)
            .first()
        )
        if my_quotation is None:
            my_quotation = Quotation.objects.filter(
                service_request=service_request,
                worker=request.user,
            ).first()

    # Customers may only view their own requests.
    if not is_owner and not is_worker:
        return _forbidden_response(
            request,
            'You do not have permission to view another customer\'s service request.',
            required_role_label='Request Owner or Worker',
        )

    # Workers may view requests open for quotation, assigned to them, or where they quoted.
    if (
        is_worker
        and not is_assigned_worker
        and not service_request.is_available_for_quotation
        and my_quotation is None
    ):
        return _forbidden_response(
            request,
            'This service request is no longer available for workers.',
            required_role_label='Request Owner',
        )

    # Only the owning customer or the assigned worker sees the exact street address.
    can_view_full_address = is_owner or is_assigned_worker

    # Owning customer sees all non-withdrawn quotations for this request.
    received_quotations = None
    if is_owner:
        received_quotations = (
            service_request.quotations.exclude(status=Quotation.Status.WITHDRAWN)
            .select_related('worker', 'worker_profile', 'worker_profile__user', 'worker_profile__user__profile')
            .order_by('-created_at')
        )

    has_active_quotation = (
        my_quotation is not None and my_quotation.status in Quotation.ACTIVE_STATUSES
    )
    can_submit_quotation = (
        is_worker
        and not is_owner
        and service_request.is_available_for_quotation
        and not has_active_quotation
    )

    context = {
        'service_request': service_request,
        'reference_images': service_request.images.all(),
        'is_owner': is_owner,
        'is_worker': is_worker,
        'can_view_full_address': can_view_full_address,
        'received_quotations': received_quotations,
        'my_quotation': my_quotation,
        'has_active_quotation': has_active_quotation,
        'can_submit_quotation': can_submit_quotation,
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

    # Map request_id -> active quotation for the logged-in worker
    active_quotes = Quotation.objects.filter(
        worker=request.user,
        service_request_id__in=[job.pk for job in page_obj],
        status__in=Quotation.ACTIVE_STATUSES,
    )
    active_quote_map = {q.service_request_id: q for q in active_quotes}
    for job in page_obj:
        job.my_active_quotation = active_quote_map.get(job.pk)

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


# ==========================================================================
# Worker Quotation Management Views
# ==========================================================================

@worker_required
def quotation_create(request, request_pk):
    """Allow an authenticated worker to submit a quotation for an available request."""
    service_request = get_object_or_404(
        ServiceRequest.objects.select_related('customer', 'customer__profile'),
        pk=request_pk,
    )

    # Workers cannot submit quotations on their own service requests.
    if service_request.customer_id == request.user.id:
        return _forbidden_response(
            request,
            'You cannot submit a quotation for your own service request.',
            required_role_label='Other Worker',
        )

    if not service_request.is_available_for_quotation:
        messages.warning(request, 'This service request is no longer accepting quotations.')
        return redirect('services:available_jobs')

    # Prevent duplicate active (Pending/Accepted) quotation from the same worker.
    existing_active = Quotation.objects.filter(
        service_request=service_request,
        worker=request.user,
        status__in=Quotation.ACTIVE_STATUSES,
    ).first()
    if existing_active is not None:
        messages.info(
            request,
            'You already have an active quotation for this service request.',
        )
        if existing_active.can_edit:
            return redirect('services:quotation_edit', pk=existing_active.pk)
        return redirect('services:my_quotations')

    worker_profile, _ = WorkerProfile.objects.get_or_create(user=request.user)
    assistant_draft = None

    if request.method == 'POST':
        form = QuotationForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    quotation = form.save(commit=False)
                    quotation.service_request = service_request
                    quotation.worker = request.user
                    quotation.worker_profile = worker_profile
                    quotation.status = Quotation.Status.PENDING
                    quotation.save()
                    _sync_request_status_after_quotation_change(service_request)
                    Notification.objects.create(
                        recipient=service_request.customer,
                        title='New Quotation Received',
                        message=(
                            f'{worker_profile.full_name} submitted a quotation of '
                            f'₹{quotation.estimated_total_price} for "{service_request.title}".'
                        ),
                        link=f"{reverse('services:request_detail', args=[service_request.pk])}#received-quotations",
                        notification_type=Notification.Type.INFO,
                        category=Notification.Category.QUOTATION,
                    )
            except IntegrityError:
                messages.error(
                    request,
                    'You already have an active quotation for this service request.',
                )
                return redirect('services:my_quotations')

            messages.success(
                request,
                f'Your quotation for "{service_request.title}" has been submitted.',
            )
            return redirect('services:my_quotations')
    else:
        session_key = f'quotation_assistant_draft_{service_request.pk}'
        assistant_draft = request.session.pop(session_key, None)
        if assistant_draft:
            form = QuotationForm(initial=assistant_draft)
            messages.info(
                request,
                'Estimate loaded from Smart Quotation Assistant. Review and approve every detail before submitting.',
            )
        else:
            form = QuotationForm()

    context = {
        'form': form,
        'service_request': service_request,
        'is_edit': False,
        'from_assistant': bool(request.method == 'GET' and assistant_draft),
    }
    return render(request, 'services/quotation_form.html', context)


@worker_required
def quotation_assistant(request, request_pk):
    """Smart Quotation Assistant: transparent cost calculator & draft helper."""
    service_request = get_object_or_404(
        ServiceRequest.objects.select_related('customer', 'customer__profile'),
        pk=request_pk,
    )

    if service_request.customer_id == request.user.id:
        return _forbidden_response(
            request,
            'You cannot prepare a quotation for your own service request.',
            required_role_label='Other Worker',
        )

    if not service_request.is_available_for_quotation:
        messages.warning(request, 'This service request is no longer accepting quotations.')
        return redirect('services:available_jobs')

    existing_active = Quotation.objects.filter(
        service_request=service_request,
        worker=request.user,
        status__in=Quotation.ACTIVE_STATUSES,
    ).first()
    if existing_active is not None:
        messages.info(
            request,
            'You already have an active quotation for this service request.',
        )
        if existing_active.can_edit:
            return redirect('services:quotation_edit', pk=existing_active.pk)
        return redirect('services:my_quotations')

    estimate = None
    historical_info = get_historical_price_range(service_request.profession_required)

    if request.method == 'POST':
        form = QuotationAssistantForm(request.POST)
        if form.is_valid():
            estimate = calculate_quotation_estimate(
                service_request=service_request,
                material_cost=form.cleaned_data['material_cost'],
                labour_cost=form.cleaned_data['labour_cost'],
                transportation_cost=form.cleaned_data['transportation_cost'],
                other_expenses=form.cleaned_data['other_expenses'],
                expected_completion_days=form.cleaned_data['expected_completion_days'],
                work_description=form.cleaned_data['work_description'],
            )
            action = request.POST.get('action', 'calculate').strip().lower()
            if action == 'apply':
                # Never auto-send: store draft for worker review in existing QuotationForm.
                session_key = f'quotation_assistant_draft_{service_request.pk}'
                request.session[session_key] = {
                    'estimated_total_price': str(estimate['estimated_total']),
                    'expected_completion_days': estimate['expected_completion_days'],
                    'material_cost': str(estimate['material_cost']),
                    'labour_cost': str(estimate['labour_cost']),
                    'proposal': estimate['draft_proposal'],
                    'additional_notes': estimate['draft_notes'],
                }
                return redirect('services:quotation_create', request_pk=service_request.pk)
    else:
        material_draft = request.session.pop(f'material_estimator_draft_{service_request.pk}', None)
        initial_material = '0.00'
        if material_draft:
            initial_material = material_draft.get('material_cost', '0.00')
            messages.info(
                request,
                f'Material cost (₹{initial_material}) transferred from Smart Material Estimator. Review and complete the remaining costs.',
            )
        form = QuotationAssistantForm(initial={
            'work_description': service_request.description,
            'material_cost': initial_material,
            'labour_cost': '0.00',
            'transportation_cost': '0.00',
            'other_expenses': '0.00',
            'expected_completion_days': 1,
        })

    context = {
        'form': form,
        'service_request': service_request,
        'estimate': estimate,
        'historical_info': historical_info,
    }
    return render(request, 'services/quotation_assistant.html', context)


@worker_required
def my_quotations(request):
    """Worker dashboard listing all quotations submitted by the logged-in worker."""
    all_quotations = Quotation.objects.filter(worker=request.user).select_related(
        'service_request',
        'service_request__customer',
        'service_request__customer__profile',
        'worker_profile',
    )
    status_filter = request.GET.get('status', '').strip()
    valid_statuses = {choice for choice, _ in Quotation.Status.choices}

    filtered_quotations = all_quotations
    if status_filter in valid_statuses:
        filtered_quotations = all_quotations.filter(status=status_filter)
    else:
        status_filter = ''

    stats = all_quotations.aggregate(
        total=Count('id'),
        pending=Count('id', filter=Q(status=Quotation.Status.PENDING)),
        accepted=Count('id', filter=Q(status=Quotation.Status.ACCEPTED)),
        closed=Count(
            'id',
            filter=Q(status__in=[Quotation.Status.REJECTED, Quotation.Status.WITHDRAWN]),
        ),
    )

    context = {
        'quotations': filtered_quotations,
        'stats': stats,
        'status_choices': Quotation.Status.choices,
        'selected_status': status_filter,
    }
    return render(request, 'services/my_quotations.html', context)


def quotation_edit(request, pk):
    """Allow the owning worker to edit their quotation while it is Pending."""
    quotation = get_object_or_404(
        Quotation.objects.select_related('service_request', 'worker_profile'),
        pk=pk,
    )
    denied = _check_quotation_owner(request, quotation)
    if denied is not None:
        return denied

    if not quotation.can_edit:
        messages.warning(request, 'Only pending quotations can be edited.')
        return redirect('services:my_quotations')

    if request.method == 'POST':
        form = QuotationForm(request.POST, instance=quotation)
        if form.is_valid():
            form.save()
            messages.success(
                request,
                f'Your quotation for "{quotation.service_request.title}" has been updated.',
            )
            return redirect('services:my_quotations')
    else:
        form = QuotationForm(instance=quotation)

    context = {
        'form': form,
        'quotation': quotation,
        'service_request': quotation.service_request,
        'is_edit': True,
    }
    return render(request, 'services/quotation_form.html', context)


@require_POST
def quotation_withdraw(request, pk):
    """Allow the owning worker to withdraw a Pending quotation."""
    quotation = get_object_or_404(
        Quotation.objects.select_related('service_request'),
        pk=pk,
    )
    denied = _check_quotation_owner(request, quotation)
    if denied is not None:
        return denied

    if not quotation.can_withdraw:
        messages.warning(request, 'Only pending quotations can be withdrawn.')
        return redirect('services:my_quotations')

    with transaction.atomic():
        quotation.status = Quotation.Status.WITHDRAWN
        quotation.save(update_fields=['status', 'updated_at'])
        _sync_request_status_after_quotation_change(quotation.service_request)

    messages.info(
        request,
        f'Your quotation for "{quotation.service_request.title}" has been withdrawn.',
    )
    return redirect('services:my_quotations')


@require_POST
def quotation_update_status(request, pk):
    """Allow the owning customer to Accept or Reject a Pending quotation."""
    quotation = get_object_or_404(
        Quotation.objects.select_related('service_request', 'worker_profile'),
        pk=pk,
    )
    service_request = quotation.service_request
    denied = _check_request_owner(request, service_request)
    if denied is not None:
        return denied

    action = request.POST.get('action', '').strip().lower()
    if action not in {'accept', 'reject'}:
        messages.error(request, 'Invalid quotation action.')
        return redirect('services:request_detail', pk=service_request.pk)

    if not quotation.is_pending:
        messages.warning(request, 'Only pending quotations can be updated.')
        return redirect('services:request_detail', pk=service_request.pk)

    if action == 'accept':
        with transaction.atomic():
            # Lock the service request and re-verify state to avoid double acceptance.
            locked_request = ServiceRequest.objects.select_for_update().get(pk=service_request.pk)
            locked_quote = Quotation.objects.select_for_update().get(pk=quotation.pk)

            already_accepted = locked_request.quotations.filter(
                status=Quotation.Status.ACCEPTED
            ).exists()
            if (
                locked_quote.status != Quotation.Status.PENDING
                or already_accepted
                or not locked_request.is_available_for_quotation
            ):
                messages.warning(
                    request,
                    'This quotation cannot be accepted because the request is no longer open for selection.',
                )
                return _quotation_status_redirect(request, service_request.pk)

            locked_quote.status = Quotation.Status.ACCEPTED
            locked_quote.save(update_fields=['status', 'updated_at'])

            # Collect competing pending quotations so we can notify those workers too.
            competing_quotes = list(
                locked_request.quotations.filter(status=Quotation.Status.PENDING)
                .exclude(pk=locked_quote.pk)
                .select_related('worker')
            )
            if competing_quotes:
                locked_request.quotations.filter(
                    pk__in=[q.pk for q in competing_quotes]
                ).update(status=Quotation.Status.REJECTED)

            locked_request.status = ServiceRequest.Status.WORKER_SELECTED
            locked_request.selected_worker = locked_quote.worker_profile
            locked_request.save(update_fields=['status', 'selected_worker', 'updated_at'])

            # Create (or retrieve) the tracked Project safely without duplicates.
            expected_end = timezone.localdate() + timedelta(days=locked_quote.expected_completion_days)
            project, _ = Project.objects.get_or_create(
                accepted_quotation=locked_quote,
                defaults={
                    'customer': locked_request.customer,
                    'worker': locked_quote.worker,
                    'worker_profile': locked_quote.worker_profile,
                    'service_request': locked_request,
                    'title': locked_request.title,
                    'status': Project.Status.NOT_STARTED,
                    'progress_percentage': 0,
                    'expected_completion_date': expected_end,
                },
            )

            # Create real in-app notifications inside the same transaction.
            Notification.objects.create(
                recipient=locked_quote.worker,
                title='Quotation Accepted — Project Assigned',
                message=(
                    f'Your quotation of ₹{locked_quote.estimated_total_price} for '
                    f'"{locked_request.title}" was accepted. A new project is ready in My Projects.'
                ),
                link=reverse('services:project_detail', args=[project.pk]),
                notification_type=Notification.Type.SUCCESS,
                category=Notification.Category.QUOTATION,
            )
            for other_quote in competing_quotes:
                Notification.objects.create(
                    recipient=other_quote.worker,
                    title='Quotation Not Selected',
                    message=(
                        f'Another worker was selected for "{locked_request.title}". '
                        f'Your quotation status is now Rejected.'
                    ),
                    link=reverse('services:my_quotations'),
                    notification_type=Notification.Type.WARNING,
                    category=Notification.Category.QUOTATION,
                )
            Notification.objects.create(
                recipient=locked_request.customer,
                title='Worker Selected — Project Created',
                message=(
                    f'You accepted {locked_quote.worker_profile.full_name}\'s quotation '
                    f'for "{locked_request.title}". Track progress from your project page.'
                ),
                link=reverse('services:project_detail', args=[project.pk]),
                notification_type=Notification.Type.SUCCESS,
                category=Notification.Category.PROJECT,
            )

        messages.success(
            request,
            f'Quotation from {quotation.worker_profile.full_name} has been accepted.',
        )
    else:
        with transaction.atomic():
            locked_quote = Quotation.objects.select_for_update().get(pk=quotation.pk)
            if locked_quote.status != Quotation.Status.PENDING:
                messages.warning(request, 'Only pending quotations can be rejected.')
                return _quotation_status_redirect(request, service_request.pk)

            locked_quote.status = Quotation.Status.REJECTED
            locked_quote.save(update_fields=['status', 'updated_at'])

            Notification.objects.create(
                recipient=locked_quote.worker,
                title='Quotation Rejected',
                message=(
                    f'Your quotation for "{service_request.title}" was rejected by the customer.'
                ),
                link=reverse('services:my_quotations'),
                notification_type=Notification.Type.WARNING,
                category=Notification.Category.QUOTATION,
            )
        messages.info(
            request,
            f'Quotation from {quotation.worker_profile.full_name} has been rejected.',
        )

    return _quotation_status_redirect(request, service_request.pk)


def _quotation_status_redirect(request, service_request_pk):
    next_target = request.POST.get('next', '').strip()
    if next_target == 'customer_dashboard':
        return redirect('accounts:customer_dashboard')
    if next_target == 'compare':
        return redirect('services:compare_quotations', pk=service_request_pk)
    return redirect('services:request_detail', pk=service_request_pk)


def compare_quotations(request, pk):
    """Side-by-side quotation comparison page for the owning customer."""
    service_request = get_object_or_404(
        ServiceRequest.objects.select_related(
            'customer',
            'selected_worker',
            'selected_worker__user',
            'selected_worker__user__profile',
        ),
        pk=pk,
    )
    denied = _check_request_owner(request, service_request)
    if denied is not None:
        return denied

    sort = request.GET.get('sort', 'price').strip().lower()
    sort_map = {
        'price': ('estimated_total_price', 'expected_completion_days', 'created_at'),
        'time': ('expected_completion_days', 'estimated_total_price', 'created_at'),
        'newest': ('-created_at',),
    }
    if sort not in sort_map:
        sort = 'price'

    quotations = (
        service_request.quotations.exclude(status=Quotation.Status.WITHDRAWN)
        .select_related('worker', 'worker_profile', 'worker_profile__user', 'worker_profile__user__profile')
        .order_by(*sort_map[sort])
    )
    accepted_quotation = quotations.filter(status=Quotation.Status.ACCEPTED).first()

    context = {
        'service_request': service_request,
        'quotations': quotations,
        'accepted_quotation': accepted_quotation,
        'current_sort': sort,
        'can_select': service_request.is_available_for_quotation and accepted_quotation is None,
    }
    return render(request, 'services/compare_quotations.html', context)


# ==========================================================================
# Project Tracking Views
# ==========================================================================

def _check_project_participant(request, project):
    """Allow access only to the project's customer or assigned worker."""
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), reverse('accounts:login'))
    if request.user.id not in (project.customer_id, project.worker_id):
        return _forbidden_response(
            request,
            'You do not have permission to view this project.',
            required_role_label='Project Customer or Assigned Worker',
        )
    return None


def _check_project_worker(request, project):
    """Allow updates only from the assigned worker."""
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), reverse('accounts:login'))
    profile = getattr(request.user, 'profile', None)
    if profile is None or not profile.is_worker or project.worker_id != request.user.id:
        return _forbidden_response(
            request,
            'Only the assigned worker can update this project.',
            required_role_label='Assigned Worker',
        )
    return None


def _check_project_customer(request, project):
    """Allow completion confirmation only from the owning customer."""
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), reverse('accounts:login'))
    profile = getattr(request.user, 'profile', None)
    if profile is None or not profile.is_customer or project.customer_id != request.user.id:
        return _forbidden_response(
            request,
            'Only the customer who owns this project can confirm completion.',
            required_role_label='Project Customer',
        )
    return None


@login_required
def project_list(request):
    """Role-aware My Projects page for workers (assigned) and customers (owned)."""
    profile = getattr(request.user, 'profile', None)
    if profile is None:
        return _forbidden_response(
            request,
            'A Worker or Customer profile is required to view projects.',
            required_role_label='Worker or Customer',
        )

    is_worker = profile.is_worker
    if is_worker:
        all_projects = Project.objects.filter(worker=request.user)
    else:
        all_projects = Project.objects.filter(customer=request.user)

    all_projects = all_projects.select_related(
        'customer',
        'customer__profile',
        'worker',
        'worker_profile',
        'worker_profile__user',
        'worker_profile__user__profile',
        'service_request',
        'accepted_quotation',
        'review',
    )

    status_filter = request.GET.get('status', '').strip()
    valid_statuses = {choice for choice, _ in Project.Status.choices}
    filtered_projects = all_projects
    if status_filter in valid_statuses:
        filtered_projects = all_projects.filter(status=status_filter)
    else:
        status_filter = ''

    stats = all_projects.aggregate(
        total=Count('id'),
        active=Count('id', filter=Q(status__in=Project.ACTIVE_STATUSES)),
        review=Count('id', filter=Q(status=Project.Status.READY_FOR_REVIEW)),
        completed=Count('id', filter=Q(status=Project.Status.COMPLETED)),
    )

    context = {
        'projects': filtered_projects,
        'stats': stats,
        'is_worker': is_worker,
        'status_choices': Project.Status.choices,
        'selected_status': status_filter,
    }
    return render(request, 'services/project_list.html', context)


def project_detail(request, pk):
    """Detailed project tracking view with timeline, progress history, and role actions."""
    project = get_object_or_404(
        Project.objects.select_related(
            'customer',
            'customer__profile',
            'worker',
            'worker_profile',
            'worker_profile__user',
            'worker_profile__user__profile',
            'service_request',
            'accepted_quotation',
        ),
        pk=pk,
    )
    denied = _check_project_participant(request, project)
    if denied is not None:
        return denied

    updates = project.updates.select_related('author', 'author__profile').prefetch_related('images')
    is_worker_owner = request.user.id == project.worker_id
    is_customer_owner = request.user.id == project.customer_id

    # Build chronological timeline from real database events only.
    timeline = [
        {
            'title': 'Service Request Posted',
            'detail': project.service_request.title,
            'timestamp': project.service_request.created_at,
            'icon': 'bi-clipboard-plus',
            'tone': 'primary',
            'done': True,
        },
        {
            'title': 'Worker Selected & Project Created',
            'detail': f'{project.worker_profile.full_name} accepted at ₹{project.accepted_quotation.estimated_total_price}',
            'timestamp': project.created_at,
            'icon': 'bi-person-check',
            'tone': 'primary',
            'done': True,
        },
    ]
    if project.started_at:
        timeline.append({
            'title': 'Project Started',
            'detail': f'Started on {project.start_date.strftime("%b %d, %Y") if project.start_date else project.started_at.strftime("%b %d, %Y")}',
            'timestamp': project.started_at,
            'icon': 'bi-play-circle',
            'tone': 'info',
            'done': True,
        })
    for upd in reversed(list(updates)):
        timeline.append({
            'title': f'Progress Update ({upd.progress_percentage}%) — {upd.get_status_at_update_display()}',
            'detail': upd.work_completed,
            'timestamp': upd.created_at,
            'icon': 'bi-graph-up-arrow',
            'tone': 'primary',
            'done': True,
        })
    if project.ready_for_review_at:
        timeline.append({
            'title': 'Marked Ready for Review',
            'detail': 'Waiting for customer confirmation.' if not project.customer_confirmed else 'Reviewed by customer.',
            'timestamp': project.ready_for_review_at,
            'icon': 'bi-eye',
            'tone': 'warning',
            'done': True,
        })
    if project.completed_at:
        timeline.append({
            'title': 'Project Completed',
            'detail': 'Confirmed by customer.',
            'timestamp': project.completed_at,
            'icon': 'bi-check-circle-fill',
            'tone': 'success',
            'done': True,
        })

    existing_review = Review.objects.filter(project=project).first()
    context = {
        'project': project,
        'updates': updates,
        'timeline': timeline,
        'is_worker_owner': is_worker_owner,
        'is_customer_owner': is_customer_owner,
        'existing_review': existing_review,
        'can_review': is_customer_owner and project.is_completed and existing_review is None,
    }
    return render(request, 'services/project_detail.html', context)


@require_POST
def project_start(request, pk):
    """Allow the assigned worker to start a Not Started project."""
    project = get_object_or_404(Project.objects.select_related('service_request'), pk=pk)
    denied = _check_project_worker(request, project)
    if denied is not None:
        return denied

    if not project.can_worker_transition_to(Project.Status.STARTED):
        messages.warning(request, 'This project cannot be started from its current status.')
        return redirect('services:project_detail', pk=project.pk)

    with transaction.atomic():
        now = timezone.now()
        today = timezone.localdate()
        project.status = Project.Status.STARTED
        if project.start_date is None:
            project.start_date = today
        if project.started_at is None:
            project.started_at = now
        project.save(update_fields=['status', 'start_date', 'started_at', 'updated_at'])

        if project.service_request.status == ServiceRequest.Status.WORKER_SELECTED:
            project.service_request.status = ServiceRequest.Status.IN_PROGRESS
            project.service_request.save(update_fields=['status', 'updated_at'])

        Notification.objects.create(
            recipient=project.customer,
            title='Project Started',
            message=f'{project.worker_profile.full_name} has started work on "{project.title}".',
            link=reverse('services:project_detail', args=[project.pk]),
            notification_type=Notification.Type.INFO,
            category=Notification.Category.PROJECT,
        )

    messages.success(request, 'Project started successfully.')
    return redirect('services:project_detail', pk=project.pk)


def project_add_update(request, pk):
    """Allow the assigned worker to post a progress update with optional photos."""
    project = get_object_or_404(Project.objects.select_related('service_request'), pk=pk)
    denied = _check_project_worker(request, project)
    if denied is not None:
        return denied

    if not project.can_worker_update:
        messages.warning(request, 'Completed or cancelled projects cannot be updated.')
        return redirect('services:project_detail', pk=project.pk)

    if request.method == 'POST':
        form = ProjectUpdateForm(request.POST, request.FILES, project=project)
        if form.is_valid():
            update_obj = form.save(author=request.user)
            photo_count = update_obj.images.count()
            if photo_count:
                photo_label = 'photo' if photo_count == 1 else 'photos'
                notif_title = 'Progress Update & New Photos'
                notif_message = (
                    f'"{project.title}" is now {update_obj.progress_percentage}% complete '
                    f'({project.get_status_display()}) with {photo_count} new progress {photo_label}.'
                )
                notif_category = Notification.Category.PHOTO
            else:
                notif_title = 'Project Progress Updated'
                notif_message = (
                    f'"{project.title}" is now {update_obj.progress_percentage}% complete '
                    f'({project.get_status_display()}).'
                )
                notif_category = Notification.Category.PROJECT

            Notification.objects.create(
                recipient=project.customer,
                title=notif_title,
                message=notif_message,
                link=reverse('services:project_detail', args=[project.pk]),
                notification_type=Notification.Type.INFO,
                category=notif_category,
            )
            messages.success(request, 'Progress update saved.')
            return redirect('services:project_detail', pk=project.pk)
    else:
        form = ProjectUpdateForm(project=project)

    context = {
        'form': form,
        'project': project,
    }
    return render(request, 'services/project_update_form.html', context)


@require_POST
def project_mark_ready_for_review(request, pk):
    """Allow the assigned worker to mark a project as Ready for Review."""
    project = get_object_or_404(Project.objects.select_related('service_request'), pk=pk)
    denied = _check_project_worker(request, project)
    if denied is not None:
        return denied

    if not project.can_worker_transition_to(Project.Status.READY_FOR_REVIEW):
        messages.warning(
            request,
            'This project cannot be marked Ready for Review from its current status.',
        )
        return redirect('services:project_detail', pk=project.pk)

    with transaction.atomic():
        now = timezone.now()
        project.status = Project.Status.READY_FOR_REVIEW
        project.progress_percentage = 100
        if project.start_date is None:
            project.start_date = timezone.localdate()
        if project.started_at is None:
            project.started_at = now
        project.ready_for_review_at = now
        project.save(update_fields=[
            'status',
            'progress_percentage',
            'start_date',
            'started_at',
            'ready_for_review_at',
            'updated_at',
        ])

        Notification.objects.create(
            recipient=project.customer,
            title='Project Ready for Review',
            message=(
                f'{project.worker_profile.full_name} marked "{project.title}" as Ready for Review. '
                f'Please review the work and confirm completion.'
            ),
            link=reverse('services:project_detail', args=[project.pk]),
            notification_type=Notification.Type.WARNING,
            category=Notification.Category.PROJECT,
        )

    messages.success(request, 'Project marked as Ready for Review. Customer has been notified.')
    return redirect('services:project_detail', pk=project.pk)


@require_POST
def project_confirm_completion(request, pk):
    """Allow ONLY the owning customer to confirm completion after review."""
    project = get_object_or_404(Project.objects.select_related('service_request'), pk=pk)
    denied = _check_project_customer(request, project)
    if denied is not None:
        return denied

    if not project.can_customer_confirm:
        messages.warning(
            request,
            'Only projects marked Ready for Review can be confirmed as completed.',
        )
        return redirect('services:project_detail', pk=project.pk)

    with transaction.atomic():
        now = timezone.now()
        project.status = Project.Status.COMPLETED
        project.progress_percentage = 100
        project.customer_confirmed = True
        project.completed_at = now
        project.save(update_fields=[
            'status',
            'progress_percentage',
            'customer_confirmed',
            'completed_at',
            'updated_at',
        ])

        project.service_request.status = ServiceRequest.Status.COMPLETED
        project.service_request.save(update_fields=['status', 'updated_at'])

        Notification.objects.create(
            recipient=project.worker,
            title='Project Completed & Confirmed',
            message=(
                f'The customer confirmed completion of "{project.title}". Great work!'
            ),
            link=reverse('services:project_detail', args=[project.pk]),
            notification_type=Notification.Type.SUCCESS,
            category=Notification.Category.PROJECT,
        )

    messages.success(request, f'Project "{project.title}" has been marked Completed.')
    return redirect('services:project_detail', pk=project.pk)


# ==========================================================================
# Reviews & Ratings Views
# ==========================================================================

def review_create(request, project_pk):
    """Allow ONLY the owning customer to review their Completed project (once)."""
    project = get_object_or_404(
        Project.objects.select_related(
            'worker_profile',
            'worker_profile__user',
            'worker_profile__user__profile',
            'customer',
        ),
        pk=project_pk,
    )
    denied = _check_project_customer(request, project)
    if denied is not None:
        return denied

    if not project.is_completed:
        messages.warning(request, 'You can only review a project after it is marked Completed.')
        return redirect('services:project_detail', pk=project.pk)

    existing_review = Review.objects.filter(project=project).first()
    if existing_review is not None:
        messages.info(request, 'You have already reviewed this project. You can edit your review below.')
        return redirect('services:review_edit', pk=existing_review.pk)

    if request.method == 'POST':
        form = ReviewForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    review = form.save(commit=False)
                    review.project = project
                    review.customer = request.user
                    review.worker = project.worker
                    review.worker_profile = project.worker_profile
                    review.save()

                    Notification.objects.create(
                        recipient=project.worker,
                        title='New Review Received',
                        message=(
                            f'You received a {review.rating}-star review for "{project.title}".'
                        ),
                        link=f"{reverse('accounts:worker_dashboard')}#my-reviews",
                        notification_type=Notification.Type.SUCCESS,
                        category=Notification.Category.REVIEW,
                    )
            except IntegrityError:
                messages.info(request, 'A review has already been submitted for this project.')
                return redirect('services:project_detail', pk=project.pk)

            messages.success(request, 'Thank you! Your review has been submitted.')
            return redirect('services:project_detail', pk=project.pk)
    else:
        form = ReviewForm()

    context = {
        'form': form,
        'project': project,
        'is_edit': False,
    }
    return render(request, 'services/review_form.html', context)


def review_edit(request, pk):
    """Allow ONLY the owning customer to edit their submitted review."""
    review = get_object_or_404(
        Review.objects.select_related(
            'project',
            'worker_profile',
            'worker_profile__user',
            'worker_profile__user__profile',
        ),
        pk=pk,
    )
    denied = _check_project_customer(request, review.project)
    if denied is not None:
        return denied

    if review.customer_id != request.user.id:
        return _forbidden_response(
            request,
            'You can only edit your own reviews.',
            required_role_label='Review Author',
        )

    if request.method == 'POST':
        form = ReviewForm(request.POST, instance=review)
        if form.is_valid():
            form.save()
            messages.success(request, 'Your review has been updated.')
            return redirect('services:project_detail', pk=review.project.pk)
    else:
        form = ReviewForm(instance=review)

    context = {
        'form': form,
        'review': review,
        'project': review.project,
        'is_edit': True,
    }
    return render(request, 'services/review_form.html', context)


# ==========================================================================
# Smart Material Estimator Views
# ==========================================================================

ESTIMATOR_FORM_MAP = {
    'painting': (PaintingEstimatorForm, estimate_painting_materials),
    'flooring': (FlooringEstimatorForm, estimate_flooring_materials),
    'electrical': (ElectricalEstimatorForm, estimate_electrical_materials),
    'plumbing': (PlumbingEstimatorForm, estimate_plumbing_materials),
}

PROFESSION_TO_ESTIMATOR = {
    WorkerProfile.Profession.PAINTER: 'painting',
    WorkerProfile.Profession.ELECTRICIAN: 'electrical',
    WorkerProfile.Profession.PLUMBER: 'plumbing',
    WorkerProfile.Profession.INTERIOR_DESIGNER: 'flooring',
}


@worker_required
def material_estimator(request):
    """Worker-only Smart Material Estimator with optional transfer to Quotation Assistant."""
    service_request = None
    request_id = request.POST.get('request_id') or request.GET.get('request_id') or ''
    request_id = str(request_id).strip()
    if request_id.isdigit():
        candidate = ServiceRequest.objects.filter(pk=int(request_id)).first()
        if (
            candidate is not None
            and candidate.customer_id != request.user.id
            and candidate.is_available_for_quotation
        ):
            service_request = candidate

    # Handle transfer of reviewed/edited material total straight to Quotation Assistant.
    if request.method == 'POST' and request.POST.get('action') == 'transfer':
        if service_request is None:
            messages.error(request, 'Please select a valid open service request to transfer costs.')
            return redirect('services:material_estimator')

        raw_total = request.POST.get('transfer_material_cost', '').strip()
        try:
            material_total = Decimal(raw_total).quantize(Decimal('0.01'))
            if material_total < 0 or material_total > Decimal('10000000.00'):
                raise InvalidOperation()
        except (InvalidOperation, ValueError):
            messages.error(request, 'Invalid material total amount. Please enter a non-negative number.')
            return redirect(f"{reverse('services:material_estimator')}?request_id={service_request.pk}")

        request.session[f'material_estimator_draft_{service_request.pk}'] = {
            'material_cost': str(material_total),
        }
        return redirect('services:quotation_assistant', request_pk=service_request.pk)

    # Pick active estimator category (default from linked request or worker profession).
    raw_category = (request.POST.get('category') or request.GET.get('category') or '').strip().lower()
    if raw_category not in ESTIMATOR_FORM_MAP:
        if service_request and service_request.profession_required in PROFESSION_TO_ESTIMATOR:
            raw_category = PROFESSION_TO_ESTIMATOR[service_request.profession_required]
        else:
            raw_category = 'painting'

    form_class, calc_func = ESTIMATOR_FORM_MAP[raw_category]
    estimate = None

    if request.method == 'POST':
        form = form_class(request.POST)
        if form.is_valid():
            cd = form.cleaned_data
            if raw_category == 'painting':
                estimate = calc_func(
                    room_length=cd['room_length'],
                    room_width=cd['room_width'],
                    wall_height=cd['wall_height'],
                    num_doors=cd['num_doors'],
                    num_windows=cd['num_windows'],
                    num_coats=cd['num_coats'],
                    coverage_rate=cd['coverage_rate'],
                    wastage_pct=cd['wastage_pct'],
                )
            elif raw_category == 'flooring':
                estimate = calc_func(
                    floor_length=cd['floor_length'],
                    floor_width=cd['floor_width'],
                    tile_size_key=cd['tile_size'],
                    wastage_pct=cd['wastage_pct'],
                )
            elif raw_category == 'electrical':
                estimate = calc_func(
                    num_lights=cd['num_lights'],
                    num_fans=cd['num_fans'],
                    num_switches=cd['num_switches'],
                    wiring_distance_m=cd['wiring_distance_m'],
                )
            elif raw_category == 'plumbing':
                estimate = calc_func(
                    num_taps=cd['num_taps'],
                    num_bathrooms=cd['num_bathrooms'],
                    pipe_length_m=cd['pipe_length_m'],
                    other_fittings=cd['other_fittings'],
                )
    else:
        form = form_class()

    context = {
        'category': raw_category,
        'categories': SERVICE_ESTIMATOR_CHOICES,
        'form': form,
        'estimate': estimate,
        'service_request': service_request,
    }
    return render(request, 'services/material_estimator.html', context)


# ==========================================================================
# Telugu & English Voice Assistant Endpoint
# ==========================================================================

@require_POST
def voice_interpret(request):
    """CSRF-protected JSON endpoint interpreting Telugu/English text commands.

    No audio is received or stored. All commands are validated on the server
    and strictly respect existing user roles and data ownership.
    """
    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except (ValueError, UnicodeDecodeError):
        return JsonResponse(
            {'ok': False, 'reply_text': 'Invalid request payload.'},
            status=400,
        )

    if not isinstance(payload, dict):
        return JsonResponse(
            {'ok': False, 'reply_text': 'Invalid request payload.'},
            status=400,
        )

    raw_text = payload.get('text', '')
    raw_language = payload.get('language', 'en-IN')
    if not isinstance(raw_text, str) or not isinstance(raw_language, str):
        return JsonResponse(
            {'ok': False, 'reply_text': 'Command text and language must be valid strings.'},
            status=400,
        )

    if len(raw_text.strip()) > MAX_COMMAND_LENGTH:
        return JsonResponse(
            {
                'ok': False,
                'reply_text': f'Command is too long (maximum {MAX_COMMAND_LENGTH} characters).',
            },
            status=400,
        )

    language = normalize_language(raw_language)
    if raw_language not in SUPPORTED_LANGUAGES and not raw_language.lower().startswith('te'):
        language = 'en-IN'

    result = interpret_voice_command(raw_text, language=language, user=request.user)
    status_code = 200 if result['ok'] else 400
    return JsonResponse(result, status=status_code)


# ==========================================================================
# Customer–Worker Messaging System
# ==========================================================================

def _display_name_for(user):
    profile = getattr(user, 'profile', None)
    if profile and profile.full_name:
        return profile.full_name
    return user.get_full_name() or user.email or user.username


def _avatar_info_for(user):
    """Return profile picture URL (for workers) and initials for display."""
    name = _display_name_for(user)
    parts = name.split()
    if len(parts) >= 2:
        initials = (parts[0][0] + parts[-1][0]).upper()
    elif parts:
        initials = parts[0][:2].upper()
    else:
        initials = 'U'

    photo_url = ''
    wp = getattr(user, 'worker_profile', None)
    if wp and wp.profile_picture:
        try:
            photo_url = wp.profile_picture.url
        except ValueError:
            photo_url = ''
    return name, initials, photo_url


def _serialize_message(msg, viewer_id):
    return {
        'id': msg.pk,
        'body': msg.body,
        'sender_id': msg.sender_id,
        'sender_name': _display_name_for(msg.sender),
        'is_mine': msg.sender_id == viewer_id,
        'is_read': msg.is_read,
        'timestamp': timezone.localtime(msg.created_at).strftime('%b %d, %I:%M %p'),
    }


def _check_conversation_participant(request, conversation):
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), reverse('accounts:login'))
    if request.user.id not in (conversation.customer_id, conversation.worker_id):
        return _forbidden_response(
            request,
            'You do not have permission to view this conversation.',
            required_role_label='Conversation Participant',
        )
    return None


@login_required
def messages_inbox(request):
    """Display all conversations belonging to the logged-in customer or worker."""
    profile = getattr(request.user, 'profile', None)
    if profile is None:
        return _forbidden_response(
            request,
            'A Customer or Worker profile is required to use messaging.',
            required_role_label='Customer or Worker',
        )

    conversations = (
        Conversation.objects.filter(Q(customer=request.user) | Q(worker=request.user))
        .select_related(
            'customer',
            'customer__profile',
            'worker',
            'worker__profile',
            'worker__worker_profile',
            'service_request',
            'project',
        )
        .prefetch_related('messages')
        .annotate(
            unread_count=Count(
                'messages',
                filter=Q(messages__is_read=False) & ~Q(messages__sender=request.user),
            )
        )
        .order_by('-updated_at', '-id')
    )

    items = []
    total_unread = 0
    for conv in conversations:
        other = conv.other_participant(request.user)
        other_name, other_initials, other_photo = _avatar_info_for(other)
        other_role = 'Worker' if other.id == conv.worker_id else 'Customer'
        prefetched_msgs = list(conv.messages.all())
        last_msg = prefetched_msgs[-1] if prefetched_msgs else None
        total_unread += conv.unread_count
        items.append({
            'conversation': conv,
            'other_name': other_name,
            'other_initials': other_initials,
            'other_photo': other_photo,
            'other_role': other_role,
            'last_message': last_msg,
            'unread_count': conv.unread_count,
        })

    context = {
        'conversation_items': items,
        'total_unread': total_unread,
    }
    return render(request, 'services/messages_inbox.html', context)


@login_required
@require_POST
def conversation_start(request):
    """Safely get-or-create a conversation tied to a project, request, or worker."""
    profile = getattr(request.user, 'profile', None)
    if profile is None:
        return _forbidden_response(
            request,
            'A Customer or Worker profile is required to start conversations.',
            required_role_label='Customer or Worker',
        )

    project_id = (request.POST.get('project_id') or '').strip()
    request_id = (request.POST.get('request_id') or '').strip()
    worker_id = (request.POST.get('worker_id') or '').strip()
    worker_profile_id = (request.POST.get('worker_profile_id') or '').strip()

    customer = None
    worker = None
    service_request = None
    project = None

    if project_id.isdigit():
        project = get_object_or_404(
            Project.objects.select_related('customer', 'worker', 'service_request'),
            pk=int(project_id),
        )
        if request.user.id not in (project.customer_id, project.worker_id):
            return _forbidden_response(
                request,
                'Only participants of this project can start a conversation.',
                required_role_label='Project Participant',
            )
        customer = project.customer
        worker = project.worker
        service_request = project.service_request

    elif request_id.isdigit():
        service_request = get_object_or_404(
            ServiceRequest.objects.select_related('customer', 'selected_worker', 'selected_worker__user'),
            pk=int(request_id),
        )
        if profile.is_customer:
            if service_request.customer_id != request.user.id:
                return _forbidden_response(
                    request,
                    'You can only message workers about your own service requests.',
                    required_role_label='Request Owner',
                )
            customer = request.user
            if worker_id.isdigit():
                wp = get_object_or_404(
                    WorkerProfile.objects.select_related('user', 'user__profile'),
                    user_id=int(worker_id),
                    user__is_active=True,
                    user__profile__account_type=UserProfile.AccountType.WORKER,
                )
                worker = wp.user
            elif service_request.selected_worker:
                worker = service_request.selected_worker.user
            else:
                messages.warning(request, 'Please select a worker to message.')
                return redirect('services:request_detail', pk=service_request.pk)
        elif profile.is_worker:
            if service_request.customer_id == request.user.id:
                return _forbidden_response(
                    request,
                    'You cannot message yourself.',
                    required_role_label='Customer or Other Worker',
                )
            # Workers may message only on open/discoverable requests or where they quoted / were selected.
            is_involved = (
                service_request.is_available_for_quotation
                or (service_request.selected_worker and service_request.selected_worker.user_id == request.user.id)
                or service_request.quotations.filter(worker=request.user).exists()
            )
            if not is_involved:
                return _forbidden_response(
                    request,
                    'You do not have permission to message this customer about this request.',
                    required_role_label='Assigned or Quoting Worker',
                )
            customer = service_request.customer
            worker = request.user

    elif worker_profile_id.isdigit():
        if not profile.is_customer:
            return _forbidden_response(
                request,
                'Only customer accounts can start a direct message from a worker profile.',
                required_role_label='Customer',
            )
        wp = get_object_or_404(
            WorkerProfile.objects.select_related('user', 'user__profile'),
            pk=int(worker_profile_id),
            user__is_active=True,
            user__profile__account_type=UserProfile.AccountType.WORKER,
        )
        if wp.user_id == request.user.id:
            return _forbidden_response(
                request,
                'You cannot message yourself.',
                required_role_label='Customer',
            )
        customer = request.user
        worker = wp.user

    else:
        messages.error(request, 'Could not determine who to message.')
        return redirect('services:inbox')

    # Prevent duplicate conversations using atomic lookup + UniqueConstraint guard.
    with transaction.atomic():
        if service_request is not None:
            conversation = Conversation.objects.filter(
                customer=customer,
                worker=worker,
                service_request=service_request,
            ).first()
            if conversation is None:
                conversation, _ = Conversation.objects.get_or_create(
                    customer=customer,
                    worker=worker,
                    service_request=service_request,
                    defaults={'project': project},
                )
            elif project is not None and conversation.project_id is None:
                conversation.project = project
                conversation.save(update_fields=['project', 'updated_at'])
        else:
            conversation, _ = Conversation.objects.get_or_create(
                customer=customer,
                worker=worker,
                service_request=None,
                defaults={'project': project},
            )

    return redirect('services:conversation_detail', pk=conversation.pk)


def conversation_detail(request, pk):
    """View a private conversation and send new messages (no edit/delete allowed)."""
    conversation = get_object_or_404(
        Conversation.objects.select_related(
            'customer',
            'customer__profile',
            'worker',
            'worker__profile',
            'worker__worker_profile',
            'service_request',
            'project',
        ),
        pk=pk,
    )
    denied = _check_conversation_participant(request, conversation)
    if denied is not None:
        return denied

    wants_json = 'application/json' in request.headers.get('Accept', '')

    if request.method == 'POST':
        form = MessageForm(request.POST)
        if form.is_valid():
            recipient = conversation.other_participant(request.user)
            sender_name = _display_name_for(request.user)
            conv_url = reverse('services:conversation_detail', args=[conversation.pk])
            with transaction.atomic():
                msg = form.save(commit=False)
                msg.conversation = conversation
                msg.sender = request.user
                msg.is_read = False
                msg.save()

                conversation.updated_at = timezone.now()
                conversation.save(update_fields=['updated_at'])

                preview = msg.body[:140] + ('...' if len(msg.body) > 140 else '')
                Notification.objects.create(
                    recipient=recipient,
                    title=f'New Message from {sender_name}',
                    message=preview,
                    link=conv_url,
                    notification_type=Notification.Type.INFO,
                    category=Notification.Category.MESSAGE,
                )

            if wants_json:
                return JsonResponse({
                    'ok': True,
                    'message': _serialize_message(msg, request.user.id),
                }, status=201)
            return redirect('services:conversation_detail', pk=conversation.pk)

        if wants_json:
            first_error = next(iter(form.errors.get('body', ['Invalid message.'])))
            return JsonResponse({'ok': False, 'error': first_error}, status=400)
    else:
        form = MessageForm()

    # Mark incoming unread messages & linked message notifications as read on open.
    conv_url = reverse('services:conversation_detail', args=[conversation.pk])
    conversation.messages.filter(is_read=False).exclude(sender=request.user).update(is_read=True)
    Notification.objects.filter(
        recipient=request.user,
        category=Notification.Category.MESSAGE,
        link=conv_url,
        is_read=False,
    ).update(is_read=True)

    messages_qs = list(
        conversation.messages.select_related('sender', 'sender__profile')
    )
    other = conversation.other_participant(request.user)
    other_name, other_initials, other_photo = _avatar_info_for(other)
    other_worker_profile = getattr(other, 'worker_profile', None) if other.id == conversation.worker_id else None

    context = {
        'conversation': conversation,
        'chat_messages': messages_qs,
        'last_message_id': messages_qs[-1].pk if messages_qs else 0,
        'form': form,
        'other_name': other_name,
        'other_initials': other_initials,
        'other_photo': other_photo,
        'other_role': 'Worker' if other.id == conversation.worker_id else 'Customer',
        'other_worker_profile': other_worker_profile,
        'max_message_length': Message.MAX_LENGTH,
    }
    return render(request, 'services/conversation_detail.html', context)


def conversation_poll(request, pk):
    """Lightweight JSON polling endpoint returning messages after `?after=<id>`."""
    conversation = get_object_or_404(Conversation, pk=pk)
    denied = _check_conversation_participant(request, conversation)
    if denied is not None:
        if not request.user.is_authenticated:
            return JsonResponse({'ok': False, 'error': 'Authentication required.'}, status=401)
        return JsonResponse({'ok': False, 'error': 'Forbidden.'}, status=403)

    raw_after = request.GET.get('after', '0').strip()
    after_id = int(raw_after) if raw_after.isdigit() else 0

    new_msgs = list(
        conversation.messages.filter(pk__gt=after_id)
        .select_related('sender', 'sender__profile')
        .order_by('created_at', 'id')
    )
    incoming_ids = [m.pk for m in new_msgs if m.sender_id != request.user.id and not m.is_read]
    if incoming_ids:
        Message.objects.filter(pk__in=incoming_ids).update(is_read=True)
        conv_url = reverse('services:conversation_detail', args=[conversation.pk])
        Notification.objects.filter(
            recipient=request.user,
            category=Notification.Category.MESSAGE,
            link=conv_url,
            is_read=False,
        ).update(is_read=True)

    return JsonResponse({
        'ok': True,
        'messages': [_serialize_message(m, request.user.id) for m in new_msgs],
    })
