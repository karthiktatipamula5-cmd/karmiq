from django.conf import settings
from django.db import models


class UserProfile(models.Model):
    """Stores KARMIQ-specific details linked 1-to-1 with Django's built-in User."""

    class AccountType(models.TextChoices):
        WORKER = 'worker', 'Worker'
        CUSTOMER = 'customer', 'Customer'

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    full_name = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=20)
    city = models.CharField(max_length=100, blank=True, default='')
    area_locality = models.CharField(max_length=150, blank=True, default='')
    address = models.TextField(max_length=500, blank=True, default='')
    account_type = models.CharField(
        max_length=20,
        choices=AccountType.choices,
    )
    email_verified = models.BooleanField(default=True)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def is_worker(self):
        return self.account_type == self.AccountType.WORKER

    @property
    def is_customer(self):
        return self.account_type == self.AccountType.CUSTOMER

    def __str__(self):
        return f'{self.full_name} ({self.get_account_type_display()})'


class Notification(models.Model):
    """In-app notification for requests, quotations, projects, photos, and reviews."""

    class Type(models.TextChoices):
        INFO = 'info', 'Info'
        SUCCESS = 'success', 'Success'
        WARNING = 'warning', 'Warning'

    class Category(models.TextChoices):
        REQUEST = 'request', 'Service Request'
        QUOTATION = 'quotation', 'Quotation'
        PROJECT = 'project', 'Project'
        PHOTO = 'photo', 'Progress Photos'
        REVIEW = 'review', 'Review'
        MESSAGE = 'message', 'Message'
        GENERAL = 'general', 'General'

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='notifications',
    )
    title = models.CharField(max_length=150)
    message = models.TextField(max_length=500)
    link = models.CharField(max_length=255, blank=True)
    notification_type = models.CharField(
        max_length=20,
        choices=Type.choices,
        default=Type.INFO,
    )
    category = models.CharField(
        max_length=20,
        choices=Category.choices,
        default=Category.GENERAL,
    )
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']

    @property
    def icon_class(self):
        icons = {
            self.Category.REQUEST: 'bi-clipboard-plus',
            self.Category.QUOTATION: 'bi-chat-left-quote',
            self.Category.PROJECT: 'bi-kanban',
            self.Category.PHOTO: 'bi-camera',
            self.Category.REVIEW: 'bi-star-fill',
            self.Category.MESSAGE: 'bi-chat-dots',
            self.Category.GENERAL: 'bi-bell',
        }
        return icons.get(self.category, 'bi-bell')

    @property
    def accent_class(self):
        accents = {
            self.Category.REQUEST: 'accent-blue',
            self.Category.QUOTATION: 'accent-indigo',
            self.Category.PROJECT: 'accent-cyan',
            self.Category.PHOTO: 'accent-teal',
            self.Category.REVIEW: 'accent-amber',
            self.Category.MESSAGE: 'accent-blue',
            self.Category.GENERAL: 'accent-slate',
        }
        return accents.get(self.category, 'accent-slate')

    def __str__(self):
        state = 'Read' if self.is_read else 'Unread'
        return f'{self.title} -> {self.recipient} ({state})'


class AdminActivityLog(models.Model):
    """Audit trail recording important administrative actions on KARMIQ."""

    class Action(models.TextChoices):
        USER_ACTIVATED = 'user_activated', 'User Activated'
        USER_DEACTIVATED = 'user_deactivated', 'User Deactivated'
        WORKER_REPORTED = 'worker_reported', 'Worker Account Flagged'
        WORKER_REPORT_RESOLVED = 'worker_report_resolved', 'Worker Report Resolved'
        REQUEST_STATUS_UPDATED = 'request_status_updated', 'Service Request Status Updated'
        REVIEW_HIDDEN = 'review_hidden', 'Review Hidden'
        REVIEW_RESTORED = 'review_restored', 'Review Restored'
        REVIEW_REPORTED = 'review_reported', 'Review Flagged'
        REVIEW_REPORT_RESOLVED = 'review_report_resolved', 'Review Report Resolved'

    admin_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='admin_activity_logs',
    )
    action = models.CharField(
        max_length=40,
        choices=Action.choices,
    )
    target_type = models.CharField(max_length=50)
    target_id = models.PositiveIntegerField(null=True, blank=True)
    target_label = models.CharField(max_length=200)
    reason = models.TextField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        admin_name = self.admin_user.email if self.admin_user else 'System'
        return f'{self.get_action_display()} on {self.target_label} by {admin_name}'
