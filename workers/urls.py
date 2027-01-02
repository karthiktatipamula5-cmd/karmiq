from django.urls import path

from . import views

app_name = 'workers'

urlpatterns = [
    path('', views.worker_list, name='list'),
    path('recommendations/', views.worker_recommendations, name='recommendations'),
    path('profile/', views.my_profile, name='my_profile'),
    path('<int:pk>/', views.profile_detail, name='profile_detail'),
    path('<int:pk>/edit/', views.profile_edit, name='profile_edit'),
    path('<int:pk>/availability/', views.toggle_availability, name='toggle_availability'),
    # Work Portfolio routes
    path('portfolio/add/', views.portfolio_create, name='portfolio_create'),
    path('portfolio/<int:project_pk>/', views.portfolio_detail, name='portfolio_detail'),
    path('portfolio/<int:project_pk>/edit/', views.portfolio_edit, name='portfolio_edit'),
    path('portfolio/<int:project_pk>/delete/', views.portfolio_delete, name='portfolio_delete'),
    path(
        'portfolio/<int:project_pk>/images/<int:image_pk>/delete/',
        views.portfolio_image_delete,
        name='portfolio_image_delete',
    ),
]
