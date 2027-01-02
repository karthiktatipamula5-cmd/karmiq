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
        self.assertRedirects(response, reverse('accounts:verification_pending'))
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


@override_settings(MEDIA_ROOT=TEMP_MEDIA_ROOT)
class FindWorkersTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEMP_MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.customer = self._create_user(
            full_name='Priya Customer',
            email='priya.find@example.com',
            account_type=UserProfile.AccountType.CUSTOMER,
            create_worker_profile=False,
        )
        # Stray WorkerProfile accidentally attached to a customer account must NEVER appear.
        self.customer_with_stray_wp = self._create_user(
            full_name='Ghost Customer',
            email='ghost.customer@example.com',
            account_type=UserProfile.AccountType.CUSTOMER,
            create_worker_profile=True,
            profession=WorkerProfile.Profession.ELECTRICIAN,
            city='Bengaluru',
            area_locality='Indiranagar',
            skills='Wiring, Lighting',
            years_of_experience=8,
            description='Should never be displayed as a worker.',
        )
        # Inactive worker must NEVER appear.
        self.inactive_worker = self._create_user(
            full_name='Inactive Worker',
            email='inactive.worker@example.com',
            account_type=UserProfile.AccountType.WORKER,
            is_active=False,
            profession=WorkerProfile.Profession.ELECTRICIAN,
            city='Bengaluru',
            skills='Wiring',
            years_of_experience=10,
        )

        # Valid workers across all 7 professions, cities, localities, and experience levels.
        self.electrician = self._create_user(
            full_name='Aarav Sharma',
            email='aarav.find@example.com',
            account_type=UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.ELECTRICIAN,
            skills='Wiring, Panel Upgrades, LED Lighting, Solar, Inverter Setup',
            years_of_experience=7,
            city='Bengaluru',
            area_locality='Indiranagar',
            description='Licensed residential and commercial electrician focused on clean safety-compliant work.',
            with_picture=True,
        )
        self.plumber = self._create_user(
            full_name='Vikram Rao',
            email='vikram.find@example.com',
            account_type=UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.PLUMBER,
            skills='Pipe Fitting, Leak Repair, Bathroom Fixtures',
            years_of_experience=3,
            city='Bengaluru',
            area_locality='Koramangala',
            description='Fast and dependable plumbing repairs for apartments and villas.',
        )
        self.carpenter = self._create_user(
            full_name='Suresh Kumar',
            email='suresh.find@example.com',
            account_type=UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.CARPENTER,
            skills='Modular Kitchen, Wardrobes, Door Fitting',
            years_of_experience=12,
            city='Mumbai',
            area_locality='Andheri West',
            description='Custom teakwood furniture maker and interior carpentry specialist.',
        )
        self.painter = self._create_user(
            full_name='Neha Joshi',
            email='neha.find@example.com',
            account_type=UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.PAINTER,
            skills='Interior Painting, Texture Walls, Waterproofing',
            years_of_experience=5,
            city='Pune',
            area_locality='Baner',
            description='Detail-oriented wall finishing and modern matte painting.',
        )
        self.ac_tech = self._create_user(
            full_name='Imran Khan',
            email='imran.find@example.com',
            account_type=UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.AC_TECHNICIAN,
            skills='Split AC Servicing, Gas Refilling, Duct Cleaning',
            years_of_experience=4,
            city='Bengaluru',
            area_locality='Indiranagar',
            description='Certified cooling technician covering split and central AC units.',
        )
        self.designer = self._create_user(
            full_name='Ananya Mehta',
            email='ananya.find@example.com',
            account_type=UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.INTERIOR_DESIGNER,
            skills='Space Planning, Lighting Design, 3D Layouts',
            years_of_experience=9,
            city='Mumbai',
            area_locality='Bandra',
            description='Contemporary residential interior designer creating calm functional homes.',
        )
        self.other_worker = self._create_user(
            full_name='Ramesh Nair',
            email='ramesh.find@example.com',
            account_type=UserProfile.AccountType.WORKER,
            profession=WorkerProfile.Profession.OTHER,
            skills='False Ceiling, Partition Work',
            years_of_experience=None,
            city='Delhi',
            area_locality='Saket',
            description='Specialist in drywall partitions and acoustic ceilings.',
        )

    def _create_user(
        self,
        full_name,
        email,
        account_type,
        is_active=True,
        create_worker_profile=None,
        profession='',
        skills='',
        years_of_experience=None,
        city='',
        area_locality='',
        description='',
        with_picture=False,
    ):
        user = User.objects.create_user(
            username=email,
            email=email,
            password='SafeFindPassword!1',
            first_name=full_name.split(' ', 1)[0],
            last_name=full_name.split(' ', 1)[1] if ' ' in full_name else '',
            is_active=is_active,
        )
        UserProfile.objects.create(
            user=user,
            full_name=full_name,
            phone_number='9876543210',
            account_type=account_type,
        )
        if create_worker_profile is None:
            create_worker_profile = account_type == UserProfile.AccountType.WORKER
        if create_worker_profile:
            WorkerProfile.objects.create(
                user=user,
                profile_picture=_make_test_image('pic.png') if with_picture else None,
                profession=profession,
                skills=skills,
                years_of_experience=years_of_experience,
                city=city,
                area_locality=area_locality,
                description=description,
            )
        return user

    def test_only_valid_active_workers_are_displayed(self):
        self.client.force_login(self.customer)
        response = self.client.get(reverse('workers:list'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_count'], 7)

        # Valid workers appear
        for name in [
            'Aarav Sharma',
            'Vikram Rao',
            'Suresh Kumar',
            'Neha Joshi',
            'Imran Khan',
            'Ananya Mehta',
            'Ramesh Nair',
        ]:
            self.assertContains(response, name)

        # Customer accounts and inactive worker must NEVER appear
        self.assertNotContains(response, 'Priya Customer')
        self.assertNotContains(response, 'Ghost Customer')
        self.assertNotContains(response, 'Inactive Worker')

        # Public detail page also blocks stray customer WorkerProfile and inactive worker
        self.assertEqual(
            self.client.get(
                reverse('workers:profile_detail', args=[self.customer_with_stray_wp.worker_profile.pk])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse('workers:profile_detail', args=[self.inactive_worker.worker_profile.pk])
            ).status_code,
            404,
        )

    def test_search_by_name_profession_and_skills(self):
        url = reverse('workers:list')

        # Search by worker name (case-insensitive)
        res = self.client.get(url, {'q': 'aarav'})
        self.assertEqual(res.context['total_count'], 1)
        self.assertContains(res, 'Aarav Sharma')

        # Search by profession display label
        res = self.client.get(url, {'q': 'AC Technician'})
        self.assertEqual(res.context['total_count'], 1)
        self.assertContains(res, 'Imran Khan')

        # Search by plural profession alias
        res = self.client.get(url, {'q': 'Electricians'})
        self.assertEqual(res.context['total_count'], 1)
        self.assertContains(res, 'Aarav Sharma')

        # Search by raw profession key
        res = self.client.get(url, {'q': 'interior_designer'})
        self.assertEqual(res.context['total_count'], 1)
        self.assertContains(res, 'Ananya Mehta')

        # Search by skills (case-insensitive substring)
        res = self.client.get(url, {'q': 'leak repair'})
        self.assertEqual(res.context['total_count'], 1)
        self.assertContains(res, 'Vikram Rao')

        # Search by location (city and locality via main search box)
        res_city = self.client.get(url, {'q': 'Pune'})
        self.assertEqual(res_city.context['total_count'], 1)
        self.assertContains(res_city, 'Neha Joshi')

        res_locality = self.client.get(url, {'q': 'Bandra'})
        self.assertEqual(res_locality.context['total_count'], 1)
        self.assertContains(res_locality, 'Ananya Mehta')

    def test_profession_filters_all_seven_and_legacy_service_param(self):
        url = reverse('workers:list')
        expected = {
            WorkerProfile.Profession.ELECTRICIAN: 'Aarav Sharma',
            WorkerProfile.Profession.PLUMBER: 'Vikram Rao',
            WorkerProfile.Profession.CARPENTER: 'Suresh Kumar',
            WorkerProfile.Profession.PAINTER: 'Neha Joshi',
            WorkerProfile.Profession.AC_TECHNICIAN: 'Imran Khan',
            WorkerProfile.Profession.INTERIOR_DESIGNER: 'Ananya Mehta',
            WorkerProfile.Profession.OTHER: 'Ramesh Nair',
        }
        for prof_key, expected_name in expected.items():
            res = self.client.get(url, {'profession': prof_key})
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.context['total_count'], 1)
            self.assertContains(res, expected_name)

        # Backwards-compatible ?service=AC Technicians
        legacy_res = self.client.get(url, {'service': 'AC Technicians'})
        self.assertEqual(legacy_res.context['total_count'], 1)
        self.assertContains(legacy_res, 'Imran Khan')

    def test_location_filters_city_and_locality(self):
        url = reverse('workers:list')

        city_res = self.client.get(url, {'city': 'bengaluru'})
        self.assertEqual(city_res.context['total_count'], 3)
        self.assertContains(city_res, 'Aarav Sharma')
        self.assertContains(city_res, 'Vikram Rao')
        self.assertContains(city_res, 'Imran Khan')

        locality_res = self.client.get(url, {'locality': 'indiranagar'})
        self.assertEqual(locality_res.context['total_count'], 2)
        self.assertContains(locality_res, 'Aarav Sharma')
        self.assertContains(locality_res, 'Imran Khan')
        self.assertNotContains(locality_res, 'Vikram Rao')

        combined_res = self.client.get(url, {'city': 'Mumbai', 'locality': 'Bandra'})
        self.assertEqual(combined_res.context['total_count'], 1)
        self.assertContains(combined_res, 'Ananya Mehta')

    def test_experience_filter_and_invalid_input(self):
        url = reverse('workers:list')

        # 5+ yrs: Aarav (7), Suresh (12), Neha (5), Ananya (9). Excludes NULL (Ramesh).
        res_5 = self.client.get(url, {'experience': '5'})
        self.assertEqual(res_5.context['total_count'], 4)
        self.assertContains(res_5, 'Aarav Sharma')
        self.assertContains(res_5, 'Suresh Kumar')
        self.assertContains(res_5, 'Neha Joshi')
        self.assertContains(res_5, 'Ananya Mehta')
        self.assertNotContains(res_5, 'Imran Khan')
        self.assertNotContains(res_5, 'Ramesh Nair')

        # 10+ yrs: Suresh (12) only
        res_10 = self.client.get(url, {'experience': '10'})
        self.assertEqual(res_10.context['total_count'], 1)
        self.assertContains(res_10, 'Suresh Kumar')

        # Arbitrary valid integer (4+ yrs) reflected in select choices
        res_4 = self.client.get(url, {'experience': '4'})
        self.assertEqual(res_4.context['total_count'], 5)
        self.assertContains(res_4, '4+ years')

        # Non-numeric experience ignored safely
        res_bad = self.client.get(url, {'experience': 'abc'})
        self.assertEqual(res_bad.status_code, 200)
        self.assertEqual(res_bad.context['total_count'], 7)

    def test_combined_filters_and_clear_filters(self):
        url = reverse('workers:list')
        res = self.client.get(
            url,
            {
                'q': 'wiring',
                'profession': WorkerProfile.Profession.ELECTRICIAN,
                'city': 'Bengaluru',
                'locality': 'Indiranagar',
                'experience': '5',
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.context['total_count'], 1)
        self.assertContains(res, 'Aarav Sharma')
        self.assertContains(res, 'Clear Filters')
        self.assertEqual(len(res.context['active_filters']), 5)

    def test_worker_card_details_and_view_profile_with_portfolio(self):
        from .models import PortfolioProject
        project = PortfolioProject.objects.create(
            worker_profile=self.electrician.worker_profile,
            title='Smart Home Panel Upgrade',
            description='Replaced main distribution board and installed smart surge relays.',
            category=WorkerProfile.Profession.ELECTRICIAN,
            location='Indiranagar, Bengaluru',
            completion_date='2026-10-12',
            cover_image=_make_test_image('panel_cover.png'),
        )

        self.client.force_login(self.customer)
        list_res = self.client.get(reverse('workers:list'), {'q': 'Aarav'})
        wp = self.electrician.worker_profile
        self.assertContains(list_res, wp.profile_picture.url)
        self.assertContains(list_res, 'Aarav Sharma')
        self.assertContains(list_res, 'Electrician')
        self.assertContains(list_res, 'Wiring')
        self.assertContains(list_res, 'Panel Upgrades')
        self.assertContains(list_res, '+1 more')
        self.assertContains(list_res, '7')
        self.assertContains(list_res, 'Indiranagar, Bengaluru')
        self.assertContains(list_res, 'Licensed residential and commercial electrician')
        self.assertContains(list_res, '1 completed project')
        self.assertContains(list_res, reverse('workers:profile_detail', args=[wp.pk]))

        # Clicking View Profile shows the existing portfolio project read-only
        detail_res = self.client.get(reverse('workers:profile_detail', args=[wp.pk]))
        self.assertEqual(detail_res.status_code, 200)
        self.assertContains(detail_res, 'Smart Home Panel Upgrade')
        self.assertContains(detail_res, reverse('workers:portfolio_detail', args=[project.pk]))
        self.assertNotContains(detail_res, reverse('workers:profile_edit', args=[wp.pk]))
        self.assertNotContains(detail_res, reverse('workers:portfolio_edit', args=[project.pk]))

    def test_empty_search_results_shows_clear_filters(self):
        res = self.client.get(reverse('workers:list'), {'q': 'NonExistentSkillXYZ'})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.context['total_count'], 0)
        self.assertContains(res, 'No matching workers found')
        self.assertContains(res, 'Clear Filters')

    def test_pagination_and_query_preservation(self):
        # Add 5 more electricians -> total 12 valid workers (7 existing + 5 new)
        for i in range(5):
            self._create_user(
                full_name=f'Extra Electrician {i}',
                email=f'extra.elec{i}@example.com',
                account_type=UserProfile.AccountType.WORKER,
                profession=WorkerProfile.Profession.ELECTRICIAN,
                city='Bengaluru',
                skills='Wiring',
                years_of_experience=2,
            )

        url = reverse('workers:list')
        page1 = self.client.get(url)
        self.assertEqual(page1.status_code, 200)
        self.assertEqual(page1.context['total_count'], 12)
        self.assertEqual(len(page1.context['workers']), 9)
        self.assertTrue(page1.context['page_obj'].has_next())

        page2 = self.client.get(url, {'page': '2'})
        self.assertEqual(page2.status_code, 200)
        self.assertEqual(len(page2.context['workers']), 3)
        self.assertTrue(page2.context['page_obj'].has_previous())

        # Invalid & out-of-range pages handled cleanly
        self.assertEqual(self.client.get(url, {'page': 'abc'}).context['page_obj'].number, 1)
        self.assertEqual(self.client.get(url, {'page': '99'}).context['page_obj'].number, 2)

        # Ensure filters persist in pagination URLs when more than 9 match
        for i in range(5):
            self._create_user(
                full_name=f'More Electrician {i}',
                email=f'more.elec{i}@example.com',
                account_type=UserProfile.AccountType.WORKER,
                profession=WorkerProfile.Profession.ELECTRICIAN,
                city='Bengaluru',
                skills='Wiring',
                years_of_experience=4,
            )
        filtered_page1 = self.client.get(
            url,
            {'profession': WorkerProfile.Profession.ELECTRICIAN, 'city': 'Bengaluru'},
        )
        self.assertEqual(filtered_page1.context['total_count'], 11)
        self.assertContains(filtered_page1, 'profession=electrician')
        self.assertContains(filtered_page1, 'city=Bengaluru')
        self.assertContains(filtered_page1, 'page=2')

    def test_customer_and_worker_access_permissions(self):
        wp = self.electrician.worker_profile

        # Customer can browse & view, cannot edit
        self.client.force_login(self.customer)
        self.assertEqual(self.client.get(reverse('workers:list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('workers:profile_detail', args=[wp.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('workers:profile_edit', args=[wp.pk])).status_code, 403)
        self.client.logout()

        # Another worker can browse & view, cannot edit someone else's profile
        self.client.force_login(self.plumber)
        self.assertEqual(self.client.get(reverse('workers:list')).status_code, 200)
        self.assertEqual(self.client.get(reverse('workers:profile_detail', args=[wp.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('workers:profile_edit', args=[wp.pk])).status_code, 403)

    def test_contact_options_respect_availability_and_ownership(self):
        wp = self.electrician.worker_profile

        # Customer sees Call / Email options when worker is Available
        self.client.force_login(self.customer)
        res_avail = self.client.get(reverse('workers:profile_detail', args=[wp.pk]))
        self.assertContains(res_avail, 'Call Worker')
        self.assertContains(res_avail, 'Send Email')
        self.assertContains(res_avail, 'mailto:aarav.find@example.com')

        # Owner does NOT see Call / Email self-contact buttons
        self.client.force_login(self.electrician)
        res_owner = self.client.get(reverse('workers:profile_detail', args=[wp.pk]))
        self.assertNotContains(res_owner, 'Call Worker')
        self.assertNotContains(res_owner, 'Send Email')

        # When worker is Unavailable, customer sees unavailable notice instead of contact buttons
        wp.availability_status = WorkerProfile.AvailabilityStatus.UNAVAILABLE
        wp.save(update_fields=['availability_status'])
        self.client.force_login(self.customer)
        res_unavail = self.client.get(reverse('workers:profile_detail', args=[wp.pk]))
        self.assertNotContains(res_unavail, 'Call Worker')
        self.assertNotContains(res_unavail, 'Send Email')
        self.assertContains(res_unavail, 'currently marked')


class WorkerRecommendationTests(TestCase):
    def setUp(self):
        from datetime import timedelta
        from django.utils import timezone
        from services.models import Project, Quotation, Review, ServiceRequest

        self.future_date = timezone.localdate() + timedelta(days=5)
        self.customer = self._create_user('Priya Customer', 'priya.rec@example.com', UserProfile.AccountType.CUSTOMER)
        self.other_customer = self._create_user('Arjun Customer', 'arjun.rec@example.com', UserProfile.AccountType.CUSTOMER)

        # Ideal Electrician: exact locality+city, matching skills, 5-star review, 8 yrs exp, budget-fit quote
        self.best_elec = self._create_worker(
            'Aarav Best',
            'aarav.rec@example.com',
            profession=WorkerProfile.Profession.ELECTRICIAN,
            skills='Wiring, Panel Upgrades, LED Lighting',
            years_of_experience=8,
            city='Bengaluru',
            area_locality='Indiranagar',
            description='Licensed residential electrician specializing in concealed wiring and LED lighting.',
        )
        # Second Electrician: different city, fewer matching skills, 2-star review, over-budget quote
        self.weak_elec = self._create_worker(
            'Vikram Far',
            'vikram.rec@example.com',
            profession=WorkerProfile.Profession.ELECTRICIAN,
            skills='Appliance Repair',
            years_of_experience=2,
            city='Delhi',
            area_locality='Saket',
            description='General electrical repair technician.',
        )
        # Missing-info Electrician: only profession + city set (no skills/experience/reviews/quotes)
        self.minimal_elec = self._create_worker(
            'Karan Minimal',
            'karan.rec@example.com',
            profession=WorkerProfile.Profession.ELECTRICIAN,
            skills='',
            years_of_experience=None,
            city='Bengaluru',
            area_locality='',
            description='',
        )
        # Bare incomplete Electrician (no skills, no city, no description) -> excluded!
        self.bare_elec = self._create_worker(
            'Bare Signup',
            'bare.rec@example.com',
            profession=WorkerProfile.Profession.ELECTRICIAN,
            skills='',
            years_of_experience=None,
            city='',
            area_locality='',
            description='',
        )
        # Inactive Electrician -> excluded!
        self.inactive_elec = self._create_worker(
            'Inactive Pro',
            'inactive.rec@example.com',
            profession=WorkerProfile.Profession.ELECTRICIAN,
            skills='Wiring',
            city='Bengaluru',
            is_active=False,
        )
        # Wrong category worker (Plumber) -> excluded when Electrician requested!
        self.plumber = self._create_worker(
            'Ramesh Plumber',
            'ramesh.rec@example.com',
            profession=WorkerProfile.Profession.PLUMBER,
            skills='Wiring, Pipe Fitting',
            city='Bengaluru',
            area_locality='Indiranagar',
        )

        # Real completed projects, quotes, and reviews
        sr1 = ServiceRequest.objects.create(
            customer=self.customer,
            title='Home Wiring Job',
            profession_required=WorkerProfile.Profession.ELECTRICIAN,
            description='Need concealed wiring and LED lights installed.',
            city='Bengaluru',
            locality='Indiranagar',
            full_address='House 10',
            estimated_budget='5000.00',
            preferred_completion_date=self.future_date,
            status=ServiceRequest.Status.COMPLETED,
        )
        q1 = Quotation.objects.create(
            service_request=sr1,
            worker=self.best_elec,
            worker_profile=self.best_elec.worker_profile,
            estimated_total_price='4500.00',
            expected_completion_days=3,
            proposal='Safe concealed copper wiring and lighting setup.',
            status=Quotation.Status.ACCEPTED,
        )
        p1 = Project.objects.create(
            customer=self.customer,
            worker=self.best_elec,
            worker_profile=self.best_elec.worker_profile,
            service_request=sr1,
            accepted_quotation=q1,
            title='Home Wiring Job',
            status=Project.Status.COMPLETED,
            progress_percentage=100,
            customer_confirmed=True,
            expected_completion_date=self.future_date,
        )
        Review.objects.create(
            project=p1,
            customer=self.customer,
            worker=self.best_elec,
            worker_profile=self.best_elec.worker_profile,
            rating=5,
            comment='Excellent neat wiring work and very punctual.',
        )

        # Second worker has an expensive quote and a 2-star review
        sr2 = ServiceRequest.objects.create(
            customer=self.other_customer,
            title='Office Electrical Job',
            profession_required=WorkerProfile.Profession.ELECTRICIAN,
            description='Electrical upgrade job.',
            city='Delhi',
            locality='Saket',
            full_address='Suite 2',
            estimated_budget='10000.00',
            preferred_completion_date=self.future_date,
            status=ServiceRequest.Status.COMPLETED,
        )
        q2 = Quotation.objects.create(
            service_request=sr2,
            worker=self.weak_elec,
            worker_profile=self.weak_elec.worker_profile,
            estimated_total_price='9500.00',
            expected_completion_days=5,
            proposal='Full commercial rate quote.',
            status=Quotation.Status.ACCEPTED,
        )
        p2 = Project.objects.create(
            customer=self.other_customer,
            worker=self.weak_elec,
            worker_profile=self.weak_elec.worker_profile,
            service_request=sr2,
            accepted_quotation=q2,
            title='Office Electrical Job',
            status=Project.Status.COMPLETED,
            progress_percentage=100,
            customer_confirmed=True,
            expected_completion_date=self.future_date,
        )
        Review.objects.create(
            project=p2,
            customer=self.other_customer,
            worker=self.weak_elec,
            worker_profile=self.weak_elec.worker_profile,
            rating=2,
            comment='Arrived late and left unfinished cables.',
        )

        self.open_request = ServiceRequest.objects.create(
            customer=self.customer,
            title='Bedroom LED & Wiring',
            profession_required=WorkerProfile.Profession.ELECTRICIAN,
            description='Need concealed wiring and LED lighting upgrade.',
            city='Bengaluru',
            locality='Indiranagar',
            full_address='Flat 4',
            estimated_budget='5000.00',
            preferred_completion_date=self.future_date,
            status=ServiceRequest.Status.OPEN,
        )

    def _create_user(self, full_name, email, account_type, is_active=True):
        user = User.objects.create_user(
            username=email,
            email=email,
            password='SafeRecPass!9',
            first_name=full_name.split(' ', 1)[0],
            is_active=is_active,
        )
        UserProfile.objects.create(
            user=user,
            full_name=full_name,
            phone_number='9876543210',
            account_type=account_type,
        )
        return user

    def _create_worker(
        self,
        full_name,
        email,
        profession='',
        skills='',
        years_of_experience=None,
        city='',
        area_locality='',
        description='',
        is_active=True,
    ):
        user = self._create_user(full_name, email, UserProfile.AccountType.WORKER, is_active=is_active)
        WorkerProfile.objects.create(
            user=user,
            profession=profession,
            skills=skills,
            years_of_experience=years_of_experience,
            city=city,
            area_locality=area_locality,
            description=description,
        )
        return user

    def test_recommendation_engine_scoring_ranking_and_exclusions(self):
        from .recommendations import recommend_workers

        results = recommend_workers(
            service_category=WorkerProfile.Profession.ELECTRICIAN,
            work_description='Need concealed wiring and LED lighting installed safely',
            preferred_location='Indiranagar, Bengaluru',
            budget='5000',
        )
        names = [item.worker.full_name for item in results]

        # Excludes bare incomplete, inactive, and wrong-category workers
        self.assertNotIn('Bare Signup', names)
        self.assertNotIn('Inactive Pro', names)
        self.assertNotIn('Ramesh Plumber', names)

        # Correct ranking: Aarav Best #1 (high score across all 6 factors)
        self.assertEqual(names[0], 'Aarav Best')
        best = results[0]
        self.assertGreaterEqual(best.score, 85)
        self.assertLessEqual(best.score, 100)
        self.assertEqual(best.average_rating, 5.0)
        self.assertEqual(best.total_reviews, 1)
        self.assertIn('Wiring', best.matched_skills)
        self.assertTrue(any('Electrician' in r for r in best.reasons))
        self.assertTrue(any('Indiranagar' in r for r in best.reasons))
        self.assertTrue(any('budget' in r.lower() for r in best.reasons))

        # Missing-info worker scores safely (0..100) without crashing
        minimal = next(item for item in results if item.worker.full_name == 'Karan Minimal')
        self.assertGreaterEqual(minimal.score, 0)
        self.assertLessEqual(minimal.score, 100)
        self.assertIsNone(minimal.average_rating)
        self.assertFalse(minimal.is_profile_complete)

        # Budget-fitting & high-rated worker clearly beats over-budget low-rated worker
        weak = next(item for item in results if item.worker.full_name == 'Vikram Far')
        self.assertGreater(best.breakdown['budget'], weak.breakdown['budget'])
        self.assertGreater(best.breakdown['rating'], weak.breakdown['rating'])
        self.assertGreater(best.breakdown['location'], weak.breakdown['location'])
        self.assertGreater(best.score, weak.score)

        # All returned scores are sorted descending
        scores = [item.score for item in results]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_no_matching_workers_returns_empty_and_friendly_message(self):
        from .recommendations import recommend_workers

        results = recommend_workers(
            service_category=WorkerProfile.Profession.PAINTER,
            work_description='Interior matte painting for 2BHK',
            preferred_location='Bengaluru',
        )
        self.assertEqual(results, [])

        self.client.force_login(self.customer)
        res = self.client.get(
            reverse('workers:recommendations'),
            {
                'service_category': WorkerProfile.Profession.PAINTER,
                'work_description': 'Interior matte painting for 2BHK',
                'preferred_location': 'Bengaluru',
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'No suitable workers found')

    def test_recommendations_view_prefill_validation_and_permissions(self):
        url = reverse('workers:recommendations')

        # Unauthenticated redirects to login
        anon = self.client.get(url)
        self.assertEqual(anon.status_code, 302)
        self.assertIn(reverse('accounts:login'), anon.url)

        # Workers cannot access customer recommendations page
        self.client.force_login(self.best_elec)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.logout()

        # Customer gets ranked results via form
        self.client.force_login(self.customer)
        res = self.client.get(
            url,
            {
                'service_category': WorkerProfile.Profession.ELECTRICIAN,
                'work_description': 'Need wiring and LED lighting',
                'preferred_location': 'Indiranagar, Bengaluru',
                'budget': '5000',
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'Aarav Best')
        self.assertContains(res, 'Suitability Score')
        self.assertContains(res, 'Why recommended')
        self.assertContains(res, 'Post Service Request')

        # Prefill from own ServiceRequest works
        prefill = self.client.get(url, {'request_id': self.open_request.pk})
        self.assertEqual(prefill.status_code, 200)
        self.assertContains(prefill, 'Pre-filled from your service request')
        self.assertContains(prefill, 'Aarav Best')

        # Cannot prefill from another customer's ServiceRequest
        self.client.force_login(self.other_customer)
        other_prefill = self.client.get(url, {'request_id': self.open_request.pk})
        self.assertEqual(other_prefill.status_code, 200)
        self.assertNotContains(other_prefill, 'Pre-filled from your service request')

        # Invalid inputs show validation errors
        bad = self.client.get(url, {'service_category': '', 'work_description': 'Hi', 'budget': '-10'})
        self.assertEqual(bad.status_code, 200)
        errors = bad.context['form'].errors
        self.assertIn('service_category', errors)
        self.assertIn('work_description', errors)
        self.assertIn('budget', errors)
