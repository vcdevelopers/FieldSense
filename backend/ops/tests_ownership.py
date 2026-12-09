import json
from datetime import date
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.models.deletion import ProtectedError
from django.test import TestCase, TransactionTestCase

from core.models import Employee, Organization
from .models import AttendanceEntry, TrackingEntry


class BackfillTests(TestCase):
    def setUp(self):
        self.organization = Organization.objects.create(name="Verified organization", domain="verified.test")
        self.other = Organization.objects.create(name="Other organization", domain="other.test")
        self.employee = Employee.objects.create(
            organization=self.organization, employeeId="VERIFIED", fullName="Employee",
            email="employee@verified.test", joiningDate=date(2026, 1, 1),
        )
        self.record = AttendanceEntry.objects.create(
            employeeCode=self.employee.pk, employeeName="Historical name", date=date(2026, 1, 2),
            checkInPhoto="preserved photo",
        )
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.manifest = Path(directory.name) / "evidence.json"

    def evidence(self, **overrides):
        return {
            "model": "AttendanceEntry", "pk": self.record.pk,
            "organization": self.organization.pk, "employee": self.employee.pk,
            "source": "reviewed-test-event:42", **overrides,
        }

    def run_backfill(self, entries=None, **options):
        stdout = StringIO()
        if entries is not None:
            self.manifest.write_text(json.dumps(entries))
            options["evidence"] = self.manifest
        call_command("backfill_ops_ownership", stdout=stdout, batch_size=1, **options)
        self.record.refresh_from_db()
        return stdout.getvalue()

    def test_dry_run_apply_and_repeat_preserve_history(self):
        entry = self.evidence()
        self.assertIn("eligible=1", self.run_backfill([entry], dry_run=True))
        self.assertIsNone(self.record.employee_id)
        self.assertIn("assigned=1", self.run_backfill([entry], apply=True))
        self.assertEqual(self.record.employee_id, self.employee.pk)
        self.assertEqual(self.record.organization_id, self.organization.pk)
        self.assertIn("verified=1", self.run_backfill([entry], apply=True))
        self.assertEqual(self.record.checkInPhoto, "preserved photo")
        self.assertEqual(self.record.employeeName, "Historical name")
        with self.assertRaises(ProtectedError):
            self.employee.delete()

    def test_missing_ambiguous_and_inconsistent_evidence_remains_unresolved(self):
        self.assertIn("orphaned=1", self.run_backfill(dry_run=True))
        incomplete = self.evidence()
        del incomplete["employee"]
        self.assertIn("ambiguous=1", self.run_backfill([incomplete], apply=True))
        self.assertIn("conflict=1", self.run_backfill([self.evidence(organization=self.other.pk)], apply=True))
        self.assertIsNone(self.record.organization_id)

    def test_database_rejects_half_assigned_ownership(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            AttendanceEntry.objects.filter(pk=self.record.pk).update(employee=self.employee)


class OpsOwnershipMigrationTests(TransactionTestCase):
    before = ("ops", "0031_attendanceentry_isregularized")
    after = ("ops", "0035_wallet_display_codes")

    def migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.migrate([target])
        return executor.loader.project_state([target]).apps

    def test_forward_and_reverse_preserve_legacy_payloads(self):
        self.addCleanup(self.migrate, self.after)
        before = self.migrate(self.before)
        legacy = before.get_model("ops", "TrackingEntry").objects.create(
            employeeId="HISTORICAL", employeeName="Historical name", date=date(2026, 1, 2),
            checkInTime="2026-01-02T09:00:00Z", routePath=[[12.0, 77.0]], checkInPhoto="proof",
        )
        after = self.migrate(self.after)
        row = after.get_model("ops", "TrackingEntry").objects.get(pk=legacy.pk)
        self.assertIsNone(row.employee_id)
        self.assertIsNone(row.organization_id)
        self.assertEqual(row.routePath, [[12.0, 77.0]])
        with connection.cursor() as cursor:
            constraints = connection.introspection.get_constraints(cursor, TrackingEntry._meta.db_table)
        self.assertEqual(constraints["track_org_owner_date_idx"]["columns"], ["organization_id", "employee_id", "date"])
        reverse = self.migrate(self.before)
        row = reverse.get_model("ops", "TrackingEntry").objects.get(pk=legacy.pk)
        self.assertEqual(row.checkInPhoto, "proof")
        self.assertEqual(row.routePath, [[12.0, 77.0]])
