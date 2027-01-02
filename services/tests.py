import shutil
import tempfile
from datetime import timedelta
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.models import UserProfile
from workers.models import WorkerProfile

from .models import ServiceRequest, ServiceRequestImage

User = get_user_model()
TEMP_MEDIA_ROOT = tempfile.mkdtemp(prefix='karmiq_services_test_media_')


def _make_test_image(name='ref.png'):
    buffer = BytesIO()
    image = Image.new('RGB', (120, 120), color=(37, 99, 235))
    image.save(buffer, format='PNG')
    return SimpleUploadedFile(name=name, content=buffer.getvalue(), content_type='image/png')


class HomePageTests(TestCase):
    def test_homepage_loads_with_required_content(self):
        response = self.client.get(reverse('services:home'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'services/home.html')

        # Required hero heading
        self.assertContains(response, 'Where Skills Find Work')

        # Required navbar items
        for nav_item in ['Home', 'Find Workers', 'Services', 'Login', 'Register']:
            self.assertContains(response, nav_item)

        # Required service category cards
        for category in [
            'Electricians',
            'Plumbers',
            'Carpenters',
            'Painters',
            'AC Technicians',
            'Interior Designers',
        ]:
            self.assertContains(response, category)

        # Required explanation section
        self.assertContains(response, 'How KARMIQ Works')


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class ServiceRequestTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.tomorrow = timezone.localdate() + timedelta(days=2)
        self.customer_one = self._create_account(
            'Priya Nair',
            'priya.req@example.com',
            UserProfile.AccountType.CUSTOMER,
        )
        self.customer_two = self._create_account(
            'Arjun Menon',
            'arjun.req@example.com',
            UserProfile.AccountType.CUSTOMER,
        )
        self.worker = self._create_account(
            'Aarav Sharma',
            'aarav.req@example.com',
            UserProfile.AccountType.WORKER,
        )

    def _create_account(self, full_name, email, account_type):
        user = User.objects.create_user(
            username=email,
            email=email,
            password='SafeRequestPass!9',
            first_name=full_name.split(' ', 1)[0],
        )
        UserProfile.objects.create(
            user=user,
            full_name=full_name,
            phone_number='9876543210',
            account_type=account_type,
        )
        if account_type == UserProfile.AccountType.WORKER:
            WorkerProfile.objects.create(user=user, profession=WorkerProfile.Profession.PLUMBER)
        return user

    def _create_request(
        self,
        customer,
        title='Kitchen Sink Leak Repair',
        profession=WorkerProfile.Profession.PLUMBER,
        city='Bengaluru',
        locality='Indiranagar',
        status=ServiceRequest.Status.OPEN,
        budget='2500.00',
        with_image=False,
    ):
        req = ServiceRequest.objects.create(
            customer=customer,
            title=title,
            profession_required=profession,
            description='Kitchen sink pipe is leaking under the cabinet and needs replacement.',
            city=city,
            locality=locality,
            full_address='Flat 402, Green Park Apartments, 12th Main Road',
            estimated_budget=budget,
            preferred_completion_date=self.tomorrow,
            status=status,
        )
        if with_image:
            ServiceRequestImage.objects.create(
                service_request=req,
                image=_make_test_image('sink_leak.png'),
            )
        return req

    def test_customer_can_create_request_with_multiple_images(self):
        self.client.force_login(self.customer_one)
        response = self.client.post(
            reverse('services:request_create'),
            {
                'title': 'Bedroom Ceiling Fan Installation',
                'profession_required': WorkerProfile.Profession.ELECTRICIAN,
                'description': 'Need a new ceiling fan mounted and wired with a regulator switch.',
                'city': 'Bengaluru',
                'locality': 'Koramangala',
                'full_address': 'House 18, 4th Block, Near Forum Mall',
                'estimated_budget': '1500.00',
                'preferred_completion_date': self.tomorrow.isoformat(),
                'reference_images': [
                    _make_test_image('fan1.png'),
                    _make_test_image('fan2.png'),
                ],
            },
        )
        req = ServiceRequest.objects.get(title='Bedroom Ceiling Fan Installation')
        self.assertRedirects(response, reverse('services:request_detail', args=[req.pk]))
        self.assertEqual(req.customer, self.customer_one)
        self.assertEqual(req.status, ServiceRequest.Status.OPEN)
        self.assertEqual(req.images.count(), 2)
        self.assertEqual(req.quotations_count, 0)

        # Optional budget works when omitted
        no_budget_res = self.client.post(
            reverse('services:request_create'),
            {
                'title': 'Living Room Wall Repainting',
                'profession_required': WorkerProfile.Profession.PAINTER,
                'description': 'Repaint two living room walls with washable matte emulsion.',
                'city': 'Pune',
                'locality': 'Baner',
                'full_address': 'Flat 201, Sunshine Towers, Baner Road',
                'estimated_budget': '',
                'preferred_completion_date': self.tomorrow.isoformat(),
            },
        )
        req2 = ServiceRequest.objects.get(title='Living Room Wall Repainting')
        self.assertRedirects(no_budget_res, reverse('services:request_detail', args=[req2.pk]))
        self.assertIsNone(req2.estimated_budget)

    def test_invalid_request_submissions_rejected(self):
        self.client.force_login(self.customer_one)
        past_date = (timezone.localdate() - timedelta(days=2)).isoformat()
        bad_file = SimpleUploadedFile('virus.txt', b'not an image', content_type='text/plain')

        response = self.client.post(
            reverse('services:request_create'),
            {
                'title': 'Hi',
                'profession_required': WorkerProfile.Profession.PLUMBER,
                'description': 'Too short',
                'city': 'A',
                'locality': 'B',
                'full_address': '12',
                'estimated_budget': '-500',
                'preferred_completion_date': past_date,
                'reference_images': [bad_file],
            },
        )
        self.assertEqual(response.status_code, 200)
        errors = response.context['form'].errors
        for field in [
            'title',
            'description',
            'city',
            'locality',
            'full_address',
            'estimated_budget',
            'preferred_completion_date',
            'reference_images',
        ]:
            self.assertIn(field, errors)
        self.assertEqual(ServiceRequest.objects.count(), 0)

    def test_customer_dashboard_shows_only_own_requests_and_stats(self):
        own_open = self._create_request(self.customer_one, title='Own Open Job', status=ServiceRequest.Status.OPEN)
        own_done = self._create_request(self.customer_one, title='Own Completed Job', status=ServiceRequest.Status.COMPLETED)
        self._create_request(self.customer_two, title='Other Customer Secret Job')

        self.client.force_login(self.customer_one)
        res = self.client.get(reverse('services:request_list'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, own_open.title)
        self.assertContains(res, own_done.title)
        self.assertNotContains(res, 'Other Customer Secret Job')
        self.assertEqual(res.context['stats']['total'], 2)
        self.assertEqual(res.context['stats']['open'], 1)
        self.assertEqual(res.context['stats']['completed'], 1)

        # Status filter works
        filtered = self.client.get(reverse('services:request_list'), {'status': ServiceRequest.Status.COMPLETED})
        self.assertContains(filtered, own_done.title)
        self.assertNotContains(filtered, own_open.title)

        # Main customer dashboard integrates the My Service Requests summary
        cust_dash = self.client.get(reverse('accounts:customer_dashboard'))
        self.assertContains(cust_dash, 'My Service Requests')
        self.assertContains(cust_dash, 'Post a Service Request')

    def test_customer_can_edit_open_request_and_remove_image(self):
        req = self._create_request(self.customer_one, with_image=True)
        existing_img = req.images.first()
        self.client.force_login(self.customer_one)

        res = self.client.post(
            reverse('services:request_edit', args=[req.pk]),
            {
                'title': 'Updated Kitchen Pipe Replacement',
                'profession_required': WorkerProfile.Profession.PLUMBER,
                'description': 'Replace complete PVC drain pipe and install brass mixer tap.',
                'city': 'Bengaluru',
                'locality': 'Whitefield',
                'full_address': 'Flat 402, Green Park Apartments, Whitefield',
                'estimated_budget': '3200.00',
                'preferred_completion_date': self.tomorrow.isoformat(),
                'reference_images': [_make_test_image('extra.png')],
            },
        )
        self.assertRedirects(res, reverse('services:request_detail', args=[req.pk]))
        req.refresh_from_db()
        self.assertEqual(req.title, 'Updated Kitchen Pipe Replacement')
        self.assertEqual(req.locality, 'Whitefield')
        self.assertEqual(req.images.count(), 2)

        # Remove single image
        rm_res = self.client.post(
            reverse('services:request_image_delete', args=[req.pk, existing_img.pk])
        )
        self.assertRedirects(rm_res, reverse('services:request_edit', args=[req.pk]))
        self.assertEqual(req.images.count(), 1)

    def test_non_open_request_cannot_be_edited(self):
        req = self._create_request(self.customer_one, status=ServiceRequest.Status.IN_PROGRESS)
        self.client.force_login(self.customer_one)
        res = self.client.get(reverse('services:request_edit', args=[req.pk]))
        self.assertRedirects(res, reverse('services:request_detail', args=[req.pk]))

    def test_customer_can_delete_open_request_with_confirmation(self):
        req = self._create_request(self.customer_one, title='Delete Me Request')
        self.client.force_login(self.customer_one)

        confirm = self.client.get(reverse('services:request_delete', args=[req.pk]))
        self.assertEqual(confirm.status_code, 200)
        self.assertTemplateUsed(confirm, 'services/request_confirm_delete.html')
        self.assertTrue(ServiceRequest.objects.filter(pk=req.pk).exists())

        post_del = self.client.post(reverse('services:request_delete', args=[req.pk]))
        self.assertRedirects(post_del, reverse('services:request_list'))
        self.assertFalse(ServiceRequest.objects.filter(pk=req.pk).exists())

        # Completed request cannot be deleted
        done_req = self._create_request(self.customer_one, status=ServiceRequest.Status.COMPLETED)
        blocked_del = self.client.post(reverse('services:request_delete', args=[done_req.pk]))
        self.assertRedirects(blocked_del, reverse('services:request_detail', args=[done_req.pk]))
        self.assertTrue(ServiceRequest.objects.filter(pk=done_req.pk).exists())

    def test_worker_available_jobs_filters_and_address_privacy(self):
        open_plumber = self._create_request(
            self.customer_one,
            title='Open Bathroom Tap Repair',
            profession=WorkerProfile.Profession.PLUMBER,
            city='Bengaluru',
            locality='Indiranagar',
            status=ServiceRequest.Status.OPEN,
            budget='1800.00',
            with_image=True,
        )
        quoted_elec = self._create_request(
            self.customer_two,
            title='Office Switchboard Upgrade',
            profession=WorkerProfile.Profession.ELECTRICIAN,
            city='Mumbai',
            locality='Andheri',
            status=ServiceRequest.Status.QUOTATIONS_RECEIVED,
            budget=None,
        )
        self._create_request(
            self.customer_one,
            title='Already Completed Painting',
            profession=WorkerProfile.Profession.PAINTER,
            city='Bengaluru',
            status=ServiceRequest.Status.COMPLETED,
        )
        cancelled = self._create_request(
            self.customer_one,
            title='Cancelled AC Service',
            profession=WorkerProfile.Profession.AC_TECHNICIAN,
            city='Bengaluru',
            status=ServiceRequest.Status.CANCELLED,
        )

        self.client.force_login(self.worker)
        res = self.client.get(reverse('services:available_jobs'))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.context['total_count'], 2)
        self.assertContains(res, open_plumber.title)
        self.assertContains(res, quoted_elec.title)
        self.assertNotContains(res, 'Already Completed Painting')
        self.assertNotContains(res, cancelled.title)

        # Filter by profession
        res_prof = self.client.get(
            reverse('services:available_jobs'),
            {'profession': WorkerProfile.Profession.PLUMBER},
        )
        self.assertEqual(res_prof.context['total_count'], 1)
        self.assertContains(res_prof, open_plumber.title)

        # Filter by city & locality
        res_loc = self.client.get(
            reverse('services:available_jobs'),
            {'city': 'mumbai', 'locality': 'andheri'},
        )
        self.assertEqual(res_loc.context['total_count'], 1)
        self.assertContains(res_loc, quoted_elec.title)

        # Request detail hides exact street address from unassigned worker
        detail = self.client.get(reverse('services:request_detail', args=[open_plumber.pk]))
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, 'Indiranagar, Bengaluru')
        self.assertNotContains(detail, 'Flat 402, Green Park Apartments')
        self.assertNotContains(detail, reverse('services:request_edit', args=[open_plumber.pk]))

        # Closed/cancelled request detail is blocked for unassigned workers
        self.assertEqual(
            self.client.get(reverse('services:request_detail', args=[cancelled.pk])).status_code,
            403,
        )

    def test_role_based_access_and_privacy_permissions(self):
        req = self._create_request(self.customer_one, title='Private Request')

        # Unauthenticated users are redirected to login
        for url in [
            reverse('services:request_list'),
            reverse('services:request_create'),
            reverse('services:request_detail', args=[req.pk]),
            reverse('services:available_jobs'),
        ]:
            res = self.client.get(url)
            self.assertEqual(res.status_code, 302)
            self.assertIn(reverse('accounts:login'), res.url)

        # Another customer cannot view, edit, or delete customer_one's request
        self.client.force_login(self.customer_two)
        self.assertEqual(self.client.get(reverse('services:request_detail', args=[req.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('services:request_edit', args=[req.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('services:request_delete', args=[req.pk])).status_code, 403)
        # Customers cannot access worker Available Jobs page
        self.assertEqual(self.client.get(reverse('services:available_jobs')).status_code, 403)
        self.client.logout()

        # Worker cannot create, edit, or delete customer requests, or open customer dashboard
        self.client.force_login(self.worker)
        self.assertEqual(self.client.get(reverse('services:request_list')).status_code, 403)
        self.assertEqual(self.client.get(reverse('services:request_create')).status_code, 403)
        self.assertEqual(self.client.get(reverse('services:request_edit', args=[req.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('services:request_delete', args=[req.pk])).status_code, 403)

        # Owner sees full address on their own request
        self.client.force_login(self.customer_one)
        owner_detail = self.client.get(reverse('services:request_detail', args=[req.pk]))
        self.assertContains(owner_detail, 'Flat 402, Green Park Apartments')
