from django.urls import path

from . import views

app_name = 'services'

urlpatterns = [
    path('', views.home, name='home'),
    # Customer Service Requests
    path('requests/', views.customer_requests, name='request_list'),
    path('requests/new/', views.request_create, name='request_create'),
    path('requests/<int:pk>/', views.request_detail, name='request_detail'),
    path('requests/<int:pk>/compare/', views.compare_quotations, name='compare_quotations'),
    path('requests/<int:pk>/edit/', views.request_edit, name='request_edit'),
    path('requests/<int:pk>/delete/', views.request_delete, name='request_delete'),
    path(
        'requests/<int:pk>/images/<int:image_pk>/delete/',
        views.request_image_delete,
        name='request_image_delete',
    ),
    # Worker Job Discovery
    path('jobs/', views.available_jobs, name='available_jobs'),
    # Worker Quotation Management
    path('jobs/<int:request_pk>/quote/', views.quotation_create, name='quotation_create'),
    path(
        'jobs/<int:request_pk>/quote/assistant/',
        views.quotation_assistant,
        name='quotation_assistant',
    ),
    path('quotations/', views.my_quotations, name='my_quotations'),
    path('quotations/<int:pk>/edit/', views.quotation_edit, name='quotation_edit'),
    path('quotations/<int:pk>/withdraw/', views.quotation_withdraw, name='quotation_withdraw'),
    path(
        'quotations/<int:pk>/status/',
        views.quotation_update_status,
        name='quotation_update_status',
    ),
    # Project Tracking System
    path('projects/', views.project_list, name='project_list'),
    path('projects/<int:pk>/', views.project_detail, name='project_detail'),
    path('projects/<int:pk>/start/', views.project_start, name='project_start'),
    path('projects/<int:pk>/update/', views.project_add_update, name='project_add_update'),
    path(
        'projects/<int:pk>/ready-for-review/',
        views.project_mark_ready_for_review,
        name='project_mark_ready_for_review',
    ),
    path(
        'projects/<int:pk>/confirm-completion/',
        views.project_confirm_completion,
        name='project_confirm_completion',
    ),
    # Reviews & Ratings
    path('projects/<int:project_pk>/review/', views.review_create, name='review_create'),
    path('reviews/<int:pk>/edit/', views.review_edit, name='review_edit'),
    # Smart Material Estimator
    path('materials/', views.material_estimator, name='material_estimator'),
    # Telugu & English Voice Assistant
    path('voice-assistant/interpret/', views.voice_interpret, name='voice_interpret'),
    # Customer–Worker Messaging
    path('messages/', views.messages_inbox, name='inbox'),
    path('messages/start/', views.conversation_start, name='conversation_start'),
    path('messages/<int:pk>/', views.conversation_detail, name='conversation_detail'),
    path('messages/<int:pk>/poll/', views.conversation_poll, name='conversation_poll'),
]
