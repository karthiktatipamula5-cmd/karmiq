from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.decorators import customer_required, get_dashboard_url_for_user, worker_required
from accounts.models import UserProfile

from .forms import (
    AvailabilityUpdateForm,
    PortfolioProjectForm,
    WorkerProfileForm,
    WorkerRecommendationForm,
    WorkerSearchForm,
)
from .models import PortfolioImage, PortfolioProject, WorkerProfile
from .recommendations import WEIGHTS, recommend_workers

WORKERS_PER_PAGE = 9

# Maps homepage plural service labels (e.g. "Electricians") to profession keys.
SERVICE_LABEL_TO_PROFESSION = {
    'electrician': WorkerProfile.Profession.ELECTRICIAN,
    'electricians': WorkerProfile.Profession.ELECTRICIAN,
    'plumber': WorkerProfile.Profession.PLUMBER,
    'plumbers': WorkerProfile.Profession.PLUMBER,
    'carpenter': WorkerProfile.Profession.CARPENTER,
    'carpenters': WorkerProfile.Profession.CARPENTER,
    'painter': WorkerProfile.Profession.PAINTER,
    'painters': WorkerProfile.Profession.PAINTER,
    'ac technician': WorkerProfile.Profession.AC_TECHNICIAN,
    'ac technicians': WorkerProfile.Profession.AC_TECHNICIAN,
    'ac_technician': WorkerProfile.Profession.AC_TECHNICIAN,
    'interior designer': WorkerProfile.Profession.INTERIOR_DESIGNER,
    'interior designers': WorkerProfile.Profession.INTERIOR_DESIGNER,
    'interior_designer': WorkerProfile.Profession.INTERIOR_DESIGNER,
    'other': WorkerProfile.Profession.OTHER,
    'others': WorkerProfile.Profession.OTHER,
}

PROFESSION_LABELS = dict(WorkerProfile.Profession.choices)


def _normalize_text(value, max_length=None):
    cleaned = ' '.join((value or '').split())
    if max_length is not None:
        return cleaned[:max_length]
    return cleaned


def _unique_sorted_values(values):
    """Deduplicate non-empty strings case-insensitively and sort alphabetically."""
    seen = {}
    for raw in values:
        cleaned = _normalize_text(raw)
        if cleaned:
            seen.setdefault(cleaned.lower(), cleaned)
    return [seen[key] for key in sorted(seen)]


def _build_query_url(base_url, params, remove_keys=(), updates=None):
    """Build a directory URL preserving active filter parameters (without page)."""
    next_params = {k: v for k, v in params.items() if v != '' and v is not None}
    for key in remove_keys:
        next_params.pop(key, None)
    next_params.pop('page', None)
    if updates:
        for key, value in updates.items():
            if value == '' or value is None:
                next_params.pop(key, None)
            else:
                next_params[key] = value
    query_string = urlencode(next_params)
    return f'{base_url}?{query_string}' if query_string else base_url


def _forbidden_response(request, message):
    """Render the consistent KARMIQ 403 Access Denied page."""
    profile = getattr(request.user, 'profile', None)
    context = {
        'required_role_label': 'Worker (Profile Owner)',
        'user_dashboard_url': get_dashboard_url_for_user(request.user),
        'has_profile': profile is not None,
        'user_role_label': profile.get_account_type_display() if profile else None,
        'custom_message': message,
    }
    return render(request, 'accounts/access_denied.html', context, status=403)


def _check_worker_owner(request, worker_profile):
    """Return a redirect/403 response if the user cannot edit this profile."""
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), reverse('accounts:login'))

    account_profile = getattr(request.user, 'profile', None)
    if account_profile is None or account_profile.account_type != UserProfile.AccountType.WORKER:
        return _forbidden_response(
            request,
            'Only worker accounts can edit worker profiles.',
        )

    if worker_profile.user_id != request.user.id:
        return _forbidden_response(
            request,
            'You can only edit your own worker profile.',
        )

    return None


def _valid_worker_profiles():
    """Return queryset strictly limited to active accounts with a Worker role."""
    return WorkerProfile.objects.filter(
        user__is_active=True,
        user__profile__account_type=UserProfile.AccountType.WORKER,
    ).select_related('user', 'user__profile')


def worker_list(request):
    """Display registered worker profiles with backend search, filtering, and pagination."""
    base_url = reverse('workers:list')
    query = _normalize_text(request.GET.get('q', ''), max_length=150)
    selected_service = _normalize_text(request.GET.get('service', ''), max_length=100)
    raw_profession = _normalize_text(request.GET.get('profession', ''), max_length=50)
    selected_city = _normalize_text(request.GET.get('city', ''), max_length=100)
    selected_locality = _normalize_text(request.GET.get('locality', ''), max_length=150)
    raw_experience = request.GET.get('experience', '').strip()

    profession_input = raw_profession or selected_service
    selected_profession = SERVICE_LABEL_TO_PROFESSION.get(profession_input.lower(), '')
    selected_profession_label = PROFESSION_LABELS.get(selected_profession, '')

    min_experience = None
    selected_experience = ''
    if raw_experience:
        try:
            parsed_experience = int(raw_experience)
            if parsed_experience >= 0:
                min_experience = parsed_experience
                selected_experience = str(parsed_experience)
        except ValueError:
            min_experience = None
            selected_experience = ''

    # Strictly include only active registered worker accounts with valid WorkerProfile rows.
    base_workers = _valid_worker_profiles()

    # Autocomplete options built from real valid worker profiles (no customer data).
    available_cities = _unique_sorted_values(base_workers.values_list('city', flat=True))
    locality_qs = (
        base_workers.filter(city__icontains=selected_city) if selected_city else base_workers
    )
    available_localities = _unique_sorted_values(
        locality_qs.values_list('area_locality', flat=True)
    )

    # 'available' sorts before 'unavailable' alphabetically, keeping available workers first.
    workers = base_workers.annotate(
        portfolio_count=Count('portfolio_projects', distinct=True)
    ).order_by('availability_status', '-updated_at', 'id')

    if query:
        query_lower = query.lower()
        matching_professions = {
            value
            for value, label in WorkerProfile.Profession.choices
            if query_lower in label.lower() or query_lower in value.lower()
        }
        alias_match = SERVICE_LABEL_TO_PROFESSION.get(query_lower)
        if alias_match:
            matching_professions.add(alias_match)

        search_filter = (
            Q(user__profile__full_name__icontains=query)
            | Q(user__first_name__icontains=query)
            | Q(user__last_name__icontains=query)
            | Q(skills__icontains=query)
            | Q(city__icontains=query)
            | Q(area_locality__icontains=query)
        )
        if matching_professions:
            search_filter |= Q(profession__in=matching_professions)
        workers = workers.filter(search_filter)

    if selected_profession:
        workers = workers.filter(profession=selected_profession)

    if selected_city:
        workers = workers.filter(city__icontains=selected_city)

    if selected_locality:
        workers = workers.filter(area_locality__icontains=selected_locality)

    if min_experience is not None:
        workers = workers.filter(years_of_experience__gte=min_experience)

    # Build canonical params for filter preservation across pills, chips, and pagination.
    canonical_params = {}
    if query:
        canonical_params['q'] = query
    if selected_profession:
        canonical_params['profession'] = selected_profession
    elif selected_service:
        canonical_params['service'] = selected_service
    if selected_city:
        canonical_params['city'] = selected_city
    if selected_locality:
        canonical_params['locality'] = selected_locality
    if selected_experience:
        canonical_params['experience'] = selected_experience

    filter_query_string = urlencode(canonical_params)

    # Ensure search form reflects normalized active values (including legacy ?service=...).
    form_initial = {
        'q': query,
        'profession': selected_profession,
        'city': selected_city,
        'locality': selected_locality,
        'experience': selected_experience,
    }
    search_form = WorkerSearchForm(initial=form_initial)
    if selected_experience:
        existing_exp_values = {val for val, _ in search_form.fields['experience'].choices}
        if selected_experience not in existing_exp_values:
            search_form.fields['experience'].choices = list(
                search_form.fields['experience'].choices
            ) + [(selected_experience, f'{selected_experience}+ years')]

    # Quick profession filter pills preserve all other active filters.
    profession_pills = [
        {
            'value': '',
            'label': 'All',
            'url': _build_query_url(base_url, canonical_params, remove_keys=('profession', 'service')),
            'active': not selected_profession,
        }
    ]
    for value, label in WorkerProfile.Profession.choices:
        profession_pills.append({
            'value': value,
            'label': label,
            'url': _build_query_url(
                base_url,
                canonical_params,
                remove_keys=('service',),
                updates={'profession': value},
            ),
            'active': selected_profession == value,
        })

    # Active filter chips with single-filter removal links.
    active_filters = []
    if query:
        active_filters.append({
            'label': 'Search',
            'value': query,
            'remove_url': _build_query_url(base_url, canonical_params, remove_keys=('q',)),
        })
    if selected_profession:
        active_filters.append({
            'label': 'Profession',
            'value': selected_profession_label,
            'remove_url': _build_query_url(
                base_url, canonical_params, remove_keys=('profession', 'service')
            ),
        })
    if selected_city:
        active_filters.append({
            'label': 'City',
            'value': selected_city,
            'remove_url': _build_query_url(base_url, canonical_params, remove_keys=('city',)),
        })
    if selected_locality:
        active_filters.append({
            'label': 'Locality',
            'value': selected_locality,
            'remove_url': _build_query_url(base_url, canonical_params, remove_keys=('locality',)),
        })
    if min_experience is not None:
        active_filters.append({
            'label': 'Experience',
            'value': f'{min_experience}+ yrs',
            'remove_url': _build_query_url(base_url, canonical_params, remove_keys=('experience',)),
        })

    paginator = Paginator(workers, WORKERS_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get('page'))
    page_numbers = list(
        paginator.get_elided_page_range(
            number=page_obj.number,
            on_each_side=2,
            on_ends=1,
        )
    ) if paginator.num_pages > 1 else []

    context = {
        'search_form': search_form,
        'workers': page_obj,
        'page_obj': page_obj,
        'page_numbers': page_numbers,
        'total_count': paginator.count,
        'filter_query_string': filter_query_string,
        'query': query,
        'selected_service': selected_service,
        'selected_profession': selected_profession,
        'selected_profession_label': selected_profession_label,
        'selected_city': selected_city,
        'selected_locality': selected_locality,
        'selected_experience': selected_experience,
        'min_experience': min_experience,
        'available_cities': available_cities,
        'available_localities': available_localities,
        'profession_choices': WorkerProfile.Profession.choices,
        'profession_pills': profession_pills,
        'active_filters': active_filters,
        'has_active_filters': bool(active_filters),
        'has_non_search_filters': bool(
            selected_profession or selected_city or selected_locality or min_experience is not None
        ),
    }
    return render(request, 'workers/worker_list.html', context)


@worker_required
def my_profile(request):
    """Redirect the logged-in worker straight to their own profile page."""
    worker_profile, _ = WorkerProfile.objects.get_or_create(user=request.user)
    return redirect('workers:profile_detail', pk=worker_profile.pk)


def profile_detail(request, pk):
    """Public/customer-viewable worker profile page (edit controls shown to owner only)."""
    worker_profile = get_object_or_404(
        _valid_worker_profiles(),
        pk=pk,
    )
    is_owner = request.user.is_authenticated and request.user.id == worker_profile.user_id
    portfolio_projects = worker_profile.portfolio_projects.prefetch_related('images')
    reviews = worker_profile.reviews.filter(is_hidden=False).select_related(
        'customer', 'customer__profile', 'project'
    )
    rating_summary = worker_profile.rating_summary
    context = {
        'worker_profile': worker_profile,
        'is_owner': is_owner,
        'completion': worker_profile.completion_details,
        'portfolio_projects': portfolio_projects,
        'reviews': reviews,
        'rating_summary': rating_summary,
    }
    return render(request, 'workers/profile_detail.html', context)


def profile_edit(request, pk):
    """Allow only the logged-in owning worker to edit their profile."""
    worker_profile = get_object_or_404(
        WorkerProfile.objects.select_related('user', 'user__profile'),
        pk=pk,
    )
    denied = _check_worker_owner(request, worker_profile)
    if denied is not None:
        return denied

    if request.method == 'POST':
        form = WorkerProfileForm(request.POST, request.FILES, instance=worker_profile)
        if form.is_valid():
            form.save()
            messages.success(request, 'Your worker profile has been updated.')
            return redirect('workers:profile_detail', pk=worker_profile.pk)
    else:
        form = WorkerProfileForm(instance=worker_profile)

    context = {
        'form': form,
        'worker_profile': worker_profile,
        'completion': worker_profile.completion_details,
    }
    return render(request, 'workers/profile_edit.html', context)


@require_POST
def toggle_availability(request, pk):
    """Allow only the owning worker to update Available/Unavailable status."""
    worker_profile = get_object_or_404(WorkerProfile, pk=pk)
    denied = _check_worker_owner(request, worker_profile)
    if denied is not None:
        return denied

    form = AvailabilityUpdateForm(request.POST)
    if form.is_valid():
        worker_profile.availability_status = form.cleaned_data['availability_status']
        worker_profile.save(update_fields=['availability_status', 'updated_at'])
        status_label = worker_profile.get_availability_status_display()
        messages.success(request, f'Availability updated to {status_label}.')
    else:
        messages.error(request, 'Invalid availability status.')

    next_target = request.POST.get('next', '').strip()
    if next_target == 'dashboard':
        return redirect('accounts:worker_dashboard')
    return redirect('workers:profile_detail', pk=worker_profile.pk)


@worker_required
def portfolio_create(request):
    """Allow a logged-in worker to add a new portfolio project."""
    worker_profile, _ = WorkerProfile.objects.get_or_create(user=request.user)

    if request.method == 'POST':
        form = PortfolioProjectForm(request.POST, request.FILES)
        if form.is_valid():
            project = form.save(worker_profile=worker_profile)
            messages.success(request, f'Project "{project.title}" has been added to your portfolio.')
            return redirect('workers:portfolio_detail', project_pk=project.pk)
    else:
        initial = {}
        if worker_profile.profession:
            initial['category'] = worker_profile.profession
        form = PortfolioProjectForm(initial=initial)

    context = {
        'form': form,
        'worker_profile': worker_profile,
        'is_edit': False,
    }
    return render(request, 'workers/portfolio_form.html', context)


def portfolio_detail(request, project_pk):
    """Public/customer-viewable project page showing description and image gallery."""
    project = get_object_or_404(
        PortfolioProject.objects.select_related(
            'worker_profile',
            'worker_profile__user',
            'worker_profile__user__profile',
        ).prefetch_related('images'),
        pk=project_pk,
    )
    worker_profile = project.worker_profile
    is_owner = request.user.is_authenticated and request.user.id == worker_profile.user_id
    context = {
        'project': project,
        'worker_profile': worker_profile,
        'gallery_images': project.images.all(),
        'is_owner': is_owner,
    }
    return render(request, 'workers/portfolio_detail.html', context)


def portfolio_edit(request, project_pk):
    """Allow only the owning worker to edit a portfolio project and add images."""
    project = get_object_or_404(
        PortfolioProject.objects.select_related(
            'worker_profile',
            'worker_profile__user',
            'worker_profile__user__profile',
        ).prefetch_related('images'),
        pk=project_pk,
    )
    denied = _check_worker_owner(request, project.worker_profile)
    if denied is not None:
        return denied

    if request.method == 'POST':
        form = PortfolioProjectForm(request.POST, request.FILES, instance=project)
        if form.is_valid():
            form.save()
            messages.success(request, f'Project "{project.title}" has been updated.')
            return redirect('workers:portfolio_detail', project_pk=project.pk)
    else:
        form = PortfolioProjectForm(instance=project)

    context = {
        'form': form,
        'project': project,
        'worker_profile': project.worker_profile,
        'gallery_images': project.images.all(),
        'is_edit': True,
    }
    return render(request, 'workers/portfolio_form.html', context)


def portfolio_delete(request, project_pk):
    """Show delete confirmation (GET) and delete the project (POST) for the owner only."""
    project = get_object_or_404(
        PortfolioProject.objects.select_related('worker_profile', 'worker_profile__user'),
        pk=project_pk,
    )
    denied = _check_worker_owner(request, project.worker_profile)
    if denied is not None:
        return denied

    if request.method == 'POST':
        title = project.title
        project.delete()
        messages.success(request, f'Project "{title}" has been deleted from your portfolio.')
        return redirect('accounts:worker_dashboard')

    context = {
        'project': project,
        'worker_profile': project.worker_profile,
    }
    return render(request, 'workers/portfolio_confirm_delete.html', context)


@require_POST
def portfolio_image_delete(request, project_pk, image_pk):
    """Allow only the owning worker to remove an individual gallery image."""
    project = get_object_or_404(
        PortfolioProject.objects.select_related('worker_profile'),
        pk=project_pk,
    )
    denied = _check_worker_owner(request, project.worker_profile)
    if denied is not None:
        return denied

    image = get_object_or_404(PortfolioImage, pk=image_pk, project=project)
    image.delete()
    messages.success(request, 'Gallery image removed.')
    return redirect('workers:portfolio_edit', project_pk=project.pk)


@customer_required
def worker_recommendations(request):
    """Recommend ranked workers using the transparent weighted scoring module."""
    from services.models import ServiceRequest

    results = None
    submitted = False
    source_request = None

    if request.method == 'GET' and any(
        key in request.GET for key in ('service_category', 'work_description', 'preferred_location', 'budget')
    ):
        form = WorkerRecommendationForm(request.GET)
        submitted = True
        if form.is_valid():
            results = recommend_workers(
                service_category=form.cleaned_data['service_category'],
                work_description=form.cleaned_data['work_description'],
                preferred_location=form.cleaned_data['preferred_location'],
                budget=form.cleaned_data['budget'],
            )
    else:
        initial = {}
        request_id = request.GET.get('request_id', '').strip()
        if request_id.isdigit():
            # Strict privacy: customers can only prefill from their own ServiceRequest.
            source_request = ServiceRequest.objects.filter(
                pk=int(request_id), customer=request.user
            ).first()
            if source_request is not None:
                initial = {
                    'service_category': source_request.profession_required,
                    'work_description': source_request.description,
                    'preferred_location': f'{source_request.locality}, {source_request.city}',
                    'budget': source_request.estimated_budget,
                }
                form = WorkerRecommendationForm(data=initial)
                submitted = True
                if form.is_valid():
                    results = recommend_workers(
                        service_category=form.cleaned_data['service_category'],
                        work_description=form.cleaned_data['work_description'],
                        preferred_location=form.cleaned_data['preferred_location'],
                        budget=form.cleaned_data['budget'],
                    )
            else:
                form = WorkerRecommendationForm()
        else:
            form = WorkerRecommendationForm()

    context = {
        'form': form,
        'results': results,
        'submitted': submitted,
        'weights': WEIGHTS,
        'source_request': source_request,
    }
    return render(request, 'workers/recommendations.html', context)
