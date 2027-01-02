from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from workers.forms import MAX_ADDITIONAL_IMAGES, MultipleFileField, validate_image_file
from workers.models import WorkerProfile

from .models import ServiceRequest, ServiceRequestImage

MAX_BUDGET = Decimal('10000000.00')


class ServiceRequestForm(forms.ModelForm):
    """Form for customers to create or edit their own service requests."""

    reference_images = MultipleFileField(
        label='Reference Photographs',
        required=False,
    )

    class Meta:
        model = ServiceRequest
        fields = [
            'title',
            'profession_required',
            'description',
            'city',
            'locality',
            'full_address',
            'estimated_budget',
            'preferred_completion_date',
        ]
        labels = {
            'title': 'Work Title',
            'profession_required': 'Profession Required',
            'description': 'Detailed Work Description',
            'city': 'City',
            'locality': 'Locality / Area',
            'full_address': 'Full Work Location / Address',
            'estimated_budget': 'Estimated Budget (Optional)',
            'preferred_completion_date': 'Preferred Completion Date',
        }
        widgets = {
            'title': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Fix kitchen sink leak and replace tap',
            }),
            'profession_required': forms.Select(attrs={
                'class': 'form-select',
            }),
            'description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'Describe what needs to be done, any issues, materials, or timing preferences...',
            }),
            'city': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Bengaluru',
            }),
            'locality': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Indiranagar',
            }),
            'full_address': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 2,
                'placeholder': 'House/Flat no., street, landmark, pincode',
            }),
            'estimated_budget': forms.NumberInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., 2500',
                'min': '1',
                'step': '0.01',
            }),
            'preferred_completion_date': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['profession_required'].empty_label = 'Select profession required'
        self.fields['estimated_budget'].required = False

    def clean_title(self):
        title = ' '.join(self.cleaned_data['title'].split())
        if len(title) < 5:
            raise ValidationError('Work title must be at least 5 characters long.')
        return title

    def clean_description(self):
        description = self.cleaned_data['description'].strip()
        if len(description) < 15:
            raise ValidationError('Please provide a detailed description (at least 15 characters).')
        return description

    def clean_city(self):
        city = ' '.join(self.cleaned_data['city'].split())
        if len(city) < 2:
            raise ValidationError('Please enter a valid city name.')
        return city

    def clean_locality(self):
        locality = ' '.join(self.cleaned_data['locality'].split())
        if len(locality) < 2:
            raise ValidationError('Please enter a valid locality or area.')
        return locality

    def clean_full_address(self):
        address = self.cleaned_data['full_address'].strip()
        if len(address) < 5:
            raise ValidationError('Please provide a complete work address.')
        return address

    def clean_estimated_budget(self):
        budget = self.cleaned_data.get('estimated_budget')
        if budget is not None:
            if budget <= 0:
                raise ValidationError('Estimated budget must be greater than zero.')
            if budget > MAX_BUDGET:
                raise ValidationError('Please enter a realistic estimated budget.')
        return budget

    def clean_preferred_completion_date(self):
        preferred_date = self.cleaned_data['preferred_completion_date']
        if preferred_date and preferred_date < timezone.localdate():
            raise ValidationError('Preferred completion date cannot be in the past.')
        return preferred_date

    def clean_reference_images(self):
        files = self.cleaned_data.get('reference_images', [])
        if len(files) > MAX_ADDITIONAL_IMAGES:
            raise ValidationError(f'You can upload up to {MAX_ADDITIONAL_IMAGES} reference images at once.')
        for file_obj in files:
            validate_image_file(file_obj, label=f'Image "{file_obj.name}"')
        return files

    def save(self, customer=None, commit=True):
        service_request = super().save(commit=False)
        if customer is not None:
            service_request.customer = customer

        uploaded_images = self.cleaned_data.get('reference_images', [])
        if commit:
            with transaction.atomic():
                service_request.save()
                for image_file in uploaded_images:
                    ServiceRequestImage.objects.create(
                        service_request=service_request,
                        image=image_file,
                    )
        return service_request


class AvailableJobsFilterForm(forms.Form):
    """Filter form for workers discovering open service requests."""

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
            'list': 'jobCityOptions',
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
            'list': 'jobLocalityOptions',
            'autocomplete': 'off',
        }),
    )
