from django.conf import settings
from django.core.validators import MaxValueValidator
from django.db import models
from django.db.models import Avg, Count


class WorkerProfile(models.Model):
    """Stores worker-specific profile details linked 1-to-1 with User.

    Full name and phone number stay in accounts.UserProfile, and email stays
    in Django's User model so data is never duplicated.
    """

    class Profession(models.TextChoices):
        ELECTRICIAN = 'electrician', 'Electrician'
        PLUMBER = 'plumber', 'Plumber'
        CARPENTER = 'carpenter', 'Carpenter'
        PAINTER = 'painter', 'Painter'
        AC_TECHNICIAN = 'ac_technician', 'AC Technician'
        INTERIOR_DESIGNER = 'interior_designer', 'Interior Designer'
        OTHER = 'other', 'Other'

    class AvailabilityStatus(models.TextChoices):
        AVAILABLE = 'available', 'Available'
        UNAVAILABLE = 'unavailable', 'Unavailable'

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='worker_profile',
    )
    profile_picture = models.ImageField(
        upload_to='worker_profiles/',
        blank=True,
        null=True,
    )
    profession = models.CharField(
        max_length=30,
        choices=Profession.choices,
        blank=True,
    )
    skills = models.CharField(
        max_length=300,
        blank=True,
        help_text='Comma-separated skills (e.g., Wiring, Panel Upgrades, LED Lighting).',
    )
    years_of_experience = models.PositiveSmallIntegerField(
        blank=True,
        null=True,
        validators=[MaxValueValidator(60)],
    )
    city = models.CharField(max_length=100, blank=True)
    area_locality = models.CharField(max_length=150, blank=True)
    description = models.TextField(max_length=1500, blank=True)
    languages_known = models.CharField(
        max_length=200,
        blank=True,
        help_text='Comma-separated languages (e.g., English, Hindi).',
    )
    availability_status = models.CharField(
        max_length=20,
        choices=AvailabilityStatus.choices,
        default=AvailabilityStatus.AVAILABLE,
    )
    is_reported = models.BooleanField(default=False)
    report_reason = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def full_name(self):
        profile = getattr(self.user, 'profile', None)
        if profile and profile.full_name:
            return profile.full_name
        return self.user.get_full_name() or self.user.username

    @property
    def phone_number(self):
        profile = getattr(self.user, 'profile', None)
        return profile.phone_number if profile else ''

    @property
    def email(self):
        return self.user.email

    @property
    def initials(self):
        parts = self.full_name.split()
        if len(parts) >= 2:
            return (parts[0][0] + parts[-1][0]).upper()
        if parts:
            return parts[0][:2].upper()
        return 'WK'

    @property
    def is_available(self):
        return self.availability_status == self.AvailabilityStatus.AVAILABLE

    @property
    def skill_list(self):
        return [item.strip() for item in self.skills.split(',') if item.strip()]

    @property
    def language_list(self):
        return [item.strip() for item in self.languages_known.split(',') if item.strip()]

    @property
    def completion_details(self):
        """Calculate completion percentage across all 12 worker profile fields."""
        checks = [
            ('Full name', bool(self.full_name.strip())),
            ('Profile picture', bool(self.profile_picture)),
            ('Profession', bool(self.profession)),
            ('Skills', bool(self.skill_list)),
            ('Years of experience', self.years_of_experience is not None),
            ('Phone number', bool(self.phone_number.strip())),
            ('Email', bool(self.email.strip())),
            ('City', bool(self.city.strip())),
            ('Area/locality', bool(self.area_locality.strip())),
            ('Description/About', bool(self.description.strip())),
            ('Languages known', bool(self.language_list)),
            ('Availability status', bool(self.availability_status)),
        ]
        completed = sum(1 for _, is_done in checks if is_done)
        total = len(checks)
        percentage = round((completed / total) * 100)
        missing = [label for label, is_done in checks if not is_done]
        return {
            'completed': completed,
            'total': total,
            'percentage': percentage,
            'missing': missing,
        }

    @property
    def completion_percentage(self):
        return self.completion_details['percentage']

    @property
    def missing_fields(self):
        return self.completion_details['missing']

    @property
    def rating_summary(self):
        """Compute real average rating and visible review count from the database."""
        stats = self.reviews.filter(is_hidden=False).aggregate(
            average=Avg('rating'),
            count=Count('id'),
        )
        avg = stats['average']
        return {
            'average': round(float(avg), 1) if avg is not None else None,
            'count': stats['count'],
        }

    @property
    def average_rating(self):
        return self.rating_summary['average']

    @property
    def total_reviews(self):
        return self.rating_summary['count']

    def __str__(self):
        profession_label = self.get_profession_display() if self.profession else 'Worker'
        return f'{self.full_name} — {profession_label}'


class PortfolioProject(models.Model):
    """A completed work project showcased on a worker's portfolio."""

    worker_profile = models.ForeignKey(
        WorkerProfile,
        on_delete=models.CASCADE,
        related_name='portfolio_projects',
    )
    title = models.CharField(max_length=150)
    description = models.TextField(max_length=2000)
    category = models.CharField(
        max_length=30,
        choices=WorkerProfile.Profession.choices,
    )
    location = models.CharField(max_length=150)
    completion_date = models.DateField()
    cover_image = models.ImageField(upload_to='portfolio/covers/')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-completion_date', '-created_at']

    @property
    def total_images_count(self):
        return 1 + self.images.count() if self.cover_image else self.images.count()

    def __str__(self):
        return f'{self.title} ({self.worker_profile.full_name})'


class PortfolioImage(models.Model):
    """Additional gallery image belonging to a PortfolioProject."""

    project = models.ForeignKey(
        PortfolioProject,
        on_delete=models.CASCADE,
        related_name='images',
    )
    image = models.ImageField(upload_to='portfolio/gallery/')
    caption = models.CharField(max_length=150, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['uploaded_at', 'id']

    def __str__(self):
        return f'Image for {self.project.title}'
