from django.test import TestCase
from django.urls import reverse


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
