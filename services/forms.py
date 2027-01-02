from decimal import Decimal

from django import forms
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from workers.forms import MAX_ADDITIONAL_IMAGES, MultipleFileField, validate_image_file
from workers.models import WorkerProfile

from .material_estimator import ESTIMATOR_CONFIG
from .models import (
    Conversation,
    Message,
    Project,
    ProjectUpdate,
    ProjectUpdateImage,
    Quotation,
    Review,
    ServiceRequest,
    ServiceRequestImage,
)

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


class QuotationForm(forms.ModelForm):
    """Form for workers to submit or edit a quotation for a ServiceRequest."""

    class Meta:
        model = Quotation
        fields = [
            'estimated_total_price',
            'expected_completion_days',
            'proposal',
            'material_cost',
            'labour_cost',
            'additional_notes',
        ]
        labels = {
            'estimated_total_price': 'Estimated Total Price',
            'expected_completion_days': 'Expected Completion Time (Days)',
            'proposal': 'Work Description / Proposal',
            'material_cost': 'Material Cost (Optional)',
            'labour_cost': 'Labour Cost (Optional)',
            'additional_notes': 'Additional Notes (Optional)',
        }
        widgets = {
            'estimated_total_price': forms.NumberInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., 3500',
                'min': '1',
                'step': '0.01',
            }),
            'expected_completion_days': forms.NumberInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., 3',
                'min': '1',
                'max': '365',
            }),
            'proposal': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'Explain how you will complete the job, approach, and quality details...',
            }),
            'material_cost': forms.NumberInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., 1500',
                'min': '0',
                'step': '0.01',
            }),
            'labour_cost': forms.NumberInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., 2000',
                'min': '0',
                'step': '0.01',
            }),
            'additional_notes': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'placeholder': 'Warranty, availability window, or anything else the customer should know...',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['material_cost'].required = False
        self.fields['labour_cost'].required = False
        self.fields['additional_notes'].required = False

    def clean_estimated_total_price(self):
        price = self.cleaned_data['estimated_total_price']
        if price is None or price <= 0:
            raise ValidationError('Estimated total price must be greater than zero.')
        if price > MAX_BUDGET:
            raise ValidationError('Please enter a realistic quotation price.')
        return price

    def clean_expected_completion_days(self):
        days = self.cleaned_data['expected_completion_days']
        if days is None or days < 1:
            raise ValidationError('Expected completion time must be at least 1 day.')
        if days > 365:
            raise ValidationError('Expected completion time cannot exceed 365 days.')
        return days

    def clean_proposal(self):
        proposal = self.cleaned_data['proposal'].strip()
        if len(proposal) < 15:
            raise ValidationError('Please write a clear proposal (at least 15 characters).')
        return proposal

    def clean_material_cost(self):
        cost = self.cleaned_data.get('material_cost')
        if cost is not None:
            if cost < 0:
                raise ValidationError('Material cost cannot be negative.')
            if cost > MAX_BUDGET:
                raise ValidationError('Please enter a realistic material cost.')
        return cost

    def clean_labour_cost(self):
        cost = self.cleaned_data.get('labour_cost')
        if cost is not None:
            if cost < 0:
                raise ValidationError('Labour cost cannot be negative.')
            if cost > MAX_BUDGET:
                raise ValidationError('Please enter a realistic labour cost.')
        return cost

    def clean_additional_notes(self):
        return self.cleaned_data.get('additional_notes', '').strip()

    def clean(self):
        cleaned = super().clean()
        total = cleaned.get('estimated_total_price')
        material = cleaned.get('material_cost')
        labour = cleaned.get('labour_cost')

        if total is not None and material is not None and labour is not None:
            if material + labour > total:
                raise ValidationError(
                    'Material cost plus labour cost cannot exceed the estimated total price.'
                )
        return cleaned


class QuotationAssistantForm(forms.Form):
    """Validated input form for the transparent Smart Quotation Assistant."""

    work_description = forms.CharField(
        label='Customer Work Description',
        required=True,
        max_length=2000,
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 3,
            'placeholder': 'Review or refine the work description for cost breakdown...',
        }),
    )
    material_cost = forms.DecimalField(
        label='Estimated Material Cost',
        required=False,
        max_digits=10,
        decimal_places=2,
        initial=Decimal('0.00'),
        widget=forms.NumberInput(attrs={
            'class': 'form-control assistant-cost-input',
            'min': '0',
            'step': '0.01',
            'placeholder': '0.00',
        }),
    )
    labour_cost = forms.DecimalField(
        label='Estimated Labour Cost',
        required=False,
        max_digits=10,
        decimal_places=2,
        initial=Decimal('0.00'),
        widget=forms.NumberInput(attrs={
            'class': 'form-control assistant-cost-input',
            'min': '0',
            'step': '0.01',
            'placeholder': '0.00',
        }),
    )
    transportation_cost = forms.DecimalField(
        label='Transportation Cost',
        required=False,
        max_digits=10,
        decimal_places=2,
        initial=Decimal('0.00'),
        widget=forms.NumberInput(attrs={
            'class': 'form-control assistant-cost-input',
            'min': '0',
            'step': '0.01',
            'placeholder': '0.00',
        }),
    )
    other_expenses = forms.DecimalField(
        label='Other Expenses',
        required=False,
        max_digits=10,
        decimal_places=2,
        initial=Decimal('0.00'),
        widget=forms.NumberInput(attrs={
            'class': 'form-control assistant-cost-input',
            'min': '0',
            'step': '0.01',
            'placeholder': '0.00',
        }),
    )
    expected_completion_days = forms.IntegerField(
        label='Expected Completion Time (Days)',
        required=True,
        min_value=1,
        max_value=365,
        initial=1,
        widget=forms.NumberInput(attrs={
            'class': 'form-control',
            'min': '1',
            'max': '365',
            'placeholder': 'e.g., 3',
        }),
    )

    def _clean_cost(self, field_name, label):
        value = self.cleaned_data.get(field_name)
        if value is None:
            return Decimal('0.00')
        if value < 0:
            raise ValidationError(f'{label} cannot be negative.')
        if value > MAX_BUDGET:
            raise ValidationError(f'Please enter a realistic {label.lower()}.')
        return value

    def clean_material_cost(self):
        return self._clean_cost('material_cost', 'Material cost')

    def clean_labour_cost(self):
        return self._clean_cost('labour_cost', 'Labour cost')

    def clean_transportation_cost(self):
        return self._clean_cost('transportation_cost', 'Transportation cost')

    def clean_other_expenses(self):
        return self._clean_cost('other_expenses', 'Other expenses')

    def clean_work_description(self):
        desc = self.cleaned_data['work_description'].strip()
        if len(desc) < 5:
            raise ValidationError('Please enter at least 5 characters describing the work.')
        return desc

    def clean(self):
        cleaned = super().clean()
        if any(field in self.errors for field in (
            'material_cost', 'labour_cost', 'transportation_cost', 'other_expenses'
        )):
            return cleaned

        total = (
            cleaned.get('material_cost', Decimal('0.00'))
            + cleaned.get('labour_cost', Decimal('0.00'))
            + cleaned.get('transportation_cost', Decimal('0.00'))
            + cleaned.get('other_expenses', Decimal('0.00'))
        )
        if total <= 0:
            raise ValidationError('Please enter at least one positive cost amount so the total is greater than ₹0.')
        if total > MAX_BUDGET:
            raise ValidationError('Estimated total exceeds the allowed limit.')
        cleaned['estimated_total'] = total
        return cleaned


class ProjectUpdateForm(forms.ModelForm):
    """Form for the assigned worker to log historical progress updates with photos."""

    status = forms.ChoiceField(
        label='Project Status',
        required=True,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    progress_images = MultipleFileField(
        label='Progress Photographs',
        required=False,
    )

    class Meta:
        model = ProjectUpdate
        fields = [
            'progress_percentage',
            'work_completed',
            'current_work_description',
            'update_date',
        ]
        labels = {
            'progress_percentage': 'Progress Percentage (0–100)',
            'work_completed': 'Work Completed',
            'current_work_description': 'Current Work Description',
            'update_date': 'Update Date',
        }
        widgets = {
            'progress_percentage': forms.NumberInput(attrs={
                'class': 'form-control',
                'min': 0,
                'max': 100,
                'placeholder': 'e.g., 50',
            }),
            'work_completed': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g., Completed wiring in bedroom and kitchen',
            }),
            'current_work_description': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'Share what was completed today and what happens next...',
            }),
            'update_date': forms.DateInput(attrs={
                'class': 'form-control',
                'type': 'date',
            }),
        }

    def __init__(self, *args, project=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.project = project
        if project is not None:
            choices = project.allowed_worker_status_choices
            self.fields['status'].choices = choices
            if not self.is_bound:
                self.fields['progress_percentage'].initial = project.progress_percentage
                self.fields['update_date'].initial = timezone.localdate()
                allowed_keys = [key for key, _ in choices]
                if Project.Status.IN_PROGRESS in allowed_keys:
                    self.fields['status'].initial = Project.Status.IN_PROGRESS
                elif allowed_keys:
                    self.fields['status'].initial = allowed_keys[0]

    def clean_progress_percentage(self):
        pct = self.cleaned_data['progress_percentage']
        if pct is None or not (0 <= pct <= 100):
            raise ValidationError('Progress percentage must be between 0 and 100.')
        return pct

    def clean_work_completed(self):
        text = ' '.join(self.cleaned_data['work_completed'].split())
        if len(text) < 5:
            raise ValidationError('Please describe the work completed (at least 5 characters).')
        return text

    def clean_current_work_description(self):
        text = self.cleaned_data['current_work_description'].strip()
        if len(text) < 10:
            raise ValidationError('Please add more detail about the current work (at least 10 characters).')
        return text

    def clean_update_date(self):
        update_date = self.cleaned_data['update_date']
        if update_date and update_date > timezone.localdate():
            raise ValidationError('Update date cannot be in the future.')
        return update_date

    def clean_status(self):
        next_status = self.cleaned_data['status']
        if self.project is None or not self.project.can_worker_transition_to(next_status):
            raise ValidationError('This status transition is not allowed for the current project state.')
        return next_status

    def clean_progress_images(self):
        files = self.cleaned_data.get('progress_images', [])
        if len(files) > MAX_ADDITIONAL_IMAGES:
            raise ValidationError(f'You can upload up to {MAX_ADDITIONAL_IMAGES} progress images at once.')
        for file_obj in files:
            validate_image_file(file_obj, label=f'Image "{file_obj.name}"')
        return files

    def save(self, author=None, commit=True):
        update_obj = super().save(commit=False)
        next_status = self.cleaned_data['status']
        update_obj.project = self.project
        update_obj.author = author
        update_obj.status_at_update = next_status
        uploaded_images = self.cleaned_data.get('progress_images', [])

        if commit:
            with transaction.atomic():
                update_obj.save()
                for image_file in uploaded_images:
                    ProjectUpdateImage.objects.create(
                        project_update=update_obj,
                        image=image_file,
                    )

                now = timezone.now()
                self.project.status = next_status
                self.project.progress_percentage = update_obj.progress_percentage

                if next_status in (Project.Status.STARTED, Project.Status.IN_PROGRESS):
                    if self.project.start_date is None:
                        self.project.start_date = update_obj.update_date
                    if self.project.started_at is None:
                        self.project.started_at = now
                    if self.project.service_request.status == ServiceRequest.Status.WORKER_SELECTED:
                        self.project.service_request.status = ServiceRequest.Status.IN_PROGRESS
                        self.project.service_request.save(update_fields=['status', 'updated_at'])

                if next_status == Project.Status.READY_FOR_REVIEW:
                    if self.project.started_at is None:
                        self.project.started_at = now
                    if self.project.start_date is None:
                        self.project.start_date = update_obj.update_date
                    self.project.ready_for_review_at = now
                    self.project.progress_percentage = 100
                    update_obj.progress_percentage = 100
                    update_obj.save(update_fields=['progress_percentage'])

                self.project.save(update_fields=[
                    'status',
                    'progress_percentage',
                    'start_date',
                    'started_at',
                    'ready_for_review_at',
                    'updated_at',
                ])
        return update_obj


class ReviewForm(forms.ModelForm):
    """Server-validated 1–5 star rating and short review form."""

    rating = forms.TypedChoiceField(
        label='Star Rating',
        coerce=int,
        choices=[
            (5, '5 Stars — Excellent'),
            (4, '4 Stars — Very Good'),
            (3, '3 Stars — Good'),
            (2, '2 Stars — Fair'),
            (1, '1 Star — Needs Improvement'),
        ],
        error_messages={
            'required': 'Please select a star rating between 1 and 5.',
            'invalid_choice': 'Rating must be between 1 and 5 stars.',
        },
    )

    class Meta:
        model = Review
        fields = ['rating', 'comment']
        labels = {
            'comment': 'Your Review',
        }
        widgets = {
            'comment': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 4,
                'placeholder': 'Share your experience with the worker\'s quality, punctuality, and communication...',
            }),
        }

    def clean_rating(self):
        rating = self.cleaned_data['rating']
        if not (1 <= rating <= 5):
            raise ValidationError('Rating must be between 1 and 5 stars.')
        return rating

    def clean_comment(self):
        comment = self.cleaned_data['comment'].strip()
        if len(comment) < 10:
            raise ValidationError('Please write a short review (at least 10 characters).')
        return comment


class PaintingEstimatorForm(forms.Form):
    room_length = forms.DecimalField(
        label='Room Length (ft)',
        min_value=Decimal('0.1'),
        max_value=Decimal('500'),
        decimal_places=2,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.1', 'min': '0.1', 'placeholder': 'e.g., 14'}),
    )
    room_width = forms.DecimalField(
        label='Room Width (ft)',
        min_value=Decimal('0.1'),
        max_value=Decimal('500'),
        decimal_places=2,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.1', 'min': '0.1', 'placeholder': 'e.g., 12'}),
    )
    wall_height = forms.DecimalField(
        label='Wall Height (ft)',
        min_value=Decimal('1'),
        max_value=Decimal('50'),
        decimal_places=2,
        initial=Decimal('10'),
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.1', 'min': '1', 'placeholder': 'e.g., 10'}),
    )
    num_doors = forms.IntegerField(
        label='Number of Doors',
        min_value=0,
        max_value=50,
        initial=1,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
    )
    num_windows = forms.IntegerField(
        label='Number of Windows',
        min_value=0,
        max_value=50,
        initial=2,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
    )
    num_coats = forms.IntegerField(
        label='Number of Coats',
        min_value=1,
        max_value=5,
        initial=2,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': '1', 'max': '5'}),
    )
    coverage_rate = forms.DecimalField(
        label='Paint Coverage Rate (sq ft / litre)',
        min_value=Decimal('10'),
        max_value=Decimal('500'),
        decimal_places=1,
        initial=Decimal(str(ESTIMATOR_CONFIG['painting']['default_coverage_sqft_per_litre'])),
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '1', 'min': '10'}),
    )
    wastage_pct = forms.DecimalField(
        label='Wastage Allowance (%)',
        min_value=Decimal('0'),
        max_value=Decimal('50'),
        decimal_places=1,
        initial=Decimal(str(ESTIMATOR_CONFIG['painting']['default_wastage_pct'])),
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '1', 'min': '0', 'max': '50'}),
    )


class FlooringEstimatorForm(forms.Form):
    floor_length = forms.DecimalField(
        label='Floor Length (ft)',
        min_value=Decimal('0.1'),
        max_value=Decimal('500'),
        decimal_places=2,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.1', 'min': '0.1', 'placeholder': 'e.g., 16'}),
    )
    floor_width = forms.DecimalField(
        label='Floor Width (ft)',
        min_value=Decimal('0.1'),
        max_value=Decimal('500'),
        decimal_places=2,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.1', 'min': '0.1', 'placeholder': 'e.g., 12'}),
    )
    tile_size = forms.ChoiceField(
        label='Tile Size',
        choices=[(k, v['label']) for k, v in ESTIMATOR_CONFIG['flooring']['tile_sizes'].items()],
        initial='24x24',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    wastage_pct = forms.DecimalField(
        label='Wastage Percentage (%)',
        min_value=Decimal('0'),
        max_value=Decimal('50'),
        decimal_places=1,
        initial=Decimal(str(ESTIMATOR_CONFIG['flooring']['default_wastage_pct'])),
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '1', 'min': '0', 'max': '50'}),
    )


class ElectricalEstimatorForm(forms.Form):
    num_lights = forms.IntegerField(
        label='Number of Lights',
        min_value=0,
        max_value=500,
        initial=0,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
    )
    num_fans = forms.IntegerField(
        label='Number of Fans',
        min_value=0,
        max_value=100,
        initial=0,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
    )
    num_switches = forms.IntegerField(
        label='Number of Switches',
        min_value=0,
        max_value=500,
        initial=0,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
    )
    wiring_distance_m = forms.DecimalField(
        label='Approx. Wiring Distance (metres)',
        min_value=Decimal('0'),
        max_value=Decimal('5000'),
        decimal_places=1,
        initial=Decimal('0'),
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.5', 'min': '0'}),
    )

    def clean(self):
        cleaned = super().clean()
        if self.errors:
            return cleaned
        if (
            cleaned.get('num_lights', 0) == 0
            and cleaned.get('num_fans', 0) == 0
            and cleaned.get('num_switches', 0) == 0
            and cleaned.get('wiring_distance_m', Decimal('0')) == 0
        ):
            raise ValidationError('Please enter at least one light, fan, switch, or wiring distance.')
        return cleaned


class PlumbingEstimatorForm(forms.Form):
    num_taps = forms.IntegerField(
        label='Number of Taps',
        min_value=0,
        max_value=200,
        initial=0,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
    )
    num_bathrooms = forms.IntegerField(
        label='Number of Bathrooms',
        min_value=0,
        max_value=50,
        initial=0,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
    )
    pipe_length_m = forms.DecimalField(
        label='Approx. Pipe Length (metres)',
        min_value=Decimal('0'),
        max_value=Decimal('2000'),
        decimal_places=1,
        initial=Decimal('0'),
        widget=forms.NumberInput(attrs={'class': 'form-control', 'step': '0.5', 'min': '0'}),
    )
    other_fittings = forms.IntegerField(
        label='Number of Other Fittings',
        min_value=0,
        max_value=300,
        initial=0,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': '0'}),
    )

    def clean(self):
        cleaned = super().clean()
        if self.errors:
            return cleaned
        if (
            cleaned.get('num_taps', 0) == 0
            and cleaned.get('num_bathrooms', 0) == 0
            and cleaned.get('pipe_length_m', Decimal('0')) == 0
            and cleaned.get('other_fittings', 0) == 0
        ):
            raise ValidationError('Please enter at least one tap, bathroom, pipe length, or fitting.')
        return cleaned


class MessageForm(forms.ModelForm):
    """Server-validated text message form."""

    class Meta:
        model = Message
        fields = ['body']
        labels = {
            'body': 'Message',
        }
        widgets = {
            'body': forms.Textarea(attrs={
                'class': 'form-control chat-input',
                'rows': 2,
                'maxlength': str(Message.MAX_LENGTH),
                'placeholder': 'Type your message...',
            }),
        }

    def clean_body(self):
        body = (self.cleaned_data.get('body') or '').strip()
        if not body:
            raise ValidationError('Message cannot be empty.')
        if len(body) > Message.MAX_LENGTH:
            raise ValidationError(f'Message cannot exceed {Message.MAX_LENGTH} characters.')
        return body
