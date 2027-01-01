import shutil
import tempfile
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.models import UserProfile

from .models import WorkerProfile

User = get_user_model()
TEMP_MEDIA_ROOT = tempfile.mkdtemp(prefix='karmiq_test_media_')


def _make_test_image(name='avatar.png', fmt='PNG', size=(120, 120)):
    """Create a real in-memory image file validated by Pillow."""
    buffer = BytesIO()
    image = Image.new('RGB', size, color=(37, 99, 235))
    image.save(buffer, format=fmt)
    return SimpleUploadedFile(name=name, content=buffer.getvalue(), content_type='image/png')


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class WorkerProfileTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.worker_one = self._create_account(
            full_name='Aarav Sharma',
            email='aarav@example.com',
            phone_number='+91 98765 43210',
            password='StrongPassword!9',
            account_type=UserProfile.AccountType.WORKER,
        )
        self.worker_two = self._create_account(
            full_name='Rohan Verma',
            email='rohan@example.com',
            phone_number='+91 99887 76655',
            password='StrongPassword!8',
            account_type=UserProfile.AccountType.WORKER,
        )
        self.customer = self._create_account(
            full_name='Priya Nair',
            email='priya@example.com',
            phone_number='9876501234',
            password='AnotherSafePass!7',
            account_type=UserProfile.AccountType.CUSTOMER,
        )

    def _create_account(self, full_name, email, phone_number, password, account_type):
        user = User.objects.create_user(
            username=email,
            email=email,
            password=password,
            first_name=full_name.split(' ', 1)[0],
        )
        UserProfile.objects.create(
            user=user,
            full_name=full_name,
            phone_number=phone_number,
            account_type=account_type,
        )
        if account_type == UserProfile.AccountType.WORKER:
            WorkerProfile.objects.create(user=user)
        return user

    def test_worker_list_page_loads(self):
        response = self.client.get(reverse('workers:list'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'workers/worker_list.html')

    def test_worker_list_displays_selected_service(self):
        response = self.client.get(reverse('workers:list'), {'service': 'Electricians'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Electricians')

    def test_worker_profile_created_automatically_on_registration(self):
        response = self.client.post(
            reverse('accounts:register'),
            {
                'full_name': 'Karan Patel',
                'email': 'karan@example.com',
                'phone_number': '9123456789',
                'account_type': UserProfile.AccountType.WORKER,
                'password': 'SafeWorkerPass!42',
                'confirm_password': 'SafeWorkerPass!42',
            },
        )
        self.assertRedirects(response, reverse('accounts:login'))
        user = User.objects.get(email='karan@example.com')
        self.assertTrue(hasattr(user, 'worker_profile'))
        self.assertEqual(user.worker_profile.full_name, 'Karan Patel')
        self.assertEqual(user.worker_profile.phone_number, '9123456789')
        self.assertEqual(user.worker_profile.email, 'karan@example.com')
        # Initially 4 of 12 fields set: full_name, email, phone_number, availability_status
        self.assertEqual(user.worker_profile.completion_percentage, 33)

    def test_customer_registration_does_not_create_worker_profile(self):
        self.client.post(
            reverse('accounts:register'),
            {
                'full_name': 'Meera Joshi',
                'email': 'meera@example.com',
                'phone_number': '9123456700',
                'account_type': UserProfile.AccountType.CUSTOMER,
                'password': 'SafeCustomerPass!42',
                'confirm_password': 'SafeCustomerPass!42',
            },
        )
        user = User.objects.get(email='meera@example.com')
        self.assertFalse(WorkerProfile.objects.filter(user=user).exists())

    def test_owner_worker_can_edit_profile_and_upload_image(self):
        wp = self.worker_one.worker_profile
        self.client.force_login(self.worker_one)

        image = _make_test_image('aarav_photo.png')
        response = self.client.post(
            reverse('workers:profile_edit', args=[wp.pk]),
            {
                'full_name': 'Aarav K. Sharma',
                'email': 'aarav.updated@example.com',
                'phone_number': '+91 90000 11111',
                'profession': WorkerProfile.Profession.ELECTRICIAN,
                'skills': 'Wiring, LED Lighting, Panel Upgrades',
                'years_of_experience': 6,
                'city': 'Bengaluru',
                'area_locality': 'Indiranagar',
                'description': 'Licensed residential and commercial electrician.',
                'languages_known': 'English, Hindi, Kannada',
                'availability_status': WorkerProfile.AvailabilityStatus.AVAILABLE,
                'profile_picture': image,
            },
        )
        self.assertRedirects(response, reverse('workers:profile_detail', args=[wp.pk]))

        self.worker_one.refresh_from_db()
        self.worker_one.profile.refresh_from_db()
        wp.refresh_from_db()

        # Verify single source of truth updates cleanly
        self.assertEqual(self.worker_one.email, 'aarav.updated@example.com')
        self.assertEqual(self.worker_one.username, 'aarav.updated@example.com')
        self.assertEqual(self.worker_one.profile.full_name, 'Aarav K. Sharma')
        self.assertEqual(self.worker_one.profile.phone_number, '+91 90000 11111')

        # Verify worker-specific fields & image
        self.assertEqual(wp.profession, WorkerProfile.Profession.ELECTRICIAN)
        self.assertEqual(wp.years_of_experience, 6)
        self.assertEqual(wp.city, 'Bengaluru')
        self.assertEqual(wp.area_locality, 'Indiranagar')
        self.assertEqual(wp.skill_list, ['Wiring', 'LED Lighting', 'Panel Upgrades'])
        self.assertEqual(wp.language_list, ['English', 'Hindi', 'Kannada'])
        self.assertTrue(bool(wp.profile_picture))
        self.assertTrue(wp.profile_picture.name.startswith('worker_profiles/'))
        self.assertEqual(wp.completion_percentage, 100)

    def test_invalid_file_upload_rejected(self):
        wp = self.worker_one.worker_profile
        self.client.force_login(self.worker_one)

        bad_file = SimpleUploadedFile('notes.txt', b'not an image', content_type='text/plain')
        response = self.client.post(
            reverse('workers:profile_edit', args=[wp.pk]),
            {
                'full_name': 'Aarav Sharma',
                'email': 'aarav@example.com',
                'phone_number': '+91 98765 43210',
                'availability_status': WorkerProfile.AvailabilityStatus.AVAILABLE,
                'profile_picture': bad_file,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('profile_picture', response.context['form'].errors)

    def test_worker_can_toggle_availability(self):
        wp = self.worker_one.worker_profile
        self.client.force_login(self.worker_one)

        res = self.client.post(
            reverse('workers:toggle_availability', args=[wp.pk]),
            {'availability_status': WorkerProfile.AvailabilityStatus.UNAVAILABLE},
        )
        self.assertRedirects(res, reverse('workers:profile_detail', args=[wp.pk]))
        wp.refresh_from_db()
        self.assertEqual(wp.availability_status, WorkerProfile.AvailabilityStatus.UNAVAILABLE)

    def test_customer_can_view_worker_profile_without_edit_controls(self):
        wp = self.worker_one.worker_profile
        wp.profession = WorkerProfile.Profession.PLUMBER
        wp.city = 'Pune'
        wp.description = 'Reliable pipe fitting specialist.'
        wp.save()

        self.client.force_login(self.customer)
        response = self.client.get(reverse('workers:profile_detail', args=[wp.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Aarav Sharma')
        self.assertContains(response, 'Plumber')
        self.assertContains(response, 'Pune')
        self.assertContains(response, 'Reliable pipe fitting specialist.')
        self.assertNotContains(response, reverse('workers:profile_edit', args=[wp.pk]))

    def test_customer_cannot_edit_worker_profile_or_toggle_availability(self):
        wp = self.worker_one.worker_profile
        self.client.force_login(self.customer)

        get_edit = self.client.get(reverse('workers:profile_edit', args=[wp.pk]))
        self.assertEqual(get_edit.status_code, 403)

        post_edit = self.client.post(
            reverse('workers:profile_edit', args=[wp.pk]),
            {'full_name': 'Hacked Name'},
        )
        self.assertEqual(post_edit.status_code, 403)

        post_avail = self.client.post(
            reverse('workers:toggle_availability', args=[wp.pk]),
            {'availability_status': WorkerProfile.AvailabilityStatus.UNAVAILABLE},
        )
        self.assertEqual(post_avail.status_code, 403)

        wp.refresh_from_db()
        self.assertEqual(wp.full_name, 'Aarav Sharma')
        self.assertEqual(wp.availability_status, WorkerProfile.AvailabilityStatus.AVAILABLE)

    def test_worker_cannot_edit_another_workers_profile(self):
        target_wp = self.worker_one.worker_profile
        self.client.force_login(self.worker_two)

        # Viewing another worker's profile is allowed, with no edit link
        view_res = self.client.get(reverse('workers:profile_detail', args=[target_wp.pk]))
        self.assertEqual(view_res.status_code, 200)
        self.assertNotContains(view_res, reverse('workers:profile_edit', args=[target_wp.pk]))

        # Editing or toggling another worker's profile is blocked with 403
        get_edit = self.client.get(reverse('workers:profile_edit', args=[target_wp.pk]))
        self.assertEqual(get_edit.status_code, 403)

        post_edit = self.client.post(
            reverse('workers:profile_edit', args=[target_wp.pk]),
            {'full_name': 'Not Allowed'},
        )
        self.assertEqual(post_edit.status_code, 403)

        post_avail = self.client.post(
            reverse('workers:toggle_availability', args=[target_wp.pk]),
            {'availability_status': WorkerProfile.AvailabilityStatus.UNAVAILABLE},
        )
        self.assertEqual(post_avail.status_code, 403)

        target_wp.refresh_from_db()
        self.assertEqual(target_wp.full_name, 'Aarav Sharma')
        self.assertEqual(target_wp.availability_status, WorkerProfile.AvailabilityStatus.AVAILABLE)

    def test_worker_dashboard_contains_profile_links(self):
        wp = self.worker_one.worker_profile
        self.client.force_login(self.worker_one)

        response = self.client.get(reverse('accounts:worker_dashboard'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, reverse('workers:profile_detail', args=[wp.pk]))
        self.assertContains(response, reverse('workers:profile_edit', args=[wp.pk]))
        self.assertContains(response, 'Profile Completion')


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class WorkPortfolioTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.worker_one = self._create_account(
            'Aarav Sharma',
            'aarav.port@example.com',
            '+91 98765 43210',
            'StrongPassword!9',
            UserProfile.AccountType.WORKER,
        )
        self.worker_two = self._create_account(
            'Rohan Verma',
            'rohan.port@example.com',
            '+91 99887 76655',
            'StrongPassword!8',
            UserProfile.AccountType.WORKER,
        )
        self.customer = self._create_account(
            'Priya Nair',
            'priya.port@example.com',
            '9876501234',
            'AnotherSafePass!7',
            UserProfile.AccountType.CUSTOMER,
        )

    def _create_account(self, full_name, email, phone_number, password, account_type):
        user = User.objects.create_user(
            username=email,
            email=email,
            password=password,
            first_name=full_name.split(' ', 1)[0],
        )
        UserProfile.objects.create(
            user=user,
            full_name=full_name,
            phone_number=phone_number,
            account_type=account_type,
        )
        if account_type == UserProfile.AccountType.WORKER:
            WorkerProfile.objects.create(user=user)
        return user

    def _create_project(self, worker_user, title='Kitchen Wiring Upgrade'):
        from .models import PortfolioImage, PortfolioProject
        project = PortfolioProject.objects.create(
            worker_profile=worker_user.worker_profile,
            title=title,
            description='Complete concealed wiring, modular switches, and LED lighting.',
            category=WorkerProfile.Profession.ELECTRICIAN,
            location='Indiranagar, Bengaluru',
            completion_date='2026-11-15',
            cover_image=_make_test_image('cover.png'),
        )
        PortfolioImage.objects.create(project=project, image=_make_test_image('extra1.png'))
        return project

    def test_empty_state_shown_when_no_projects(self):
        self.client.force_login(self.worker_one)
        dash = self.client.get(reverse('accounts:worker_dashboard'))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, 'My Portfolio')
        self.assertContains(dash, 'Add New Project')
        self.assertContains(dash, 'No portfolio projects yet')

        profile = self.client.get(reverse('workers:profile_detail', args=[self.worker_one.worker_profile.pk]))
        self.assertEqual(profile.status_code, 200)
        self.assertContains(profile, 'No projects uploaded yet')

    def test_worker_can_create_project_with_multiple_images(self):
        from .models import PortfolioProject
        self.client.force_login(self.worker_one)

        response = self.client.post(
            reverse('workers:portfolio_create'),
            {
                'title': 'Modern Living Room Painting',
                'category': WorkerProfile.Profession.PAINTER,
                'location': 'Koramangala, Bengaluru',
                'completion_date': '2026-12-01',
                'description': 'Smooth matte interior finish across living and dining area.',
                'cover_image': _make_test_image('living_cover.png'),
                'additional_images': [
                    _make_test_image('angle_1.png'),
                    _make_test_image('angle_2.png'),
                ],
            },
        )
        project = PortfolioProject.objects.get(title='Modern Living Room Painting')
        self.assertRedirects(response, reverse('workers:portfolio_detail', args=[project.pk]))
        self.assertEqual(project.worker_profile, self.worker_one.worker_profile)
        self.assertEqual(project.images.count(), 2)
        self.assertEqual(project.total_images_count, 3)

    def test_invalid_portfolio_image_and_future_date_rejected(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import PortfolioProject

        self.client.force_login(self.worker_one)
        bad_file = SimpleUploadedFile('malware.txt', b'not an image', content_type='text/plain')
        future_date = (timezone.localdate() + timedelta(days=10)).isoformat()

        response = self.client.post(
            reverse('workers:portfolio_create'),
            {
                'title': 'Bad Upload Project',
                'category': WorkerProfile.Profession.CARPENTER,
                'location': 'Mumbai',
                'completion_date': future_date,
                'description': 'Attempting invalid file and future completion date.',
                'cover_image': _make_test_image('valid_cover.png'),
                'additional_images': [bad_file],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('completion_date', response.context['form'].errors)
        self.assertIn('additional_images', response.context['form'].errors)
        self.assertEqual(PortfolioProject.objects.count(), 0)

    def test_owner_can_edit_project_and_remove_gallery_image(self):
        project = self._create_project(self.worker_one)
        extra_img = project.images.first()
        self.client.force_login(self.worker_one)

        response = self.client.post(
            reverse('workers:portfolio_edit', args=[project.pk]),
            {
                'title': 'Updated Kitchen Wiring',
                'category': WorkerProfile.Profession.ELECTRICIAN,
                'location': 'Whitefield, Bengaluru',
                'completion_date': '2026-11-20',
                'description': 'Updated description with surge protection and LED strips.',
                'additional_images': [_make_test_image('extra2.png')],
            },
        )
        self.assertRedirects(response, reverse('workers:portfolio_detail', args=[project.pk]))
        project.refresh_from_db()
        self.assertEqual(project.title, 'Updated Kitchen Wiring')
        self.assertEqual(project.location, 'Whitefield, Bengaluru')
        self.assertEqual(project.images.count(), 2)

        # Remove one gallery image
        del_img_res = self.client.post(
            reverse('workers:portfolio_image_delete', args=[project.pk, extra_img.pk])
        )
        self.assertRedirects(del_img_res, reverse('workers:portfolio_edit', args=[project.pk]))
        self.assertEqual(project.images.count(), 1)

    def test_owner_can_delete_project_with_confirmation(self):
        from .models import PortfolioProject
        project = self._create_project(self.worker_one, title='Temp Bathroom Plumbing')
        self.client.force_login(self.worker_one)

        confirm_page = self.client.get(reverse('workers:portfolio_delete', args=[project.pk]))
        self.assertEqual(confirm_page.status_code, 200)
        self.assertTemplateUsed(confirm_page, 'workers/portfolio_confirm_delete.html')
        self.assertContains(confirm_page, 'Temp Bathroom Plumbing')
        self.assertTrue(PortfolioProject.objects.filter(pk=project.pk).exists())

        post_delete = self.client.post(reverse('workers:portfolio_delete', args=[project.pk]))
        self.assertRedirects(post_delete, reverse('accounts:worker_dashboard'))
        self.assertFalse(PortfolioProject.objects.filter(pk=project.pk).exists())

    def test_customer_can_view_portfolio_without_edit_or_delete_controls(self):
        project = self._create_project(self.worker_one, title='Custom Wardrobe Design')
        self.client.force_login(self.customer)

        profile_res = self.client.get(
            reverse('workers:profile_detail', args=[self.worker_one.worker_profile.pk])
        )
        self.assertEqual(profile_res.status_code, 200)
        self.assertContains(profile_res, 'Custom Wardrobe Design')
        self.assertNotContains(profile_res, reverse('workers:portfolio_edit', args=[project.pk]))
        self.assertNotContains(profile_res, reverse('workers:portfolio_delete', args=[project.pk]))

        detail_res = self.client.get(reverse('workers:portfolio_detail', args=[project.pk]))
        self.assertEqual(detail_res.status_code, 200)
        self.assertContains(detail_res, 'Custom Wardrobe Design')
        self.assertNotContains(detail_res, reverse('workers:portfolio_edit', args=[project.pk]))
        self.assertNotContains(detail_res, reverse('workers:portfolio_delete', args=[project.pk]))

    def test_customer_and_other_worker_cannot_create_edit_or_delete_projects(self):
        from .models import PortfolioProject
        project = self._create_project(self.worker_one, title='Protected Project')
        img = project.images.first()

        # Customer blocked from create, edit, delete, and image removal
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse('workers:portfolio_create')).status_code, 403)
        self.assertEqual(self.client.get(reverse('workers:portfolio_edit', args=[project.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('workers:portfolio_edit', args=[project.pk]), {'title': 'Hack'}).status_code, 403)
        self.assertEqual(self.client.get(reverse('workers:portfolio_delete', args=[project.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('workers:portfolio_delete', args=[project.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('workers:portfolio_image_delete', args=[project.pk, img.pk])).status_code, 403)
        self.client.logout()

        # Another worker blocked from editing or deleting worker_one's project
        self.client.force_login(self.worker_two)
        self.assertEqual(self.client.get(reverse('workers:portfolio_edit', args=[project.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('workers:portfolio_edit', args=[project.pk]), {'title': 'Hack'}).status_code, 403)
        self.assertEqual(self.client.get(reverse('workers:portfolio_delete', args=[project.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('workers:portfolio_delete', args=[project.pk])).status_code, 403)
        self.assertEqual(self.client.post(reverse('workers:portfolio_image_delete', args=[project.pk, img.pk])).status_code, 403)

        project.refresh_from_db()
        self.assertEqual(project.title, 'Protected Project')
        self.assertTrue(PortfolioProject.objects.filter(pk=project.pk).exists())
