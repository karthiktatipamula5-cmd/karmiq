from django.contrib import admin

from .models import PortfolioImage, PortfolioProject, WorkerProfile


@admin.register(WorkerProfile)
class WorkerProfileAdmin(admin.ModelAdmin):
    list_display = (
        'display_full_name',
        'profession',
        'city',
        'years_of_experience',
        'availability_status',
        'completion_display',
        'updated_at',
    )
    list_filter = ('profession', 'availability_status', 'city')
    search_fields = ('user__profile__full_name', 'user__email', 'city', 'area_locality', 'skills')
    readonly_fields = ('created_at', 'updated_at')

    @admin.display(description='Full Name')
    def display_full_name(self, obj):
        return obj.full_name

    @admin.display(description='Completion')
    def completion_display(self, obj):
        return f'{obj.completion_percentage}%'


class PortfolioImageInline(admin.TabularInline):
    model = PortfolioImage
    extra = 1
    fields = ('image', 'caption', 'uploaded_at')
    readonly_fields = ('uploaded_at',)


@admin.register(PortfolioProject)
class PortfolioProjectAdmin(admin.ModelAdmin):
    list_display = ('title', 'worker_profile', 'category', 'location', 'completion_date', 'created_at')
    list_filter = ('category', 'completion_date')
    search_fields = ('title', 'description', 'location', 'worker_profile__user__profile__full_name')
    readonly_fields = ('created_at', 'updated_at')
    inlines = [PortfolioImageInline]
