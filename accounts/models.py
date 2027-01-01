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
