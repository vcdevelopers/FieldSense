"""Isolated acceptance coverage for verified CRM and inventory reconciliation."""
from datetime import date
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth.hashers import is_password_usable
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APITestCase

from core import tests_auth_phase2a4 as baseline
from core.models import Employee
from crm.models import Customer, Distributor, DistributorLink, Lead, SalesTarget, Territory
from inventory.models import ProductOrder, Vendor


@override_settings(SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False, LOGIN_MAX_ATTEMPTS=100)
class VerifiedOwnershipTests(APITestCase):
    password = baseline.Phase2A4AuthorizationTests.password
    setUpTestData = classmethod(baseline.Phase2A4AuthorizationTests.setUpTestData.__func__)
    employee = classmethod(baseline.Phase2A4AuthorizationTests.employee.__func__)
    product = staticmethod(baseline.Phase2A4AuthorizationTests.product)
    sales_profile = staticmethod(baseline.Phase2A4AuthorizationTests.sales_profile)
    session = baseline.Phase2A4AuthorizationTests.session
    setUp = baseline.Phase2A4AuthorizationTests.setUp

    def records(self, org, assignee):
        territory = Territory.objects.create(
            organization=org, sales_employee=assignee, name="Assigned", region="North",
            district="Example", coverageArea="Example",
        )
        distributor = Distributor.objects.create(
            organization=org, distributorId=org.pk, firmName="Assigned distributor",
            yearsOfEstablishment=1, yearsOfExperience=1, dateOfBirth=date(2000, 1, 1),
        )
        link = DistributorLink.objects.create(
            organization=org, distributorId=distributor, sales_territory=territory, firmName="Link",
        )
        link.sales_employees.add(assignee)
        return {
            "territories": territory,
            "distributors": distributor,
            "distributor-links": link,
            "leads": Lead.objects.create(organization=org, name="Lead A", company="Example", source="local"),
            "customers": Customer.objects.create(organization=org, name="Customer"),
            "sales-targets": SalesTarget.objects.create(
                organization=org, employee=assignee, sales_territory=territory, targetValue=350,
                productCategory="Seed", period="2026-Q4",
            ),
        }

    def test_crm_resources_and_reports_serve_verified_org_only(self):
        own = self.records(self.a, self.sales)
        other = self.records(self.b, self.admin_b)
        admin, _ = self.session(self.admin_a)
        for route, record in own.items():
            with self.subTest(route=route):
                response = admin.get(f"/api/crm/{route}/")
                self.assertEqual(response.status_code, 200)
                self.assertEqual({value["id"] for value in response.json()}, {record.pk})
                self.assertEqual(admin.get(f"/api/crm/{route}/{other[route].pk}/").status_code, 404)
        root, _ = self.session(self.global_admin)
        self.assertEqual(root.get("/api/crm/leads/", HTTP_X_ORGANIZATION_ID=self.b.pk).json()[0]["id"], other["leads"].pk)
        self.assertEqual(root.get("/api/crm/leads/", HTTP_X_ORGANIZATION_ID="wrong").status_code, 403)
        report = admin.get("/api/ops/reports/", {"module": "sales-executive"}).json()
        self.assertEqual(next(row["target"] for row in report["data"] if row["employee"] == self.sales.fullName), 350)
        manager, _ = self.session(self.manager)
        self.assertEqual(
            {row["id"] for row in manager.get("/api/crm/distributor-links/").json()},
            {own["distributor-links"].pk},
        )
        self.assertEqual(manager.get("/api/crm/customers/").json(), [])

    def test_crm_assignments_validate_and_preserve_organization(self):
        admin, csrf = self.session(self.admin_a)
        payload = {
            "organization": self.b.pk, "name": "New territory", "region": "North",
            "district": "Example", "coverageArea": "Example", "assignedSalesExecutiveId": self.admin_b.pk,
        }
        self.assertEqual(admin.post("/api/crm/territories/", payload, format="json", **csrf).status_code, 400)
        payload["assignedSalesExecutiveId"] = self.profile.pk
        response = admin.post("/api/crm/territories/", payload, format="json", **csrf)
        self.assertEqual(response.status_code, 201, response.data)
        pk = response.data["id"]
        self.assertEqual(response.data["organization"], self.a.pk)
        self.assertEqual(response.data["sales_employee"], self.sales.pk)
        response = admin.patch(f"/api/crm/territories/{pk}/", {"name": "Updated", "organization": self.b.pk}, format="json", **csrf)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["organization"], self.a.pk)
        Employee.objects.filter(pk=self.sales.pk).update(fullName="Renamed")
        manager, _ = self.session(self.manager)
        self.assertEqual(manager.get(f"/api/crm/territories/{pk}/").status_code, 200)
        Employee.objects.filter(pk=self.sales.pk).update(organization=self.b, employeeId="AFTER-TRANSFER")
        tenant_b, _ = self.session(self.admin_b)
        self.assertEqual(tenant_b.get(f"/api/crm/territories/{pk}/").status_code, 404)
        self.assertEqual(Territory.objects.get(pk=pk).organization_id, self.a.pk)
        self.assertEqual(admin.delete(f"/api/crm/territories/{pk}/", **csrf).status_code, 204)

    def test_reviewed_backfill_is_idempotent_and_does_not_infer_from_payload(self):
        other = Lead.objects.create(name="Conflicting", company="Example", source="legacy")
        Lead.objects.create(name="No evidence", company="Example", source="legacy")
        incomplete = SalesTarget.objects.create(
            employeeId=self.sales.pk, territoryId="legacy", targetValue=99, period="2020-Q1",
        )
        with TemporaryDirectory() as directory:
            manifest = Path(directory) / "evidence.json"
            def run(entries, apply=False):
                manifest.write_text(json.dumps(entries))
                output = StringIO()
                call_command("backfill_crm_ownership", evidence=manifest, apply=apply, batch_size=1, stdout=output)
                return output.getvalue()
            good = dict(model="Lead", pk=self.lead.pk, organization=self.a.pk, source="reviewed-test:1")
            conflict = dict(good, pk=other.pk)
            partial = dict(good, model="SalesTarget", pk=incomplete.pk)
            evidence = [good, conflict, dict(conflict, organization=self.b.pk), partial]
            result = run(evidence)
            for expected in ("eligible=1", "ambiguous=1", "orphaned=1", "conflict=1"):
                self.assertIn(expected, result)
            self.lead.refresh_from_db()
            self.assertIsNone(self.lead.organization_id)
            self.assertIn("assigned=1", run(evidence, apply=True))
            self.assertNotIn("assigned=1", run(evidence, apply=True))
            self.assertIn("conflict=1", run([dict(good, organization=self.b.pk)], apply=True))
        self.lead.refresh_from_db()
        other.refresh_from_db()
        incomplete.refresh_from_db()
        self.assertEqual(self.lead.organization_id, self.a.pk)
        self.assertEqual(self.lead.name, "Legacy Lead")
        self.assertIsNone(other.organization_id)
        self.assertIsNone(incomplete.organization_id)

    def test_booking_reconciliation_and_rejection_preserve_stock(self):
        legacy = ProductOrder.objects.create(
            organization=self.a, productId=self.product_a.pk, locationId=self.warehouse_a.pk,
            employeeId=self.sales.pk, quantity=1, totalPrice=7,
        )
        employee, csrf = self.session(self.sales)
        payload = {"productId": self.product_a.pk, "locationId": self.warehouse_a.pk, "quantity": 2}
        res = employee.post("/api/inventory/orders/", payload, format="json", **csrf)
        self.assertEqual(res.status_code, 201, res.data)
        output = StringIO()
        call_command("reconcile_inventory_bookings", stdout=output)
        for expected in ("missing_reservations=1", "verified_reservations=1", "manual_review=1"):
            self.assertIn(expected, output.getvalue())
        self.stock_a.refresh_from_db()
        self.assertEqual((self.stock_a.quantityAvailable, self.stock_a.quantityReserved), (10, 2))
        admin, csrf = self.session(self.admin_a)
        for status in ("approved", "rejected"):
            rejected = admin.patch(f"/api/inventory/orders/{legacy.pk}/", {"status": status}, format="json", **csrf)
            self.assertEqual(rejected.status_code, 400)
        res = admin.patch(f"/api/inventory/orders/{res.data['id']}/", {"status": "rejected"}, format="json", **csrf)
        self.assertEqual(res.status_code, 200, res.data)
        self.stock_a.refresh_from_db()
        legacy.refresh_from_db()
        self.assertEqual((self.stock_a.quantityAvailable, self.stock_a.quantityReserved, legacy.status), (10, 0, "pending"))

    def test_vendor_without_password_has_unique_unusable_credential(self):
        first = Vendor.objects.create(name="New one", status="Inactive")
        second = Vendor.objects.create(name="New two", status="Inactive")
        self.assertFalse(is_password_usable(first.password))
        self.assertFalse(is_password_usable(second.password))
        self.assertNotEqual(first.password, second.password)


class CRMInventoryMigrationTests(TransactionTestCase):
    previous = [("crm", "0003_territory_geofencingradius"), ("inventory", "0012_add_performance_indexes")]
    current = [("crm", "0004_verified_ownership"), ("inventory", "0013_alter_vendor_password")]

    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def test_upgrade_and_reverse_preserve_legacy_payload_and_vendor_hash(self):
        self.addCleanup(self.migrate, self.current)
        previous = self.migrate(self.previous)
        lead = previous.get_model("crm", "Lead").objects.create(name="Legacy", company="Past", source="original")
        stored = baseline.hash_raw_password("migration-test-only!72")
        vendor = previous.get_model("inventory", "Vendor").objects.create(name="Legacy vendor", password=stored)
        current = self.migrate(self.current)
        row = current.get_model("crm", "Lead").objects.get(pk=lead.pk)
        self.assertIsNone(row.organization_id)
        self.assertEqual((row.name, row.company, row.source), ("Legacy", "Past", "original"))
        self.assertEqual(current.get_model("inventory", "Vendor").objects.get(pk=vendor.pk).password, stored)
        with connection.cursor() as cursor:
            constraints = connection.introspection.get_constraints(cursor, "crm_salestarget")
        self.assertTrue(constraints["crm_salestarget_verified_owner"]["check"])
        self.assertEqual(constraints["crm_salestarget_scope_idx"]["columns"], ["organization_id", "employee_id", "period"])
        connection.check_constraints()
        reverse = self.migrate(self.previous)
        self.assertEqual(reverse.get_model("crm", "Lead").objects.get(pk=lead.pk).source, "original")
        self.assertEqual(reverse.get_model("inventory", "Vendor").objects.get(pk=vendor.pk).password, stored)


@override_settings(SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False, LOGIN_MAX_ATTEMPTS=100)
class SQLiteBookingConcurrencyTests(TransactionTestCase):
    password = baseline.Phase2A4AuthorizationTests.password
    employee = classmethod(baseline.Phase2A4AuthorizationTests.employee.__func__)
    product = staticmethod(baseline.Phase2A4AuthorizationTests.product)
    sales_profile = staticmethod(baseline.Phase2A4AuthorizationTests.sales_profile)
    session = baseline.Phase2A4AuthorizationTests.session

    def test_concurrent_requests_cannot_reserve_more_than_available_stock(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.core.cache import cache
        from django.db import connections

        if connection.vendor != "sqlite":
            self.skipTest("SQLite lock handling applies only to the configured SQLite engine.")
        cache.clear()
        baseline.Phase2A4AuthorizationTests.setUpTestData.__func__(type(self))
        first, creds1 = self.session(self.sales)
        second, creds2 = self.session(self.sales_other)
        payload = {"productId": self.product_a.pk, "locationId": self.warehouse_a.pk, "quantity": 7}
        ready = Barrier(2)

        def book(client, credentials):
            try:
                ready.wait(timeout=10)
                return client.post("/api/inventory/orders/", payload, format="json", **credentials).status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(book, first, creds1), pool.submit(book, second, creds2)]
            outcomes = [job.result(timeout=30) for job in jobs]
        self.assertTrue(set(outcomes) <= {201, 400, 409}, outcomes)
        self.assertLessEqual(outcomes.count(201), 1)
        self.stock_a.refresh_from_db()
        self.assertEqual(self.stock_a.quantityReserved, 7 * outcomes.count(201))
        self.assertEqual(ProductOrder.objects.filter(organization=self.a).count(), outcomes.count(201))
        if 201 not in outcomes:
            res = first.post("/api/inventory/orders/", payload, format="json", **creds1)
            self.assertEqual(res.status_code, 201, res.data)
