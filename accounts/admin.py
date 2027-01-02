from django.contrib import admin

from .models import AdminActivityLog, Notification, UserProfile


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('full_name', 'user_email', 'phone_number', 'account_type', 'created_at')
    list_filter = ('account_type', 'created_at')
    search_fields = ('full_name', 'phone_number', 'user__email')
    readonly_fields = ('created_at', 'updated_at')

    @admin.display(description='Email', ordering='user__email')
    def user_email(self, obj):
        return obj.user.email


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('title', 'recipient', 'category', 'notification_type', 'is_read', 'created_at')
    list_filter = ('category', 'is_read', 'notification_type', 'created_at')
    search_fields = ('title', 'message', 'recipient__email')
    readonly_fields = ('created_at',)


@admin.register(AdminActivityLog)
class AdminActivityLogAdmin(admin.ModelAdmin):
    list_display = ('action', 'target_type', 'target_label', 'admin_user', 'created_at')
    list_filter = ('action', 'target_type', 'created_at')
    search_fields = ('target_label', 'reason', 'admin_user__email')
    readonly_fields = ('admin_user', 'action', 'target_type', 'target_id', 'target_label', 'reason', 'created_at')
