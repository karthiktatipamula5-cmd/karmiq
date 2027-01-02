from django.contrib import admin

from .models import ServiceRequest, ServiceRequestImage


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
