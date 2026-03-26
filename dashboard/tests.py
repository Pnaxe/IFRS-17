from django.test import TestCase
from django.urls import reverse


class DashboardTests(TestCase):
    """Test cases for dashboard functionality"""

    def test_dashboard_view(self):
        """Test that dashboard view returns 200"""
        response = self.client.get(reverse('dashboard:dashboard'))
        self.assertEqual(response.status_code, 200)