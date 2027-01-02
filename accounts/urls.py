from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('register/', views.register_page, name='register'),
    path('login/', views.login_page, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('dashboard/', views.dashboard_redirect, name='dashboard'),
    path('dashboard/worker/', views.worker_dashboard, name='worker_dashboard'),
    path('dashboard/customer/', views.customer_dashboard, name='customer_dashboard'),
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
]
