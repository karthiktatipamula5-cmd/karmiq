from django.urls import path

from . import views

app_name = 'services'

urlpatterns = [
    path('', views.home, name='home'),
    # Customer Service Requests
    path('requests/', views.customer_requests, name='request_list'),
    path('requests/new/', views.request_create, name='request_create'),
    path('requests/<int:pk>/', views.request_detail, name='request_detail'),
    path('requests/<int:pk>/edit/', views.request_edit, name='request_edit'),
    path('requests/<int:pk>/delete/', views.request_delete, name='request_delete'),
    path(
        'requests/<int:pk>/images/<int:image_pk>/delete/',
        views.request_image_delete,
        name='request_image_delete',
    ),
    # Worker Job Discovery
    path('jobs/', views.available_jobs, name='available_jobs'),
]
