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


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class QuotationTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.tomorrow = timezone.localdate() + timedelta(days=3)
        self.customer_one = self._create_account(
            'Priya Nair',
            'priya.quote@example.com',
            UserProfile.AccountType.CUSTOMER,
        )
        self.customer_two = self._create_account(
            'Arjun Menon',
            'arjun.quote@example.com',
            UserProfile.AccountType.CUSTOMER,
        )
        self.worker_one = self._create_account(
            'Aarav Sharma',
            'aarav.quote@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.ELECTRICIAN,
            experience=6,
            with_picture=True,
        )
        self.worker_two = self._create_account(
            'Vikram Rao',
            'vikram.quote@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.ELECTRICIAN,
            experience=4,
        )
        self.service_request = ServiceRequest.objects.create(
            customer=self.customer_one,
            title='Complete Living Room Rewiring',
            profession_required=WorkerProfile.Profession.ELECTRICIAN,
            description='Need concealed copper wiring and new modular switchboards installed.',
            city='Bengaluru',
            locality='Indiranagar',
            full_address='Flat 301, Oak Residency, Indiranagar',
            estimated_budget='5000.00',
            preferred_completion_date=self.tomorrow,
            status=ServiceRequest.Status.OPEN,
        )

    def _create_account(self, full_name, email, account_type, profession='', experience=None, with_picture=False):
        user = User.objects.create_user(
            username=email,
            email=email,
            password='SafeQuotePass!9',
            first_name=full_name.split(' ', 1)[0],
        )
        UserProfile.objects.create(
            user=user,
            full_name=full_name,
            phone_number='9876543210',
            account_type=account_type,
        )
        if account_type == UserProfile.AccountType.WORKER:
            WorkerProfile.objects.create(
                user=user,
                profession=profession,
                years_of_experience=experience,
                profile_picture=_make_test_image('worker_pic.png') if with_picture else None,
            )
        return user

    def _create_quotation(self, worker_user, price='4500.00', days=3, status='pending'):
        from .models import Quotation
        return Quotation.objects.create(
            service_request=self.service_request,
            worker=worker_user,
            worker_profile=worker_user.worker_profile,
            estimated_total_price=price,
            expected_completion_days=days,
            proposal='I will use ISI-certified copper wiring and complete neat testing.',
            material_cost='2000.00',
            labour_cost='2500.00',
            status=status,
        )

    def test_worker_can_submit_quotation_and_syncs_request_status(self):
        from .models import Quotation
        self.client.force_login(self.worker_one)

        # Available Jobs displays Submit Quotation button
        jobs_res = self.client.get(reverse('services:available_jobs'))
        self.assertContains(jobs_res, 'Submit Quotation')
        self.assertContains(jobs_res, reverse('services:quotation_create', args=[self.service_request.pk]))

        # Submit valid quotation
        res = self.client.post(
            reverse('services:quotation_create', args=[self.service_request.pk]),
            {
                'estimated_total_price': '4800.00',
                'expected_completion_days': '4',
                'proposal': 'Complete concealed wiring with surge protection and full testing.',
                'material_cost': '2200.00',
                'labour_cost': '2600.00',
                'additional_notes': 'Includes 6-month workmanship warranty.',
            },
        )
        self.assertRedirects(res, reverse('services:my_quotations'))

        quote = Quotation.objects.get(service_request=self.service_request, worker=self.worker_one)
        self.assertEqual(quote.status, Quotation.Status.PENDING)
        self.assertEqual(str(quote.estimated_total_price), '4800.00')
        self.assertEqual(quote.expected_completion_days, 4)

        self.service_request.refresh_from_db()
        self.assertEqual(self.service_request.status, ServiceRequest.Status.QUOTATIONS_RECEIVED)
        self.assertEqual(self.service_request.quotations_count, 1)

    def test_price_timeline_and_cost_breakdown_validation(self):
        from .models import Quotation
        self.client.force_login(self.worker_one)

        bad_res = self.client.post(
            reverse('services:quotation_create', args=[self.service_request.pk]),
            {
                'estimated_total_price': '-100',
                'expected_completion_days': '0',
                'proposal': 'Too short',
                'material_cost': '-50',
                'labour_cost': '100',
            },
        )
        self.assertEqual(bad_res.status_code, 200)
        errors = bad_res.context['form'].errors
        self.assertIn('estimated_total_price', errors)
        self.assertIn('expected_completion_days', errors)
        self.assertIn('proposal', errors)
        self.assertIn('material_cost', errors)

        # Material + labour exceeding total price rejected
        mismatch_res = self.client.post(
            reverse('services:quotation_create', args=[self.service_request.pk]),
            {
                'estimated_total_price': '1000',
                'expected_completion_days': '2',
                'proposal': 'Valid proposal text describing the complete work plan.',
                'material_cost': '700',
                'labour_cost': '500',
            },
        )
        self.assertEqual(mismatch_res.status_code, 200)
        self.assertContains(
            mismatch_res,
            'Material cost plus labour cost cannot exceed the estimated total price.',
        )
        self.assertEqual(Quotation.objects.count(), 0)

    def test_duplicate_active_quotation_prevented_by_view_and_db(self):
        from django.db import IntegrityError
        from .models import Quotation

        existing = self._create_quotation(self.worker_one)
        self.client.force_login(self.worker_one)

        # View redirects to edit existing pending quotation
        res = self.client.get(reverse('services:quotation_create', args=[self.service_request.pk]))
        self.assertRedirects(res, reverse('services:quotation_edit', args=[existing.pk]))

        # Database constraint also enforces uniqueness
        with self.assertRaises(IntegrityError):
            Quotation.objects.create(
                service_request=self.service_request,
                worker=self.worker_one,
                worker_profile=self.worker_one.worker_profile,
                estimated_total_price='5200.00',
                expected_completion_days=2,
                proposal='Duplicate active quotation attempt.',
                status=Quotation.Status.PENDING,
            )

    def test_worker_dashboard_edit_and_withdraw_quotation(self):
        from .models import Quotation
        quote = self._create_quotation(self.worker_one)
        self.service_request.status = ServiceRequest.Status.QUOTATIONS_RECEIVED
        self.service_request.save(update_fields=['status'])

        self.client.force_login(self.worker_one)
        dash = self.client.get(reverse('services:my_quotations'))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, self.service_request.title)
        self.assertContains(dash, '4500.00')
        self.assertContains(dash, 'Pending')

        # Edit pending quotation
        edit_res = self.client.post(
            reverse('services:quotation_edit', args=[quote.pk]),
            {
                'estimated_total_price': '4200.00',
                'expected_completion_days': '2',
                'proposal': 'Updated competitive proposal with 2-day turnaround.',
                'material_cost': '2000.00',
                'labour_cost': '2200.00',
            },
        )
        self.assertRedirects(edit_res, reverse('services:my_quotations'))
        quote.refresh_from_db()
        self.assertEqual(str(quote.estimated_total_price), '4200.00')
        self.assertEqual(quote.expected_completion_days, 2)

        # Withdraw pending quotation -> reverts request back to Open
        withdraw_res = self.client.post(reverse('services:quotation_withdraw', args=[quote.pk]))
        self.assertRedirects(withdraw_res, reverse('services:my_quotations'))
        quote.refresh_from_db()
        self.service_request.refresh_from_db()
        self.assertEqual(quote.status, Quotation.Status.WITHDRAWN)
        self.assertEqual(self.service_request.status, ServiceRequest.Status.OPEN)
        self.assertEqual(self.service_request.quotations_count, 0)

        # Withdrawn quotation can no longer be edited
        blocked_edit = self.client.get(reverse('services:quotation_edit', args=[quote.pk]))
        self.assertRedirects(blocked_edit, reverse('services:my_quotations'))

    def test_customer_receives_quotations_and_accepts_one(self):
        from .models import Quotation
        q1 = self._create_quotation(self.worker_one, price='4500.00', days=3)
        q2 = self._create_quotation(self.worker_two, price='4900.00', days=2)
        self.service_request.status = ServiceRequest.Status.QUOTATIONS_RECEIVED
        self.service_request.save(update_fields=['status'])

        self.client.force_login(self.customer_one)

        # Customer dashboard shows Received Quotations with worker profile info & links
        dash = self.client.get(reverse('accounts:customer_dashboard'))
        self.assertContains(dash, 'Received Quotations')
        self.assertContains(dash, 'Aarav Sharma')
        self.assertContains(dash, 'Vikram Rao')
        self.assertContains(dash, self.worker_one.worker_profile.profile_picture.url)
        self.assertContains(dash, '6 yr')
        self.assertContains(dash, reverse('workers:profile_detail', args=[self.worker_one.worker_profile.pk]))

        # Request detail shows both quotations
        detail = self.client.get(reverse('services:request_detail', args=[self.service_request.pk]))
        self.assertContains(detail, '4500.00')
        self.assertContains(detail, '4900.00')

        # Accept q1 -> q1 Accepted, q2 auto-Rejected, request becomes Worker Selected
        accept_res = self.client.post(
            reverse('services:quotation_update_status', args=[q1.pk]),
            {'action': 'accept'},
        )
        self.assertRedirects(accept_res, reverse('services:request_detail', args=[self.service_request.pk]))

        q1.refresh_from_db()
        q2.refresh_from_db()
        self.service_request.refresh_from_db()
        self.assertEqual(q1.status, Quotation.Status.ACCEPTED)
        self.assertEqual(q2.status, Quotation.Status.REJECTED)
        self.assertEqual(self.service_request.status, ServiceRequest.Status.WORKER_SELECTED)
        self.assertEqual(self.service_request.selected_worker, self.worker_one.worker_profile)

    def test_quotation_security_and_role_permissions(self):
        quote = self._create_quotation(self.worker_one)

        # Worker cannot quote their own service request
        own_req = ServiceRequest.objects.create(
            customer=self.worker_one,
            title='My Own Request Edge Case',
            profession_required=WorkerProfile.Profession.ELECTRICIAN,
            description='Edge case where a worker owns a service request.',
            city='Bengaluru',
            locality='HSR',
            full_address='House 1, HSR',
            preferred_completion_date=self.tomorrow,
            status=ServiceRequest.Status.OPEN,
        )
        self.client.force_login(self.worker_one)
        self.assertEqual(
            self.client.get(reverse('services:quotation_create', args=[own_req.pk])).status_code,
            403,
        )
        # Worker cannot accept/reject quotations
        self.assertEqual(
            self.client.post(
                reverse('services:quotation_update_status', args=[quote.pk]),
                {'action': 'accept'},
            ).status_code,
            403,
        )
        self.client.logout()

        # Worker two cannot edit or withdraw Worker one's quotation
        self.client.force_login(self.worker_two)
        self.assertEqual(self.client.get(reverse('services:quotation_edit', args=[quote.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('services:quotation_withdraw', args=[quote.pk])).status_code, 403)
        self.client.logout()

        # Customers cannot submit, edit, or withdraw worker quotations
        self.client.force_login(self.customer_one)
        self.assertEqual(self.client.get(reverse('services:quotation_create', args=[self.service_request.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('services:my_quotations')).status_code, 403)
        self.assertEqual(self.client.get(reverse('services:quotation_edit', args=[quote.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('services:quotation_withdraw', args=[quote.pk])).status_code, 403)
        self.client.logout()

        # Another customer cannot view or update status on customer_one's quotations
        self.client.force_login(self.customer_two)
        c2_dash = self.client.get(reverse('accounts:customer_dashboard'))
        self.assertNotContains(c2_dash, 'Aarav Sharma')
        self.assertEqual(
            self.client.post(
                reverse('services:quotation_update_status', args=[quote.pk]),
                {'action': 'accept'},
            ).status_code,
            403,
        )


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class QuotationComparisonAndNotificationTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        from .models import Quotation
        self.tomorrow = timezone.localdate() + timedelta(days=5)
        self.customer = self._create_account(
            'Priya Nair',
            'priya.cmp@example.com',
            UserProfile.AccountType.CUSTOMER,
        )
        self.other_customer = self._create_account(
            'Arjun Menon',
            'arjun.cmp@example.com',
            UserProfile.AccountType.CUSTOMER,
        )
        self.worker_fast = self._create_account(
            'Fast Worker',
            'fast.cmp@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.PLUMBER,
            experience=5,
            skills='Pipe Fitting, Leak Repair',
        )
        self.worker_cheap = self._create_account(
            'Budget Worker',
            'cheap.cmp@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.PLUMBER,
            experience=3,
            skills='Tap Repair, Bathroom Fittings',
        )
        self.worker_withdrawn = self._create_account(
            'Withdrawn Worker',
            'withdrawn.cmp@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.PLUMBER,
            experience=8,
        )

        self.service_request = ServiceRequest.objects.create(
            customer=self.customer,
            title='Bathroom Pipe Replacement',
            profession_required=WorkerProfile.Profession.PLUMBER,
            description='Replace leaking bathroom water supply line and install new mixer.',
            city='Bengaluru',
            locality='Indiranagar',
            full_address='Flat 12, Maple Grove, Indiranagar',
            estimated_budget='5000.00',
            preferred_completion_date=self.tomorrow,
            status=ServiceRequest.Status.QUOTATIONS_RECEIVED,
        )

        self.q_fast = Quotation.objects.create(
            service_request=self.service_request,
            worker=self.worker_fast,
            worker_profile=self.worker_fast.worker_profile,
            estimated_total_price='4800.00',
            expected_completion_days=2,
            proposal='Express two-day completion with premium CPVC pipes.',
            material_cost='2300.00',
            labour_cost='2500.00',
            additional_notes='1-year leak warranty.',
            status=Quotation.Status.PENDING,
        )
        self.q_cheap = Quotation.objects.create(
            service_request=self.service_request,
            worker=self.worker_cheap,
            worker_profile=self.worker_cheap.worker_profile,
            estimated_total_price='3600.00',
            expected_completion_days=5,
            proposal='Affordable thorough repair covering pipes and sealant.',
            material_cost='1600.00',
            labour_cost='2000.00',
            status=Quotation.Status.PENDING,
        )
        self.q_withdrawn = Quotation.objects.create(
            service_request=self.service_request,
            worker=self.worker_withdrawn,
            worker_profile=self.worker_withdrawn.worker_profile,
            estimated_total_price='3000.00',
            expected_completion_days=1,
            proposal='Withdrawn quote should not appear in comparison.',
            status=Quotation.Status.WITHDRAWN,
        )

    def _create_account(self, full_name, email, account_type, profession='', experience=None, skills=''):
        user = User.objects.create_user(
            username=email,
            email=email,
            password='SafeComparePass!9',
            first_name=full_name.split(' ', 1)[0],
        )
        UserProfile.objects.create(
            user=user,
            full_name=full_name,
            phone_number='9876543210',
            account_type=account_type,
        )
        if account_type == UserProfile.AccountType.WORKER:
            WorkerProfile.objects.create(
                user=user,
                profession=profession,
                years_of_experience=experience,
                skills=skills,
            )
        return user

    def test_compare_quotations_displays_details_and_sorts(self):
        self.client.force_login(self.customer)
        url = reverse('services:compare_quotations', args=[self.service_request.pk])

        # Default sort: lowest price first (3600 before 4800); withdrawn excluded
        res_price = self.client.get(url, {'sort': 'price'})
        self.assertEqual(res_price.status_code, 200)
        self.assertEqual(list(res_price.context['quotations']), [self.q_cheap, self.q_fast])
        self.assertContains(res_price, 'Budget Worker')
        self.assertContains(res_price, 'Fast Worker')
        self.assertContains(res_price, 'Pipe Fitting')
        self.assertContains(res_price, '1-year leak warranty.')
        self.assertContains(res_price, 'View Portfolio')
        self.assertContains(res_price, f'{reverse("workers:profile_detail", args=[self.worker_fast.worker_profile.pk])}#portfolio')
        self.assertNotContains(res_price, 'Withdrawn Worker')

        # Sort by shortest completion time (2 days before 5 days)
        res_time = self.client.get(url, {'sort': 'time'})
        self.assertEqual(res_time.status_code, 200)
        self.assertEqual(list(res_time.context['quotations']), [self.q_fast, self.q_cheap])

    def test_accept_quotation_creates_notifications_and_blocks_duplicates(self):
        from accounts.models import Notification
        from .models import Quotation

        self.client.force_login(self.customer)

        # Accepting a withdrawn quotation is blocked
        self.client.post(
            reverse('services:quotation_update_status', args=[self.q_withdrawn.pk]),
            {'action': 'accept', 'next': 'compare'},
        )
        self.q_withdrawn.refresh_from_db()
        self.assertEqual(self.q_withdrawn.status, Quotation.Status.WITHDRAWN)

        # Accept the fastest quotation
        res = self.client.post(
            reverse('services:quotation_update_status', args=[self.q_fast.pk]),
            {'action': 'accept', 'next': 'compare'},
        )
        self.assertRedirects(res, reverse('services:compare_quotations', args=[self.service_request.pk]))

        self.q_fast.refresh_from_db()
        self.q_cheap.refresh_from_db()
        self.service_request.refresh_from_db()
        self.assertEqual(self.q_fast.status, Quotation.Status.ACCEPTED)
        self.assertEqual(self.q_cheap.status, Quotation.Status.REJECTED)
        self.assertEqual(self.service_request.status, ServiceRequest.Status.WORKER_SELECTED)
        self.assertEqual(self.service_request.selected_worker, self.worker_fast.worker_profile)

        # Attempt to accept the now-rejected second quotation -> stays Rejected
        self.client.post(
            reverse('services:quotation_update_status', args=[self.q_cheap.pk]),
            {'action': 'accept', 'next': 'compare'},
        )
        self.q_cheap.refresh_from_db()
        self.assertEqual(self.q_cheap.status, Quotation.Status.REJECTED)
        self.assertEqual(
            self.service_request.quotations.filter(status=Quotation.Status.ACCEPTED).count(),
            1,
        )

        # Notifications created for selected worker, rejected worker, and customer
        self.assertEqual(
            Notification.objects.filter(
                recipient=self.worker_fast,
                title='Quotation Accepted — Project Assigned',
            ).count(),
            1,
        )
        self.assertEqual(
            Notification.objects.filter(recipient=self.worker_cheap, title='Quotation Not Selected').count(),
            1,
        )
        self.assertEqual(
            Notification.objects.filter(
                recipient=self.customer,
                title='Worker Selected — Project Created',
            ).count(),
            1,
        )

        # Customer dashboard shows Accepted Quotation & Selected Worker Details
        cust_dash = self.client.get(reverse('accounts:customer_dashboard'))
        self.assertContains(cust_dash, 'Accepted Quotations')
        self.assertContains(cust_dash, 'Fast Worker')

        # Worker dashboard shows all 4 quotation status buckets and request status
        self.client.force_login(self.worker_fast)
        w_dash = self.client.get(reverse('accounts:worker_dashboard'))
        self.assertContains(w_dash, 'My Quotations Overview')
        self.assertContains(w_dash, 'Worker Selected')
        self.assertEqual(w_dash.context['quotation_stats']['accepted'], 1)
        self.assertEqual(w_dash.context['unread_notifications_count'], 1)

        # Marking notifications read works cleanly
        notif = Notification.objects.get(recipient=self.worker_fast)
        self.client.post(reverse('accounts:notification_mark_read', args=[notif.pk]))
        notif.refresh_from_db()
        self.assertTrue(notif.is_read)

    def test_reject_individual_quotation_notifies_worker(self):
        from accounts.models import Notification
        from .models import Quotation

        self.client.force_login(self.customer)
        self.client.post(
            reverse('services:quotation_update_status', args=[self.q_cheap.pk]),
            {'action': 'reject', 'next': 'compare'},
        )
        self.q_cheap.refresh_from_db()
        self.q_fast.refresh_from_db()
        self.assertEqual(self.q_cheap.status, Quotation.Status.REJECTED)
        self.assertEqual(self.q_fast.status, Quotation.Status.PENDING)
        self.assertTrue(
            Notification.objects.filter(recipient=self.worker_cheap, title='Quotation Rejected').exists()
        )

    def test_compare_and_status_permissions_strictly_enforced(self):
        compare_url = reverse('services:compare_quotations', args=[self.service_request.pk])

        # Unauthenticated redirects to login
        res = self.client.get(compare_url)
        self.assertEqual(res.status_code, 302)
        self.assertIn(reverse('accounts:login'), res.url)

        # Other customer blocked from comparing or accepting
        self.client.force_login(self.other_customer)
        self.assertEqual(self.client.get(compare_url).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse('services:quotation_update_status', args=[self.q_fast.pk]),
                {'action': 'accept'},
            ).status_code,
            403,
        )
        self.client.logout()

        # Worker blocked from comparing or accepting their own quotation
        self.client.force_login(self.worker_fast)
        self.assertEqual(self.client.get(compare_url).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse('services:quotation_update_status', args=[self.q_fast.pk]),
                {'action': 'accept'},
            ).status_code,
            403,
        )


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class ProjectTrackingTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        from .models import Quotation
        self.future_date = timezone.localdate() + timedelta(days=7)
        self.customer = self._create_account(
            'Priya Nair',
            'priya.proj@example.com',
            UserProfile.AccountType.CUSTOMER,
        )
        self.other_customer = self._create_account(
            'Arjun Menon',
            'arjun.proj@example.com',
            UserProfile.AccountType.CUSTOMER,
        )
        self.worker = self._create_account(
            'Aarav Sharma',
            'aarav.proj@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.ELECTRICIAN,
        )
        self.other_worker = self._create_account(
            'Vikram Rao',
            'vikram.proj@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.ELECTRICIAN,
        )
        self.service_request = ServiceRequest.objects.create(
            customer=self.customer,
            title='Complete Office Wiring',
            profession_required=WorkerProfile.Profession.ELECTRICIAN,
            description='Full rewiring for small office with circuit breaker panel.',
            city='Bengaluru',
            locality='Indiranagar',
            full_address='Suite 204, Tech Park, Indiranagar',
            estimated_budget='12000.00',
            preferred_completion_date=self.future_date,
            status=ServiceRequest.Status.QUOTATIONS_RECEIVED,
        )
        self.quotation = Quotation.objects.create(
            service_request=self.service_request,
            worker=self.worker,
            worker_profile=self.worker.worker_profile,
            estimated_total_price='11000.00',
            expected_completion_days=5,
            proposal='Commercial-grade wiring with safety earthing and testing.',
            status=Quotation.Status.PENDING,
        )

    def _create_account(self, full_name, email, account_type, profession=''):
        user = User.objects.create_user(
            username=email,
            email=email,
            password='SafeProjectPass!9',
            first_name=full_name.split(' ', 1)[0],
        )
        UserProfile.objects.create(
            user=user,
            full_name=full_name,
            phone_number='9876543210',
            account_type=account_type,
        )
        if account_type == UserProfile.AccountType.WORKER:
            WorkerProfile.objects.create(user=user, profession=profession)
        return user

    def _accept_and_get_project(self):
        from .models import Project
        self.client.force_login(self.customer)
        self.client.post(
            reverse('services:quotation_update_status', args=[self.quotation.pk]),
            {'action': 'accept'},
        )
        return Project.objects.get(accepted_quotation=self.quotation)

    def test_project_created_on_quotation_acceptance_and_duplicates_prevented(self):
        from django.db import IntegrityError
        from .models import Project

        project = self._accept_and_get_project()
        self.assertEqual(project.customer, self.customer)
        self.assertEqual(project.worker, self.worker)
        self.assertEqual(project.service_request, self.service_request)
        self.assertEqual(project.accepted_quotation, self.quotation)
        self.assertEqual(project.title, 'Complete Office Wiring')
        self.assertEqual(project.status, Project.Status.NOT_STARTED)
        self.assertEqual(project.progress_percentage, 0)
        self.assertEqual(
            project.expected_completion_date,
            timezone.localdate() + timedelta(days=5),
        )

        # DB OneToOne constraint blocks duplicate projects for same quotation
        with self.assertRaises(IntegrityError):
            Project.objects.create(
                customer=self.customer,
                worker=self.worker,
                worker_profile=self.worker.worker_profile,
                service_request=self.service_request,
                accepted_quotation=self.quotation,
                title='Duplicate Attempt',
                expected_completion_date=self.future_date,
            )

    def test_full_worker_progress_history_review_and_customer_completion(self):
        from accounts.models import Notification
        from .models import Project

        project = self._accept_and_get_project()
        today = timezone.localdate().isoformat()

        # Worker dashboard My Projects lists assigned project
        self.client.force_login(self.worker)
        w_list = self.client.get(reverse('services:project_list'))
        self.assertEqual(w_list.status_code, 200)
        self.assertContains(w_list, project.title)

        # Start project
        start_res = self.client.post(reverse('services:project_start', args=[project.pk]))
        self.assertRedirects(start_res, reverse('services:project_detail', args=[project.pk]))
        project.refresh_from_db()
        self.service_request.refresh_from_db()
        self.assertEqual(project.status, Project.Status.STARTED)
        self.assertEqual(self.service_request.status, ServiceRequest.Status.IN_PROGRESS)
        self.assertIsNotNone(project.started_at)

        # Log first progress update with photo
        u1 = self.client.post(
            reverse('services:project_add_update', args=[project.pk]),
            {
                'status': Project.Status.IN_PROGRESS,
                'progress_percentage': '40',
                'update_date': today,
                'work_completed': 'Conduits laid across office walls',
                'current_work_description': 'Completed wall chasing and PVC conduit installation.',
                'progress_images': [_make_test_image('step1.png')],
            },
        )
        self.assertRedirects(u1, reverse('services:project_detail', args=[project.pk]))

        # Log second progress update (preserves first update!)
        u2 = self.client.post(
            reverse('services:project_add_update', args=[project.pk]),
            {
                'status': Project.Status.IN_PROGRESS,
                'progress_percentage': '80',
                'update_date': today,
                'work_completed': 'Wiring pulled and panel mounted',
                'current_work_description': 'Pulled copper wiring and mounted MCB distribution board.',
                'progress_images': [_make_test_image('step2.png')],
            },
        )
        self.assertRedirects(u2, reverse('services:project_detail', args=[project.pk]))
        project.refresh_from_db()
        self.assertEqual(project.progress_percentage, 80)
        self.assertEqual(project.updates.count(), 2)

        # Mark Ready for Review
        review_res = self.client.post(
            reverse('services:project_mark_ready_for_review', args=[project.pk])
        )
        self.assertRedirects(review_res, reverse('services:project_detail', args=[project.pk]))
        project.refresh_from_db()
        self.assertEqual(project.status, Project.Status.READY_FOR_REVIEW)
        self.assertEqual(project.progress_percentage, 100)
        self.assertFalse(project.customer_confirmed)

        # Worker CANNOT confirm completion themselves
        self.assertEqual(
            self.client.post(reverse('services:project_confirm_completion', args=[project.pk])).status_code,
            403,
        )

        # Customer reviews updates, photos, timeline, and confirms completion
        self.client.force_login(self.customer)
        detail = self.client.get(reverse('services:project_detail', args=[project.pk]))
        self.assertContains(detail, 'Conduits laid across office walls')
        self.assertContains(detail, 'Wiring pulled and panel mounted')
        self.assertContains(detail, 'Marked Ready for Review')
        self.assertContains(detail, 'Confirm Completion')

        confirm_res = self.client.post(
            reverse('services:project_confirm_completion', args=[project.pk])
        )
        self.assertRedirects(confirm_res, reverse('services:project_detail', args=[project.pk]))
        project.refresh_from_db()
        self.service_request.refresh_from_db()
        self.assertEqual(project.status, Project.Status.COMPLETED)
        self.assertTrue(project.customer_confirmed)
        self.assertIsNotNone(project.completed_at)
        self.assertEqual(self.service_request.status, ServiceRequest.Status.COMPLETED)
        self.assertTrue(
            Notification.objects.filter(
                recipient=self.worker,
                title='Project Completed & Confirmed',
            ).exists()
        )

    def test_invalid_status_transitions_and_form_validation(self):
        from .models import Project

        project = self._accept_and_get_project()
        self.client.force_login(self.worker)

        # Customer cannot confirm completion while project is Not Started
        self.client.force_login(self.customer)
        self.client.post(reverse('services:project_confirm_completion', args=[project.pk]))
        project.refresh_from_db()
        self.assertEqual(project.status, Project.Status.NOT_STARTED)

        # Worker cannot jump directly to COMPLETED or upload invalid image / >100%
        self.client.force_login(self.worker)
        bad_file = SimpleUploadedFile('bad.txt', b'not image', content_type='text/plain')
        future_date = (timezone.localdate() + timedelta(days=2)).isoformat()
        res = self.client.post(
            reverse('services:project_add_update', args=[project.pk]),
            {
                'status': Project.Status.COMPLETED,
                'progress_percentage': '150',
                'update_date': future_date,
                'work_completed': 'Done',
                'current_work_description': 'Short',
                'progress_images': [bad_file],
            },
        )
        self.assertEqual(res.status_code, 200)
        errors = res.context['form'].errors
        self.assertIn('status', errors)
        self.assertIn('progress_percentage', errors)
        self.assertIn('update_date', errors)
        self.assertIn('progress_images', errors)
        self.assertEqual(project.updates.count(), 0)

        # Worker cannot mark Ready for Review directly from Not Started
        self.client.post(reverse('services:project_mark_ready_for_review', args=[project.pk]))
        project.refresh_from_db()
        self.assertEqual(project.status, Project.Status.NOT_STARTED)

    def test_project_permissions_strictly_enforced(self):
        project = self._accept_and_get_project()
        self.client.logout()

        # Unauthenticated redirects to login
        res = self.client.get(reverse('services:project_detail', args=[project.pk]))
        self.assertEqual(res.status_code, 302)
        self.assertIn(reverse('accounts:login'), res.url)

        # Other worker blocked from viewing or updating
        self.client.force_login(self.other_worker)
        self.assertEqual(self.client.get(reverse('services:project_detail', args=[project.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('services:project_start', args=[project.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('services:project_add_update', args=[project.pk])).status_code, 403)
        self.client.logout()

        # Other customer blocked from viewing or confirming completion
        self.client.force_login(self.other_customer)
        self.assertEqual(self.client.get(reverse('services:project_detail', args=[project.pk])).status_code, 403)
        self.assertEqual(
            self.client.post(reverse('services:project_confirm_completion', args=[project.pk])).status_code,
            403,
        )
        self.client.logout()

        # Owning customer cannot post worker progress updates
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse('services:project_add_update', args=[project.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('services:project_start', args=[project.pk])).status_code, 403)


class ReviewAndRatingTests(TestCase):
    def setUp(self):
        from .models import Project, Quotation
        self.future_date = timezone.localdate() + timedelta(days=5)
        self.customer_one = self._create_account(
            'Priya Nair',
            'priya.rev@example.com',
            UserProfile.AccountType.CUSTOMER,
        )
        self.customer_two = self._create_account(
            'Arjun Menon',
            'arjun.rev@example.com',
            UserProfile.AccountType.CUSTOMER,
        )
        self.worker = self._create_account(
            'Aarav Sharma',
            'aarav.rev@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.CARPENTER,
        )
        self.completed_project_1 = self._create_project(
            self.customer_one,
            'Custom Bookshelf Build',
            Project.Status.COMPLETED,
        )
        self.completed_project_2 = self._create_project(
            self.customer_two,
            'Bedroom Wardrobe Repair',
            Project.Status.COMPLETED,
        )
        self.incomplete_project = self._create_project(
            self.customer_one,
            'Ongoing Kitchen Cabinet',
            Project.Status.IN_PROGRESS,
        )

    def _create_account(self, full_name, email, account_type, profession=''):
        user = User.objects.create_user(
            username=email,
            email=email,
            password='SafeReviewPass!9',
            first_name=full_name.split(' ', 1)[0],
        )
        UserProfile.objects.create(
            user=user,
            full_name=full_name,
            phone_number='9876543210',
            account_type=account_type,
        )
        if account_type == UserProfile.AccountType.WORKER:
            WorkerProfile.objects.create(user=user, profession=profession)
        return user

    def _create_project(self, customer, title, status):
        from .models import Project, Quotation
        sr = ServiceRequest.objects.create(
            customer=customer,
            title=title,
            profession_required=WorkerProfile.Profession.CARPENTER,
            description='Woodwork request created for review testing.',
            city='Bengaluru',
            locality='Koramangala',
            full_address='House 10, 5th Block',
            preferred_completion_date=self.future_date,
            status=ServiceRequest.Status.COMPLETED if status == Project.Status.COMPLETED else ServiceRequest.Status.IN_PROGRESS,
        )
        q = Quotation.objects.create(
            service_request=sr,
            worker=self.worker,
            worker_profile=self.worker.worker_profile,
            estimated_total_price='5000.00',
            expected_completion_days=4,
            proposal='Clean carpentry work with quality plywood finish.',
            status=Quotation.Status.ACCEPTED,
        )
        return Project.objects.create(
            customer=customer,
            worker=self.worker,
            worker_profile=self.worker.worker_profile,
            service_request=sr,
            accepted_quotation=q,
            title=title,
            status=status,
            progress_percentage=100 if status == Project.Status.COMPLETED else 50,
            customer_confirmed=(status == Project.Status.COMPLETED),
            expected_completion_date=self.future_date,
        )

    def test_customer_can_review_completed_project_and_updates_average(self):
        from accounts.models import Notification
        from .models import Review

        # Customer 1 reviews completed_project_1 with 5 stars
        self.client.force_login(self.customer_one)
        dash_before = self.client.get(reverse('accounts:customer_dashboard'))
        self.assertContains(dash_before, 'Ready for Your Review')
        self.assertContains(dash_before, 'Custom Bookshelf Build')

        # My Projects page shows Rate & Review button on unreviewed completed project
        list_before = self.client.get(reverse('services:project_list'))
        self.assertContains(list_before, reverse('services:review_create', args=[self.completed_project_1.pk]))
        self.assertContains(list_before, 'Rate &amp; Review')
        # Incomplete project does NOT expose a review link
        self.assertNotContains(list_before, reverse('services:review_create', args=[self.incomplete_project.pk]))

        # Project detail page shows Write a Review button on completed project
        detail_before = self.client.get(reverse('services:project_detail', args=[self.completed_project_1.pk]))
        self.assertContains(detail_before, reverse('services:review_create', args=[self.completed_project_1.pk]))

        res1 = self.client.post(
            reverse('services:review_create', args=[self.completed_project_1.pk]),
            {'rating': '5', 'comment': 'Excellent craftsmanship and delivered right on time!'},
        )
        self.assertRedirects(res1, reverse('services:project_detail', args=[self.completed_project_1.pk]))
        # After submitting, My Projects switches button to Edit Review
        rev1 = Review.objects.get(project=self.completed_project_1)
        list_after = self.client.get(reverse('services:project_list'))
        self.assertContains(list_after, reverse('services:review_edit', args=[rev1.pk]))
        self.assertNotContains(list_after, reverse('services:review_create', args=[self.completed_project_1.pk]))
        self.assertEqual(self.worker.worker_profile.average_rating, 5.0)
        self.assertEqual(self.worker.worker_profile.total_reviews, 1)
        self.assertTrue(
            Notification.objects.filter(recipient=self.worker, title='New Review Received').exists()
        )

        # Customer 2 reviews completed_project_2 with 3 stars -> avg becomes 4.0
        self.client.force_login(self.customer_two)
        self.client.post(
            reverse('services:review_create', args=[self.completed_project_2.pk]),
            {'rating': '3', 'comment': 'Decent work overall though finishing took extra time.'},
        )
        self.assertEqual(self.worker.worker_profile.average_rating, 4.0)
        self.assertEqual(self.worker.worker_profile.total_reviews, 2)

        # Customer 2 edits review from 3 -> 4 -> avg updates automatically to 4.5
        rev2 = Review.objects.get(project=self.completed_project_2)
        edit_res = self.client.post(
            reverse('services:review_edit', args=[rev2.pk]),
            {'rating': '4', 'comment': 'Very happy after final adjustment and clean-up.'},
        )
        self.assertRedirects(edit_res, reverse('services:project_detail', args=[self.completed_project_2.pk]))
        self.assertEqual(self.worker.worker_profile.average_rating, 4.5)
        self.assertEqual(self.worker.worker_profile.total_reviews, 2)

        # Worker dashboard My Reviews & public profile show updated average & feedback
        self.client.force_login(self.worker)
        w_dash = self.client.get(reverse('accounts:worker_dashboard'))
        self.assertContains(w_dash, 'My Reviews')
        self.assertContains(w_dash, '4.5')
        self.assertContains(w_dash, 'Excellent craftsmanship')

        profile = self.client.get(reverse('workers:profile_detail', args=[self.worker.worker_profile.pk]))
        self.assertContains(profile, 'Reviews &amp; Ratings')
        self.assertContains(profile, '4.5')
        self.assertContains(profile, '2 reviews')

    def test_cannot_review_incomplete_project_or_invalid_rating(self):
        from .models import Review

        self.client.force_login(self.customer_one)
        # Incomplete project redirects with warning
        inc_res = self.client.get(
            reverse('services:review_create', args=[self.incomplete_project.pk])
        )
        self.assertRedirects(inc_res, reverse('services:project_detail', args=[self.incomplete_project.pk]))
        self.assertEqual(Review.objects.count(), 0)

        # Out-of-range rating & short comment rejected server-side
        bad_res = self.client.post(
            reverse('services:review_create', args=[self.completed_project_1.pk]),
            {'rating': '6', 'comment': 'Good'},
        )
        self.assertEqual(bad_res.status_code, 200)
        self.assertIn('rating', bad_res.context['form'].errors)
        self.assertIn('comment', bad_res.context['form'].errors)
        self.assertEqual(Review.objects.count(), 0)

    def test_duplicate_reviews_and_unauthorized_access_blocked(self):
        from django.db import IntegrityError
        from .models import Review

        review = Review.objects.create(
            project=self.completed_project_1,
            customer=self.customer_one,
            worker=self.worker,
            worker_profile=self.worker.worker_profile,
            rating=5,
            comment='Super clean work and very polite professional.',
        )

        # Duplicate review via view redirects to edit
        self.client.force_login(self.customer_one)
        dup_res = self.client.get(
            reverse('services:review_create', args=[self.completed_project_1.pk])
        )
        self.assertRedirects(dup_res, reverse('services:review_edit', args=[review.pk]))

        # Duplicate review at DB level raises IntegrityError (OneToOneField)
        from django.db import transaction
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Review.objects.create(
                    project=self.completed_project_1,
                    customer=self.customer_one,
                    worker=self.worker,
                    worker_profile=self.worker.worker_profile,
                    rating=4,
                    comment='Trying to insert a duplicate review row.',
                )

        # Another customer cannot review or edit customer_one's review
        self.client.force_login(self.customer_two)
        self.assertEqual(
            self.client.get(reverse('services:review_create', args=[self.completed_project_1.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse('services:review_edit', args=[review.pk])).status_code,
            403,
        )

        # Worker cannot review themselves or edit customer's review
        self.client.force_login(self.worker)
        self.assertEqual(
            self.client.get(reverse('services:review_create', args=[self.completed_project_1.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse('services:review_edit', args=[review.pk])).status_code,
            403,
        )


class SmartQuotationAssistantTests(TestCase):
    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone

        self.future_date = timezone.localdate() + timedelta(days=5)
        self.customer = self._create_account('Priya Nair', 'priya.asst@example.com', UserProfile.AccountType.CUSTOMER)
        self.worker = self._create_account(
            'Aarav Sharma',
            'aarav.asst@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.ELECTRICIAN,
        )
        self.worker_two = self._create_account(
            'Rohan Verma',
            'rohan.asst@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.ELECTRICIAN,
        )
        self.service_request = ServiceRequest.objects.create(
            customer=self.customer,
            title='Home Inverter & Wiring Setup',
            profession_required=WorkerProfile.Profession.ELECTRICIAN,
            description='Need concealed wiring and inverter setup with safety switchboard.',
            city='Bengaluru',
            locality='Indiranagar',
            full_address='Flat 202, Green Residency',
            estimated_budget='6000.00',
            preferred_completion_date=self.future_date,
            status=ServiceRequest.Status.OPEN,
        )

    def _create_account(self, full_name, email, account_type, profession=''):
        user = User.objects.create_user(
            username=email,
            email=email,
            password='SafeAssistantPass!9',
            first_name=full_name.split(' ', 1)[0],
        )
        UserProfile.objects.create(
            user=user,
            full_name=full_name,
            phone_number='9876543210',
            account_type=account_type,
        )
        if account_type == UserProfile.AccountType.WORKER:
            WorkerProfile.objects.create(user=user, profession=profession)
        return user

    def test_total_calculation_and_insufficient_historical_data(self):
        from .quotation_assistant import calculate_quotation_estimate

        estimate = calculate_quotation_estimate(
            service_request=self.service_request,
            material_cost='2000.00',
            labour_cost='1500.00',
            transportation_cost='300.00',
            other_expenses='200.00',
            expected_completion_days=3,
        )
        self.assertEqual(str(estimate['estimated_total']), '4000.00')
        self.assertFalse(estimate['historical_range']['sufficient_data'])
        self.assertIn('insufficient', estimate['historical_range']['explanation'].lower())
        self.assertEqual(sum(row['share'] for row in estimate['cost_breakdown']), 100.0)
        self.assertIn('Transportation: ₹300.00', estimate['draft_notes'])
        self.assertIn('Other expenses: ₹200.00', estimate['draft_notes'])

    def test_historical_price_range_shown_when_sufficient_data_exists(self):
        from .models import Quotation
        from .quotation_assistant import get_historical_price_range

        for idx, price in enumerate(['3000.00', '4500.00', '6000.00']):
            sr = ServiceRequest.objects.create(
                customer=self.customer,
                title=f'Past Electrical Job {idx}',
                profession_required=WorkerProfile.Profession.ELECTRICIAN,
                description='Historical electrical service request for pricing check.',
                city='Bengaluru',
                locality='HSR',
                full_address='House 1',
                preferred_completion_date=self.future_date,
                status=ServiceRequest.Status.QUOTATIONS_RECEIVED,
            )
            Quotation.objects.create(
                service_request=sr,
                worker=self.worker_two,
                worker_profile=self.worker_two.worker_profile,
                estimated_total_price=price,
                expected_completion_days=2,
                proposal='Historical quotation proposal text.',
                status=Quotation.Status.PENDING,
            )

        info = get_historical_price_range(WorkerProfile.Profession.ELECTRICIAN)
        self.assertTrue(info['sufficient_data'])
        self.assertEqual(info['sample_count'], 3)
        self.assertEqual(float(info['min_price']), 3000.0)
        self.assertEqual(float(info['max_price']), 6000.0)
        self.assertEqual(float(info['median_price']), 4500.0)

    def test_assistant_calculate_apply_and_manual_submit_flow(self):
        from .models import Quotation

        self.client.force_login(self.worker)
        url = reverse('services:quotation_assistant', args=[self.service_request.pk])

        # Generate breakdown (must NOT auto-create/send Quotation)
        calc_res = self.client.post(
            url,
            {
                'action': 'calculate',
                'work_description': self.service_request.description,
                'material_cost': '2500',
                'labour_cost': '2000',
                'transportation_cost': '300',
                'other_expenses': '200',
                'expected_completion_days': '3',
            },
        )
        self.assertEqual(calc_res.status_code, 200)
        self.assertContains(calc_res, '5000.00')
        self.assertContains(calc_res, 'Draft Only')
        self.assertEqual(Quotation.objects.count(), 0)

        # Apply draft -> redirects to existing quotation_create prefilled (still NOT saved yet!)
        apply_res = self.client.post(
            url,
            {
                'action': 'apply',
                'work_description': self.service_request.description,
                'material_cost': '2500',
                'labour_cost': '2000',
                'transportation_cost': '300',
                'other_expenses': '200',
                'expected_completion_days': '3',
            },
            follow=True,
        )
        self.assertRedirects(apply_res, reverse('services:quotation_create', args=[self.service_request.pk]))
        self.assertEqual(Quotation.objects.count(), 0)
        self.assertContains(apply_res, '5000.00')
        self.assertContains(apply_res, 'Transportation: ₹300.00')

        # Worker reviews and submits final quotation manually -> saved cleanly & visible to customer
        submit_res = self.client.post(
            reverse('services:quotation_create', args=[self.service_request.pk]),
            {
                'estimated_total_price': '5000.00',
                'expected_completion_days': '3',
                'material_cost': '2500.00',
                'labour_cost': '2000.00',
                'proposal': 'Approved proposal covering wiring, inverter setup, and testing.',
                'additional_notes': 'Transportation: ₹300.00 | Other expenses: ₹200.00',
            },
        )
        self.assertRedirects(submit_res, reverse('services:my_quotations'))
        self.assertEqual(Quotation.objects.count(), 1)

        # Customer can compare it normally
        self.client.force_login(self.customer)
        compare_res = self.client.get(reverse('services:compare_quotations', args=[self.service_request.pk]))
        self.assertEqual(compare_res.status_code, 200)
        self.assertContains(compare_res, '5000.00')
        self.assertContains(compare_res, 'Transportation: ₹300.00')

    def test_validation_and_permissions(self):
        from .models import Quotation

        url = reverse('services:quotation_assistant', args=[self.service_request.pk])

        # Unauthenticated redirects to login
        self.assertEqual(self.client.get(url).status_code, 302)

        # Customer blocked (403)
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(url).status_code, 403)

        # Worker cannot quote own request (403)
        own_req = ServiceRequest.objects.create(
            customer=self.worker,
            title='Own Request For Assistant',
            profession_required=WorkerProfile.Profession.ELECTRICIAN,
            description='Edge case own request.',
            city='Bengaluru',
            locality='HSR',
            full_address='House 1',
            preferred_completion_date=self.future_date,
            status=ServiceRequest.Status.OPEN,
        )
        self.client.force_login(self.worker)
        self.assertEqual(
            self.client.get(reverse('services:quotation_assistant', args=[own_req.pk])).status_code,
            403,
        )

        # Negative and invalid costs rejected server-side
        bad = self.client.post(
            url,
            {
                'action': 'calculate',
                'work_description': 'Valid work description text',
                'material_cost': '-100',
                'labour_cost': 'abc',
                'transportation_cost': '0',
                'other_expenses': '0',
                'expected_completion_days': '0',
            },
        )
        self.assertEqual(bad.status_code, 200)
        errors = bad.context['form'].errors
        self.assertIn('material_cost', errors)
        self.assertIn('labour_cost', errors)
        self.assertIn('expected_completion_days', errors)
        self.assertEqual(Quotation.objects.count(), 0)


class SmartMaterialEstimatorTests(TestCase):
    def setUp(self):
        self.future_date = timezone.localdate() + timedelta(days=6)
        self.customer = self._create_account(
            'Priya Nair',
            'priya.mat@example.com',
            UserProfile.AccountType.CUSTOMER,
        )
        self.worker = self._create_account(
            'Aarav Sharma',
            'aarav.mat@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.PAINTER,
        )
        self.service_request = ServiceRequest.objects.create(
            customer=self.customer,
            title='Living Room Interior Painting',
            profession_required=WorkerProfile.Profession.PAINTER,
            description='Repaint living room walls with two coats of emulsion and primer.',
            city='Bengaluru',
            locality='Indiranagar',
            full_address='Flat 301, Palm Heights',
            estimated_budget='9000.00',
            preferred_completion_date=self.future_date,
            status=ServiceRequest.Status.OPEN,
        )
        self.closed_request = ServiceRequest.objects.create(
            customer=self.customer,
            title='Closed Painting Job',
            profession_required=WorkerProfile.Profession.PAINTER,
            description='Already completed painting job.',
            city='Bengaluru',
            locality='Indiranagar',
            full_address='Flat 302, Palm Heights',
            preferred_completion_date=self.future_date,
            status=ServiceRequest.Status.COMPLETED,
        )

    def _create_account(self, full_name, email, account_type, profession=''):
        user = User.objects.create_user(
            username=email,
            email=email,
            password='SafeMaterialPass!9',
            first_name=full_name.split(' ', 1)[0],
        )
        UserProfile.objects.create(
            user=user,
            full_name=full_name,
            phone_number='9876543210',
            account_type=account_type,
        )
        if account_type == UserProfile.AccountType.WORKER:
            WorkerProfile.objects.create(user=user, profession=profession)
        return user

    def test_painting_calculation_and_opening_clamp(self):
        from .material_estimator import estimate_painting_materials

        result = estimate_painting_materials(
            room_length=14,
            room_width=12,
            wall_height=10,
            num_doors=1,
            num_windows=2,
            num_coats=2,
            coverage_rate=110,
            wastage_pct=10,
        )
        self.assertEqual(result['category'], 'painting')
        self.assertFalse(result['is_rough_estimate'])
        by_key = {item['key']: item for item in result['items']}
        # gross=520, openings=21+30=51, net=469, 2 coats=938, raw=8.5273, +10%=9.38 L
        self.assertEqual(str(by_key['interior_paint']['quantity']), '9.38')
        # primer: 469/120 * 1.10 = 4.30 L
        self.assertEqual(str(by_key['wall_primer']['quantity']), '4.30')
        # No hardcoded market prices
        self.assertEqual(str(result['total_material_cost']), '0.00')

        # Openings larger than wall area must clamp safely to 0.00 (never negative)
        clamped = estimate_painting_materials(
            room_length=5,
            room_width=5,
            wall_height=8,
            num_doors=10,
            num_windows=10,
            num_coats=2,
        )
        clamped_items = {item['key']: item for item in clamped['items']}
        self.assertEqual(str(clamped_items['interior_paint']['quantity']), '0.00')
        self.assertEqual(str(clamped_items['wall_primer']['quantity']), '0.00')

    def test_flooring_calculation_with_wastage(self):
        from .material_estimator import estimate_flooring_materials

        result = estimate_flooring_materials(
            floor_length=10,
            floor_width=10,
            tile_size_key='24x24',
            wastage_pct=10,
        )
        self.assertEqual(result['category'], 'flooring')
        self.assertFalse(result['is_rough_estimate'])
        by_key = {item['key']: item for item in result['items']}
        # 100 sq ft + 10% = 110 sq ft / 4 sq ft per tile = 27.5 -> ceil = 28 tiles
        self.assertEqual(str(by_key['tiles']['quantity']), '28.00')
        self.assertEqual(str(by_key['tile_adhesive']['quantity']), '27.50')
        self.assertEqual(str(by_key['tile_grout']['quantity']), '5.50')
        self.assertIn('+3 tiles', by_key['tiles']['wastage_allowance'])

    def test_electrical_and_plumbing_marked_as_rough_estimates(self):
        from .material_estimator import (
            estimate_electrical_materials,
            estimate_plumbing_materials,
        )

        elec = estimate_electrical_materials(
            num_lights=4,
            num_fans=2,
            num_switches=6,
            wiring_distance_m=15,
        )
        self.assertTrue(elec['is_rough_estimate'])
        e_items = {item['key']: item for item in elec['items']}
        # 15 + 4*5 + 2*6 = 47.00 m wire; conduit = 47 * 0.9 = 42.30 m; boxes = ceil(12*0.25) = 3
        self.assertEqual(str(e_items['wiring_cable']['quantity']), '47.00')
        self.assertEqual(str(e_items['conduit_pipe']['quantity']), '42.30')
        self.assertEqual(str(e_items['junction_boxes']['quantity']), '3.00')

        plumb = estimate_plumbing_materials(
            num_taps=3,
            num_bathrooms=2,
            pipe_length_m=10,
            other_fittings=4,
        )
        self.assertTrue(plumb['is_rough_estimate'])
        p_items = {item['key']: item for item in plumb['items']}
        # 10 + 2*8 = 26.00 m pipe; elbows = 3*2 + 2*4 + 4 = 18; valves = 2*2 = 4; sealant = 2
        self.assertEqual(str(p_items['plumbing_pipe']['quantity']), '26.00')
        self.assertEqual(str(p_items['elbows_connectors']['quantity']), '18.00')
        self.assertEqual(str(p_items['isolation_valves']['quantity']), '4.00')
        self.assertEqual(str(p_items['sealant_consumables']['quantity']), '2.00')
        self.assertEqual(str(p_items['other_fittings']['quantity']), '4.00')

    def test_view_validation_for_all_categories(self):
        self.client.force_login(self.worker)
        url = reverse('services:material_estimator')

        # Negative painting measurements & excessive wastage rejected
        bad_paint = self.client.post(url, {
            'action': 'calculate',
            'category': 'painting',
            'room_length': '-10',
            'room_width': '0',
            'wall_height': '10',
            'num_doors': '-1',
            'num_windows': '2',
            'num_coats': '0',
            'coverage_rate': '110',
            'wastage_pct': '80',
        })
        self.assertEqual(bad_paint.status_code, 200)
        p_errors = bad_paint.context['form'].errors
        self.assertIn('room_length', p_errors)
        self.assertIn('room_width', p_errors)
        self.assertIn('num_doors', p_errors)
        self.assertIn('num_coats', p_errors)
        self.assertIn('wastage_pct', p_errors)

        # All-zero electrical & plumbing rejected by cross-field validation
        bad_elec = self.client.post(url, {
            'action': 'calculate',
            'category': 'electrical',
            'num_lights': '0',
            'num_fans': '0',
            'num_switches': '0',
            'wiring_distance_m': '0',
        })
        self.assertEqual(bad_elec.status_code, 200)
        self.assertTrue(bad_elec.context['form'].non_field_errors())

        bad_plumb = self.client.post(url, {
            'action': 'calculate',
            'category': 'plumbing',
            'num_taps': '0',
            'num_bathrooms': '0',
            'pipe_length_m': '0',
            'other_fittings': '0',
        })
        self.assertEqual(bad_plumb.status_code, 200)
        self.assertTrue(bad_plumb.context['form'].non_field_errors())

        # Valid POST calculates and renders assumptions + editable fields
        ok_paint = self.client.post(url, {
            'action': 'calculate',
            'category': 'painting',
            'request_id': str(self.service_request.pk),
            'room_length': '14',
            'room_width': '12',
            'wall_height': '10',
            'num_doors': '1',
            'num_windows': '2',
            'num_coats': '2',
            'coverage_rate': '110',
            'wastage_pct': '10',
        })
        self.assertEqual(ok_paint.status_code, 200)
        self.assertContains(ok_paint, '9.38')
        self.assertContains(ok_paint, 'Calculation Assumptions')
        self.assertContains(ok_paint, 'Transfer to Smart Quotation Assistant')

    def test_transfer_to_quotation_assistant_and_no_auto_send(self):
        from .models import Quotation

        self.client.force_login(self.worker)
        url = reverse('services:material_estimator')

        # Negative transfer amount rejected cleanly
        bad_transfer = self.client.post(
            url,
            {
                'action': 'transfer',
                'category': 'painting',
                'request_id': str(self.service_request.pk),
                'transfer_material_cost': '-500',
            },
            follow=True,
        )
        self.assertContains(bad_transfer, 'Invalid material total amount')
        self.assertEqual(Quotation.objects.count(), 0)

        # Valid edited material cost transfers to Quotation Assistant without auto-sending
        transfer_res = self.client.post(
            url,
            {
                'action': 'transfer',
                'category': 'painting',
                'request_id': str(self.service_request.pk),
                'transfer_material_cost': '3250.50',
            },
            follow=True,
        )
        self.assertRedirects(
            transfer_res,
            reverse('services:quotation_assistant', args=[self.service_request.pk]),
        )
        self.assertContains(transfer_res, '3250.50')
        self.assertContains(transfer_res, 'transferred from Smart Material Estimator')
        self.assertEqual(Quotation.objects.count(), 0)

        # Worker completes quotation manually via assistant -> apply -> submit
        apply_res = self.client.post(
            reverse('services:quotation_assistant', args=[self.service_request.pk]),
            {
                'action': 'apply',
                'work_description': self.service_request.description,
                'material_cost': '3250.50',
                'labour_cost': '2500.00',
                'transportation_cost': '200.00',
                'other_expenses': '0.00',
                'expected_completion_days': '3',
            },
            follow=True,
        )
        self.assertRedirects(
            apply_res,
            reverse('services:quotation_create', args=[self.service_request.pk]),
        )
        self.assertContains(apply_res, '5950.50')
        self.assertEqual(Quotation.objects.count(), 0)

    def test_permissions_and_closed_request_guard(self):
        url = reverse('services:material_estimator')

        # Unauthenticated redirects to login
        self.assertEqual(self.client.get(url).status_code, 302)

        # Customer blocked (403)
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(url).status_code, 403)

        # Worker cannot transfer to closed request or own request
        self.client.force_login(self.worker)
        closed_res = self.client.post(
            url,
            {
                'action': 'transfer',
                'category': 'painting',
                'request_id': str(self.closed_request.pk),
                'transfer_material_cost': '1000.00',
            },
            follow=True,
        )
        self.assertContains(closed_res, 'select a valid open service request')

        own_req = ServiceRequest.objects.create(
            customer=self.worker,
            title='Own Painting Request',
            profession_required=WorkerProfile.Profession.PAINTER,
            description='Should not link for transfer.',
            city='Bengaluru',
            locality='HSR',
            full_address='House 1',
            preferred_completion_date=self.future_date,
            status=ServiceRequest.Status.OPEN,
        )
        own_res = self.client.post(
            url,
            {
                'action': 'transfer',
                'category': 'painting',
                'request_id': str(own_req.pk),
                'transfer_material_cost': '1000.00',
            },
            follow=True,
        )
        self.assertContains(own_res, 'select a valid open service request')


class VoiceAssistantTests(TestCase):
    def setUp(self):
        from .models import Project, Quotation

        self.future_date = timezone.localdate() + timedelta(days=5)
        self.customer = self._create_account(
            'Priya Nair',
            'priya.voice@example.com',
            UserProfile.AccountType.CUSTOMER,
        )
        self.other_customer = self._create_account(
            'Arjun Menon',
            'arjun.voice@example.com',
            UserProfile.AccountType.CUSTOMER,
        )
        self.plumber = self._create_account(
            'Ramesh Rao',
            'ramesh.voice@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.PLUMBER,
            city='Hyderabad',
        )
        self.electrician = self._create_account(
            'Aarav Sharma',
            'aarav.voice@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.ELECTRICIAN,
            city='Bengaluru',
        )
        self.painter = self._create_account(
            'Kiran Reddy',
            'kiran.voice@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.PAINTER,
            city='Hyderabad',
        )

        # Customer's request + quotation + active project
        self.cust_request = ServiceRequest.objects.create(
            customer=self.customer,
            title='Tap Leak Repair',
            profession_required=WorkerProfile.Profession.PLUMBER,
            description='Fix leaking kitchen tap.',
            city='Hyderabad',
            locality='Banjara Hills',
            full_address='Flat 4, Park View',
            preferred_completion_date=self.future_date,
            status=ServiceRequest.Status.QUOTATIONS_RECEIVED,
        )
        self.cust_quote = Quotation.objects.create(
            service_request=self.cust_request,
            worker=self.plumber,
            worker_profile=self.plumber.worker_profile,
            estimated_total_price='1200.00',
            expected_completion_days=1,
            proposal='Quick leak repair with replacement washer.',
            status=Quotation.Status.ACCEPTED,
        )
        self.cust_project = Project.objects.create(
            customer=self.customer,
            worker=self.plumber,
            worker_profile=self.plumber.worker_profile,
            service_request=self.cust_request,
            accepted_quotation=self.cust_quote,
            title='Tap Leak Repair',
            status=Project.Status.IN_PROGRESS,
            progress_percentage=50,
            expected_completion_date=self.future_date,
        )

        # Other customer's PRIVATE request + quotation + project (must NEVER leak!)
        self.other_request = ServiceRequest.objects.create(
            customer=self.other_customer,
            title='Private Villa Painting',
            profession_required=WorkerProfile.Profession.PAINTER,
            description='Full exterior painting job.',
            city='Hyderabad',
            locality='Jubilee Hills',
            full_address='Villa 9',
            preferred_completion_date=self.future_date,
            status=ServiceRequest.Status.QUOTATIONS_RECEIVED,
        )
        self.other_quote = Quotation.objects.create(
            service_request=self.other_request,
            worker=self.painter,
            worker_profile=self.painter.worker_profile,
            estimated_total_price='25000.00',
            expected_completion_days=6,
            proposal='Two coats exterior weatherproof paint.',
            status=Quotation.Status.PENDING,
        )
        self.other_project = Project.objects.create(
            customer=self.other_customer,
            worker=self.painter,
            worker_profile=self.painter.worker_profile,
            service_request=self.other_request,
            accepted_quotation=self.other_quote,
            title='Private Villa Painting',
            status=Project.Status.IN_PROGRESS,
            progress_percentage=30,
            expected_completion_date=self.future_date,
        )

    def _create_account(self, full_name, email, account_type, profession='', city=''):
        user = User.objects.create_user(
            username=email,
            email=email,
            password='SafeVoicePass!9',
            first_name=full_name.split(' ', 1)[0],
        )
        UserProfile.objects.create(
            user=user,
            full_name=full_name,
            phone_number='9876543210',
            account_type=account_type,
        )
        if account_type == UserProfile.AccountType.WORKER:
            WorkerProfile.objects.create(user=user, profession=profession, city=city)
        return user

    def _post_voice(self, text, language='en-IN'):
        import json
        return self.client.post(
            reverse('services:voice_interpret'),
            data=json.dumps({'text': text, 'language': language}),
            content_type='application/json',
        )

    def test_widget_present_on_homepage(self):
        res = self.client.get(reverse('services:home'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'voiceWidgetToggle')
        self.assertContains(res, 'voiceLanguageSelect')
        self.assertContains(res, 'voiceCommandInput')
        self.assertContains(res, 'voice_assistant.js')
        self.assertContains(res, reverse('services:voice_interpret'))

    def test_telugu_commands_find_workers_and_quotations(self):
        self.client.force_login(self.customer)

        res_plumber = self._post_voice('నాకు ఒక ప్లంబర్ కావాలి', 'te-IN')
        self.assertEqual(res_plumber.status_code, 200)
        data = res_plumber.json()
        self.assertEqual(data['intent'], 'find_workers')
        self.assertEqual(data['extracted']['profession_key'], 'plumber')
        self.assertIn('profession=plumber', data['action_url'])
        self.assertEqual(data['summary_items'][0]['value'], 1)

        res_painter = self._post_voice('నాకు పెయింటర్ కావాలి.', 'te-IN')
        self.assertEqual(res_painter.json()['extracted']['profession_key'], 'painter')

        res_quote = self._post_voice('నా quotation చూపించు.', 'te-IN')
        q_data = res_quote.json()
        self.assertEqual(q_data['intent'], 'view_quotations')
        # Strictly customer's OWN quotation count (1), NOT other_customer's!
        self.assertEqual(q_data['summary_items'][0]['value'], 1)
        self.assertEqual(q_data['summary_items'][1]['value'], 0)

    def test_english_commands_and_strict_user_isolation(self):
        self.client.force_login(self.customer)

        elec = self._post_voice('Find an electrician near me.', 'en-IN').json()
        self.assertEqual(elec['intent'], 'find_workers')
        self.assertEqual(elec['extracted']['profession_key'], 'electrician')
        self.assertEqual(elec['summary_items'][0]['value'], 1)

        hyderabad = self._post_voice('I need a plumber in Hyderabad', 'en-IN').json()
        self.assertEqual(hyderabad['extracted']['city'], 'Hyderabad')
        self.assertIn('city=Hyderabad', hyderabad['action_url'])

        proj = self._post_voice('Show my active projects.', 'en-IN').json()
        self.assertEqual(proj['intent'], 'view_projects')
        # Strictly 1 total / 1 active (other_customer's project is excluded)
        self.assertEqual(proj['summary_items'][0]['value'], 1)
        self.assertEqual(proj['summary_items'][1]['value'], 1)

        dash = self._post_voice('Open my dashboard', 'en-IN').json()
        self.assertEqual(dash['action_url'], reverse('accounts:customer_dashboard'))

        help_res = self._post_voice('Help', 'en-IN').json()
        self.assertEqual(help_res['intent'], 'help')

    def test_worker_commands_and_role_awareness(self):
        self.client.force_login(self.plumber)

        jobs = self._post_voice('Show available jobs', 'en-IN').json()
        self.assertEqual(jobs['intent'], 'view_available_jobs')
        self.assertEqual(jobs['action_url'], reverse('services:available_jobs'))

        quotes = self._post_voice('Show my quotations', 'en-IN').json()
        self.assertEqual(quotes['intent'], 'view_quotations')
        self.assertEqual(quotes['action_url'], reverse('services:my_quotations'))
        self.assertEqual(quotes['summary_items'][0]['value'], 1)
        self.assertEqual(quotes['summary_items'][2]['value'], 1)  # 1 accepted

        dash = self._post_voice('Open my dashboard', 'en-IN').json()
        self.assertEqual(dash['action_url'], reverse('accounts:worker_dashboard'))

        # Workers cannot start a customer service request via voice
        req = self._post_voice('Create a service request for a painter', 'en-IN').json()
        self.assertFalse(req['requires_confirmation'])
        self.assertEqual(req['action_url'], reverse('services:available_jobs'))

    def test_create_service_request_requires_confirmation_and_never_auto_submits(self):
        self.client.force_login(self.customer)
        initial_count = ServiceRequest.objects.count()

        res = self._post_voice('Create a service request for a painter in Hyderabad', 'en-IN')
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['intent'], 'create_service_request')
        self.assertTrue(data['requires_confirmation'])
        self.assertEqual(data['extracted']['profession_key'], 'painter')
        self.assertEqual(data['extracted']['city'], 'Hyderabad')
        self.assertIn(reverse('services:request_create'), data['action_url'])
        self.assertIn('profession=painter', data['action_url'])
        self.assertIn('city=Hyderabad', data['action_url'])
        # Crucial safety check: NO ServiceRequest row created automatically
        self.assertEqual(ServiceRequest.objects.count(), initial_count)

    def test_blocked_actions_and_guest_security(self):
        self.client.force_login(self.customer)
        for cmd, lang in [
            ('Accept quotation now', 'en-IN'),
            ('Make payment for the worker', 'en-IN'),
            ('Change my password', 'en-IN'),
            ('కొటేషన్ ఆమోదించు', 'te-IN'),
            ('పేమెంట్ చేయాలి', 'te-IN'),
        ]:
            data = self._post_voice(cmd, lang).json()
            self.assertEqual(data['intent'], 'blocked_action', msg=cmd)
            self.assertTrue(data['is_blocked'], msg=cmd)
            self.assertEqual(data['action_url'], '')

        # Guest must be redirected to login for private intents & never see counts
        self.client.logout()
        for cmd in ['Show my quotations', 'Show my active projects', 'Create a service request']:
            data = self._post_voice(cmd, 'en-IN').json()
            self.assertEqual(data['action_url'], reverse('accounts:login'))
            self.assertEqual(data['summary_items'], [])

    def test_server_side_validation_errors(self):
        # GET is not allowed
        self.assertEqual(self.client.get(reverse('services:voice_interpret')).status_code, 405)

        # Empty command
        self.assertEqual(self._post_voice('   ', 'en-IN').status_code, 400)

        # Overlong command
        self.assertEqual(self._post_voice('a' * 450, 'en-IN').status_code, 400)

        # Invalid JSON
        bad_json = self.client.post(
            reverse('services:voice_interpret'),
            data='{not json',
            content_type='application/json',
        )
        self.assertEqual(bad_json.status_code, 400)

        # Non-string text field
        import json
        bad_type = self.client.post(
            reverse('services:voice_interpret'),
            data=json.dumps({'text': ['list'], 'language': 'en-IN'}),
            content_type='application/json',
        )
        self.assertEqual(bad_type.status_code, 400)


class MessagingTests(TestCase):
    def setUp(self):
        from .models import Project, Quotation

        self.future_date = timezone.localdate() + timedelta(days=5)
        self.customer = self._create_account(
            'Priya Nair',
            'priya.msg@example.com',
            UserProfile.AccountType.CUSTOMER,
        )
        self.other_customer = self._create_account(
            'Arjun Menon',
            'arjun.msg@example.com',
            UserProfile.AccountType.CUSTOMER,
        )
        self.worker = self._create_account(
            'Aarav Sharma',
            'aarav.msg@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.ELECTRICIAN,
        )
        self.other_worker = self._create_account(
            'Vikram Rao',
            'vikram.msg@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.PLUMBER,
        )
        self.service_request = ServiceRequest.objects.create(
            customer=self.customer,
            title='Living Room Fan Installation',
            profession_required=WorkerProfile.Profession.ELECTRICIAN,
            description='Install two ceiling fans and regulator switches.',
            city='Bengaluru',
            locality='Indiranagar',
            full_address='Flat 401, Sunrise Apartments',
            preferred_completion_date=self.future_date,
            status=ServiceRequest.Status.WORKER_SELECTED,
            selected_worker=self.worker.worker_profile,
        )
        self.quotation = Quotation.objects.create(
            service_request=self.service_request,
            worker=self.worker,
            worker_profile=self.worker.worker_profile,
            estimated_total_price='1800.00',
            expected_completion_days=1,
            proposal='Clean fan installation with safety testing.',
            status=Quotation.Status.ACCEPTED,
        )
        self.project = Project.objects.create(
            customer=self.customer,
            worker=self.worker,
            worker_profile=self.worker.worker_profile,
            service_request=self.service_request,
            accepted_quotation=self.quotation,
            title='Living Room Fan Installation',
            status=Project.Status.IN_PROGRESS,
            progress_percentage=30,
            expected_completion_date=self.future_date,
        )

    def _create_account(self, full_name, email, account_type, profession=''):
        user = User.objects.create_user(
            username=email,
            email=email,
            password='SafeMsgPass!9',
            first_name=full_name.split(' ', 1)[0],
        )
        UserProfile.objects.create(
            user=user,
            full_name=full_name,
            phone_number='9876543210',
            account_type=account_type,
        )
        if account_type == UserProfile.AccountType.WORKER:
            WorkerProfile.objects.create(user=user, profession=profession)
        return user

    def test_full_customer_worker_chat_notifications_and_deduplication(self):
        from accounts.models import Notification
        from .models import Conversation, Message

        self.client.force_login(self.customer)

        # Start from service request
        start_req = self.client.post(
            reverse('services:conversation_start'),
            {'request_id': str(self.service_request.pk), 'worker_id': str(self.worker.pk)},
        )
        conv = Conversation.objects.get()
        self.assertRedirects(start_req, reverse('services:conversation_detail', args=[conv.pk]))

        # Starting again from linked project reuses the SAME conversation (no duplicate!)
        start_proj = self.client.post(
            reverse('services:conversation_start'),
            {'project_id': str(self.project.pk)},
        )
        self.assertRedirects(start_proj, reverse('services:conversation_detail', args=[conv.pk]))
        self.assertEqual(Conversation.objects.count(), 1)
        conv.refresh_from_db()
        self.assertEqual(conv.project_id, self.project.pk)

        # Customer sends a message
        send_res = self.client.post(
            reverse('services:conversation_detail', args=[conv.pk]),
            {'body': 'Hello Aarav, can you come tomorrow at 10 AM?'},
        )
        self.assertRedirects(send_res, reverse('services:conversation_detail', args=[conv.pk]))
        self.assertEqual(Message.objects.count(), 1)

        # Worker has 1 unread message notification linked to this conversation
        notif = Notification.objects.get(recipient=self.worker, category=Notification.Category.MESSAGE)
        self.assertFalse(notif.is_read)
        self.assertEqual(notif.link, reverse('services:conversation_detail', args=[conv.pk]))

        # Worker inbox displays unread badge & preview
        self.client.force_login(self.worker)
        inbox = self.client.get(reverse('services:inbox'))
        self.assertEqual(inbox.status_code, 200)
        self.assertContains(inbox, 'Priya Nair')
        self.assertContains(inbox, '1 new')
        self.assertEqual(inbox.context['unread_messages_count'], 1)

        # Worker opens conversation -> marks message & notification read
        chat = self.client.get(reverse('services:conversation_detail', args=[conv.pk]))
        self.assertContains(chat, 'can you come tomorrow at 10 AM?')
        notif.refresh_from_db()
        self.assertTrue(notif.is_read)
        self.assertEqual(conv.unread_count_for(self.worker), 0)

        # Worker replies via JSON AJAX endpoint
        reply_res = self.client.post(
            reverse('services:conversation_detail', args=[conv.pk]),
            {'body': 'Yes, 10 AM works great for me!'},
            HTTP_ACCEPT='application/json',
        )
        self.assertEqual(reply_res.status_code, 201)
        reply_data = reply_res.json()
        self.assertTrue(reply_data['ok'])
        self.assertTrue(reply_data['message']['is_mine'])

        # Customer polls for messages after the first message ID and receives the reply
        first_msg_id = Message.objects.order_by('id').first().pk
        self.client.force_login(self.customer)
        poll_res = self.client.get(
            reverse('services:conversation_poll', args=[conv.pk]),
            {'after': str(first_msg_id)},
        )
        self.assertEqual(poll_res.status_code, 200)
        polled = poll_res.json()['messages']
        self.assertEqual(len(polled), 1)
        self.assertEqual(polled[0]['body'], 'Yes, 10 AM works great for me!')
        self.assertFalse(polled[0]['is_mine'])
        self.assertEqual(conv.unread_count_for(self.customer), 0)

    def test_direct_profile_conversation_and_empty_state(self):
        from .models import Conversation

        # Empty state for unrelated customer
        self.client.force_login(self.other_customer)
        empty = self.client.get(reverse('services:inbox'))
        self.assertContains(empty, 'No conversations yet')

        # Direct message from worker profile creates 1 general conversation & deduplicates
        self.client.post(
            reverse('services:conversation_start'),
            {'worker_profile_id': str(self.other_worker.worker_profile.pk)},
        )
        self.client.post(
            reverse('services:conversation_start'),
            {'worker_profile_id': str(self.other_worker.worker_profile.pk)},
        )
        self.assertEqual(
            Conversation.objects.filter(
                customer=self.other_customer,
                worker=self.other_worker,
                service_request__isnull=True,
            ).count(),
            1,
        )

    def test_validation_and_strict_access_control(self):
        from .models import Conversation, Message

        conv = Conversation.objects.create(
            customer=self.customer,
            worker=self.worker,
            service_request=self.service_request,
            project=self.project,
        )

        # Unauthenticated redirects to login on page & gets 401 on poll
        self.assertEqual(self.client.get(reverse('services:inbox')).status_code, 302)
        self.assertEqual(self.client.get(reverse('services:conversation_detail', args=[conv.pk])).status_code, 302)
        self.assertEqual(self.client.get(reverse('services:conversation_poll', args=[conv.pk])).status_code, 401)

        # Unrelated customer blocked (403)
        self.client.force_login(self.other_customer)
        self.assertEqual(self.client.get(reverse('services:conversation_detail', args=[conv.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse('services:conversation_poll', args=[conv.pk])).status_code, 403)
        self.assertEqual(
            self.client.post(reverse('services:conversation_detail', args=[conv.pk]), {'body': 'Snooping'}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse('services:conversation_start'), {'project_id': str(self.project.pk)}).status_code,
            403,
        )

        # Unrelated worker blocked (403) and cannot direct-message another worker
        self.client.force_login(self.other_worker)
        self.assertEqual(self.client.get(reverse('services:conversation_detail', args=[conv.pk])).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse('services:conversation_start'),
                {'worker_profile_id': str(self.worker.worker_profile.pk)},
            ).status_code,
            403,
        )

        # Empty and overlong messages rejected server-side
        self.client.force_login(self.customer)
        empty_json = self.client.post(
            reverse('services:conversation_detail', args=[conv.pk]),
            {'body': '   '},
            HTTP_ACCEPT='application/json',
        )
        self.assertEqual(empty_json.status_code, 400)
        long_json = self.client.post(
            reverse('services:conversation_detail', args=[conv.pk]),
            {'body': 'x' * 2050},
            HTTP_ACCEPT='application/json',
        )
        self.assertEqual(long_json.status_code, 400)
        self.assertEqual(Message.objects.count(), 0)

    def test_integration_buttons_rendered_on_pages(self):
        # Customer sees Message Worker on worker profile, request detail, and project detail
        self.client.force_login(self.customer)
        prof_res = self.client.get(reverse('workers:profile_detail', args=[self.worker.worker_profile.pk]))
        self.assertContains(prof_res, 'Message Worker')
        req_res = self.client.get(reverse('services:request_detail', args=[self.service_request.pk]))
        self.assertContains(req_res, 'Message Worker')
        proj_res = self.client.get(reverse('services:project_detail', args=[self.project.pk]))
        self.assertContains(proj_res, 'Message Worker')

        # Worker sees Message Customer on request detail and project detail
        self.client.force_login(self.worker)
        w_req = self.client.get(reverse('services:request_detail', args=[self.service_request.pk]))
        self.assertContains(w_req, 'Message Customer')
        w_proj = self.client.get(reverse('services:project_detail', args=[self.project.pk]))
        self.assertContains(w_proj, 'Message Customer')


class EndToEndMarketplaceWorkflowTests(TestCase):
    """Single connected smoke test verifying all KARMIQ modules work together."""

    def test_complete_customer_worker_admin_lifecycle(self):
        from accounts.models import AdminActivityLog, Notification
        from .models import Conversation, Message, Project, Quotation, Review

        future_date = (timezone.localdate() + timedelta(days=7)).isoformat()
        today = timezone.localdate().isoformat()

        # 1. Register Customer and Worker
        self.client.post(reverse('accounts:register'), {
            'full_name': 'E2E Customer',
            'email': 'e2e.customer@example.com',
            'phone_number': '9876543210',
            'account_type': UserProfile.AccountType.CUSTOMER,
            'password': 'StrongE2EPassword!9',
            'confirm_password': 'StrongE2EPassword!9',
        })
        self.client.post(reverse('accounts:register'), {
            'full_name': 'E2E Painter',
            'email': 'e2e.painter@example.com',
            'phone_number': '9123456789',
            'account_type': UserProfile.AccountType.WORKER,
            'password': 'StrongE2EPassword!9',
            'confirm_password': 'StrongE2EPassword!9',
        })
        customer = User.objects.get(email='e2e.customer@example.com')
        worker = User.objects.get(email='e2e.painter@example.com')

        # Verify both newly registered email addresses via the generated tokens
        import re
        from django.core import mail
        self.assertEqual(len(mail.outbox), 2)
        for email_msg in mail.outbox:
            match = re.search(r'https?://[^/\s]+(/accounts/verify-email/[^\s]+)', email_msg.body)
            self.assertIsNotNone(match)
            self.client.get(match.group(1))
        customer.profile.refresh_from_db()
        worker.profile.refresh_from_db()
        self.assertTrue(customer.profile.email_verified)
        self.assertTrue(worker.profile.email_verified)
        admin_user = User.objects.create_user(
            username='e2e.admin@example.com',
            email='e2e.admin@example.com',
            password='StrongAdminPassword!9',
            is_staff=True,
        )

        # 2. Worker logs in and completes core profile fields
        self.client.force_login(worker)
        wp = worker.worker_profile
        self.client.post(reverse('workers:profile_edit', args=[wp.pk]), {
            'full_name': 'E2E Painter',
            'email': 'e2e.painter@example.com',
            'phone_number': '9123456789',
            'profession': WorkerProfile.Profession.PAINTER,
            'skills': 'Interior Painting, Primer',
            'years_of_experience': '5',
            'city': 'Hyderabad',
            'area_locality': 'Banjara Hills',
            'description': 'Experienced interior wall painter.',
            'languages_known': 'English, Telugu',
            'availability_status': WorkerProfile.AvailabilityStatus.AVAILABLE,
        })

        # 3. Customer logs in, checks recommendations, posts a ServiceRequest
        self.client.force_login(customer)
        self.client.post(reverse('services:request_create'), {
            'title': 'Bedroom Wall Repaint',
            'profession_required': WorkerProfile.Profession.PAINTER,
            'description': 'Repaint bedroom walls with two coats of emulsion.',
            'city': 'Hyderabad',
            'locality': 'Banjara Hills',
            'full_address': 'Flat 202, Lake View',
            'estimated_budget': '8000',
            'preferred_completion_date': future_date,
        })
        sr = ServiceRequest.objects.get(title='Bedroom Wall Repaint')
        rec_res = self.client.get(reverse('workers:recommendations'), {
            'service_category': WorkerProfile.Profession.PAINTER,
            'work_description': 'interior painting primer',
            'preferred_location': 'Hyderabad',
            'budget': '8000',
        })
        self.assertContains(rec_res, 'E2E Painter')

        # 4. Worker receives notification, uses Material Estimator -> Quotation Assistant -> submits quote
        self.assertTrue(
            Notification.objects.filter(recipient=worker, category=Notification.Category.REQUEST).exists()
        )
        self.client.force_login(worker)
        self.client.post(reverse('services:material_estimator'), {
            'action': 'transfer',
            'category': 'painting',
            'request_id': str(sr.pk),
            'transfer_material_cost': '3000.00',
        })
        self.client.post(reverse('services:quotation_assistant', args=[sr.pk]), {
            'action': 'apply',
            'work_description': sr.description,
            'material_cost': '3000.00',
            'labour_cost': '3500.00',
            'transportation_cost': '300.00',
            'other_expenses': '200.00',
            'expected_completion_days': '3',
        })
        # Still 0 quotations until manual submit!
        self.assertEqual(Quotation.objects.count(), 0)
        self.client.post(reverse('services:quotation_create', args=[sr.pk]), {
            'estimated_total_price': '7000.00',
            'expected_completion_days': '3',
            'material_cost': '3000.00',
            'labour_cost': '3500.00',
            'proposal': 'Two coats emulsion with primer and clean masking.',
        })
        quote = Quotation.objects.get(service_request=sr, worker=worker)

        # 5. Customer compares and accepts quotation -> creates exactly 1 Project
        self.client.force_login(customer)
        compare_res = self.client.get(reverse('services:compare_quotations', args=[sr.pk]))
        self.assertContains(compare_res, '7000.00')
        self.client.post(reverse('services:quotation_update_status', args=[quote.pk]), {'action': 'accept'})
        self.assertEqual(Project.objects.count(), 1)
        project = Project.objects.get(accepted_quotation=quote)

        # 6. Customer & Worker exchange messages in 1 deduplicated Conversation
        self.client.post(reverse('services:conversation_start'), {'project_id': str(project.pk)})
        conv = Conversation.objects.get(customer=customer, worker=worker, service_request=sr)
        self.client.post(reverse('services:conversation_detail', args=[conv.pk]), {'body': 'Please start tomorrow morning.'})
        self.client.force_login(worker)
        self.client.post(reverse('services:conversation_detail', args=[conv.pk]), {'body': 'Confirmed! Will arrive at 9 AM.'})
        self.assertEqual(Message.objects.filter(conversation=conv).count(), 2)
        inbox = self.client.get(reverse('services:inbox'))
        self.assertEqual(inbox.status_code, 200)
        self.assertContains(inbox, 'E2E Customer')

        # 7. Worker starts, updates progress, marks ready for review; Customer confirms & reviews
        self.client.post(reverse('services:project_start', args=[project.pk]))
        self.client.post(reverse('services:project_add_update', args=[project.pk]), {
            'status': Project.Status.IN_PROGRESS,
            'progress_percentage': '60',
            'update_date': today,
            'work_completed': 'Primer and first coat finished',
            'current_work_description': 'Completed masking, primer, and first wall coat.',
        })
        self.client.post(reverse('services:project_mark_ready_for_review', args=[project.pk]))

        self.client.force_login(customer)
        self.client.post(reverse('services:project_confirm_completion', args=[project.pk]))
        project.refresh_from_db()
        self.assertEqual(project.status, Project.Status.COMPLETED)
        self.client.post(reverse('services:review_create', args=[project.pk]), {
            'rating': '5',
            'comment': 'Smooth finish, punctual, and spotless cleanup afterwards!',
        })
        self.assertEqual(Review.objects.count(), 1)
        self.assertEqual(wp.average_rating, 5.0)

        # 8. Admin checks dashboard stats, workers list, and moderates review with audit log
        self.client.force_login(admin_user)
        admin_dash = self.client.get(reverse('accounts:admin_dashboard'))
        self.assertEqual(admin_dash.context['stats']['completed_projects'], 1)
        self.assertEqual(admin_dash.context['stats']['total_reviews'], 1)
        admin_workers = self.client.get(reverse('accounts:admin_workers'))
        self.assertContains(admin_workers, 'E2E Painter')
        self.assertContains(admin_workers, '5.0')
        rev = Review.objects.get()
        self.client.post(reverse('accounts:admin_review_moderate', args=[rev.pk]), {
            'action': 'hide',
            'reason': 'QA moderation check',
        })
        self.assertEqual(wp.total_reviews, 0)
        self.client.post(reverse('accounts:admin_review_moderate', args=[rev.pk]), {
            'action': 'restore',
            'reason': 'QA restore check',
        })
        self.assertEqual(wp.total_reviews, 1)
        self.assertEqual(AdminActivityLog.objects.count(), 2)
