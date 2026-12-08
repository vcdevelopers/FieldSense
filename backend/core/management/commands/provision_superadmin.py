"""Explicitly provision a database-backed Global Superadmin Employee account."""

from datetime import date
import getpass
import sys
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import Employee, Role
from core.services.password_service import hash_raw_password


class Command(BaseCommand):
    help = "Explicitly provision a database-backed Global Superadmin (organization=None, role=ADMIN)."

    def add_arguments(self, parser):
        parser.add_argument("--email", type=str, required=True, help="Superadmin email address")
        parser.add_argument("--name", type=str, default="Super Admin", help="Full name")
        parser.add_argument(
            "--password-stdin",
            action="store_true",
            help="Read superadmin password from stdin (avoids CLI argument exposure)",
        )
        parser.add_argument(
            "--update-password",
            action="store_true",
            help="Update password if the superadmin account already exists",
        )

    def handle(self, *args, **options):
        email = options["email"].strip().lower()
        name = options["name"].strip()
        if options["password_stdin"]:
            raw_password = sys.stdin.readline().rstrip("\r\n")
        else:
            raw_password = getpass.getpass("Enter superadmin password: ")
            confirm = getpass.getpass("Confirm superadmin password: ")
            if raw_password != confirm:
                raise CommandError("Passwords do not match.")

        if len(raw_password) < 8:
            raise CommandError("Superadmin password must be at least 8 characters long.")

        hashed = hash_raw_password(raw_password)

        with transaction.atomic():
            role, _ = Role.objects.get_or_create(
                roleCode="ADMIN",
                organization=None,
                defaults={
                    "roleName": "Superadmin",
                    "roleType": "Management",
                    "defaultDashboard": "organizations",
                    "rolePriority": 1,
                    "activeStatus": True,
                },
            )

            existing = Employee.objects.filter(email=email, is_deleted=False).first()
            if existing:
                if not options["update_password"]:
                    raise CommandError(
                        f"An active account with email '{email}' already exists. Pass --update-password to rotate."
                    )
                existing.password = hashed
                existing.roleId = role
                existing.organization = None
                existing.accountStatus = True
                existing.is_global_admin = True
                existing.save(
                    update_fields=["password", "roleId", "organization", "accountStatus", "is_global_admin"]
                )
                self.stdout.write(self.style.SUCCESS(f"Updated Global Superadmin credentials for {email}."))
                return

            admin_emp = Employee.objects.create(
                fullName=name,
                email=email,
                mobileNumber="0000000000",
                password=hashed,
                roleId=role,
                organization=None,
                designation="System Administrator",
                employmentType="Full-time",
                workMode="Office",
                joiningDate=date.today(),
                accountStatus=True,
                is_global_admin=True,
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"Provisioned Global Superadmin account (id={admin_emp.id}, employeeId={admin_emp.employeeId})."
                )
            )
