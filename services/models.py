from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from workers.models import WorkerProfile


class ServiceRequest(models.Model):
    """A customer-posted job request looking for a skilled worker."""

    class Status(models.TextChoices):
        OPEN = 'open', 'Open'
        QUOTATIONS_RECEIVED = 'quotations_received', 'Quotations Received'
        WORKER_SELECTED = 'worker_selected', 'Worker Selected'
        IN_PROGRESS = 'in_progress', 'In Progress'
        COMPLETED = 'completed', 'Completed'
        CANCELLED = 'cancelled', 'Cancelled'

    # Statuses where the request is visible to workers and open for quotation.
    DISCOVERABLE_STATUSES = (
        Status.OPEN,
        Status.QUOTATIONS_RECEIVED,
    )

    # Statuses where a customer may delete their own request.
    DELETABLE_STATUSES = (
        Status.OPEN,
        Status.QUOTATIONS_RECEIVED,
        Status.CANCELLED,
    )

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='service_requests',
    )
    selected_worker = models.ForeignKey(
        WorkerProfile,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_requests',
    )
    title = models.CharField(max_length=150)
    profession_required = models.CharField(
        max_length=30,
        choices=WorkerProfile.Profession.choices,
    )
    description = models.TextField(max_length=2000)
    city = models.CharField(max_length=100)
    locality = models.CharField(max_length=150)
    full_address = models.TextField(max_length=500)
    estimated_budget = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(1)],
    )
    preferred_completion_date = models.DateField()
    status = models.CharField(
        max_length=30,
        choices=Status.choices,
        default=Status.OPEN,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def is_open(self):
        return self.status == self.Status.OPEN

    @property
    def can_edit(self):
        return self.status == self.Status.OPEN

    @property
    def can_delete(self):
        return self.status in self.DELETABLE_STATUSES

    @property
    def is_available_for_quotation(self):
        return self.status in self.DISCOVERABLE_STATUSES

    @property
    def quotations_count(self):
        """Placeholder count (0) until the Quotation module is added."""
        return 0

    @property
    def status_style(self):
        styles = {
            self.Status.OPEN: 'status-open',
            self.Status.QUOTATIONS_RECEIVED: 'status-quotations',
            self.Status.WORKER_SELECTED: 'status-selected',
            self.Status.IN_PROGRESS: 'status-progress',
            self.Status.COMPLETED: 'status-completed',
            self.Status.CANCELLED: 'status-cancelled',
        }
        return styles.get(self.status, 'status-cancelled')

    def __str__(self):
        return f'{self.title} ({self.get_status_display()})'


class ServiceRequestImage(models.Model):
    """Reference photograph uploaded by a customer for a ServiceRequest."""

    service_request = models.ForeignKey(
        ServiceRequest,
        on_delete=models.CASCADE,
        related_name='images',
    )
    image = models.ImageField(upload_to='service_requests/')
    caption = models.CharField(max_length=150, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['uploaded_at', 'id']

    def __str__(self):
        return f'Reference image for {self.service_request.title}'
