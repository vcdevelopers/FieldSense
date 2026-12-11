from django.conf import settings
from django.utils import timezone
from rest_framework.test import APITestCase

from core.authentication import SESSION_AUTH_KEY
from core.models import Employee, Organization, Role
from crm.models import Lead


class Phase2A5SecurityTests(APITestCase):
    def setUp(self):
        self.org_a = Organization.objects.create(name="Security A", domain="security-a.example.test")
        self.org_b = Organization.objects.create(name="Security B", domain="security-b.example.test")
        self.role_a = Role.objects.create(
            organization=self.org_a,
            roleCode="EMPLOYEE",
            roleName="Employee",
            roleType="Operational",
            rolePriority=100,
            activeStatus=True,
        )
        self.role_b = Role.objects.create(
            organization=self.org_b,
            roleCode="EMPLOYEE",
            roleName="Employee",
            roleType="Operational",
            rolePriority=100,
            activeStatus=True,
        )
        self.employee_a = Employee.objects.create(
            fullName="Security Employee A",
            email="security-a@example.test",
            organization=self.org_a,
            roleId=self.role_a,
            password="unused",
            mobileNumber="0000000000",
            joiningDate=timezone.now().date(),
            accountStatus=True,
        )
        self.employee_b = Employee.objects.create(
            fullName="Security Employee B",
            email="security-b@example.test",
            organization=self.org_b,
            roleId=self.role_b,
            password="unused",
            mobileNumber="0000000000",
            joiningDate=timezone.now().date(),
            accountStatus=True,
        )

    def login(self, employee):
        session = self.client.session
        session[SESSION_AUTH_KEY] = {
            "principal_type": "employee",
            "principal_id": str(employee.id),
            "pwd_fp": __import__(
                "core.services.password_service", fromlist=["compute_password_fingerprint"]
            ).compute_password_fingerprint(employee.password),
        }
        session.save()

    def test_drf_defaults_are_authenticated_and_not_allow_any(self):
        classes = settings.REST_FRAMEWORK
        self.assertIn(
            "core.authentication.EmployeeSessionAuthentication",
            classes["DEFAULT_AUTHENTICATION_CLASSES"],
        )
        self.assertIn(
            "core.permissions.IsAuthenticatedPrincipal",
            classes["DEFAULT_PERMISSION_CLASSES"],
        )
        self.assertNotIn(
            "rest_framework.permissions.AllowAny",
            classes["DEFAULT_PERMISSION_CLASSES"],
        )

    def test_anonymous_requests_cannot_access_registered_protected_resources(self):
        for path in (
            "/api/employees/",
            "/api/crm/leads/",
            "/api/inventory/products/",
            "/api/ops/attendance/",
            "/api/ops/reports/",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertIn(response.status_code, (401, 403))

    def test_authenticated_employee_can_read_crm_and_inventory_apis(self):
        Lead.objects.create(name="Legacy lead", company="Legacy Co", source="test")
        self.login(self.employee_a)

        crm_response = self.client.get("/api/crm/leads/")
        inventory_response = self.client.get("/api/inventory/products/")
        sales_report_response = self.client.get("/api/ops/reports/?module=sales-executive")
        inventory_report_response = self.client.get("/api/ops/reports/?module=inventory")

        self.assertEqual(crm_response.status_code, 200)
        self.assertEqual(crm_response.json()[0]["name"], "Legacy lead")
        self.assertEqual(inventory_response.status_code, 200)
        self.assertEqual(sales_report_response.status_code, 200)
        self.assertEqual(inventory_report_response.status_code, 200)

    def test_public_csrf_login_and_registration_contract(self):
        self.assertEqual(self.client.get("/api/auth/csrf/").status_code, 200)
        response = self.client.post("/api/auth/login/", {"email": "", "password": ""}, format="json")
        self.assertEqual(response.status_code, 401)

    def test_legacy_identity_headers_cannot_spoof_employee_or_tenant(self):
        self.login(self.employee_a)
        response = self.client.get(
            "/api/employees/",
            HTTP_X_USER_ID=str(self.employee_b.id),
            HTTP_X_USER_ROLE="ADMIN",
            HTTP_X_ORGANIZATION_ID=str(self.org_b.id),
        )
        self.assertEqual(response.status_code, 200)
        ids = {row["id"] for row in response.json()}
        self.assertIn(str(self.employee_a.id), ids)
        self.assertNotIn(str(self.employee_b.id), ids)

