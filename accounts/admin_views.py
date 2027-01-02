"""KARMIQ Admin Dashboard and Management views.

Every view is strictly protected server-side by @admin_required
(Django staff or superuser only). Passwords and password hashes are never
displayed or passed to templates. All administrative mutations record an
AdminActivityLog entry with administrator, action, target, reason, and time.
"""

from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from services.models import Project, Quotation, Review, ServiceRequest
from workers.models import WorkerProfile

from .decorators import admin_required
from .models import AdminActivityLog, UserProfile

User = get_user_model()
ADMIN_PAGE_SIZE = 10


def _paginate_admin_items(request, items, per_page=ADMIN_PAGE_SIZE):
    """Paginate a queryset/list with Django Paginator and preserve active filters."""
    paginator = Paginator(items, per_page)
    page_obj = paginator.get_page(request.GET.get('page'))
    params = request.GET.copy()
    params.pop('page', None)
    page_numbers = (
        list(paginator.get_elided_page_range(number=page_obj.number, on_each_side=1, on_ends=1))
        if paginator.num_pages > 1
        else []
    )
    return page_obj, page_numbers, urlencode(params)

UNRESOLVED_REQUEST_STATUSES = (
    ServiceRequest.Status.OPEN,
    ServiceRequest.Status.QUOTATIONS_RECEIVED,
    ServiceRequest.Status.WORKER_SELECTED,
    ServiceRequest.Status.IN_PROGRESS,
)

# Permitted administrative status overrides on service requests.
PERMITTED_ADMIN_REQUEST_STATUSES = (
    ServiceRequest.Status.OPEN,
    ServiceRequest.Status.QUOTATIONS_RECEIVED,
    ServiceRequest.Status.CANCELLED,
)


def _clean_reason(raw_reason, max_length=500):
    return ' '.join((raw_reason or '').split())[:max_length]


def _log_admin_action(admin_user, action, target_type, target_id, target_label, reason=''):
    AdminActivityLog.objects.create(
        admin_user=admin_user,
        action=action,
        target_type=target_type,
        target_id=target_id,
        target_label=str(target_label)[:200],
        reason=_clean_reason(reason),
    )


def _user_display_label(user):
    profile = getattr(user, 'profile', None)
    name = profile.full_name if (profile and profile.full_name) else user.get_full_name()
    return f'{name} ({user.email})' if name else (user.email or user.username)


@admin_required
def admin_dashboard(request):
    """Overview dashboard displaying live database statistics and recent activity."""
    total_users = User.objects.count()
    total_customers = UserProfile.objects.filter(
        account_type=UserProfile.AccountType.CUSTOMER
    ).count()
    total_workers = UserProfile.objects.filter(
        account_type=UserProfile.AccountType.WORKER
    ).count()
    total_requests = ServiceRequest.objects.count()
    pending_requests = ServiceRequest.objects.filter(
        status__in=ServiceRequest.DISCOVERABLE_STATUSES
    ).count()
    total_quotations = Quotation.objects.count()
    active_projects = Project.objects.filter(status__in=Project.ACTIVE_STATUSES).count()
    completed_projects = Project.objects.filter(status=Project.Status.COMPLETED).count()
    total_reviews = Review.objects.count()

    reported_reviews_count = Review.objects.filter(is_reported=True).count()
    hidden_reviews_count = Review.objects.filter(is_hidden=True).count()
    reported_workers_count = WorkerProfile.objects.filter(is_reported=True).count()

    worker_profiles = WorkerProfile.objects.select_related('user', 'user__profile')
    incomplete_workers_count = sum(
        1 for wp in worker_profiles if wp.completion_percentage < 100
    )

    recent_logs = AdminActivityLog.objects.select_related('admin_user')[:10]
    recent_requests = ServiceRequest.objects.select_related(
        'customer', 'customer__profile'
    ).order_by('-created_at')[:5]

    context = {
        'active_nav': 'dashboard',
        'stats': {
            'total_users': total_users,
            'total_customers': total_customers,
            'total_workers': total_workers,
            'total_requests': total_requests,
            'pending_requests': pending_requests,
            'total_quotations': total_quotations,
            'active_projects': active_projects,
            'completed_projects': completed_projects,
            'total_reviews': total_reviews,
            'reported_reviews': reported_reviews_count,
            'hidden_reviews': hidden_reviews_count,
            'reported_workers': reported_workers_count,
            'incomplete_workers': incomplete_workers_count,
        },
        'recent_logs': recent_logs,
        'recent_requests': recent_requests,
    }
    return render(request, 'accounts/admin_dashboard.html', context)


@admin_required
def admin_users(request):
    """Searchable list of all registered customers, workers, and staff accounts."""
    query = ' '.join((request.GET.get('q') or '').split())[:150]
    role = (request.GET.get('role') or '').strip().lower()
    state = (request.GET.get('state') or '').strip().lower()

    # Explicitly select only safe display fields (never pass password hashes to template).
    users_qs = (
        User.objects.select_related('profile', 'worker_profile')
        .order_by('-date_joined', '-id')
    )

    if query:
        users_qs = users_qs.filter(
            Q(email__icontains=query)
            | Q(username__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
            | Q(profile__full_name__icontains=query)
        )

    if role == 'customer':
        users_qs = users_qs.filter(profile__account_type=UserProfile.AccountType.CUSTOMER)
    elif role == 'worker':
        users_qs = users_qs.filter(profile__account_type=UserProfile.AccountType.WORKER)
    elif role == 'staff':
        users_qs = users_qs.filter(Q(is_staff=True) | Q(is_superuser=True))
    else:
        role = ''

    if state == 'active':
        users_qs = users_qs.filter(is_active=True)
    elif state == 'inactive':
        users_qs = users_qs.filter(is_active=False)
    else:
        state = ''

    page_obj, page_numbers, filter_query_string = _paginate_admin_items(request, users_qs)

    user_rows = []
    for u in page_obj:
        profile = getattr(u, 'profile', None)
        wp = getattr(u, 'worker_profile', None)
        if u.is_superuser:
            role_label = 'Superuser'
        elif u.is_staff:
            role_label = 'Staff'
        elif profile:
            role_label = profile.get_account_type_display()
        else:
            role_label = 'No Role'
        display_name = profile.full_name if (profile and profile.full_name) else (u.get_full_name() or '—')
        user_rows.append({
            'id': u.pk,
            'display_name': display_name,
            'email': u.email,
            'role_label': role_label,
            'is_active': u.is_active,
            'is_superuser': u.is_superuser,
            'is_self': u.pk == request.user.pk,
            'date_joined': u.date_joined,
            'worker_profile_id': wp.pk if wp else None,
        })

    context = {
        'active_nav': 'users',
        'user_rows': user_rows,
        'page_obj': page_obj,
        'page_numbers': page_numbers,
        'filter_query_string': filter_query_string,
        'query': query,
        'selected_role': role,
        'selected_state': state,
    }
    return render(request, 'accounts/admin_users.html', context)


@admin_required
@require_POST
def admin_user_toggle_active(request, user_id):
    """Activate or deactivate a user account and record an audit log entry."""
    target_user = get_object_or_404(User.objects.select_related('profile'), pk=user_id)
    reason = _clean_reason(request.POST.get('reason'))

    if target_user.pk == request.user.pk:
        messages.error(request, 'You cannot deactivate your own administrator account.')
        return redirect('accounts:admin_users')

    if target_user.is_superuser and not request.user.is_superuser:
        messages.error(request, 'Only a superuser can change another superuser account.')
        return redirect('accounts:admin_users')

    if not reason:
        messages.error(request, 'Please provide a brief reason for this account change.')
        return redirect('accounts:admin_users')

    new_state = not target_user.is_active
    with transaction.atomic():
        target_user.is_active = new_state
        target_user.save(update_fields=['is_active'])
        action = (
            AdminActivityLog.Action.USER_ACTIVATED
            if new_state else
            AdminActivityLog.Action.USER_DEACTIVATED
        )
        _log_admin_action(
            admin_user=request.user,
            action=action,
            target_type='User',
            target_id=target_user.pk,
            target_label=_user_display_label(target_user),
            reason=reason,
        )

    state_word = 'activated' if new_state else 'deactivated'
    messages.success(request, f'Account {_user_display_label(target_user)} has been {state_word}.')
    return redirect('accounts:admin_users')


@admin_required
def admin_workers(request):
    """Manage worker profiles, completeness, portfolios, ratings (read-only), and reports."""
    profession = (request.GET.get('profession') or '').strip()
    filter_mode = (request.GET.get('filter') or '').strip().lower()
    valid_professions = {k for k, _ in WorkerProfile.Profession.choices}

    qs = (
        WorkerProfile.objects.select_related('user', 'user__profile')
        .annotate(
            portfolio_count=Count('portfolio_projects', distinct=True),
            visible_avg_rating=Avg('reviews__rating', filter=Q(reviews__is_hidden=False)),
            visible_review_count=Count('reviews', filter=Q(reviews__is_hidden=False), distinct=True),
        )
        .order_by('-is_reported', '-updated_at', 'id')
    )
    if profession in valid_professions:
        qs = qs.filter(profession=profession)
    else:
        profession = ''

    if filter_mode == 'reported':
        qs = qs.filter(is_reported=True)

    rows = []
    for wp in qs:
        completion = wp.completion_details
        if filter_mode == 'incomplete' and completion['percentage'] >= 100:
            continue
        rating_info = {
            'average': round(float(wp.visible_avg_rating), 1) if wp.visible_avg_rating is not None else None,
            'count': wp.visible_review_count,
        }
        rows.append({
            'profile': wp,
            'completion': completion,
            'rating_info': rating_info,
            'portfolio_count': wp.portfolio_count,
        })

    page_obj, page_numbers, filter_query_string = _paginate_admin_items(request, rows)

    context = {
        'active_nav': 'workers',
        'worker_rows': page_obj,
        'page_obj': page_obj,
        'page_numbers': page_numbers,
        'filter_query_string': filter_query_string,
        'profession_choices': WorkerProfile.Profession.choices,
        'selected_profession': profession,
        'selected_filter': filter_mode,
    }
    return render(request, 'accounts/admin_workers.html', context)


@admin_required
@require_POST
def admin_worker_report_action(request, worker_pk):
    """Flag or resolve a reported worker account (never modifies ratings)."""
    wp = get_object_or_404(WorkerProfile.objects.select_related('user', 'user__profile'), pk=worker_pk)
    action = (request.POST.get('action') or '').strip().lower()
    reason = _clean_reason(request.POST.get('reason'), max_length=300)

    if action not in {'flag', 'resolve'}:
        messages.error(request, 'Invalid worker report action.')
        return redirect('accounts:admin_workers')

    if not reason:
        messages.error(request, 'Please provide a reason for the audit log.')
        return redirect('accounts:admin_workers')

    with transaction.atomic():
        if action == 'flag':
            wp.is_reported = True
            wp.report_reason = reason
            wp.save(update_fields=['is_reported', 'report_reason', 'updated_at'])
            log_action = AdminActivityLog.Action.WORKER_REPORTED
            msg = f'Flagged {wp.full_name} for administrative review.'
        else:
            wp.is_reported = False
            wp.report_reason = ''
            wp.save(update_fields=['is_reported', 'report_reason', 'updated_at'])
            log_action = AdminActivityLog.Action.WORKER_REPORT_RESOLVED
            msg = f'Resolved report flag on {wp.full_name}.'

        _log_admin_action(
            admin_user=request.user,
            action=log_action,
            target_type='WorkerProfile',
            target_id=wp.pk,
            target_label=f'{wp.full_name} ({wp.email})',
            reason=reason,
        )

    messages.success(request, msg)
    return redirect('accounts:admin_workers')


@admin_required
def admin_requests(request):
    """View, filter, and administratively update service requests."""
    status_filter = (request.GET.get('status') or '').strip()
    category_filter = (request.GET.get('category') or '').strip()
    unresolved_only = (request.GET.get('unresolved') or '').strip() == '1'

    valid_statuses = {k for k, _ in ServiceRequest.Status.choices}
    valid_categories = {k for k, _ in WorkerProfile.Profession.choices}

    qs = (
        ServiceRequest.objects.select_related('customer', 'customer__profile', 'selected_worker')
        .annotate(quotes_count=Count('quotations'))
        .order_by('-created_at')
    )
    if status_filter in valid_statuses:
        qs = qs.filter(status=status_filter)
    else:
        status_filter = ''

    if category_filter in valid_categories:
        qs = qs.filter(profession_required=category_filter)
    else:
        category_filter = ''

    if unresolved_only:
        qs = qs.filter(status__in=UNRESOLVED_REQUEST_STATUSES)

    permitted_choices = [
        (status, label)
        for status, label in ServiceRequest.Status.choices
        if status in PERMITTED_ADMIN_REQUEST_STATUSES
    ]

    page_obj, page_numbers, filter_query_string = _paginate_admin_items(request, qs)

    context = {
        'active_nav': 'requests',
        'service_requests': page_obj,
        'page_obj': page_obj,
        'page_numbers': page_numbers,
        'filter_query_string': filter_query_string,
        'status_choices': ServiceRequest.Status.choices,
        'category_choices': WorkerProfile.Profession.choices,
        'permitted_choices': permitted_choices,
        'selected_status': status_filter,
        'selected_category': category_filter,
        'unresolved_only': unresolved_only,
    }
    return render(request, 'accounts/admin_requests.html', context)


@admin_required
@require_POST
def admin_request_status(request, request_pk):
    """Update a service request status to a permitted admin status with audit log."""
    sr = get_object_or_404(ServiceRequest, pk=request_pk)
    new_status = (request.POST.get('status') or '').strip()
    reason = _clean_reason(request.POST.get('reason'))

    if new_status not in PERMITTED_ADMIN_REQUEST_STATUSES:
        messages.error(request, 'That status change is not permitted from the admin panel.')
        return redirect('accounts:admin_requests')

    if not reason:
        messages.error(request, 'Please provide a reason for updating the service request status.')
        return redirect('accounts:admin_requests')

    if sr.status == new_status:
        messages.info(request, f'"{sr.title}" is already in that status.')
        return redirect('accounts:admin_requests')

    old_label = sr.get_status_display()
    with transaction.atomic():
        sr.status = new_status
        sr.save(update_fields=['status', 'updated_at'])
        new_label = sr.get_status_display()
        _log_admin_action(
            admin_user=request.user,
            action=AdminActivityLog.Action.REQUEST_STATUS_UPDATED,
            target_type='ServiceRequest',
            target_id=sr.pk,
            target_label=sr.title,
            reason=f'{old_label} -> {new_label}. {reason}',
        )

    messages.success(request, f'Updated "{sr.title}" from {old_label} to {new_label}.')
    return redirect('accounts:admin_requests')


@admin_required
def admin_reviews(request):
    """Review moderation console for inspecting, flagging, hiding, and restoring reviews."""
    filter_mode = (request.GET.get('filter') or 'all').strip().lower()
    qs = Review.objects.select_related(
        'project',
        'customer',
        'customer__profile',
        'worker_profile',
        'worker_profile__user',
        'worker_profile__user__profile',
    ).order_by('-is_reported', '-created_at')

    if filter_mode == 'reported':
        qs = qs.filter(is_reported=True)
    elif filter_mode == 'hidden':
        qs = qs.filter(is_hidden=True)
    elif filter_mode == 'visible':
        qs = qs.filter(is_hidden=False)
    else:
        filter_mode = 'all'

    page_obj, page_numbers, filter_query_string = _paginate_admin_items(request, qs)

    context = {
        'active_nav': 'reviews',
        'reviews': page_obj,
        'page_obj': page_obj,
        'page_numbers': page_numbers,
        'filter_query_string': filter_query_string,
        'selected_filter': filter_mode,
    }
    return render(request, 'accounts/admin_reviews.html', context)


@admin_required
@require_POST
def admin_review_moderate(request, review_pk):
    """Hide, restore, flag, or resolve a review with a recorded audit reason."""
    review = get_object_or_404(
        Review.objects.select_related('project', 'worker_profile', 'worker_profile__user__profile'),
        pk=review_pk,
    )
    action = (request.POST.get('action') or '').strip().lower()
    reason = _clean_reason(request.POST.get('reason'), max_length=300)

    if action not in {'hide', 'restore', 'flag_report', 'clear_report'}:
        messages.error(request, 'Invalid moderation action.')
        return redirect('accounts:admin_reviews')

    if not reason:
        messages.error(request, 'Please record a reason for this review moderation action.')
        return redirect('accounts:admin_reviews')

    with transaction.atomic():
        if action == 'hide':
            review.is_hidden = True
            review.moderation_reason = reason
            review.moderated_at = timezone.now()
            review.save(update_fields=['is_hidden', 'moderation_reason', 'moderated_at', 'updated_at'])
            log_action = AdminActivityLog.Action.REVIEW_HIDDEN
            msg = 'Review hidden from public display and worker average rating.'
        elif action == 'restore':
            review.is_hidden = False
            review.moderation_reason = reason
            review.moderated_at = timezone.now()
            review.save(update_fields=['is_hidden', 'moderation_reason', 'moderated_at', 'updated_at'])
            log_action = AdminActivityLog.Action.REVIEW_RESTORED
            msg = 'Review restored to public display.'
        elif action == 'flag_report':
            review.is_reported = True
            review.report_reason = reason
            review.save(update_fields=['is_reported', 'report_reason', 'updated_at'])
            log_action = AdminActivityLog.Action.REVIEW_REPORTED
            msg = 'Review flagged as reported for investigation.'
        else:
            review.is_reported = False
            review.report_reason = ''
            review.save(update_fields=['is_reported', 'report_reason', 'updated_at'])
            log_action = AdminActivityLog.Action.REVIEW_REPORT_RESOLVED
            msg = 'Review report marked resolved.'

        _log_admin_action(
            admin_user=request.user,
            action=log_action,
            target_type='Review',
            target_id=review.pk,
            target_label=f'{review.rating}/5 on {review.project.title}',
            reason=reason,
        )

    messages.success(request, msg)
    return redirect('accounts:admin_reviews')


@admin_required
def admin_activity_logs(request):
    """Filterable audit log of all administrative actions."""
    action_filter = (request.GET.get('action') or '').strip()
    valid_actions = {k for k, _ in AdminActivityLog.Action.choices}

    qs = AdminActivityLog.objects.select_related('admin_user').order_by('-created_at', '-id')
    if action_filter in valid_actions:
        qs = qs.filter(action=action_filter)
    else:
        action_filter = ''

    context = {
        'active_nav': 'logs',
        'logs': qs[:200],
        'action_choices': AdminActivityLog.Action.choices,
        'selected_action': action_filter,
    }
    return render(request, 'accounts/admin_activity_logs.html', context)
