from django.test import SimpleTestCase


class DisabledBusinessApiTests(SimpleTestCase):
    def test_crm_and_inventory_endpoints_are_explicitly_unavailable(self):
        routes = (
            ("/api/crm/leads/", "CRM"),
            ("/api/inventory/orders/", "Inventory"),
        )

        for route, feature in routes:
            with self.subTest(route=route):
                response = self.client.get(route)

                self.assertEqual(response.status_code, 503)
                self.assertEqual(
                    response.json(),
                    {
                        "detail": f"{feature} is temporarily unavailable pending a separate review.",
                        "code": "feature_temporarily_unavailable",
                    },
                )

    def test_disabled_business_endpoints_do_not_accept_writes(self):
        for route in ("/api/crm/leads/", "/api/inventory/orders/"):
            with self.subTest(route=route):
                response = self.client.post(route, data={}, content_type="application/json")
                self.assertEqual(response.status_code, 503)

    def test_crm_and_inventory_reports_are_unavailable(self):
        routes = (
            "/api/ops/reports/?module=sales-executive",
            "/api/ops/reports/?module=inventory",
        )

        for route in routes:
            with self.subTest(route=route):
                response = self.client.get(route)
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["code"], "feature_temporarily_unavailable")
