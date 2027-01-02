import os
import re
import uuid

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.utils import timezone
from PIL import Image, UnidentifiedImageError

from .models import PortfolioImage, PortfolioProject, WorkerProfile

User = get_user_model()

PHONE_ALLOWED_RE = re.compile(r'^[0-9+\-\s()]+$')
ALLOWED_IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp'}
ALLOWED_IMAGE_FORMATS = {
    'JPEG': '.jpg',
    'PNG': '.png',
    'WEBP': '.webp',
}
MAX_IMAGE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_IMAGE_DIMENSION_PX = 8000
MAX_ADDITIONAL_IMAGES = 10


def validate_image_file(file_obj, label='Image'):
    """Validate size, extension, decoded format, dimensions, and sanitize filename."""
    if not file_obj or getattr(file_obj, 'size', 0) <= 0:
        raise ValidationError(f'{label} appears to be empty.')
    if file_obj.size > MAX_IMAGE_SIZE_BYTES:
        raise ValidationError(f'{label} must be 5 MB or smaller.')
    ext = os.path.splitext(os.path.basename(file_obj.name))[1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValidationError(f'{label} must be a JPG, JPEG, PNG, or WEBP file.')
    try:
        file_obj.seek(0)
        with Image.open(file_obj) as img:
            img_format = (img.format or '').upper()
            width, height = img.size
            img.verify()
        file_obj.seek(0)
    except (UnidentifiedImageError, OSError, SyntaxError):
        raise ValidationError(f'{label} is not a valid image file.')

    if img_format not in ALLOWED_IMAGE_FORMATS:
        raise ValidationError(f'{label} content must be a real JPEG, PNG, or WEBP image.')
    if width <= 0 or height <= 0 or width > MAX_IMAGE_DIMENSION_PX or height > MAX_IMAGE_DIMENSION_PX:
        raise ValidationError(
            f'{label} dimensions must not exceed {MAX_IMAGE_DIMENSION_PX}×{MAX_IMAGE_DIMENSION_PX} pixels.'
        )

    # Replace client-supplied filename with a safe random UUID name + verified extension.
    file_obj.name = f'{uuid.uuid4().hex}{ALLOWED_IMAGE_FORMATS[img_format]}'
    return file_obj


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    """Form field that cleanly accepts multiple uploaded files."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault('widget', MultipleFileInput(attrs={
            'class': 'form-control',
            'accept': '.jpg,.jpeg,.png,.webp,image/*',
        }))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single_file_clean = super().clean
        if not data:
            return []
        if isinstance(data, (list, tuple)):
            return [single_file_clean(item, initial) for item in data]
        return [single_file_clean(data, initial)]


EXPERIENCE_FILTER_CHOICES = [
    ('', 'Any Experience'),
    ('1', '1+ years'),
    ('2', '2+ years'),
    ('3', '3+ years'),
    ('5', '5+ years'),
    ('10', '10+ years'),
]


class WorkerSearchForm(forms.Form):
    """Server-side search and filter form for the Find Workers directory."""

    q = forms.CharField(
        label='Search',
        required=False,
        max_length=150,
        widget=forms.TextInput(attrs={
            'class': 'form-control search-input',
            'placeholder': 'Search by name, profession, skill, or location (e.g., Aarav, Wiring, Bengaluru)',
            'aria-label': 'Search workers by name, profession, skills, or location',
        }),
    )
    profession = forms.ChoiceField(
        label='Profession',
        required=False,
        choices=[('', 'All Professions')] + list(WorkerProfile.Profession.choices),
        widget=forms.Select(attrs={
            'class': 'form-select',
        }),
    )
    city = forms.CharField(
        label='City',
        required=False,
        max_length=100,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Any city',
            'list': 'cityOptions',
            'autocomplete': 'off',
        }),
    )
    locality = forms.CharField(
        label='Locality',
        required=False,
        max_length=150,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Any locality / area',
            'list': 'localityOptions',
            'autocomplete': 'off',
        }),
    )
    experience = forms.ChoiceField(
        label='Experience',
        required=False,
        choices=EXPERIENCE_FILTER_CHOICES,
        widget=forms.Select(attrs={
            'class': 'form-select',
        }),
    )


class WorkerProfileForm(forms.ModelForm):
    """Form for workers to update their WorkerProfile plus shared account fields.

    full_name and phone_number save to accounts.UserProfile, and email saves
    to Django's User model so data is never duplicated across tables.
    """

    full_name = forms.CharField(
        label='Full Name',
        max_length=150,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'Enter your full name',
        }),
    )
    email = forms.EmailField(
        label='Email Address',
        max_length=254,
        widget=forms.EmailInput(attrs={
            'class': 'form-control',
            'placeholder': 'you@example.com',
        }),
    )
    phone_number = forms.CharField(
        label='Phone Number',
        max_length=20,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': '+91 98765 43210',
        }),
    )

    class Meta:
        model = WorkerProfile
        fields = [
            'profile_picture',
            'profession',
            'skills',
            'years_of_experience',
            'city',
            'area_locality',
            'description',
            'languages_known',
            'availability_status',
        ]
        labels = {
            'profile_picture': 'Profile Picture',
            'profession': 'Profession',
            'skills': 'Skills',
            'years_of_experience': 'Years of Experience',
            'city': 'City',
            'area_locality': 'Area / Locality',
            'description': 'Description / About',
            'languages_known': 'Languages Known',
            'availability_status': 'Availability Status',
        }
        widgets = {
            'profile_picture': forms.ClearableFileInput(attrs={
                'class': 'form-control',
                'accept': '.jpg,.jpeg,.png,.webp,image/*',
            }),
            'profession': forms.Select(attrs={
                'class': 'form-select',
            }),
            'skills': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Wiring, Switchboards, Inverter Setup',
            }),
            'years_of_experience': forms.NumberInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., 5',
                'min': 0,
                'max': 60,
            }),
            'city': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Bengaluru',
            }),
            'area_locality': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Indiranagar',
            }),
            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'Briefly describe your experience, specialties, and work style...',
            }),
            'languages_known': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., English, Hindi, Kannada',
            }),
            'availability_status': forms.Select(attrs={
                'class': 'form-select',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = self.instance.user
        self.user_profile = getattr(self.user, 'profile', None)

        self.fields['full_name'].initial = self.instance.full_name
        self.fields['email'].initial = self.instance.email
        self.fields['phone_number'].initial = self.instance.phone_number

        # Make key fields clear in the profession dropdown
        self.fields['profession'].empty_label = 'Select your profession'
        self.fields['profession'].required = False

    def clean_full_name(self):
        full_name = ' '.join(self.cleaned_data['full_name'].split())
        if len(full_name) < 2:
            raise ValidationError('Please enter your full name (at least 2 characters).')
        return full_name

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        duplicate_exists = (
            User.objects.filter(email__iexact=email).exclude(pk=self.user.pk).exists()
            or User.objects.filter(username__iexact=email).exclude(pk=self.user.pk).exists()
        )
        if duplicate_exists:
            raise ValidationError('Another account is already using this email address.')
        return email

    def clean_phone_number(self):
        phone = self.cleaned_data['phone_number'].strip()
        if not PHONE_ALLOWED_RE.match(phone):
            raise ValidationError('Phone number can only contain digits, spaces, +, -, and parentheses.')
        digits_only = re.sub(r'\D', '', phone)
        if not (7 <= len(digits_only) <= 15):
            raise ValidationError('Please enter a valid phone number (7 to 15 digits).')
        return phone

    def clean_years_of_experience(self):
        years = self.cleaned_data.get('years_of_experience')
        if years is not None and not (0 <= years <= 60):
            raise ValidationError('Years of experience must be between 0 and 60.')
        return years

    def clean_skills(self):
        raw = self.cleaned_data.get('skills', '')
        items = [part.strip() for part in raw.split(',') if part.strip()]
        return ', '.join(items)

    def clean_languages_known(self):
        raw = self.cleaned_data.get('languages_known', '')
        items = [part.strip() for part in raw.split(',') if part.strip()]
        return ', '.join(items)

    def clean_city(self):
        return ' '.join(self.cleaned_data.get('city', '').split())

    def clean_area_locality(self):
        return ' '.join(self.cleaned_data.get('area_locality', '').split())

    def clean_description(self):
        return self.cleaned_data.get('description', '').strip()

    def clean_profile_picture(self):
        picture = self.cleaned_data.get('profile_picture')
        # Only run upload validation on newly uploaded files (not already-saved FieldFiles).
        if isinstance(picture, UploadedFile):
            validate_image_file(picture, label='Profile picture')
        return picture

    def save(self, commit=True):
        worker_profile = super().save(commit=False)
        full_name = self.cleaned_data['full_name']
        email = self.cleaned_data['email']
        phone_number = self.cleaned_data['phone_number']

        name_parts = full_name.split(' ', 1)
        first_name = name_parts[0][:150]
        last_name = name_parts[1][:150] if len(name_parts) > 1 else ''

        if commit:
            with transaction.atomic():
                # Update existing User (email + username stay synchronized)
                self.user.email = email
                self.user.username = email
                self.user.first_name = first_name
                self.user.last_name = last_name
                self.user.save(update_fields=['email', 'username', 'first_name', 'last_name'])

                # Update existing accounts.UserProfile (no duplicate columns)
                if self.user_profile is not None:
                    self.user_profile.full_name = full_name
                    self.user_profile.phone_number = phone_number
                    self.user_profile.save(update_fields=['full_name', 'phone_number', 'updated_at'])

                worker_profile.save()

        return worker_profile


class AvailabilityUpdateForm(forms.Form):
    """Simple validated form for toggling Available / Unavailable status."""

    availability_status = forms.ChoiceField(
        choices=WorkerProfile.AvailabilityStatus.choices,
    )


class WorkerRecommendationForm(forms.Form):
    """Validated customer requirements form for worker recommendations."""

    service_category = forms.ChoiceField(
        label='Required Service Category',
        required=True,
        choices=[('', 'Select service category')] + list(WorkerProfile.Profession.choices),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    work_description = forms.CharField(
        label='Work Description',
        required=True,
        max_length=1500,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Describe the work and skills needed (e.g., concealed wiring, LED lighting, switchboard repair)...',
        }),
    )
    preferred_location = forms.CharField(
        label='Preferred Location',
        required=False,
        max_length=150,
        widget=forms.TextInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g., Indiranagar, Bengaluru',
        }),
    )
    budget = forms.DecimalField(
        label='Approximate Budget (Optional)',
        required=False,
        min_value=1,
        max_value=10000000,
        decimal_places=2,
        max_digits=10,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'placeholder': 'e.g., 5000',
            'min': '1',
            'step': '0.01',
        }),
    )

    def clean_work_description(self):
        desc = self.cleaned_data['work_description'].strip()
        if len(desc) < 5:
            raise ValidationError('Please describe the work briefly (at least 5 characters).')
        return desc

    def clean_preferred_location(self):
        return ' '.join(self.cleaned_data.get('preferred_location', '').split())


class PortfolioProjectForm(forms.ModelForm):
    """Form for creating and editing worker portfolio projects with multiple images."""

    additional_images = MultipleFileField(
        label='Additional Project Images',
        required=False,
    )

    class Meta:
        model = PortfolioProject
        fields = [
            'title',
            'category',
            'location',
            'completion_date',
            'description',
            'cover_image',
        ]
        labels = {
            'title': 'Project Title',
            'category': 'Work Category',
            'location': 'Project Location',
            'completion_date': 'Completion Date',
            'description': 'Project Description',
            'cover_image': 'Project Cover Image',
        }
        widgets = {
            'title': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Full 2BHK Modular Kitchen Wiring',
            }),
            'category': forms.Select(attrs={
                'class': 'form-select',
            }),
            'location': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Indiranagar, Bengaluru',
            }),
            'completion_date': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date',
            }),
            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'Describe the work done, materials used, and final result...',
            }),
            'cover_image': forms.ClearableFileInput(attrs={
                'class': 'form-control',
                'accept': '.jpg,.jpeg,.png,.webp,image/*',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['category'].empty_label = 'Select work category'

    def clean_title(self):
        title = ' '.join(self.cleaned_data['title'].split())
        if len(title) < 3:
            raise ValidationError('Project title must be at least 3 characters long.')
        return title

    def clean_location(self):
        location = ' '.join(self.cleaned_data['location'].split())
        if len(location) < 2:
            raise ValidationError('Please enter a valid project location.')
        return location

    def clean_description(self):
        description = self.cleaned_data['description'].strip()
        if len(description) < 10:
            raise ValidationError('Please write a brief project description (at least 10 characters).')
        return description

    def clean_completion_date(self):
        completion_date = self.cleaned_data['completion_date']
        if completion_date and completion_date > timezone.localdate():
            raise ValidationError('Completion date cannot be in the future.')
        return completion_date

    def clean_cover_image(self):
        cover = self.cleaned_data.get('cover_image')
        if not cover:
            raise ValidationError('Please upload a project cover image.')
        if isinstance(cover, UploadedFile):
            validate_image_file(cover, label='Cover image')
        return cover

    def clean_additional_images(self):
        files = self.cleaned_data.get('additional_images', [])
        if len(files) > MAX_ADDITIONAL_IMAGES:
            raise ValidationError(f'You can upload up to {MAX_ADDITIONAL_IMAGES} additional images at once.')
        for file_obj in files:
            validate_image_file(file_obj, label=f'Image "{file_obj.name}"')
        return files

    def save(self, worker_profile=None, commit=True):
        project = super().save(commit=False)
        if worker_profile is not None:
            project.worker_profile = worker_profile

        additional_files = self.cleaned_data.get('additional_images', [])
        if commit:
            with transaction.atomic():
                project.save()
                for image_file in additional_files:
                    PortfolioImage.objects.create(project=project, image=image_file)
        return project
