from django.urls import path

from . import admin_views, views

app_name = 'accounts'

urlpatterns = [
    path('register/', views.register_page, name='register'),
    path('login/', views.login_page, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('dashboard/', views.dashboard_redirect, name='dashboard'),
    path('dashboard/worker/', views.worker_dashboard, name='worker_dashboard'),
    path('dashboard/customer/', views.customer_dashboard, name='customer_dashboard'),
    path('profile/', views.customer_profile, name='customer_profile'),
    path('profile/edit/', views.customer_profile_edit, name='customer_profile_edit'),
    # In-app Notifications
    path('notifications/', views.notifications_list, name='notifications'),
    path(
        'notifications/<int:pk>/open/',
        views.notification_open,
        name='notification_open',
    ),
    path(
        'notifications/<int:pk>/read/',
        views.notification_mark_read,
        name='notification_mark_read',
    ),
    path(
        'notifications/<int:pk>/delete/',
        views.notification_delete,
        name='notification_delete',
    ),
    path(
        'notifications/read-all/',
        views.notifications_mark_all_read,
        name='notifications_mark_all_read',
    ),
    # Admin Dashboard & Management System (Staff / Superuser only)
    path('manage/', admin_views.admin_dashboard, name='admin_dashboard'),
    path('manage/users/', admin_views.admin_users, name='admin_users'),
    path(
        'manage/users/<int:user_id>/toggle-active/',
        admin_views.admin_user_toggle_active,
        name='admin_user_toggle_active',
    ),
    path('manage/workers/', admin_views.admin_workers, name='admin_workers'),
    path(
        'manage/workers/<int:worker_pk>/report/',
        admin_views.admin_worker_report_action,
        name='admin_worker_report_action',
    ),
    path('manage/requests/', admin_views.admin_requests, name='admin_requests'),
    path(
        'manage/requests/<int:request_pk>/status/',
        admin_views.admin_request_status,
        name='admin_request_status',
    ),
    path('manage/reviews/', admin_views.admin_reviews, name='admin_reviews'),
    path(
        'manage/reviews/<int:review_pk>/moderate/',
        admin_views.admin_review_moderate,
        name='admin_review_moderate',
    ),
    path('manage/logs/', admin_views.admin_activity_logs, name='admin_activity_logs'),
]
