from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from .models import UserProfile

User = get_user_model()


class AuthenticationAndRoleTests(TestCase):
    def setUp(self):
        self.worker_data = {
            'full_name': 'Aarav Sharma',
            'email': 'aarav@example.com',
            'phone_number': '+91 98765 43210',
            'account_type': UserProfile.AccountType.WORKER,
            'password': 'StrongPassword!9',
            'confirm_password': 'StrongPassword!9',
        }
        self.customer_data = {
            'full_name': 'Priya Nair',
            'email': 'priya@example.com',
            'phone_number': '9876501234',
            'account_type': UserProfile.AccountType.CUSTOMER,
            'password': 'AnotherSafePass!7',
            'confirm_password': 'AnotherSafePass!7',
        }

    def _create_user_with_profile(self, data):
        user = User.objects.create_user(
            username=data['email'].lower(),
            email=data['email'].lower(),
            password=data['password'],
            first_name=data['full_name'].split(' ', 1)[0],
        )
        UserProfile.objects.create(
            user=user,
            full_name=data['full_name'],
            phone_number=data['phone_number'],
            account_type=data['account_type'],
        )
        return user

    def test_login_and_register_pages_render_with_csrf(self):
        for url_name, template in [
            ('accounts:login', 'accounts/login.html'),
            ('accounts:register', 'accounts/register.html'),
        ]:
            response = self.client.get(reverse(url_name))
            self.assertEqual(response.status_code, 200)
            self.assertTemplateUsed(response, template)
            self.assertContains(response, 'csrfmiddlewaretoken')

    def test_register_preselects_valid_role_query_param(self):
        response = self.client.get(reverse('accounts:register'), {'role': 'worker'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['form'].initial.get('account_type'), 'worker')

        invalid_response = self.client.get(reverse('accounts:register'), {'role': 'admin'})
        self.assertEqual(invalid_response.status_code, 200)
        self.assertNotIn('account_type', invalid_response.context['form'].initial)

    def test_worker_registration_creates_hashed_user_and_profile(self):
        payload = {**self.worker_data, 'email': 'Aarav@Example.COM'}
        response = self.client.post(reverse('accounts:register'), payload)
        self.assertRedirects(response, reverse('accounts:login'))

        user = User.objects.get(email='aarav@example.com')
        self.assertEqual(user.username, 'aarav@example.com')
        self.assertNotEqual(user.password, payload['password'])
        self.assertTrue(user.check_password(payload['password']))
        self.assertEqual(user.profile.full_name, 'Aarav Sharma')
        self.assertEqual(user.profile.phone_number, '+91 98765 43210')
        self.assertEqual(user.profile.account_type, UserProfile.AccountType.WORKER)
        self.assertFalse(user.profile.email_verified)

    def test_customer_registration_creates_profile(self):
        response = self.client.post(reverse('accounts:register'), self.customer_data)
        self.assertRedirects(response, reverse('accounts:login'))

        user = User.objects.get(email='priya@example.com')
        self.assertTrue(user.check_password(self.customer_data['password']))
        self.assertEqual(user.profile.account_type, UserProfile.AccountType.CUSTOMER)
        self.assertFalse(user.profile.email_verified)

    def test_duplicate_email_registration_is_blocked_case_insensitively(self):
        self._create_user_with_profile(self.worker_data)
        duplicate_payload = {**self.customer_data, 'email': 'AARAV@example.com'}
        response = self.client.post(reverse('accounts:register'), duplicate_payload)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'An account with this email address already exists.')
        self.assertEqual(User.objects.count(), 1)

    def test_registration_validation_errors(self):
        # Mismatched passwords
        bad_confirm = {**self.worker_data, 'confirm_password': 'DifferentPassword!1'}
        res = self.client.post(reverse('accounts:register'), bad_confirm)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'Passwords do not match.')

        # Weak password
        weak_pass = {**self.worker_data, 'password': '12345', 'confirm_password': '12345'}
        res = self.client.post(reverse('accounts:register'), weak_pass)
        self.assertEqual(res.status_code, 200)
        self.assertIn('password', res.context['form'].errors)

        # Invalid phone number
        bad_phone = {**self.worker_data, 'phone_number': 'abc'}
        res = self.client.post(reverse('accounts:register'), bad_phone)
        self.assertEqual(res.status_code, 200)
        self.assertIn('phone_number', res.context['form'].errors)

        # Invalid account type
        bad_role = {**self.worker_data, 'account_type': 'superuser'}
        res = self.client.post(reverse('accounts:register'), bad_role)
        self.assertEqual(res.status_code, 200)
        self.assertIn('account_type', res.context['form'].errors)

        self.assertEqual(User.objects.count(), 0)

    def test_worker_login_redirects_to_worker_dashboard(self):
        self._create_user_with_profile(self.worker_data)
        response = self.client.post(
            reverse('accounts:login'),
            {'email': 'AARAV@example.com', 'password': self.worker_data['password']},
        )
        self.assertRedirects(response, reverse('accounts:worker_dashboard'))

        dashboard = self.client.get(reverse('accounts:worker_dashboard'))
        self.assertEqual(dashboard.status_code, 200)
        self.assertContains(dashboard, 'Aarav Sharma')
        self.assertContains(dashboard, 'aarav@example.com')
        self.assertContains(dashboard, '+91 98765 43210')
        self.assertContains(dashboard, 'Worker')

    def test_customer_login_redirects_to_customer_dashboard(self):
        self._create_user_with_profile(self.customer_data)
        response = self.client.post(
            reverse('accounts:login'),
            {'email': self.customer_data['email'], 'password': self.customer_data['password']},
        )
        self.assertRedirects(response, reverse('accounts:customer_dashboard'))

        dashboard = self.client.get(reverse('accounts:customer_dashboard'))
        self.assertEqual(dashboard.status_code, 200)
        self.assertContains(dashboard, 'Priya Nair')
        self.assertContains(dashboard, 'Customer')

    def test_invalid_login_rejected(self):
        self._create_user_with_profile(self.worker_data)
        for email, password in [
            (self.worker_data['email'], 'WrongPassword!1'),
            ('nobody@example.com', self.worker_data['password']),
        ]:
            response = self.client.post(
                reverse('accounts:login'),
                {'email': email, 'password': password},
            )
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'Invalid email or password.')

    def test_role_based_access_control(self):
        # Unauthenticated users are redirected to login
        for url_name in ['accounts:worker_dashboard', 'accounts:customer_dashboard']:
            res = self.client.get(reverse(url_name))
            self.assertRedirects(
                res,
                f"{reverse('accounts:login')}?next={reverse(url_name)}",
            )

        # Worker cannot access Customer dashboard
        self._create_user_with_profile(self.worker_data)
        self.client.post(
            reverse('accounts:login'),
            {'email': self.worker_data['email'], 'password': self.worker_data['password']},
        )
        res = self.client.get(reverse('accounts:customer_dashboard'))
        self.assertEqual(res.status_code, 403)
        self.assertTemplateUsed(res, 'accounts/access_denied.html')
        self.client.post(reverse('accounts:logout'))

        # Customer cannot access Worker dashboard
        self._create_user_with_profile(self.customer_data)
        self.client.post(
            reverse('accounts:login'),
            {'email': self.customer_data['email'], 'password': self.customer_data['password']},
        )
        res = self.client.get(reverse('accounts:worker_dashboard'))
        self.assertEqual(res.status_code, 403)
        self.assertTemplateUsed(res, 'accounts/access_denied.html')

    def test_logout_requires_post_and_ends_session(self):
        self._create_user_with_profile(self.worker_data)
        self.client.post(
            reverse('accounts:login'),
            {'email': self.worker_data['email'], 'password': self.worker_data['password']},
        )

        # GET logout is not allowed (POST-only CSRF protection)
        get_logout = self.client.get(reverse('accounts:logout'))
        self.assertEqual(get_logout.status_code, 405)

        # POST logout clears session and redirects home
        post_logout = self.client.post(reverse('accounts:logout'))
        self.assertRedirects(post_logout, reverse('services:home'))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_dashboard_redirect_and_navbar_state(self):
        # Logged out homepage shows Login and Register links
        home_logged_out = self.client.get(reverse('services:home'))
        self.assertContains(home_logged_out, reverse('accounts:login'))
        self.assertContains(home_logged_out, reverse('accounts:register'))
        self.assertContains(home_logged_out, 'Where Skills Find Work')

        # Logged in shows Dashboard and Logout
        self._create_user_with_profile(self.worker_data)
        self.client.post(
            reverse('accounts:login'),
            {'email': self.worker_data['email'], 'password': self.worker_data['password']},
        )
        self.assertRedirects(
            self.client.get(reverse('accounts:dashboard')),
            reverse('accounts:worker_dashboard'),
        )
        home_logged_in = self.client.get(reverse('services:home'))
        self.assertContains(home_logged_in, reverse('accounts:dashboard'))
        self.assertContains(home_logged_in, reverse('accounts:logout'))

    def test_csrf_enforced_on_post_endpoints(self):
        csrf_client = Client(enforce_csrf_checks=True)
        for url_name in ['accounts:register', 'accounts:login', 'accounts:logout']:
            response = csrf_client.post(reverse(url_name), {})
            self.assertEqual(response.status_code, 403)


import shutil
import tempfile

from django.test import Client, TestCase, override_settings

NOTIF_TEMP_MEDIA_ROOT = tempfile.mkdtemp(prefix='karmiq_notif_media_')


@override_settings(MEDIA_ROOT=NOTIF_TEMP_MEDIA_ROOT)
class NotificationSystemTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(NOTIF_TEMP_MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        from workers.models import WorkerProfile

        self.future_date = timezone.localdate() + timedelta(days=4)
        self.customer = self._create_account('Priya Nair', 'priya.notif@example.com', UserProfile.AccountType.CUSTOMER)
        self.other_customer = self._create_account('Arjun Menon', 'arjun.notif@example.com', UserProfile.AccountType.CUSTOMER)
        self.plumber = self._create_account(
            'Aarav Plumber',
            'aarav.notif@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.PLUMBER,
        )
        self.painter = self._create_account(
            'Neha Painter',
            'neha.notif@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.PAINTER,
        )

    def _create_account(self, full_name, email, account_type, profession=''):
        from workers.models import WorkerProfile

        user = User.objects.create_user(
            username=email,
            email=email,
            password='SafeNotifPass!9',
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

    def test_matching_worker_notified_on_new_service_request(self):
        from services.models import ServiceRequest
        from workers.models import WorkerProfile
        from .models import Notification

        self.client.force_login(self.customer)
        self.client.post(
            reverse('services:request_create'),
            {
                'title': 'Bathroom Pipe Leak Fix',
                'profession_required': WorkerProfile.Profession.PLUMBER,
                'description': 'Water pipe behind the washbasin is leaking continuously.',
                'city': 'Bengaluru',
                'locality': 'Indiranagar',
                'full_address': 'Flat 302, Green Heights',
                'estimated_budget': '2000',
                'preferred_completion_date': self.future_date.isoformat(),
            },
        )
        req = ServiceRequest.objects.get(title='Bathroom Pipe Leak Fix')

        # Plumber receives matching request notification; Painter does NOT
        plumber_notif = Notification.objects.get(recipient=self.plumber)
        self.assertEqual(plumber_notif.category, Notification.Category.REQUEST)
        self.assertEqual(plumber_notif.title, 'New Matching Service Request')
        self.assertEqual(plumber_notif.link, reverse('services:request_detail', args=[req.pk]))
        self.assertFalse(Notification.objects.filter(recipient=self.painter).exists())

    def test_customer_notified_on_quotation_and_project_photo_update(self):
        from io import BytesIO
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        from services.models import Project, Quotation, ServiceRequest
        from workers.models import WorkerProfile
        from .models import Notification

        sr = ServiceRequest.objects.create(
            customer=self.customer,
            title='Kitchen Tap Replacement',
            profession_required=WorkerProfile.Profession.PLUMBER,
            description='Need existing kitchen tap replaced with a new mixer tap.',
            city='Bengaluru',
            locality='Koramangala',
            full_address='House 14, 6th Block',
            preferred_completion_date=self.future_date,
            status=ServiceRequest.Status.OPEN,
        )

        # Worker submits quotation -> Customer notified
        self.client.force_login(self.plumber)
        self.client.post(
            reverse('services:quotation_create', args=[sr.pk]),
            {
                'estimated_total_price': '1800',
                'expected_completion_days': '1',
                'proposal': 'Same-day tap replacement and full leak testing.',
            },
        )
        quote_notif = Notification.objects.get(recipient=self.customer, category=Notification.Category.QUOTATION)
        self.assertEqual(quote_notif.title, 'New Quotation Received')
        self.assertIn(reverse('services:request_detail', args=[sr.pk]), quote_notif.link)

        # Customer accepts quotation -> project created
        quote = Quotation.objects.get(service_request=sr, worker=self.plumber)
        self.client.force_login(self.customer)
        self.client.post(reverse('services:quotation_update_status', args=[quote.pk]), {'action': 'accept'})
        project = Project.objects.get(accepted_quotation=quote)

        # Worker posts progress update WITH photo -> Customer gets PHOTO notification
        buf = BytesIO()
        Image.new('RGB', (80, 80), color=(37, 99, 235)).save(buf, format='PNG')
        photo = SimpleUploadedFile('progress.png', buf.getvalue(), content_type='image/png')

        from django.utils import timezone
        self.client.force_login(self.plumber)
        self.client.post(
            reverse('services:project_add_update', args=[project.pk]),
            {
                'status': Project.Status.IN_PROGRESS,
                'progress_percentage': '60',
                'update_date': timezone.localdate().isoformat(),
                'work_completed': 'Old tap removed and fittings prepped',
                'current_work_description': 'Cleaned valve threads and fitted new connector.',
                'progress_images': [photo],
            },
        )
        photo_notif = Notification.objects.get(recipient=self.customer, category=Notification.Category.PHOTO)
        self.assertEqual(photo_notif.title, 'Progress Update & New Photos')
        self.assertEqual(photo_notif.link, reverse('services:project_detail', args=[project.pk]))

    def test_open_mark_read_delete_filters_and_security(self):
        from .models import Notification

        n1 = Notification.objects.create(
            recipient=self.customer,
            title='First Update',
            message='Check your requests page.',
            link=reverse('services:request_list'),
            category=Notification.Category.REQUEST,
        )
        n2 = Notification.objects.create(
            recipient=self.customer,
            title='External Blocked Link',
            message='Should redirect safely.',
            link='https://evil.example.com',
            category=Notification.Category.GENERAL,
        )

        # Navbar dropdown, unread filter, and dashboard card render properly
        self.client.force_login(self.customer)
        dash = self.client.get(reverse('accounts:customer_dashboard'))
        self.assertContains(dash, 'Recent Notifications')
        self.assertEqual(dash.context['unread_notifications_count'], 2)

        unread_page = self.client.get(reverse('accounts:notifications'), {'filter': 'unread'})
        self.assertEqual(unread_page.context['unread_count'], 2)

        # Clicking n1 marks it read and redirects to target page
        open_res = self.client.get(reverse('accounts:notification_open', args=[n1.pk]))
        self.assertRedirects(open_res, reverse('services:request_list'))
        n1.refresh_from_db()
        self.assertTrue(n1.is_read)

        # Malicious external link safely falls back to notifications list
        safe_res = self.client.get(reverse('accounts:notification_open', args=[n2.pk]))
        self.assertRedirects(safe_res, reverse('accounts:notifications'))
        n2.refresh_from_db()
        self.assertTrue(n2.is_read)

        # Deleting own notification removes it
        del_res = self.client.post(reverse('accounts:notification_delete', args=[n1.pk]))
        self.assertRedirects(del_res, reverse('accounts:notifications'))
        self.assertFalse(Notification.objects.filter(pk=n1.pk).exists())

        # Another user cannot open, mark read, or delete someone else's notification
        self.client.force_login(self.other_customer)
        self.assertEqual(self.client.get(reverse('accounts:notification_open', args=[n2.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('accounts:notification_mark_read', args=[n2.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('accounts:notification_delete', args=[n2.pk])).status_code, 404)
        self.assertTrue(Notification.objects.filter(pk=n2.pk).exists())


class AdminDashboardAndManagementTests(TestCase):
    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        from services.models import Project, Quotation, Review, ServiceRequest
        from workers.models import WorkerProfile

        self.future_date = timezone.localdate() + timedelta(days=5)
        self.admin_user = User.objects.create_user(
            username='admin@example.com',
            email='admin@example.com',
            password='StrongAdminPass!9',
            first_name='Admin',
            is_staff=True,
        )
        self.customer = self._create_account('Priya Nair', 'priya.adm@example.com', UserProfile.AccountType.CUSTOMER)
        self.worker = self._create_account(
            'Aarav Sharma',
            'aarav.adm@example.com',
            UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.ELECTRICIAN,
        )
        self.open_request = ServiceRequest.objects.create(
            customer=self.customer,
            title='Ceiling Fan Wiring',
            profession_required=WorkerProfile.Profession.ELECTRICIAN,
            description='Need two ceiling fans wired.',
            city='Bengaluru',
            locality='Indiranagar',
            full_address='House 12',
            preferred_completion_date=self.future_date,
            status=ServiceRequest.Status.OPEN,
        )
        self.completed_request = ServiceRequest.objects.create(
            customer=self.customer,
            title='Main Switchboard Repair',
            profession_required=WorkerProfile.Profession.ELECTRICIAN,
            description='Replaced MCB panel.',
            city='Bengaluru',
            locality='HSR',
            full_address='Flat 301',
            preferred_completion_date=self.future_date,
            status=ServiceRequest.Status.COMPLETED,
        )
        self.quote = Quotation.objects.create(
            service_request=self.completed_request,
            worker=self.worker,
            worker_profile=self.worker.worker_profile,
            estimated_total_price='3000.00',
            expected_completion_days=2,
            proposal='Replace old breakers safely.',
            status=Quotation.Status.ACCEPTED,
        )
        self.completed_project = Project.objects.create(
            customer=self.customer,
            worker=self.worker,
            worker_profile=self.worker.worker_profile,
            service_request=self.completed_request,
            accepted_quotation=self.quote,
            title='Main Switchboard Repair',
            status=Project.Status.COMPLETED,
            progress_percentage=100,
            customer_confirmed=True,
            expected_completion_date=self.future_date,
        )
        self.review = Review.objects.create(
            project=self.completed_project,
            customer=self.customer,
            worker=self.worker,
            worker_profile=self.worker.worker_profile,
            rating=5,
            comment='Great electrical repair and very clean finish.',
        )

    def _create_account(self, full_name, email, account_type, profession=''):
        from workers.models import WorkerProfile

        user = User.objects.create_user(
            username=email,
            email=email,
            password='SafeUserPass!9',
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

    def test_permissions_block_guests_customers_and_workers(self):
        admin_urls = [
            reverse('accounts:admin_dashboard'),
            reverse('accounts:admin_users'),
            reverse('accounts:admin_workers'),
            reverse('accounts:admin_requests'),
            reverse('accounts:admin_reviews'),
            reverse('accounts:admin_activity_logs'),
        ]
        # Guest redirected to login
        for url in admin_urls:
            res = self.client.get(url)
            self.assertEqual(res.status_code, 302)
            self.assertIn(reverse('accounts:login'), res.url)

        # Customer blocked with 403
        self.client.force_login(self.customer)
        for url in admin_urls:
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse('accounts:admin_user_toggle_active', args=[self.worker.pk]),
                {'reason': 'Unauthorized attempt'},
            ).status_code,
            403,
        )

        # Worker blocked with 403
        self.client.force_login(self.worker)
        for url in admin_urls:
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse('accounts:admin_review_moderate', args=[self.review.pk]),
                {'action': 'hide', 'reason': 'Unauthorized attempt'},
            ).status_code,
            403,
        )

    def test_admin_login_redirect_and_live_dashboard_stats(self):
        login_res = self.client.post(
            reverse('accounts:login'),
            {'email': 'admin@example.com', 'password': 'StrongAdminPass!9'},
        )
        self.assertRedirects(login_res, reverse('accounts:admin_dashboard'))

        dash = self.client.get(reverse('accounts:admin_dashboard'))
        self.assertEqual(dash.status_code, 200)
        stats = dash.context['stats']
        self.assertEqual(stats['total_users'], 3)
        self.assertEqual(stats['total_customers'], 1)
        self.assertEqual(stats['total_workers'], 1)
        self.assertEqual(stats['total_requests'], 2)
        self.assertEqual(stats['pending_requests'], 1)
        self.assertEqual(stats['total_quotations'], 1)
        self.assertEqual(stats['active_projects'], 0)
        self.assertEqual(stats['completed_projects'], 1)
        self.assertEqual(stats['total_reviews'], 1)
        self.assertEqual(stats['incomplete_workers'], 1)

    def test_user_management_and_password_privacy(self):
        from .models import AdminActivityLog

        self.client.force_login(self.admin_user)
        users_page = self.client.get(reverse('accounts:admin_users'), {'q': 'priya', 'role': 'customer'})
        self.assertEqual(users_page.status_code, 200)
        self.assertContains(users_page, 'Priya Nair')
        self.assertNotContains(users_page, 'Aarav Sharma')
        # Password hash must never be exposed
        self.assertNotContains(users_page, 'pbkdf2_sha256')

        # Deactivate customer with reason -> logged in AdminActivityLog
        self.client.post(
            reverse('accounts:admin_user_toggle_active', args=[self.customer.pk]),
            {'reason': 'Temporary verification hold'},
        )
        self.customer.refresh_from_db()
        self.assertFalse(self.customer.is_active)
        self.assertTrue(
            AdminActivityLog.objects.filter(
                admin_user=self.admin_user,
                action=AdminActivityLog.Action.USER_DEACTIVATED,
                target_id=self.customer.pk,
            ).exists()
        )

        # Admin cannot deactivate themselves
        self.client.post(
            reverse('accounts:admin_user_toggle_active', args=[self.admin_user.pk]),
            {'reason': 'Self test'},
        )
        self.admin_user.refresh_from_db()
        self.assertTrue(self.admin_user.is_active)

    def test_worker_report_request_status_and_review_moderation(self):
        from .models import AdminActivityLog

        self.client.force_login(self.admin_user)

        # Flag & resolve worker report (ratings remain untouched)
        self.client.post(
            reverse('accounts:admin_worker_report_action', args=[self.worker.worker_profile.pk]),
            {'action': 'flag', 'reason': 'Customer complaint under review'},
        )
        self.worker.worker_profile.refresh_from_db()
        self.assertTrue(self.worker.worker_profile.is_reported)
        self.assertEqual(self.worker.worker_profile.average_rating, 5.0)

        # Admin updates service request to permitted status (cancelled) with audit log
        self.client.post(
            reverse('accounts:admin_request_status', args=[self.open_request.pk]),
            {'status': 'cancelled', 'reason': 'Duplicate request confirmed with customer'},
        )
        self.open_request.refresh_from_db()
        self.assertEqual(self.open_request.status, 'cancelled')

        # Disallowed status override (completed) is rejected
        self.client.post(
            reverse('accounts:admin_request_status', args=[self.open_request.pk]),
            {'status': 'completed', 'reason': 'Invalid shortcut'},
        )
        self.open_request.refresh_from_db()
        self.assertEqual(self.open_request.status, 'cancelled')

        # Hide review -> excluded from public rating summary and profile page
        self.client.post(
            reverse('accounts:admin_review_moderate', args=[self.review.pk]),
            {'action': 'hide', 'reason': 'Contains inappropriate language'},
        )
        self.review.refresh_from_db()
        self.assertTrue(self.review.is_hidden)
        self.assertEqual(self.worker.worker_profile.total_reviews, 0)
        self.assertIsNone(self.worker.worker_profile.average_rating)
        pub_profile = self.client.get(reverse('workers:profile_detail', args=[self.worker.worker_profile.pk]))
        self.assertNotContains(pub_profile, 'Great electrical repair and very clean finish.')

        # Restore review -> returns to public rating summary & profile page
        self.client.post(
            reverse('accounts:admin_review_moderate', args=[self.review.pk]),
            {'action': 'restore', 'reason': 'Verified after investigation'},
        )
        self.review.refresh_from_db()
        self.assertFalse(self.review.is_hidden)
        self.assertEqual(self.worker.worker_profile.total_reviews, 1)
        self.assertEqual(self.worker.worker_profile.average_rating, 5.0)

        # All 4 valid mutations were logged
        self.assertEqual(AdminActivityLog.objects.count(), 4)
        logs_page = self.client.get(reverse('accounts:admin_activity_logs'))
        self.assertContains(logs_page, 'Contains inappropriate language')
        self.assertContains(logs_page, 'Duplicate request confirmed with customer')


class SecurityHardeningTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()

        from workers.models import WorkerProfile

        self.customer = User.objects.create_user(
            username='cust.sec@example.com',
            email='cust.sec@example.com',
            password='StrongPassword!9',
        )
        UserProfile.objects.create(
            user=self.customer,
            full_name='Priya Sec',
            phone_number='9876543210',
            account_type=UserProfile.AccountType.CUSTOMER,
        )
        self.worker = User.objects.create_user(
            username='work.sec@example.com',
            email='work.sec@example.com',
            password='StrongPassword!9',
        )
        UserProfile.objects.create(
            user=self.worker,
            full_name='Aarav Sec',
            phone_number='9123456789',
            account_type=UserProfile.AccountType.WORKER,
        )
        self.worker_profile = WorkerProfile.objects.create(
            user=self.worker,
            profession=WorkerProfile.Profession.ELECTRICIAN,
            availability_status=WorkerProfile.AvailabilityStatus.AVAILABLE,
        )

    def tearDown(self):
        from django.core.cache import cache
        cache.clear()

    def test_brute_force_login_rate_limiting(self):
        login_url = reverse('accounts:login')
        for _ in range(5):
            res = self.client.post(
                login_url,
                {'email': 'cust.sec@example.com', 'password': 'WrongPassword!1'},
            )
            self.assertEqual(res.status_code, 200)

        # 6th attempt is rate-limited (HTTP 429) even with the correct password
        blocked = self.client.post(
            login_url,
            {'email': 'cust.sec@example.com', 'password': 'StrongPassword!9'},
        )
        self.assertEqual(blocked.status_code, 429)
        self.assertContains(blocked, 'Too many failed login attempts', status_code=429)

    def test_upload_validation_and_safe_uuid_filename(self):
        from io import BytesIO
        from django.core.exceptions import ValidationError
        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image
        from workers.forms import MAX_IMAGE_SIZE_BYTES, validate_image_file

        # Rejects dangerous / unsupported extension
        with self.assertRaises(ValidationError):
            validate_image_file(SimpleUploadedFile('shell.php', b'<?php echo 1; ?>'))
        with self.assertRaises(ValidationError):
            validate_image_file(SimpleUploadedFile('vector.svg', b'<svg></svg>'))

        # Rejects fake .png containing plain text
        with self.assertRaises(ValidationError):
            validate_image_file(SimpleUploadedFile('fake.png', b'not an image'))

        # Rejects BMP bytes disguised as .jpg
        bmp_buf = BytesIO()
        Image.new('RGB', (20, 20), color=(0, 0, 255)).save(bmp_buf, format='BMP')
        with self.assertRaises(ValidationError):
            validate_image_file(SimpleUploadedFile('spoof.jpg', bmp_buf.getvalue()))

        # Rejects empty and oversized files
        with self.assertRaises(ValidationError):
            validate_image_file(SimpleUploadedFile('empty.png', b''))
        with self.assertRaises(ValidationError):
            validate_image_file(SimpleUploadedFile('huge.png', b'x' * (MAX_IMAGE_SIZE_BYTES + 1)))

        # Valid PNG is accepted and renamed to a safe random UUID filename
        png_buf = BytesIO()
        Image.new('RGB', (40, 40), color=(37, 99, 235)).save(png_buf, format='PNG')
        valid = SimpleUploadedFile('../../my secret photo.png', png_buf.getvalue(), content_type='image/png')
        cleaned = validate_image_file(valid)
        self.assertTrue(cleaned.name.endswith('.png'))
        self.assertNotIn('secret', cleaned.name)
        self.assertNotIn('..', cleaned.name)
        self.assertEqual(len(cleaned.name), 32 + len('.png'))

    def test_open_redirect_protection(self):
        from django.test import RequestFactory
        from .views import _is_safe_internal_url

        req = RequestFactory().get('/', HTTP_HOST='testserver')
        self.assertTrue(_is_safe_internal_url('/requests/', req))
        self.assertFalse(_is_safe_internal_url('https://evil.example.com', req))
        self.assertFalse(_is_safe_internal_url('//evil.example.com', req))
        self.assertFalse(_is_safe_internal_url('/\\evil.example.com', req))

    def test_worker_contact_info_hidden_from_anonymous_visitors(self):
        url = reverse('workers:profile_detail', args=[self.worker_profile.pk])

        # Anonymous visitor cannot see phone/email or direct call/email buttons
        anon = self.client.get(url)
        self.assertEqual(anon.status_code, 200)
        self.assertNotContains(anon, '9123456789')
        self.assertNotContains(anon, 'work.sec@example.com')
        self.assertNotContains(anon, 'Call Worker')
        self.assertContains(anon, 'Log In to Contact Worker')

        # Logged-in customer can view contact options normally
        self.client.force_login(self.customer)
        auth = self.client.get(url)
        self.assertContains(auth, '9123456789')
        self.assertContains(auth, 'work.sec@example.com')
        self.assertContains(auth, 'Call Worker')

    def test_security_headers_and_session_settings(self):
        from django.conf import settings

        res = self.client.get(reverse('services:home'))
        self.assertEqual(res.headers.get('X-Content-Type-Options'), 'nosniff')
        self.assertEqual(res.headers.get('X-Frame-Options'), 'DENY')
        self.assertEqual(res.headers.get('Referrer-Policy'), 'same-origin')
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertEqual(settings.SESSION_COOKIE_SAMESITE, 'Lax')
        self.assertEqual(settings.CSRF_COOKIE_SAMESITE, 'Lax')


class CustomerProfileTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            username='priya.cp@example.com',
            email='priya.cp@example.com',
            password='StrongPassword!9',
            first_name='Priya',
            last_name='Nair',
        )
        self.customer_profile = UserProfile.objects.create(
            user=self.customer,
            full_name='Priya Nair',
            phone_number='9876543210',
            account_type=UserProfile.AccountType.CUSTOMER,
        )
        self.other_customer = User.objects.create_user(
            username='arjun.cp@example.com',
            email='arjun.cp@example.com',
            password='StrongPassword!9',
            first_name='Arjun',
        )
        self.other_profile = UserProfile.objects.create(
            user=self.other_customer,
            full_name='Arjun Menon',
            phone_number='9000011111',
            account_type=UserProfile.AccountType.CUSTOMER,
        )
        self.worker = User.objects.create_user(
            username='worker.cp@example.com',
            email='worker.cp@example.com',
            password='StrongPassword!9',
        )
        UserProfile.objects.create(
            user=self.worker,
            full_name='Aarav Worker',
            phone_number='9123456789',
            account_type=UserProfile.AccountType.WORKER,
        )

    def test_customer_can_view_and_edit_own_profile(self):
        self.client.force_login(self.customer)

        # Dashboard exposes View Profile & Edit Profile links
        dash = self.client.get(reverse('accounts:customer_dashboard'))
        self.assertContains(dash, reverse('accounts:customer_profile'))
        self.assertContains(dash, reverse('accounts:customer_profile_edit'))

        # Profile view shows saved data
        prof_page = self.client.get(reverse('accounts:customer_profile'))
        self.assertEqual(prof_page.status_code, 200)
        self.assertContains(prof_page, 'Priya Nair')
        self.assertContains(prof_page, 'priya.cp@example.com')

        # Edit form pre-fills current saved info
        edit_get = self.client.get(reverse('accounts:customer_profile_edit'))
        self.assertEqual(edit_get.status_code, 200)
        self.assertEqual(edit_get.context['form'].initial['full_name'], 'Priya Nair')
        self.assertEqual(edit_get.context['form'].initial['phone_number'], '9876543210')

        # Save valid updates (when REQUIRE_EMAIL_VERIFICATION=False, stays on profile page)
        edit_post = self.client.post(
            reverse('accounts:customer_profile_edit'),
            {
                'full_name': 'Priya K. Nair',
                'email': 'Priya.Updated@Example.com',
                'phone_number': '+91 98765 00000',
                'city': 'Hyderabad',
                'area_locality': 'Banjara Hills',
                'address': 'Flat 302, Green Residency, Road No. 12',
            },
            follow=True,
        )
        self.assertRedirects(edit_post, reverse('accounts:customer_profile'))
        self.assertContains(edit_post, 'Your profile has been updated successfully.')
        self.assertContains(edit_post, 'Priya K. Nair')
        self.assertContains(edit_post, 'Hyderabad')
        self.assertContains(edit_post, 'Flat 302, Green Residency')

        self.customer.refresh_from_db()
        self.customer_profile.refresh_from_db()
        self.assertEqual(self.customer.email, 'priya.updated@example.com')
        self.assertEqual(self.customer.username, 'priya.updated@example.com')
        self.assertEqual(self.customer.first_name, 'Priya')
        self.assertEqual(self.customer.last_name, 'K. Nair')
        self.assertEqual(self.customer_profile.full_name, 'Priya K. Nair')
        self.assertEqual(self.customer_profile.phone_number, '+91 98765 00000')
        self.assertEqual(self.customer_profile.city, 'Hyderabad')
        self.assertEqual(self.customer_profile.area_locality, 'Banjara Hills')
        self.assertEqual(self.customer_profile.address, 'Flat 302, Green Residency, Road No. 12')

    def test_validation_blocks_duplicate_email_and_invalid_fields(self):
        self.client.force_login(self.customer)
        res = self.client.post(
            reverse('accounts:customer_profile_edit'),
            {
                'full_name': 'A',
                'email': 'ARJUN.CP@example.com',
                'phone_number': 'invalid-phone',
                'city': 'Hyderabad',
                'area_locality': '',
                'address': '',
            },
        )
        self.assertEqual(res.status_code, 200)
        errors = res.context['form'].errors
        self.assertIn('full_name', errors)
        self.assertIn('email', errors)
        self.assertIn('phone_number', errors)
        self.assertContains(res, 'Please correct the errors below')

        # Existing DB record untouched
        self.customer_profile.refresh_from_db()
        self.assertEqual(self.customer_profile.full_name, 'Priya Nair')

    def test_permissions_and_tampering_protection(self):
        prof_url = reverse('accounts:customer_profile')
        edit_url = reverse('accounts:customer_profile_edit')

        # Unauthenticated redirects to login
        self.assertEqual(self.client.get(prof_url).status_code, 302)
        self.assertEqual(self.client.get(edit_url).status_code, 302)

        # Workers blocked (403)
        self.client.force_login(self.worker)
        self.assertEqual(self.client.get(prof_url).status_code, 403)
        self.assertEqual(self.client.get(edit_url).status_code, 403)

        # Tampering with user_id / account_type cannot edit another customer or escalate role
        self.client.force_login(self.customer)
        self.client.post(
            edit_url,
            {
                'user_id': str(self.other_customer.pk),
                'account_type': 'worker',
                'full_name': 'Priya Safe',
                'email': 'priya.cp@example.com',
                'phone_number': '9876543210',
                'city': 'Pune',
                'area_locality': '',
                'address': '',
            },
        )
        self.other_profile.refresh_from_db()
        self.customer_profile.refresh_from_db()
        self.assertEqual(self.other_profile.full_name, 'Arjun Menon')
        self.assertEqual(self.customer_profile.full_name, 'Priya Safe')
        self.assertEqual(self.customer_profile.account_type, UserProfile.AccountType.CUSTOMER)


class PasswordResetTests(TestCase):
    def setUp(self):
        self.customer = User.objects.create_user(
            username='priya.pr@example.com',
            email='priya.pr@example.com',
            password='OldPassword!99',
        )
        UserProfile.objects.create(
            user=self.customer,
            full_name='Priya Reset',
            phone_number='9876543210',
            account_type=UserProfile.AccountType.CUSTOMER,
        )
        self.worker = User.objects.create_user(
            username='aarav.pr@example.com',
            email='aarav.pr@example.com',
            password='OldWorkerPassword!99',
        )
        UserProfile.objects.create(
            user=self.worker,
            full_name='Aarav Reset',
            phone_number='9123456789',
            account_type=UserProfile.AccountType.WORKER,
        )

    def _extract_reset_path(self, email_body):
        import re
        match = re.search(r'https?://[^/\s]+(/accounts/password-reset/[^\s]+)', email_body)
        self.assertIsNotNone(match, msg=f'Reset URL not found in email:\n{email_body}')
        return match.group(1)

    def test_login_page_has_forgot_password_link(self):
        res = self.client.get(reverse('accounts:login'))
        self.assertContains(res, 'Forgot Password?')
        self.assertContains(res, reverse('accounts:password_reset'))

    def test_unknown_email_does_not_leak_account_existence(self):
        from django.core import mail
        mail.outbox.clear()

        known_res = self.client.post(
            reverse('accounts:password_reset'),
            {'email': 'priya.pr@example.com'},
            follow=True,
        )
        known_count = len(mail.outbox)
        mail.outbox.clear()

        unknown_res = self.client.post(
            reverse('accounts:password_reset'),
            {'email': 'nobody.here@example.com'},
            follow=True,
        )
        self.assertRedirects(known_res, reverse('accounts:password_reset_done'))
        self.assertRedirects(unknown_res, reverse('accounts:password_reset_done'))
        self.assertEqual(known_count, 1)
        self.assertEqual(len(mail.outbox), 0)
        self.assertContains(unknown_res, 'If an account exists with the email address you entered')

    def test_full_password_reset_flow_for_customer_and_worker(self):
        from django.core import mail

        for user, old_pw, new_pw in [
            (self.customer, 'OldPassword!99', 'NewStrongCustPass!2027'),
            (self.worker, 'OldWorkerPassword!99', 'NewStrongWorkPass!2027'),
        ]:
            mail.outbox.clear()
            self.client.post(reverse('accounts:password_reset'), {'email': user.email})
            self.assertEqual(len(mail.outbox), 1)
            reset_path = self._extract_reset_path(mail.outbox[0].body)

            # First GET redirects to Django's token-stripped URL (set-password)
            confirm_get = self.client.get(reset_path, follow=True)
            self.assertEqual(confirm_get.status_code, 200)
            self.assertContains(confirm_get, 'Set a new password')
            set_url = confirm_get.request['PATH_INFO']

            # Weak & mismatched passwords rejected by Django validators
            weak_res = self.client.post(set_url, {'new_password1': '12345', 'new_password2': '12345'})
            self.assertEqual(weak_res.status_code, 200)
            self.assertIn('new_password2', weak_res.context['form'].errors)

            mismatch_res = self.client.post(set_url, {'new_password1': new_pw, 'new_password2': 'Different!999'})
            self.assertEqual(mismatch_res.status_code, 200)
            self.assertIn('new_password2', mismatch_res.context['form'].errors)

            # Valid strong password updates hash and redirects to complete
            ok_res = self.client.post(set_url, {'new_password1': new_pw, 'new_password2': new_pw})
            self.assertRedirects(ok_res, reverse('accounts:password_reset_complete'))

            user.refresh_from_db()
            self.assertFalse(user.check_password(old_pw))
            self.assertTrue(user.check_password(new_pw))

            # Re-using the same reset link is now invalid
            reused = self.client.get(reset_path, follow=True)
            self.assertContains(reused, 'Invalid or expired link')

    def test_invalid_token_shows_expired_message(self):
        bad_url = reverse('accounts:password_reset_confirm', args=['MQ', 'invalid-token-123'])
        res = self.client.get(bad_url)
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'Invalid or expired link')


@override_settings(REQUIRE_EMAIL_VERIFICATION=True)
class EmailVerificationTests(TestCase):
    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def tearDown(self):
        from django.core.cache import cache
        cache.clear()

    def _extract_verify_path(self, email_body):
        import re
        match = re.search(r'https?://[^/\s]+(/accounts/verify-email/[^\s]+)', email_body)
        self.assertIsNotNone(match, msg=f'Verify URL not found in email:\n{email_body}')
        return match.group(1)

    def test_customer_registration_sends_email_blocks_until_verified(self):
        from django.core import mail
        mail.outbox.clear()

        reg_res = self.client.post(reverse('accounts:register'), {
            'full_name': 'Priya Verify',
            'email': 'priya.ver@example.com',
            'phone_number': '9876543210',
            'account_type': UserProfile.AccountType.CUSTOMER,
            'password': 'StrongVerifyPass!9',
            'confirm_password': 'StrongVerifyPass!9',
        }, follow=True)
        self.assertRedirects(reg_res, reverse('accounts:verification_pending'))
        self.assertContains(reg_res, 'Verify your email')
        self.assertEqual(len(mail.outbox), 1)
        verify_path = self._extract_verify_path(mail.outbox[0].body)

        user = User.objects.get(email='priya.ver@example.com')
        self.assertFalse(user.profile.email_verified)

        # Unverified customer logging in is sent to verification_pending and blocked from protected pages
        login_res = self.client.post(reverse('accounts:login'), {
            'email': 'priya.ver@example.com',
            'password': 'StrongVerifyPass!9',
        })
        self.assertRedirects(login_res, reverse('accounts:verification_pending'))
        self.assertRedirects(
            self.client.get(reverse('accounts:customer_dashboard')),
            reverse('accounts:verification_pending'),
        )
        self.assertRedirects(
            self.client.get(reverse('services:request_create')),
            reverse('accounts:verification_pending'),
        )

        # Click verification link -> marks verified & unlocks dashboard
        verify_res = self.client.get(verify_path, follow=True)
        user.profile.refresh_from_db()
        self.assertTrue(user.profile.email_verified)
        self.assertIsNotNone(user.profile.email_verified_at)
        self.assertContains(verify_res, 'verified')
        self.assertEqual(self.client.get(reverse('accounts:customer_dashboard')).status_code, 200)

    def test_worker_registration_and_verification_flow(self):
        from django.core import mail
        mail.outbox.clear()

        self.client.post(reverse('accounts:register'), {
            'full_name': 'Aarav Verify',
            'email': 'aarav.ver@example.com',
            'phone_number': '9123456789',
            'account_type': UserProfile.AccountType.WORKER,
            'password': 'StrongVerifyPass!9',
            'confirm_password': 'StrongVerifyPass!9',
        })
        self.assertEqual(len(mail.outbox), 1)
        verify_path = self._extract_verify_path(mail.outbox[0].body)

        user = User.objects.get(email='aarav.ver@example.com')
        self.client.force_login(user)
        # Blocked from worker dashboard & available jobs while unverified
        self.assertRedirects(
            self.client.get(reverse('accounts:worker_dashboard')),
            reverse('accounts:verification_pending'),
        )
        self.assertRedirects(
            self.client.get(reverse('services:available_jobs')),
            reverse('accounts:verification_pending'),
        )

        # Verify -> unlocked
        self.client.get(verify_path)
        user.profile.refresh_from_db()
        self.assertTrue(user.profile.email_verified)
        self.assertEqual(self.client.get(reverse('accounts:worker_dashboard')).status_code, 200)

    def test_invalid_token_and_resend_rate_limiting_and_non_enumeration(self):
        from django.core import mail
        mail.outbox.clear()

        # Invalid/tampered token fails gracefully
        bad_res = self.client.get(
            reverse('accounts:verify_email', args=['invalid-token-xyz']),
            follow=True,
        )
        self.assertContains(bad_res, 'invalid or has expired')

        # Register user (1 email sent, starts 60s cooldown)
        self.client.post(reverse('accounts:register'), {
            'full_name': 'Cooldown User',
            'email': 'cool.ver@example.com',
            'phone_number': '9876543210',
            'account_type': UserProfile.AccountType.CUSTOMER,
            'password': 'StrongVerifyPass!9',
            'confirm_password': 'StrongVerifyPass!9',
        })
        self.assertEqual(len(mail.outbox), 1)

        # Immediate resend is rate-limited (HTTP 429)
        limited = self.client.post(
            reverse('accounts:resend_verification'),
            {'email': 'cool.ver@example.com'},
        )
        self.assertEqual(limited.status_code, 429)
        self.assertContains(limited, 'Please wait 60 seconds', status_code=429)
        self.assertEqual(len(mail.outbox), 1)

        # Unknown email resend sends 0 emails & shows generic confirmation
        unknown = self.client.post(
            reverse('accounts:resend_verification'),
            {'email': 'unknown@example.com'},
            follow=True,
        )
        self.assertContains(unknown, 'If an unverified account exists')
        self.assertEqual(len(mail.outbox), 1)

    def test_changing_email_in_customer_profile_requires_reverification(self):
        from django.core import mail
        mail.outbox.clear()

        user = User.objects.create_user(
            username='existing.ver@example.com',
            email='existing.ver@example.com',
            password='StrongVerifyPass!9',
        )
        UserProfile.objects.create(
            user=user,
            full_name='Existing Customer',
            phone_number='9876543210',
            account_type=UserProfile.AccountType.CUSTOMER,
        )
        self.assertTrue(user.profile.email_verified)
        self.client.force_login(user)

        res = self.client.post(reverse('accounts:customer_profile_edit'), {
            'full_name': 'Existing Customer',
            'email': 'newemail.ver@example.com',
            'phone_number': '9876543210',
            'city': 'Hyderabad',
            'area_locality': '',
            'address': '',
        })
        self.assertRedirects(res, reverse('accounts:verification_pending'))
        user.profile.refresh_from_db()
        self.assertFalse(user.profile.email_verified)
        self.assertEqual(len(mail.outbox), 1)

    def test_registration_and_resend_survive_smtp_failure_and_log_exception(self):
        import smtplib
        from unittest.mock import patch

        with (
            patch('accounts.email_verification.send_mail', side_effect=smtplib.SMTPConnectError(421, b'blocked')),
            self.assertLogs('accounts.email_verification', level='ERROR') as log_ctx,
        ):
            reg_res = self.client.post(
                reverse('accounts:register'),
                {
                    'full_name': 'SMTP Outage User',
                    'email': 'outage.ver@example.com',
                    'phone_number': '9876543210',
                    'account_type': UserProfile.AccountType.CUSTOMER,
                    'password': 'StrongVerifyPass!9',
                    'confirm_password': 'StrongVerifyPass!9',
                },
                follow=True,
            )

        # Must NOT return HTTP 500; user stays unverified and sees helpful warning.
        self.assertRedirects(reg_res, reverse('accounts:verification_pending'))
        self.assertContains(reg_res, 'could not send the verification email')
        self.assertTrue(any('Failed to send verification email' in line for line in log_ctx.output))

        user = User.objects.get(email='outage.ver@example.com')
        self.assertFalse(user.profile.email_verified)

        # Dashboard stays blocked until actually verified.
        self.client.force_login(user)
        self.assertRedirects(
            self.client.get(reverse('accounts:customer_dashboard')),
            reverse('accounts:verification_pending'),
        )

        # Failed resend also handles SMTP error gracefully without HTTP 500 or 429 lockout.
        with (
            patch('accounts.email_verification.send_mail', side_effect=OSError('Network unreachable')),
            self.assertLogs('accounts.email_verification', level='ERROR'),
        ):
            resend_res = self.client.post(reverse('accounts:resend_verification'), follow=True)
        self.assertRedirects(resend_res, reverse('accounts:verification_pending'))
        self.assertContains(resend_res, 'could not send the verification email')

        # Because the failed send did NOT record a cooldown, retrying succeeds cleanly once SMTP recovers.
        from django.core import mail
        mail.outbox.clear()
        ok_resend = self.client.post(reverse('accounts:resend_verification'), follow=True)
        self.assertRedirects(ok_resend, reverse('accounts:verification_pending'))
        self.assertEqual(len(mail.outbox), 1)


class EmailVerificationDisabledByDefaultTests(TestCase):
    def test_new_customer_and_worker_can_register_login_and_access_dashboards_without_email(self):
        from django.conf import settings
        from django.core import mail
        self.assertFalse(settings.REQUIRE_EMAIL_VERIFICATION)
        mail.outbox.clear()

        # Customer registers -> no email sent, goes to login -> accesses dashboard & profile
        cust_reg = self.client.post(reverse('accounts:register'), {
            'full_name': 'Direct Customer',
            'email': 'direct.cust@example.com',
            'phone_number': '9876543210',
            'account_type': UserProfile.AccountType.CUSTOMER,
            'password': 'StrongDirectPass!9',
            'confirm_password': 'StrongDirectPass!9',
        })
        self.assertRedirects(cust_reg, reverse('accounts:login'))
        self.assertEqual(len(mail.outbox), 0)

        cust_login = self.client.post(reverse('accounts:login'), {
            'email': 'direct.cust@example.com',
            'password': 'StrongDirectPass!9',
        })
        self.assertRedirects(cust_login, reverse('accounts:customer_dashboard'))
        self.assertEqual(self.client.get(reverse('accounts:customer_dashboard')).status_code, 200)
        self.assertEqual(self.client.get(reverse('accounts:customer_profile')).status_code, 200)
        self.client.post(reverse('accounts:logout'))

        # Worker registers -> no email sent, goes to login -> accesses dashboard
        work_reg = self.client.post(reverse('accounts:register'), {
            'full_name': 'Direct Worker',
            'email': 'direct.work@example.com',
            'phone_number': '9123456789',
            'account_type': UserProfile.AccountType.WORKER,
            'password': 'StrongDirectPass!9',
            'confirm_password': 'StrongDirectPass!9',
        })
        self.assertRedirects(work_reg, reverse('accounts:login'))
        self.assertEqual(len(mail.outbox), 0)

        work_login = self.client.post(reverse('accounts:login'), {
            'email': 'direct.work@example.com',
            'password': 'StrongDirectPass!9',
        })
        self.assertRedirects(work_login, reverse('accounts:worker_dashboard'))
        self.assertEqual(self.client.get(reverse('accounts:worker_dashboard')).status_code, 200)


class EnsureSuperuserCommandTests(TestCase):
    def _run_cmd(self, env_overrides):
        from io import StringIO
        from unittest.mock import patch
        from django.core.management import call_command

        out, err = StringIO(), StringIO()
        with patch.dict('os.environ', env_overrides, clear=False):
            call_command('ensure_superuser', stdout=out, stderr=err)
        return out.getvalue(), err.getvalue()

    def test_noop_when_env_vars_missing(self):
        out, err = self._run_cmd({'DJANGO_SUPERUSER_EMAIL': '', 'DJANGO_SUPERUSER_PASSWORD': ''})
        self.assertEqual(User.objects.count(), 0)
        self.assertEqual(out, '')
        self.assertEqual(err, '')

    def test_creates_superuser_without_logging_password_and_is_idempotent(self):
        secret = 'UltraStrongSuper!2027'
        out, err = self._run_cmd({
            'DJANGO_SUPERUSER_EMAIL': 'Admin.Boss@Example.com',
            'DJANGO_SUPERUSER_PASSWORD': secret,
        })
        self.assertNotIn(secret, out)
        self.assertNotIn(secret, err)
        self.assertIn('created successfully', out)

        admin = User.objects.get(email='admin.boss@example.com')
        self.assertEqual(admin.username, 'admin.boss@example.com')
        self.assertTrue(admin.is_staff)
        self.assertTrue(admin.is_superuser)
        self.assertTrue(admin.check_password(secret))

        # Running again skips safely without crashing or changing password
        out2, _ = self._run_cmd({
            'DJANGO_SUPERUSER_EMAIL': 'admin.boss@example.com',
            'DJANGO_SUPERUSER_PASSWORD': 'AnotherStrongPassword!99',
        })
        self.assertIn('already exists', out2)
        admin.refresh_from_db()
        self.assertTrue(admin.check_password(secret))

    def test_never_elevates_existing_customer_or_accepts_weak_password(self):
        customer = User.objects.create_user(
            username='cust.safe@example.com',
            email='cust.safe@example.com',
            password='CustomerOriginal!9',
        )
        UserProfile.objects.create(
            user=customer,
            full_name='Normal Customer',
            phone_number='9876543210',
            account_type=UserProfile.AccountType.CUSTOMER,
        )

        # Existing customer email is skipped and NOT elevated
        self._run_cmd({
            'DJANGO_SUPERUSER_EMAIL': 'cust.safe@example.com',
            'DJANGO_SUPERUSER_PASSWORD': 'TryToElevatePass!99',
        })
        customer.refresh_from_db()
        self.assertFalse(customer.is_staff)
        self.assertFalse(customer.is_superuser)
        self.assertTrue(customer.check_password('CustomerOriginal!9'))

        # Weak password rejected without logging the weak value
        weak_pw = '12345'
        out, err = self._run_cmd({
            'DJANGO_SUPERUSER_EMAIL': 'newadmin@example.com',
            'DJANGO_SUPERUSER_PASSWORD': weak_pw,
        })
        self.assertFalse(User.objects.filter(email='newadmin@example.com').exists())
        self.assertNotIn(weak_pw, out)
        self.assertNotIn(weak_pw, err)
        self.assertIn('password strength', err)


class AdminPaginationTests(TestCase):
    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        from services.models import Project, Quotation, Review, ServiceRequest
        from workers.models import WorkerProfile

        self.future_date = timezone.localdate() + timedelta(days=5)
        self.admin_user = User.objects.create_user(
            username='pag.admin@example.com',
            email='pag.admin@example.com',
            password='StrongAdminPass!9',
            is_staff=True,
        )
        self.customers = []
        for i in range(13):
            u = User.objects.create_user(
                username=f'cust{i}@example.com',
                email=f'cust{i}@example.com',
                password='SafePassword!9',
            )
            UserProfile.objects.create(
                user=u,
                full_name=f'Customer {i:02d}',
                phone_number='9876543210',
                account_type=UserProfile.AccountType.CUSTOMER,
            )
            self.customers.append(u)

        self.workers = []
        for i in range(12):
            u = User.objects.create_user(
                username=f'work{i}@example.com',
                email=f'work{i}@example.com',
                password='SafePassword!9',
            )
            UserProfile.objects.create(
                user=u,
                full_name=f'Worker {i:02d}',
                phone_number='9123456789',
                account_type=UserProfile.AccountType.WORKER,
            )
            WorkerProfile.objects.create(
                user=u,
                profession=WorkerProfile.Profession.PLUMBER,
            )
            self.workers.append(u)

        for i in range(13):
            sr = ServiceRequest.objects.create(
                customer=self.customers[i],
                title=f'Plumbing Job {i:02d}',
                profession_required=WorkerProfile.Profession.PLUMBER,
                description='Fix leaking bathroom pipe.',
                city='Hyderabad',
                locality='Madhapur',
                full_address=f'Flat {i}',
                preferred_completion_date=self.future_date,
                status=ServiceRequest.Status.OPEN,
            )
            if i < 12:
                q = Quotation.objects.create(
                    service_request=sr,
                    worker=self.workers[i],
                    worker_profile=self.workers[i].worker_profile,
                    estimated_total_price='1500.00',
                    expected_completion_days=1,
                    proposal='Fast plumbing fix.',
                    status=Quotation.Status.ACCEPTED,
                )
                proj = Project.objects.create(
                    customer=self.customers[i],
                    worker=self.workers[i],
                    worker_profile=self.workers[i].worker_profile,
                    service_request=sr,
                    accepted_quotation=q,
                    title=sr.title,
                    status=Project.Status.COMPLETED,
                    progress_percentage=100,
                    customer_confirmed=True,
                    expected_completion_date=self.future_date,
                )
                Review.objects.create(
                    project=proj,
                    customer=self.customers[i],
                    worker=self.workers[i],
                    worker_profile=self.workers[i].worker_profile,
                    rating=5,
                    comment=f'Great work on job {i:02d}!',
                )

    def test_all_four_admin_lists_paginate_at_10_and_preserve_filters(self):
        self.client.force_login(self.admin_user)

        # 1. Customers list (13 filtered -> 10 on page 1, 3 on page 2)
        u_p1 = self.client.get(reverse('accounts:admin_users'), {'role': 'customer', 'q': 'Customer'})
        self.assertEqual(len(u_p1.context['user_rows']), 10)
        self.assertEqual(u_p1.context['page_obj'].paginator.count, 13)
        self.assertContains(u_p1, 'role=customer')
        self.assertContains(u_p1, 'page=2')
        u_p2 = self.client.get(reverse('accounts:admin_users'), {'role': 'customer', 'q': 'Customer', 'page': '2'})
        self.assertEqual(len(u_p2.context['user_rows']), 3)

        # 2. Workers list (12 plumbers -> 10 on page 1, 2 on page 2)
        w_p1 = self.client.get(reverse('accounts:admin_workers'), {'profession': 'plumber'})
        self.assertEqual(len(w_p1.context['worker_rows']), 10)
        self.assertContains(w_p1, 'profession=plumber')
        w_p2 = self.client.get(reverse('accounts:admin_workers'), {'profession': 'plumber', 'page': '2'})
        self.assertEqual(len(w_p2.context['worker_rows']), 2)

        # 3. Service requests list (13 unresolved -> 10 on page 1, 3 on page 2)
        r_p1 = self.client.get(reverse('accounts:admin_requests'), {'category': 'plumber', 'unresolved': '1'})
        self.assertEqual(len(r_p1.context['service_requests']), 10)
        self.assertContains(r_p1, 'category=plumber')
        self.assertContains(r_p1, 'unresolved=1')
        r_p2 = self.client.get(reverse('accounts:admin_requests'), {'category': 'plumber', 'unresolved': '1', 'page': '2'})
        self.assertEqual(len(r_p2.context['service_requests']), 3)

        # 4. Reviews list (12 visible -> 10 on page 1, 2 on page 2)
        rev_p1 = self.client.get(reverse('accounts:admin_reviews'), {'filter': 'visible'})
        self.assertEqual(len(rev_p1.context['reviews']), 10)
        self.assertContains(rev_p1, 'filter=visible')
        rev_p2 = self.client.get(reverse('accounts:admin_reviews'), {'filter': 'visible', 'page': '2'})
        self.assertEqual(len(rev_p2.context['reviews']), 2)

        # Empty result message still works cleanly
        empty = self.client.get(reverse('accounts:admin_reviews'), {'filter': 'hidden'})
        self.assertContains(empty, 'No reviews matched this filter.')

    def test_pagination_pages_remain_admin_only(self):
        self.client.force_login(self.customers[0])
        self.assertEqual(self.client.get(reverse('accounts:admin_users'), {'page': '2'}).status_code, 403)
        self.assertEqual(self.client.get(reverse('accounts:admin_workers'), {'page': '2'}).status_code, 403)
        self.assertEqual(self.client.get(reverse('accounts:admin_requests'), {'page': '2'}).status_code, 403)
        self.assertEqual(self.client.get(reverse('accounts:admin_reviews'), {'page': '2'}).status_code, 403)
