"""Seed synthetic tenant fixtures in the approved FieldSense development database."""
from datetime import date
from getpass import GetPassWarning, getpass
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
from warnings import catch_warnings, simplefilter

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, connection, transaction
from django.db.models import Q

from core.models import Department, Employee, Organization, Role, Site
from core.services.password_service import hash_raw_password

LOCAL_DATABASE = Path("/home/rc/FieldSense/backend/db.sqlite3")
MODULES = ["Master Setup", "Employee Portal", "Daily Tracking", "Team Tracking", "Reports", "reports"]
ROLES = (
    ("ADMIN", "Organization Admin", "Management", "admin-dashboard", 1),
    ("MANAGER", "Manager", "Management", "rm-dashboard", 2),
    ("EMPLOYEE", "Employee", "Execution", "employee-dashboard", 3),
)
ACCOUNTS = (
    ("admin", "ADMIN", "Acceptance Admin", "ACC0001"),
    ("manager", "MANAGER", "Acceptance Manager", "ACC0002"),
    ("employee1", "EMPLOYEE", "Acceptance Employee One", "ACC0003"),
    ("employee2", "EMPLOYEE", "Acceptance Employee Two", "ACC0004"),
)


def fixture_id(domain, key):
    return str(uuid5(NAMESPACE_URL, f"https://{domain}/fieldsense-acceptance/{key}"))


def verify_local_database():
    if (
        not settings.DEBUG
        or connection.vendor != "sqlite"
        or Path(connection.settings_dict["NAME"]).resolve() != LOCAL_DATABASE
        or not LOCAL_DATABASE.is_file()
    ):
        raise CommandError(f"Requires development settings and local SQLite at {LOCAL_DATABASE}.")


def fixture_plan():
    for tenant in ("a", "b"):
        domain = f"acceptance-{tenant}.example.test"
        org_id = fixture_id(domain, "organization")
        dept_id = fixture_id(domain, "department")
        site_id = fixture_id(domain, "site")
        name = f"FieldSense Local Acceptance {tenant.upper()}"
        yield Organization, Q(name__iexact=name) | Q(domain__iexact=domain), dict(
            id=org_id, name=name, domain=domain, modulesEnabled=MODULES, is_deleted=False,
        )
        yield Department, Q(organization_id=org_id, departmentCode__iexact="ACC"), dict(
            id=dept_id, organization_id=org_id, departmentCode="ACC", departmentName="Acceptance",
            trackingEnabled=True, is_deleted=False, activeStatus=True,
        )
        yield Site, Q(organization_id=org_id, siteCode__iexact="ACC"), dict(
            id=site_id, organization_id=org_id, siteCode="ACC", name="Acceptance Site",
            modulesEnabled=MODULES, status="Active", is_deleted=False,
        )
        for code, name, kind, dashboard, priority in ROLES:
            yield Role, Q(organization_id=org_id, roleCode__iexact=code), dict(
                id=fixture_id(domain, code), organization_id=org_id, roleCode=code, roleName=name,
                roleType=kind, defaultDashboard=dashboard, rolePriority=priority,
                activeStatus=True, is_deleted=False,
            )
        for key, role, name, code in ACCOUNTS:
            email = f"{key}@{domain}"
            yield Employee, Q(email__iexact=email) | Q(organization_id=org_id, employeeId=code), dict(
                id=fixture_id(domain, key), email=email, employeeId=code, fullName=name,
                organization_id=org_id, roleId_id=fixture_id(domain, role),
                departmentId_id=dept_id, siteId_id=site_id,
                mobileNumber="0000000000", designation=role.title(), employmentType="Full-time",
                workMode="Field", joiningDate=date(2026, 1, 1),
                reportingManager=fixture_id(domain, "manager") if role == "EMPLOYEE" else None,
                trackingEnabled=True, attendanceRequired=True, accountStatus=True,
                is_deleted=False, is_global_admin=False,
            )


def missing_fixtures():
    missing = []
    for model, natural_key, fields in fixture_plan():
        matches = list(
            model.objects.using("default")
            .filter(Q(pk=fields["id"]) | natural_key)
            .values(*fields)[:2]
        )
        if not matches:
            missing.append((model, fields))
        elif matches != [fields]:
            if model is Organization and len(matches) == 1:
                actual = matches[0]
                actual_without_modules = {
                    key: value
                    for key, value in actual.items()
                    if key != "modulesEnabled"
                }
                expected_without_modules = {
                    key: value
                    for key, value in fields.items()
                    if key != "modulesEnabled"
                }
                actual_modules = set(actual.get("modulesEnabled") or [])
                expected_modules = set(fields["modulesEnabled"])
                if (
                    actual_without_modules == expected_without_modules
                    and expected_modules.issubset(actual_modules)
                ):
                    continue
            raise CommandError(
                f"Conflicting {model.__name__} in the reserved acceptance fixture set."
            )
    return missing


def prompt_password(accounts):
    try:
        with catch_warnings():
            simplefilter("error", GetPassWarning)
            password = getpass("Password for new local acceptance accounts: ")
            confirmation = getpass("Confirm acceptance password: ")
    except (GetPassWarning, EOFError, KeyboardInterrupt) as exc:
        raise CommandError("Secure interactive password input is required.") from exc
    if not password or password != confirmation:
        raise CommandError("Passwords must be non-empty and match.")
    for fields in accounts:
        try:
            validate_password(password, user=Employee(**fields))
        except ValidationError as exc:
            raise CommandError("Password failed validation. " + " ".join(exc.messages)) from exc
    return password


class Command(BaseCommand):
    help = "Plan or create two synthetic local acceptance tenants. Defaults to dry-run."
    requires_migrations_checks = True

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--dry-run", action="store_true", help="Check fixtures without writing.")
        mode.add_argument("--apply", action="store_true", help="Create missing fixtures after prompting.")

    def execute(self, *args, **options):
        verify_local_database()
        return super().execute(*args, **options)

    def handle(self, *args, **options):
        missing = missing_fixtures()
        if not options["apply"] or not missing:
            label = "Dry run" if not options["apply"] else "Already seeded"
            self.stdout.write(f"{label}. {len(missing)} fixture records to create. No writes.")
            return
        accounts = [fields for model, fields in missing if model is Employee]
        password = prompt_password(accounts) if accounts else None
        try:
            with transaction.atomic(using="default"):
                if missing_fixtures() != missing:
                    raise CommandError("The fixture plan changed during password entry. Run dry-run again.")
                for model, fields in missing:
                    values = fields.copy()
                    if model is Employee:
                        values["password"] = hash_raw_password(password)
                    model.objects.using("default").create(**values)
        except IntegrityError as exc:
            raise CommandError("A fixture conflict prevented seeding. No fixture writes were committed.") from exc
        self.stdout.write(self.style.SUCCESS(f"Created {len(missing)} local acceptance fixture records."))
