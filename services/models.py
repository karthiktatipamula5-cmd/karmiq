from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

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
        """Return count of non-withdrawn quotations submitted for this request."""
        return self.quotations.exclude(status=Quotation.Status.WITHDRAWN).count()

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


class Quotation(models.Model):
    """A worker's price and timeline proposal for a customer ServiceRequest."""

    class Status(models.TextChoices):
        PENDING = 'pending', 'Pending'
        ACCEPTED = 'accepted', 'Accepted'
        REJECTED = 'rejected', 'Rejected'
        WITHDRAWN = 'withdrawn', 'Withdrawn'

    ACTIVE_STATUSES = (
        Status.PENDING,
        Status.ACCEPTED,
    )

    service_request = models.ForeignKey(
        ServiceRequest,
        on_delete=models.CASCADE,
        related_name='quotations',
    )
    worker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='submitted_quotations',
    )
    worker_profile = models.ForeignKey(
        WorkerProfile,
        on_delete=models.CASCADE,
        related_name='quotations',
    )
    estimated_total_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(1)],
    )
    expected_completion_days = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(365)],
    )
    proposal = models.TextField(max_length=2000)
    material_cost = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    labour_cost = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        validators=[MinValueValidator(0)],
    )
    additional_notes = models.TextField(max_length=1000, blank=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(
                fields=['service_request', 'worker'],
                condition=Q(status__in=['pending', 'accepted']),
                name='unique_active_quotation_per_worker_request',
            ),
        ]

    @property
    def is_pending(self):
        return self.status == self.Status.PENDING

    @property
    def can_edit(self):
        return self.status == self.Status.PENDING

    @property
    def can_withdraw(self):
        return self.status == self.Status.PENDING

    @property
    def status_style(self):
        styles = {
            self.Status.PENDING: 'quote-pending',
            self.Status.ACCEPTED: 'quote-accepted',
            self.Status.REJECTED: 'quote-rejected',
            self.Status.WITHDRAWN: 'quote-withdrawn',
        }
        return styles.get(self.status, 'quote-withdrawn')

    def __str__(self):
        return f'Quote by {self.worker_profile.full_name} for {self.service_request.title} ({self.get_status_display()})'


class Project(models.Model):
    """Tracks execution progress of an accepted ServiceRequest & Quotation."""

    class Status(models.TextChoices):
        NOT_STARTED = 'not_started', 'Not Started'
        STARTED = 'started', 'Started'
        IN_PROGRESS = 'in_progress', 'In Progress'
        ON_HOLD = 'on_hold', 'On Hold'
        READY_FOR_REVIEW = 'ready_for_review', 'Ready for Review'
        COMPLETED = 'completed', 'Completed'
        CANCELLED = 'cancelled', 'Cancelled'

    # Strictly validated status transitions allowed for the assigned worker.
    # Workers can NEVER set status to COMPLETED or CANCELLED.
    WORKER_ALLOWED_TRANSITIONS = {
        Status.NOT_STARTED: (Status.STARTED, Status.IN_PROGRESS, Status.ON_HOLD),
        Status.STARTED: (Status.IN_PROGRESS, Status.ON_HOLD, Status.READY_FOR_REVIEW),
        Status.IN_PROGRESS: (Status.IN_PROGRESS, Status.ON_HOLD, Status.READY_FOR_REVIEW),
        Status.ON_HOLD: (Status.STARTED, Status.IN_PROGRESS, Status.READY_FOR_REVIEW),
        Status.READY_FOR_REVIEW: (Status.IN_PROGRESS, Status.ON_HOLD),
        Status.COMPLETED: (),
        Status.CANCELLED: (),
    }

    ACTIVE_STATUSES = (
        Status.NOT_STARTED,
        Status.STARTED,
        Status.IN_PROGRESS,
        Status.ON_HOLD,
        Status.READY_FOR_REVIEW,
    )

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='customer_projects',
    )
    worker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='worker_projects',
    )
    worker_profile = models.ForeignKey(
        WorkerProfile,
        on_delete=models.CASCADE,
        related_name='tracked_projects',
    )
    service_request = models.OneToOneField(
        ServiceRequest,
        on_delete=models.CASCADE,
        related_name='project',
    )
    accepted_quotation = models.OneToOneField(
        Quotation,
        on_delete=models.CASCADE,
        related_name='project',
    )
    title = models.CharField(max_length=150)
    status = models.CharField(
        max_length=25,
        choices=Status.choices,
        default=Status.NOT_STARTED,
    )
    progress_percentage = models.PositiveSmallIntegerField(
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    start_date = models.DateField(null=True, blank=True)
    expected_completion_date = models.DateField()
    started_at = models.DateTimeField(null=True, blank=True)
    ready_for_review_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    customer_confirmed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def is_completed(self):
        return self.status == self.Status.COMPLETED

    @property
    def is_cancelled(self):
        return self.status == self.Status.CANCELLED

    @property
    def is_active(self):
        return self.status in self.ACTIVE_STATUSES

    @property
    def can_worker_start(self):
        return self.status == self.Status.NOT_STARTED

    @property
    def can_worker_update(self):
        return bool(self.WORKER_ALLOWED_TRANSITIONS.get(self.status, ()))

    @property
    def can_mark_ready_for_review(self):
        return self.Status.READY_FOR_REVIEW in self.WORKER_ALLOWED_TRANSITIONS.get(self.status, ())

    @property
    def can_customer_confirm(self):
        return self.status == self.Status.READY_FOR_REVIEW and not self.customer_confirmed

    def can_worker_transition_to(self, next_status):
        return next_status in self.WORKER_ALLOWED_TRANSITIONS.get(self.status, ())

    @property
    def allowed_worker_status_choices(self):
        allowed = self.WORKER_ALLOWED_TRANSITIONS.get(self.status, ())
        label_map = dict(self.Status.choices)
        return [(value, label_map[value]) for value in allowed]

    @property
    def status_style(self):
        styles = {
            self.Status.NOT_STARTED: 'proj-not-started',
            self.Status.STARTED: 'proj-started',
            self.Status.IN_PROGRESS: 'proj-in-progress',
            self.Status.ON_HOLD: 'proj-on-hold',
            self.Status.READY_FOR_REVIEW: 'proj-review',
            self.Status.COMPLETED: 'proj-completed',
            self.Status.CANCELLED: 'proj-cancelled',
        }
        return styles.get(self.status, 'proj-cancelled')

    def __str__(self):
        return f'{self.title} ({self.get_status_display()})'


class ProjectUpdate(models.Model):
    """Historical progress update logged by the assigned worker."""

    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name='updates',
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='project_updates',
    )
    progress_percentage = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(0), MaxValueValidator(100)],
    )
    status_at_update = models.CharField(
        max_length=25,
        choices=Project.Status.choices,
    )
    work_completed = models.CharField(max_length=250)
    current_work_description = models.TextField(max_length=2000)
    update_date = models.DateField(default=timezone.localdate)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-update_date', '-created_at']

    def __str__(self):
        return f'{self.project.title} — {self.progress_percentage}% ({self.update_date})'


class ProjectUpdateImage(models.Model):
    """Progress photograph attached to a ProjectUpdate."""

    project_update = models.ForeignKey(
        ProjectUpdate,
        on_delete=models.CASCADE,
        related_name='images',
    )
    image = models.ImageField(upload_to='project_updates/')
    caption = models.CharField(max_length=150, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['uploaded_at', 'id']

    def __str__(self):
        return f'Progress photo for {self.project_update.project.title}'


class Review(models.Model):
    """Customer rating (1–5 stars) and feedback for a completed Project."""

    project = models.OneToOneField(
        Project,
        on_delete=models.CASCADE,
        related_name='review',
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='submitted_reviews',
    )
    worker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='received_reviews',
    )
    worker_profile = models.ForeignKey(
        WorkerProfile,
        on_delete=models.CASCADE,
        related_name='reviews',
    )
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
    )
    comment = models.TextField(max_length=1200)
    is_reported = models.BooleanField(default=False)
    report_reason = models.CharField(max_length=300, blank=True)
    is_hidden = models.BooleanField(default=False)
    moderation_reason = models.CharField(max_length=300, blank=True)
    moderated_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    @property
    def filled_stars(self):
        return range(self.rating)

    @property
    def empty_stars(self):
        return range(5 - self.rating)

    @property
    def is_edited(self):
        return (self.updated_at - self.created_at).total_seconds() > 2

    def __str__(self):
        return f'{self.rating}/5 for {self.worker_profile.full_name} ({self.project.title})'


class Conversation(models.Model):
    """Private chat thread between one customer and one worker."""

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='customer_conversations',
    )
    worker = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='worker_conversations',
    )
    service_request = models.ForeignKey(
        ServiceRequest,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='conversations',
    )
    project = models.ForeignKey(
        Project,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='conversations',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-id']
        constraints = [
            models.UniqueConstraint(
                fields=['customer', 'worker', 'service_request'],
                condition=Q(service_request__isnull=False),
                name='unique_conv_per_customer_worker_request',
            ),
            models.UniqueConstraint(
                fields=['customer', 'worker'],
                condition=Q(service_request__isnull=True),
                name='unique_general_conv_per_customer_worker',
            ),
        ]

    def other_participant(self, user):
        if user.id == self.customer_id:
            return self.worker
        return self.customer

    def unread_count_for(self, user):
        return self.messages.filter(is_read=False).exclude(sender=user).count()

    @property
    def last_message(self):
        return self.messages.order_by('-created_at', '-id').first()

    @property
    def context_title(self):
        if self.project_id:
            return f'Project: {self.project.title}'
        if self.service_request_id:
            return f'Request: {self.service_request.title}'
        return 'Direct Conversation'

    def __str__(self):
        return f'Conversation {self.customer} <-> {self.worker} ({self.context_title})'


class Message(models.Model):
    """Single text message inside a Conversation."""

    MAX_LENGTH = 2000

    conversation = models.ForeignKey(
        Conversation,
        on_delete=models.CASCADE,
        related_name='messages',
    )
    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='sent_messages',
    )
    body = models.TextField(max_length=MAX_LENGTH)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']

    def __str__(self):
        return f'Msg #{self.pk} from {self.sender} in Conv #{self.conversation_id}'
