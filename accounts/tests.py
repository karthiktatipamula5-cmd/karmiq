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
