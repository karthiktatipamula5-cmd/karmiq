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

    def test_customer_registration_creates_profile(self):
        response = self.client.post(reverse('accounts:register'), self.customer_data)
        self.assertRedirects(response, reverse('accounts:login'))

        user = User.objects.get(email='priya@example.com')
        self.assertTrue(user.check_password(self.customer_data['password']))
        self.assertEqual(user.profile.account_type, UserProfile.AccountType.CUSTOMER)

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


class NotificationSystemTests(TestCase):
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
