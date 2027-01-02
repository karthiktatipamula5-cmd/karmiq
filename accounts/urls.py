from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import admin_views, views
from .forms import KarmiqPasswordResetForm, KarmiqSetPasswordForm

app_name = 'accounts'

urlpatterns = [
    path('register/', views.register_page, name='register'),
    path('verify-email/pending/', views.verification_pending, name='verification_pending'),
    path('verify-email/resend/', views.resend_verification, name='resend_verification'),
    path('verify-email/<str:token>/', views.verify_email, name='verify_email'),
    path('login/', views.login_page, name='login'),
    path('logout/', views.logout_view, name='logout'),
    # Forgot Password / Password Reset (Django built-in views)
    path(
        'password-reset/',
        auth_views.PasswordResetView.as_view(
            template_name='accounts/password_reset_form.html',
            email_template_name='accounts/password_reset_email.txt',
            subject_template_name='accounts/password_reset_subject.txt',
            form_class=KarmiqPasswordResetForm,
            success_url=reverse_lazy('accounts:password_reset_done'),
        ),
        name='password_reset',
    ),
    path(
        'password-reset/done/',
        auth_views.PasswordResetDoneView.as_view(
            template_name='accounts/password_reset_done.html',
        ),
        name='password_reset_done',
    ),
    path(
        'password-reset/<uidb64>/<token>/',
        auth_views.PasswordResetConfirmView.as_view(
            template_name='accounts/password_reset_confirm.html',
            form_class=KarmiqSetPasswordForm,
            success_url=reverse_lazy('accounts:password_reset_complete'),
        ),
        name='password_reset_confirm',
    ),
    path(
        'password-reset/complete/',
        auth_views.PasswordResetCompleteView.as_view(
            template_name='accounts/password_reset_complete.html',
        ),
        name='password_reset_complete',
    ),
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
