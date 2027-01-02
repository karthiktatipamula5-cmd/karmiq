from django.contrib import admin

from .models import (
    Project,
    ProjectUpdate,
    ProjectUpdateImage,
    Quotation,
    Review,
    ServiceRequest,
    ServiceRequestImage,
)


class ServiceRequestImageInline(admin.TabularInline):
    model = ServiceRequestImage
    extra = 1
    fields = ('image', 'caption', 'uploaded_at')
    readonly_fields = ('uploaded_at',)


@admin.register(ServiceRequest)
class ServiceRequestAdmin(admin.ModelAdmin):
    list_display = (
        'title',
        'customer',
        'profession_required',
        'city',
        'locality',
        'estimated_budget',
        'preferred_completion_date',
        'status',
        'created_at',
    )
    list_filter = ('status', 'profession_required', 'city', 'preferred_completion_date')
    search_fields = ('title', 'description', 'city', 'locality', 'customer__email')
    readonly_fields = ('created_at', 'updated_at')
    inlines = [ServiceRequestImageInline]


@admin.register(Quotation)
class QuotationAdmin(admin.ModelAdmin):
    list_display = (
        'service_request',
        'worker_profile',
        'estimated_total_price',
        'expected_completion_days',
        'status',
        'created_at',
    )
    list_filter = ('status', 'created_at')
    search_fields = (
        'service_request__title',
        'worker_profile__user__profile__full_name',
        'worker__email',
        'proposal',
    )
    readonly_fields = ('created_at', 'updated_at')


class ProjectUpdateImageInline(admin.TabularInline):
    model = ProjectUpdateImage
    extra = 1
    fields = ('image', 'caption', 'uploaded_at')
    readonly_fields = ('uploaded_at',)


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = (
        'title',
        'customer',
        'worker_profile',
        'status',
        'progress_percentage',
        'expected_completion_date',
        'customer_confirmed',
    )
    list_filter = ('status', 'customer_confirmed', 'expected_completion_date')
    search_fields = ('title', 'customer__email', 'worker__email')
    readonly_fields = ('created_at', 'updated_at', 'started_at', 'ready_for_review_at', 'completed_at')


@admin.register(ProjectUpdate)
class ProjectUpdateAdmin(admin.ModelAdmin):
    list_display = ('project', 'author', 'progress_percentage', 'status_at_update', 'update_date')
    list_filter = ('status_at_update', 'update_date')
    search_fields = ('project__title', 'work_completed', 'current_work_description')
    inlines = [ProjectUpdateImageInline]


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    list_display = ('project', 'worker_profile', 'customer', 'rating', 'created_at', 'updated_at')
    list_filter = ('rating', 'created_at')
    search_fields = ('project__title', 'comment', 'worker_profile__user__profile__full_name', 'customer__email')
    readonly_fields = ('created_at', 'updated_at')
