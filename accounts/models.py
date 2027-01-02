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
    account_type = models.CharField(
        max_length=20,
        choices=AccountType.choices,
    )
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
    """Simple in-app notification for quotation and request updates."""

    class Type(models.TextChoices):
        INFO = 'info', 'Info'
        SUCCESS = 'success', 'Success'
        WARNING = 'warning', 'Warning'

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
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        state = 'Read' if self.is_read else 'Unread'
        return f'{self.title} -> {self.recipient} ({state})'
