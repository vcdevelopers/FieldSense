from django.test import SimpleTestCase


class BusinessApiAvailabilityTests(SimpleTestCase):
    def test_crm_and_inventory_endpoints_are_registered_and_require_authentication(self):
        routes = ("/api/crm/leads/", "/api/inventory/orders/")

        for route in routes:
            with self.subTest(route=route):
                response = self.client.get(route)
                self.assertIn(response.status_code, (401, 403))

    def test_anonymous_writes_to_business_endpoints_require_authentication(self):
        for route in ("/api/crm/leads/", "/api/inventory/orders/"):
            with self.subTest(route=route):
                response = self.client.post(route, data={}, content_type="application/json")
                self.assertIn(response.status_code, (401, 403))

    def test_crm_and_inventory_reports_require_authentication(self):
        routes = (
            "/api/ops/reports/?module=sales-executive",
            "/api/ops/reports/?module=inventory",
        )

        for route in routes:
            with self.subTest(route=route):
                response = self.client.get(route)
                self.assertIn(response.status_code, (401, 403))
