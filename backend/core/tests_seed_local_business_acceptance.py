"""Isolated verification of the local CRM and Inventory fixture command."""
from io import StringIO
import secrets
from unittest.mock import patch

from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connection
from django.test import override_settings
from rest_framework.test import APITestCase

from core import tests_auth_phase2a4 as baseline
from core.models import Employee, Organization
from crm.models import DistributorLink, SalesTarget
from inventory.models import InventoryTransaction, Location, Product, ProductOrder, PurchaseOrder, StockLevel, Vendor


COMMAND = "core.management.commands.seed_local_business_acceptance"
PREREQUISITES = "core.management.commands.seed_local_acceptance"
NAME = "seed_local_business_acceptance"


@override_settings(DEBUG=True, SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False, LOGIN_MAX_ATTEMPTS=20)
class BusinessAcceptanceSeedTests(APITestCase):
    password = secrets.token_urlsafe(24)
    session = baseline.Phase2A4AuthorizationTests.session

    @classmethod
    def setUpTestData(cls):
        with (
            patch(f"{PREREQUISITES}.verify_local_database"),
            patch(f"{PREREQUISITES}.getpass", side_effect=[cls.password, cls.password]),
        ):
            call_command("seed_local_acceptance", apply=True, stdout=StringIO())
        cls.employee_a = Employee.objects.get(email="employee1@acceptance-a.example.test")
        cls.manager_a = Employee.objects.get(email="manager@acceptance-a.example.test")
        cls.admin_a = Employee.objects.get(email="admin@acceptance-a.example.test")
        cls.admin_b = Employee.objects.get(email="admin@acceptance-b.example.test")
        cls.org_a = cls.admin_a.organization
        cls.org_b = cls.admin_b.organization

    def setUp(self):
        cache.clear()

    def seed(self, **options):
        output = StringIO()
        with patch(f"{COMMAND}.verify_local_database"), patch(f"{PREREQUISITES}.getpass", side_effect=[self.password] * 2):
            call_command(NAME, stdout=output, **options)
        return output.getvalue()

    def test_default_and_explicit_dry_run_have_no_writes(self):
        with patch(f"{COMMAND}.verify_local_database"), patch(f"{COMMAND}.prompt_password") as prompt:
            for options in ({}, {"dry_run": True}):
                output = StringIO()
                call_command(NAME, stdout=output, **options)
                self.assertIn("Planned organization A: 18 records", output.getvalue())
                self.assertIn("Planned organization B: 18 records", output.getvalue())
                self.assertIn("No writes.", output.getvalue())
            prompt.assert_not_called()
        self.assertFalse(Vendor.objects.exists())
        self.assertFalse(StockLevel.objects.exists())
        self.assertFalse(DistributorLink.objects.exists())

    def test_apply_and_repeat_preserve_accounts_and_opening_inventory(self):
        employee_state = list(Employee.objects.order_by("pk").values_list("pk", "password", "roleId_id", "accountStatus"))
        output = self.seed(apply=True)
        self.assertIn("Created organization A: 18 records", output)
        self.assertIn("Created organization B: 18 records", output)
        self.assertNotIn(self.password, output)
        for org in (self.org_a, self.org_b):
            stock = StockLevel.objects.get(organization=org)
            self.assertEqual((stock.quantityAvailable, stock.quantityReserved), (24, 0))
            txn = InventoryTransaction.objects.get(organization=org)
            self.assertEqual((txn.transactionType, txn.quantityIn, txn.stockAfter), ("OPENING_STOCK", 24, 24))
            target = SalesTarget.objects.get(organization=org)
            self.assertEqual(target.employee.organization_id, org.pk)
            self.assertEqual(target.sales_territory.organization_id, org.pk)
            link = DistributorLink.objects.get(organization=org)
            self.assertEqual(link.distributorId.organization_id, org.pk)
            self.assertEqual(list(link.sales_employees.values_list("pk", flat=True)), [target.employee_id])
        original_hashes = list(Vendor.objects.order_by("pk").values_list("pk", "password"))
        with patch(f"{COMMAND}.prompt_password") as prompt:
            self.assertIn("Planned organization A: 0 records", self.seed(apply=True))
        prompt.assert_not_called()
        self.assertEqual(InventoryTransaction.objects.count(), 2)
        self.assertEqual(Organization.objects.count(), 2)
        self.assertEqual(list(Vendor.objects.order_by("pk").values_list("pk", "password")), original_hashes)
        self.assertEqual(list(Employee.objects.order_by("pk").values_list("pk", "password", "roleId_id", "accountStatus")), employee_state)
        self.assertEqual(ProductOrder.objects.count(), 0)
        self.assertEqual(PurchaseOrder.objects.filter(status="SENT_TO_VENDOR").count(), 2)

    def test_conflict_and_incomplete_stock_pair_are_rejected(self):
        self.seed(apply=True)
        product = Product.objects.get(organization=self.org_a)
        Product.objects.filter(pk=product.pk).update(organization=self.org_b)
        with self.assertRaisesMessage(CommandError, "Conflicting Product"):
            self.seed(apply=True)
        self.assertEqual(Product.objects.get(pk=product.pk).organization_id, self.org_b.pk)
        Product.objects.filter(pk=product.pk).update(organization=self.org_a)
        InventoryTransaction.objects.filter(organization=self.org_a).delete()
        with self.assertRaisesMessage(CommandError, "Incomplete opening stock"):
            self.seed(apply=True)
        self.assertEqual(StockLevel.objects.get(organization=self.org_a).quantityAvailable, 24)
        self.assertEqual(InventoryTransaction.objects.count(), 1)

    def test_apply_refuses_alternate_configuration_before_prompt(self):
        settings = {**connection.settings_dict, "NAME": "/home/rc/FieldSense/backend/local.sqlite3"}
        with (
            patch.object(connection, "settings_dict", settings),
            patch(f"{COMMAND}.prompt_password") as prompt,
            self.assertRaisesMessage(CommandError, "Requires development settings and local SQLite"),
        ):
            call_command(NAME, apply=True, stdout=StringIO())
        prompt.assert_not_called()
        self.assertFalse(Product.objects.exists())

    def test_partial_failure_rolls_back_business_fixtures(self):
        with patch(f"{COMMAND}.record_transaction", side_effect=IntegrityError):
            with self.assertRaisesMessage(CommandError, "rolled back"):
                self.seed(apply=True)
        self.assertFalse(StockLevel.objects.exists())
        self.assertFalse(Vendor.objects.exists())
        self.assertFalse(SalesTarget.objects.exists())
        self.assertEqual(Employee.objects.count(), 8)

    def test_seeded_sales_scope_and_inventory_workflows(self):
        self.seed(apply=True)
        manager, _ = self.session(self.manager_a)
        self.assertEqual(len(manager.get("/api/crm/sales-targets/").json()), 1)
        admin, csrf = self.session(self.admin_a)
        admin_b, _ = self.session(self.admin_b)
        self.assertEqual(len(admin.get("/api/crm/distributor-links/").json()), 1)
        self.assertEqual(admin.get(f"/api/crm/distributor-links/{DistributorLink.objects.get(organization=self.org_b).pk}/").status_code, 404)
        self.assertEqual(len(admin_b.get("/api/inventory/products/").json()), 1)
        employee, employee_csrf = self.session(self.employee_a)
        self.assertEqual(employee.get("/api/crm/sales-targets/").json(), [])
        product = Product.objects.get(organization=self.org_a)
        source = Location.objects.get(organization=self.org_a, name="Acceptance Source")
        destination = Location.objects.get(organization=self.org_a, name="Acceptance Destination")

        for amount, decision in ((2, "approved"), (3, "rejected")):
            res = employee.post("/api/inventory/orders/", {"productId": product.pk, "locationId": source.pk, "quantity": amount}, format="json", **employee_csrf)
            self.assertEqual(res.status_code, 201, res.data)
            order_id = res.data["id"]
            res = admin.patch(f"/api/inventory/orders/{order_id}/", {"status": decision}, format="json", **csrf)
            self.assertEqual(res.status_code, 200, res.data)
        stock = StockLevel.objects.get(organization=self.org_a, locationId=source.pk)
        self.assertEqual((stock.quantityAvailable, stock.quantityReserved), (22, 0))

        vendor, vendor_csrf = self.session(Vendor.objects.get(organization=self.org_a))
        orders = vendor.get("/api/inventory/purchase-orders/").json()
        self.assertEqual(len(orders), 1)
        po = orders[0]["id"]
        res = vendor.patch(f"/api/inventory/purchase-orders/{po}/", {"status": "CONFIRMED"}, format="json", **vendor_csrf)
        self.assertEqual(res.status_code, 200, res.data)
        res = admin.post("/api/inventory/goods-receipts/", {
            "grnNumber": "ACCEPT-TEST-GRN", "purchaseOrder": po,
            "items": [{"productId": product.pk, "orderedQuantity": 6, "receivedQuantity": 6, "acceptedQuantity": 6}],
        }, format="json", **csrf)
        self.assertEqual(res.status_code, 201, res.data)
        res = admin.post("/api/inventory/stock-transfers/", {
            "transferNumber": "ACCEPT-TEST-TRANSFER", "sourceLocationId": source.pk,
            "destinationLocationId": destination.pk, "status": "REQUESTED",
            "items": [{"productId": product.pk, "quantity": 4}],
        }, format="json", **csrf)
        self.assertEqual(res.status_code, 201, res.data)
        transfer_id = res.data["id"]
        for status in ("APPROVED", "RECEIVED"):
            res = admin.patch(f"/api/inventory/stock-transfers/{transfer_id}/", {"status": status}, format="json", **csrf)
            self.assertEqual(res.status_code, 200, res.data)
        stock.refresh_from_db()
        self.assertEqual(stock.quantityAvailable, 24)
        self.assertEqual(StockLevel.objects.get(organization=self.org_a, locationId=destination.pk).quantityAvailable, 4)
        self.assertEqual(StockLevel.objects.get(organization=self.org_b).quantityAvailable, 24)
        self.seed(apply=True)
        stock.refresh_from_db()
        self.assertEqual(stock.quantityAvailable, 24)
        self.assertEqual(InventoryTransaction.objects.filter(transactionType="OPENING_STOCK").count(), 2)
