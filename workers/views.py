from django.contrib import messages
from django.contrib.auth.views import redirect_to_login
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.decorators import get_dashboard_url_for_user, worker_required
from accounts.models import UserProfile

from .forms import AvailabilityUpdateForm, PortfolioProjectForm, WorkerProfileForm
from .models import PortfolioImage, PortfolioProject, WorkerProfile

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
}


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


def worker_list(request):
    """Display registered worker profiles with optional profession filtering."""
    selected_service = request.GET.get('service', '').strip()
    mapped_profession = SERVICE_LABEL_TO_PROFESSION.get(selected_service.lower())

    # 'available' sorts before 'unavailable' alphabetically, keeping available workers first.
    workers = WorkerProfile.objects.select_related('user', 'user__profile').order_by(
        'availability_status', '-updated_at'
    )
    if mapped_profession:
        workers = workers.filter(profession=mapped_profession)

    context = {
        'workers': workers,
        'selected_service': selected_service,
        'selected_profession': mapped_profession,
        'profession_choices': WorkerProfile.Profession.choices,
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
        WorkerProfile.objects.select_related('user', 'user__profile'),
        pk=pk,
    )
    is_owner = request.user.is_authenticated and request.user.id == worker_profile.user_id
    portfolio_projects = worker_profile.portfolio_projects.prefetch_related('images')
    context = {
        'worker_profile': worker_profile,
        'is_owner': is_owner,
        'completion': worker_profile.completion_details,
        'portfolio_projects': portfolio_projects,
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
