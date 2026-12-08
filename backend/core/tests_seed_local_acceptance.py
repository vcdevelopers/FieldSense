from datetime import date
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError
from django.test import TestCase, override_settings

from core.models import Department, Employee, Organization, Role, Site
from core.services.password_service import verify_password

COMMAND = "core.management.commands.seed_local_acceptance"


class SeedLocalAcceptanceTests(TestCase):
    password = "violet-nacre-canoe-74"

    def seed(self, **options):
        output = StringIO()
        # The production path guard is exercised separately against this isolated database.
        with patch(f"{COMMAND}.verify_local_database"):
            call_command("seed_local_acceptance", stdout=output, **options)
        return output.getvalue()

    @override_settings(DEBUG=True)
    def test_apply_rejects_other_database_path(self):
        with patch(f"{COMMAND}.getpass") as prompt, self.assertRaisesMessage(CommandError, "local SQLite"):
            call_command("seed_local_acceptance", apply=True)
        prompt.assert_not_called()
        self.assertFalse(Organization.objects.exists())

    def test_dry_run_plans_fixtures_without_prompts_or_writes(self):
        with patch(f"{COMMAND}.getpass") as prompt:
            self.assertIn("20 fixture records to create", self.seed())
            self.assertIn("No writes", self.seed(dry_run=True))
        prompt.assert_not_called()
        self.assertFalse(Organization.objects.exists())
        self.assertFalse(Employee.objects.exists())

    def test_apply_is_idempotent_and_preserves_global_admin(self):
        global_role = Role.objects.create(roleName="Global Admin", roleCode="ADMIN", rolePriority=1)
        global_admin = Employee.objects.create(
            email="existing-admin@example.test", fullName="Existing Admin", roleId=global_role,
            joiningDate=date(2026, 1, 1), is_global_admin=True,
        )
        with patch(f"{COMMAND}.getpass", side_effect=[self.password] * 2) as prompt:
            self.assertNotIn(self.password, self.seed(apply=True))
            self.assertIn("Already seeded", self.seed(apply=True))
        self.assertEqual(prompt.call_count, 2)
        self.assertEqual(Organization.objects.count(), 2)
        self.assertEqual(Department.objects.count(), 2)
        self.assertEqual(Site.objects.count(), 2)
        self.assertEqual(Role.objects.count(), 7)
        self.assertEqual(Employee.objects.count(), 9)
        global_admin.refresh_from_db()
        self.assertTrue(global_admin.is_global_admin)
        self.assertIsNone(global_admin.organization_id)
        left = Employee.objects.get(email="employee1@acceptance-a.example.test")
        right = Employee.objects.get(email="employee1@acceptance-b.example.test")
        self.assertEqual((left.employeeId, left.fullName), (right.employeeId, right.fullName))
        self.assertNotEqual(left.pk, right.pk)
        self.assertNotEqual(left.organization_id, right.organization_id)
        for employee in (left, right):
            manager = Employee.objects.get(pk=employee.reportingManager)
            self.assertEqual(manager.organization_id, employee.organization_id)
            self.assertEqual(manager.roleId.roleCode, "MANAGER")
            self.assertFalse(employee.is_global_admin)
            self.assertNotEqual(employee.password, self.password)
            self.assertTrue(verify_password(self.password, employee.password)[0])

    def test_conflicting_email_preserves_existing_record(self):
        other = Employee.objects.create(
            email="EMPLOYEE1@acceptance-b.example.test", fullName="Other account",
            joiningDate=date(2026, 1, 1),
        )
        with patch(f"{COMMAND}.getpass") as prompt, self.assertRaisesMessage(CommandError, "Conflicting Employee"):
            self.seed(apply=True)
        prompt.assert_not_called()
        self.assertFalse(Organization.objects.exists())
        other.refresh_from_db()
        self.assertEqual(other.fullName, "Other account")

    def test_database_error_rolls_back_earlier_inserts(self):
        with (
            patch(f"{COMMAND}.getpass", side_effect=[self.password] * 2),
            patch.object(Site, "save", side_effect=IntegrityError),
            self.assertRaisesMessage(CommandError, "No fixture writes were committed"),
        ):
            self.seed(apply=True)
        self.assertFalse(Organization.objects.exists())
        self.assertFalse(Department.objects.exists())

    def test_password_mismatch_writes_nothing(self):
        with (
            patch(f"{COMMAND}.getpass", side_effect=[self.password, "different"]),
            self.assertRaisesMessage(CommandError, "must be non-empty and match"),
        ):
            self.seed(apply=True)
        self.assertFalse(Organization.objects.exists())
