"""Session and authorization regressions for protected CRM and Inventory APIs."""
from datetime import date

from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APIClient, APITestCase

from core.models import Employee, Organization, Role
from core.services.password_service import hash_raw_password
from crm.models import Lead, SalesExecutive
from inventory.models import Category, InventoryTransaction, Location, Product, ProductOrder, StockLevel, UOM, Vendor


@override_settings(SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False, LOGIN_MAX_ATTEMPTS=100)
class Phase2A4AuthorizationTests(APITestCase):
    password = "Field-tests-only!73"

    @classmethod
    def setUpTestData(cls):
        cls.password_hash = hash_raw_password(cls.password)
        cls.a = Organization.objects.create(name="CRM Inventory A")
        cls.b = Organization.objects.create(name="CRM Inventory B")
        cls.admin_a = cls.employee("admin-a", "ADMIN", cls.a)
        cls.admin_b = cls.employee("admin-b", "ADMIN", cls.b)
        cls.manager = cls.employee("manager-a", "MANAGER", cls.a)
        cls.sales = cls.employee("sales-a", "SALES_EXEC", cls.a, manager=cls.manager)
        cls.sales_other = cls.employee("other-a", "SALES_EXEC", cls.a)
        cls.global_admin = cls.employee("global", "ADMIN", None, global_admin=True)
        cls.warehouse_a = Location.objects.create(organization=cls.a, name="Warehouse A", type="Warehouse")
        cls.warehouse_b = Location.objects.create(organization=cls.b, name="Warehouse B", type="Warehouse")
        cls.cat_a = Category.objects.create(organization=cls.a, name="Category A", type="Physical")
        cls.cat_b = Category.objects.create(organization=cls.b, name="Category B", type="Physical")
        cls.unit_a = UOM.objects.create(organization=cls.a, name="Unit A", shortCode="A")
        cls.unit_b = UOM.objects.create(organization=cls.b, name="Unit B", shortCode="B")
        cls.product_a = cls.product("SAMPLE-A", cls.a, cls.cat_a, cls.unit_a)
        cls.product_b = cls.product("SAMPLE-B", cls.b, cls.cat_b, cls.unit_b)
        cls.stock_a = StockLevel.objects.create(
            organization=cls.a, productId=cls.product_a.pk, locationId=cls.warehouse_a.pk,
            quantityAvailable=10,
        )
        cls.stock_b = StockLevel.objects.create(
            organization=cls.b, productId=cls.product_b.pk, locationId=cls.warehouse_b.pk,
            quantityAvailable=10,
        )
        cls.vendor = Vendor.objects.create(
            organization=cls.a, name="Vendor A", email="vendor-a@example.test",
            linkedWarehouse=cls.warehouse_a.pk, password=cls.password_hash, status="Active",
        )
        cls.other_vendor = Vendor.objects.create(
            organization=cls.a, name="Other Vendor", email="other@vendor.example.test",
            linkedWarehouse=cls.warehouse_a.pk, password=cls.password_hash, status="Active",
        )
        cls.profile = cls.sales_profile(cls.sales)
        cls.other_profile = cls.sales_profile(cls.sales_other)
        cls.lead = Lead.objects.create(name="Legacy Lead", company="Legacy", source="Local")

    def setUp(self):
        cache.clear()

    @classmethod
    def employee(cls, name, code, org, manager=None, global_admin=False):
        role, _ = Role.objects.get_or_create(
            roleCode=code, organization=org,
            defaults={"roleName": code, "rolePriority": 1, "roleType": "Management"},
        )
        return Employee.objects.create(
            organization=org, roleId=role, email=f"{name}@example.test", fullName=name,
            reportingManager=manager.pk if manager else None, is_global_admin=global_admin,
            password=cls.password_hash, joiningDate=date(2026, 1, 1),
        )

    @staticmethod
    def product(code, org, category, unit):
        return Product.objects.create(
            organization=org, name=code, productId=code, sku=code,
            category=category.pk, uom=unit.pk, brand="Example", sellingPrice=7.0,
        )

    @staticmethod
    def sales_profile(employee):
        return SalesExecutive.objects.create(
            employeeId=employee, fullName=employee.fullName, role="Sales Executive",
            department="Sales", phone="0000000000", email=employee.email, workMode="Field",
        )

    def session(self, account):
        client = APIClient(enforce_csrf_checks=True)
        client.get("/api/auth/csrf/")
        login = client.post(
            "/api/auth/login/", {"email": account.email, "password": self.password}, format="json",
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )
        self.assertEqual(login.status_code, 200, login.data)
        return client, {"HTTP_X_CSRFTOKEN": client.cookies["csrftoken"].value}

    def test_protected_lists_require_sessions_and_disabled_session_is_revoked(self):
        for route in ("/api/crm/leads/", "/api/crm/sales-executives/", "/api/inventory/products/"):
            self.assertEqual(self.client.get(route).status_code, 401)
        client, _ = self.session(self.sales)
        Employee.objects.filter(pk=self.sales.pk).update(accountStatus=False)
        self.assertEqual(client.get("/api/inventory/products/").status_code, 401)

    def test_manager_sales_profile_scope_and_legacy_global_view(self):
        client, csrf = self.session(self.manager)
        self.assertEqual(
            {row["id"] for row in client.get("/api/crm/sales-executives/").json()},
            {self.profile.pk},
        )
        self.assertEqual(client.get(f"/api/crm/sales-executives/{self.other_profile.pk}/").status_code, 404)
        self.assertEqual(client.patch(
            f"/api/crm/sales-executives/{self.profile.pk}/", {"status": "Inactive"}, **csrf, format="json",
        ).status_code, 403)
        self.assertEqual(client.get("/api/crm/leads/").json(), [])
        global_client, _ = self.session(self.global_admin)
        self.assertEqual(global_client.get("/api/crm/leads/").json()[0]["id"], self.lead.pk)
        self.assertEqual(global_client.get("/api/crm/leads/", HTTP_X_ORGANIZATION_ID=self.a.pk).json(), [])

    def test_admin_creates_scoped_sales_profile_and_rejects_external_employee(self):
        client, csrf = self.session(self.admin_a)
        payload = {
            "employeeId": self.admin_b.pk, "fullName": "Supplied", "role": "Sales Executive",
            "department": "Sales", "email": "submitted@example.test", "phone": "0000", "workMode": "Field",
        }
        self.assertEqual(client.post("/api/crm/sales-executives/", payload, format="json", **csrf).status_code, 400)
        payload["employeeId"] = self.manager.pk
        response = client.post("/api/crm/sales-executives/", payload, format="json", **csrf)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["email"], self.manager.email)

    def test_catalog_scope_and_privileged_operations_use_session_identity(self):
        client, csrf = self.session(self.sales)
        forged = {
            "HTTP_X_ORGANIZATION_ID": self.b.pk, "HTTP_X_USER_ID": self.admin_b.pk,
            "HTTP_X_USER_ROLE": "ADMIN",
        }
        response = client.get("/api/inventory/products/", **forged)
        self.assertEqual({row["id"] for row in response.json()}, {self.product_a.pk})
        self.assertEqual(client.post("/api/inventory/stock-levels/add_stock/", {}, format="json", **forged, **csrf).status_code, 403)
        admin, csrf = self.session(self.admin_a)
        path = f"/api/inventory/products/{self.product_b.pk}/"
        self.assertEqual(admin.get(path).status_code, 404)
        self.assertEqual(admin.patch(path, {"name": "Updated"}, format="json", **csrf).status_code, 404)
        self.assertEqual(admin.delete(path, **csrf).status_code, 404)
        path = f"/api/inventory/products/{self.product_a.pk}/"
        self.assertEqual(admin.patch(path, {"category": self.cat_b.pk}, format="json", **csrf).status_code, 400)
        self.assertEqual(admin.patch(path, {"name": "No CSRF"}, format="json").status_code, 403)
        self.product_a.refresh_from_db()
        self.assertEqual(self.product_a.category, self.cat_a.pk)

    def test_global_switch_and_inventory_report_are_scoped(self):
        client, _ = self.session(self.global_admin)
        response = client.get("/api/inventory/products/", HTTP_X_ORGANIZATION_ID=self.b.pk)
        self.assertEqual({row["id"] for row in response.json()}, {self.product_b.pk})
        report = client.get("/api/ops/reports/", {"module": "inventory"}, HTTP_X_ORGANIZATION_ID=self.b.pk)
        self.assertEqual(report.status_code, 200)
        self.assertEqual({row["item"] for row in report.json()["data"]}, {self.product_b.name})
        self.assertEqual(client.get("/api/inventory/products/", HTTP_X_ORGANIZATION_ID="invalid").status_code, 403)

    def test_employee_booking_binds_owner_price_and_reservation(self):
        client, csrf = self.session(self.sales)
        payload = {
            "productId": self.product_a.pk, "locationId": self.warehouse_a.pk,
            "quantity": 2, "totalPrice": 1, "employeeId": self.admin_b.pk, "organization": self.b.pk,
        }
        res = client.post("/api/inventory/orders/", payload, format="json", **csrf)
        self.assertEqual(res.status_code, 201, res.data)
        order = ProductOrder.objects.get(pk=res.data["id"])
        self.assertEqual((order.employeeId, order.organization_id, order.totalPrice), (self.sales.pk, self.a.pk, 14.0))
        self.stock_a.refresh_from_db()
        self.assertEqual(self.stock_a.quantityReserved, 2)
        admin, admin_csrf = self.session(self.admin_a)
        res = admin.patch(f"/api/inventory/orders/{order.pk}/", {"status": "approved"}, format="json", **admin_csrf)
        self.assertEqual(res.status_code, 200, res.data)
        self.stock_a.refresh_from_db()
        self.stock_b.refresh_from_db()
        self.assertEqual((self.stock_a.quantityAvailable, self.stock_a.quantityReserved), (8, 0))
        self.assertEqual((self.stock_b.quantityAvailable, self.stock_b.quantityReserved), (10, 0))
        self.assertEqual(InventoryTransaction.objects.filter(referenceNumber=order.pk).count(), 2)

    def test_vendor_reads_only_own_profile_without_credentials(self):
        client, csrf = self.session(self.vendor)
        res = client.get("/api/inventory/vendors/")
        self.assertEqual({row["id"] for row in res.json()}, {self.vendor.pk})
        self.assertNotIn("password", res.json()[0])
        self.assertEqual(client.get(f"/api/inventory/vendors/{self.other_vendor.pk}/").status_code, 404)
        self.assertEqual(client.post("/api/inventory/categories/", {}, format="json", **csrf).status_code, 403)
        self.assertEqual(client.get("/api/crm/leads/").status_code, 403)

    def test_vendor_creation_uses_verified_organization_and_explicit_password(self):
        client, csrf = self.session(self.admin_a)
        payload = {
            "name": "New Vendor", "type": "Distributor", "contactPerson": "Contact", "phone": "0000000000",
            "email": "new@vendor.example.test", "address": "Example", "gstId": "TEST", "status": "Active",
            "linkedWarehouse": self.warehouse_a.pk, "organization": self.b.pk, "user": self.admin_a.pk,
        }
        self.assertEqual(client.post("/api/inventory/vendors/", payload, format="json", **csrf).status_code, 400)
        payload["password"] = self.password
        res = client.post("/api/inventory/vendors/", payload, format="json", **csrf)
        self.assertEqual(res.status_code, 201, res.data)
        self.assertNotIn("password", res.data)
        vendor = Vendor.objects.get(pk=res.data["id"])
        self.assertEqual(vendor.organization_id, self.a.pk)
        self.assertIsNone(vendor.user_id)
        self.session(vendor)

    def test_purchase_order_receipt_and_stock_adjustment_remain_tenant_bound(self):
        admin, csrf = self.session(self.admin_a)
        order = {
            "poNumber": "TEST-PO", "vendorId": self.vendor.pk, "locationId": self.warehouse_a.pk,
            "status": "SENT_TO_VENDOR",
            "items": [{"productId": self.product_a.pk, "quantity": 3, "purchasePrice": 5, "lineTotal": 15}],
        }
        res = admin.post("/api/inventory/purchase-orders/", order, format="json", **csrf)
        self.assertEqual(res.status_code, 201, res.data)
        po = res.data["id"]
        vendor, vendor_csrf = self.session(self.vendor)
        listing = vendor.get("/api/inventory/purchase-orders/")
        self.assertEqual(listing.status_code, 200, listing.data)
        self.assertEqual(listing.data[0]["items"][0]["productId"], self.product_a.pk)
        res = vendor.patch(
            f"/api/inventory/purchase-orders/{po}/", {"status": "CONFIRMED"}, format="json", **vendor_csrf,
        )
        self.assertEqual(res.status_code, 200, res.data)
        receipt = {
            "grnNumber": "TEST-GRN", "purchaseOrder": po,
            "items": [{"productId": self.product_a.pk, "orderedQuantity": 3, "receivedQuantity": 2, "acceptedQuantity": 2}],
        }
        res = admin.post("/api/inventory/goods-receipts/", receipt, format="json", **csrf)
        self.assertEqual(res.status_code, 201, res.data)
        receipt["grnNumber"] = "TEST-GRN-RETRY"
        self.assertEqual(admin.post("/api/inventory/goods-receipts/", receipt, format="json", **csrf).status_code, 400)
        adjustment = {
            "productId": self.product_a.pk, "locationId": self.warehouse_a.pk, "quantityToAdd": 2,
        }
        self.assertEqual(admin.post("/api/inventory/stock-levels/add_stock/", adjustment, format="json", **csrf).status_code, 200)
        self.stock_a.refresh_from_db()
        self.assertEqual(self.stock_a.quantityAvailable, 14)

    def test_vendor_legacy_default_cannot_create_session(self):
        from core.services.password_service import hash_raw_password
        weak = "Vendor@123"
        Vendor.objects.filter(pk=self.vendor.pk).update(password=hash_raw_password(weak))
        client = APIClient(enforce_csrf_checks=True)
        client.get("/api/auth/csrf/")
        res = client.post(
            "/api/auth/login/", {"email": self.vendor.email, "password": weak}, format="json",
            HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
        )
        self.assertEqual(res.status_code, 401)
