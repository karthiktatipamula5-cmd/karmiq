from django.test import TestCase
from django.urls import reverse


class WorkersPageTests(TestCase):
    def test_worker_list_page_loads(self):
        response = self.client.get(reverse('workers:list'))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'workers/worker_list.html')

    def test_worker_list_displays_selected_service(self):
        response = self.client.get(reverse('workers:list'), {'service': 'Electricians'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Electricians')
