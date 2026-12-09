"""Isolated security and regression tests for Phase 2A.1 authentication foundation."""

from datetime import date, timedelta
from io import StringIO
from unittest.mock import patch

from django.contrib.auth.hashers import make_password
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from core.models import Department, Employee, Organization, RegistrationRequest, Role
from core.serializers import EmployeeSerializer, RegistrationRequestSerializer
from core.services.password_service import (
    ensure_password_hashed,
    hash_raw_password,
    is_malformed_encoded_password,
    is_password_hashed,
    is_unusable_password,
    verify_password,
)
from inventory.models import Vendor
from inventory.serializers import VendorSerializer


@override_settings(
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
    LOGIN_MAX_ATTEMPTS=50,
)
class Phase2A1AuthenticationSecurityTests(APITestCase):
    def setUp(self):
        cache.clear()
        self.org_a = Organization.objects.create(name="Org A")
        self.org_b = Organization.objects.create(name="Org B")

        self.role_emp = Role.objects.create(
            roleName="Employee",
            roleCode="EMPLOYEE",
            roleType="Field",
            defaultDashboard="employee-dashboard",
            rolePriority=5,
            organization=self.org_a,
        )
        self.role_mgr = Role.objects.create(
            roleName="Manager",
            roleCode="MANAGER",
            roleType="Management",
            defaultDashboard="rm-dashboard",
            rolePriority=2,
            organization=self.org_a,
        )
        self.dept = Department.objects.create(
            departmentName="Sales",
            organization=self.org_a,
        )

        self.emp_password = "StrongEmpPass!123"
        self.emp = Employee.objects.create(
            organization=self.org_a,
            fullName="Alice Field",
            email="alice@orga.test",
            mobileNumber="9999999991",
            password=hash_raw_password(self.emp_password),
            roleId=self.role_emp,
            departmentId=self.dept,
            designation="Field Exec",
            employmentType="Full-time",
            workMode="Field",
            joiningDate=date.today(),
            accountStatus=True,
        )

        self.other_emp = Employee.objects.create(
            organization=self.org_b,
            employeeId="EMP9999",
            fullName="Bob Other",
            email="bob@orgb.test",
            mobileNumber="9999999992",
            password=hash_raw_password("OtherPass!123"),
            roleId=self.role_emp,
            departmentId=self.dept,
            designation="Field Exec",
            employmentType="Full-time",
            workMode="Field",
            joiningDate=date.today(),
            accountStatus=True,
        )

        self.vendor_password = "VendorPass!123"
        self.vendor = Vendor.objects.create(
            organization=self.org_a,
            name="Acme Supplies",
            contactPerson="Vikram Vendor",
            email="vendor@orga.test",
            phone="8888888888",
            password=hash_raw_password(self.vendor_password),
            status="Active",
        )

        self.csrf_client = APIClient(enforce_csrf_checks=True)

    def _get_csrf_token(self, client: APIClient) -> str:
        res = client.get("/api/auth/csrf/")
        self.assertEqual(res.status_code, 200)
        return res.cookies["csrftoken"].value

    def _login(self, client: APIClient, email: str, password: str):
        csrf = self._get_csrf_token(client)
        return client.post(
            "/api/auth/login/",
            {"email": email, "password": password},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )

    # ------------------------------------------------------------------
    # Credential Security
    # ------------------------------------------------------------------

    def test_valid_hashed_employee_login(self):
        res = self._login(self.csrf_client, self.emp.email, self.emp_password)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["email"], self.emp.email)
        self.assertNotIn("password", res.data)
        self.assertIn("sessionid", res.cookies)
        self.assertTrue(res.cookies["sessionid"]["httponly"])

    def test_valid_hashed_vendor_login(self):
        res = self._login(self.csrf_client, self.vendor.email, self.vendor_password)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["roleCode"], "VENDOR")
        self.assertNotIn("password", res.data)

    def test_invalid_password_and_unknown_account(self):
        res_bad = self._login(self.csrf_client, self.emp.email, "WrongPass!1")
        self.assertEqual(res_bad.status_code, 401)
        self.assertNotIn("sessionid", res_bad.cookies)

        res_unknown = self._login(self.csrf_client, "nobody@orga.test", "AnyPass!1")
        self.assertEqual(res_unknown.status_code, 401)
        self.assertEqual(res_bad.data["error"], res_unknown.data["error"])

    def test_disabled_and_deleted_accounts_rejected(self):
        self.emp.accountStatus = False
        self.emp.save(update_fields=["accountStatus"])
        res_disabled = self._login(self.csrf_client, self.emp.email, self.emp_password)
        self.assertEqual(res_disabled.status_code, 403)

        self.emp.accountStatus = True
        self.emp.is_deleted = True
        self.emp.save(update_fields=["accountStatus", "is_deleted"])
        res_deleted = self._login(self.csrf_client, self.emp.email, self.emp_password)
        self.assertEqual(res_deleted.status_code, 401)

    def test_legacy_plaintext_password_migrates_on_login(self):
        legacy_raw = "LegacyPlain99!"
        self.emp.password = legacy_raw
        self.emp.save(update_fields=["password"])

        res = self._login(self.csrf_client, self.emp.email, legacy_raw)
        self.assertEqual(res.status_code, 200)
        self.emp.refresh_from_db()
        self.assertTrue(is_password_hashed(self.emp.password))
        self.assertNotEqual(self.emp.password, legacy_raw)

    def test_already_hashed_password_not_double_hashed_on_sync(self):
        hashed = hash_raw_password("SamplePass!1")
        self.assertEqual(ensure_password_hashed(hashed), hashed)

    def test_hash_raw_password_does_not_trust_hash_like_user_input(self):
        fake_hash = "pbkdf2_sha256$1000000$mysalt$myhash"
        stored = hash_raw_password(fake_hash)
        self.assertNotEqual(stored, fake_hash)
        self.assertTrue(verify_password(fake_hash, stored)[0])

    def test_unusable_password_rejected_and_skipped_by_migration(self):
        unusable = make_password(None)
        self.assertTrue(is_unusable_password(unusable))
        self.emp.password = unusable
        self.emp.save(update_fields=["password"])

        res = self._login(self.csrf_client, self.emp.email, unusable)
        self.assertEqual(res.status_code, 401)
        out = StringIO()
        call_command("migrate_passwords", "--verify", stdout=out)
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.password, unusable)

    def test_malformed_encoded_password_rejected_even_if_matched_literally(self):
        malformed = "pbkdf2_sha256$corrupted$salt$hash"
        self.assertTrue(is_malformed_encoded_password(malformed))
        self.emp.password = malformed
        self.emp.save(update_fields=["password"])

        ok, needs_upgrade = verify_password(malformed, malformed)
        self.assertFalse(ok)
        self.assertFalse(needs_upgrade)

        res = self._login(self.csrf_client, self.emp.email, malformed)
        self.assertEqual(res.status_code, 401)
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.password, malformed)

    def test_serializer_password_exclusion_and_hashing(self):
        emp_data = EmployeeSerializer(self.emp).data
        self.assertNotIn("password", emp_data)

        vendor_data = VendorSerializer(self.vendor).data
        self.assertNotIn("password", vendor_data)

        reg = RegistrationRequest.objects.create(
            fullName="Req User",
            email="req@orga.test",
            mobileNumber="7777777777",
            password=hash_raw_password("ReqPass!123"),
        )
        reg_data = RegistrationRequestSerializer(reg).data
        self.assertNotIn("password", reg_data)

    def test_change_password_hashes_password(self):
        self._login(self.csrf_client, self.emp.email, self.emp_password)
        csrf = self.csrf_client.cookies["csrftoken"].value
        res = self.csrf_client.post(
            f"/api/employees/{self.emp.id}/change_password/",
            {"new_password": "NewStrongPass!456"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(res.status_code, 200)
        self.emp.refresh_from_db()
        self.assertTrue(is_password_hashed(self.emp.password))
        self.assertTrue(verify_password("NewStrongPass!456", self.emp.password)[0])

    def test_hardcoded_superadmin_removed_and_db_provisioning_works(self):
        res = self._login(self.csrf_client, "admin@example.com", "Admin@123")
        self.assertEqual(res.status_code, 401)

        out = StringIO()
        with patch("sys.stdin", StringIO("SuperStrong!789\n")):
            call_command(
                "provision_superadmin",
                "--email",
                "superadmin@fieldsense.test",
                "--password-stdin",
                stdout=out,
            )
        res_ok = self._login(self.csrf_client, "superadmin@fieldsense.test", "SuperStrong!789")
        self.assertEqual(res_ok.status_code, 200)
        self.assertTrue(res_ok.data["isGlobalAdmin"])
        self.assertEqual(res_ok.data["roleCode"], "ADMIN")

    def test_employee_serializer_blocks_global_admin_privilege_escalation(self):
        global_admin_role = Role.objects.create(
            roleName="Global Admin",
            roleCode="ADMIN",
            roleType="Management",
            defaultDashboard="organizations",
            rolePriority=1,
            organization=None,
        )
        # Cannot remove organization from existing employee
        ser_remove_org = EmployeeSerializer(
            instance=self.emp,
            data={"organization": None, "roleId": global_admin_role.id},
            partial=True,
        )
        self.assertFalse(ser_remove_org.is_valid())
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.organization_id, self.org_a.id)

        # Cannot create organization-less ADMIN via serializer
        ser_create_global = EmployeeSerializer(
            data={
                "fullName": "Escalated User",
                "email": "escalated@orga.test",
                "mobileNumber": "5555555555",
                "password": "Escalate!123",
                "roleId": global_admin_role.id,
                "organization": None,
                "designation": "Admin",
                "employmentType": "Full-time",
                "workMode": "Office",
                "joiningDate": str(date.today()),
            }
        )
        self.assertFalse(ser_create_global.is_valid())
        self.assertFalse(Employee.objects.filter(email="escalated@orga.test").exists())

    def test_migrate_passwords_command_dry_run_and_apply_idempotent(self):
        self.emp.password = "PlainEmp!1"
        self.emp.save(update_fields=["password"])
        self.vendor.password = "PlainVen!1"
        self.vendor.save(update_fields=["password"])
        reg = RegistrationRequest.objects.create(
            fullName="Plain Reg",
            email="plainreg@orga.test",
            mobileNumber="6666666666",
            password="PlainReg!1",
        )

        dry_out = StringIO()
        call_command("migrate_passwords", "--dry-run", stdout=dry_out)
        self.emp.refresh_from_db()
        self.assertFalse(is_password_hashed(self.emp.password))

        apply_out = StringIO()
        call_command("migrate_passwords", "--verify", stdout=apply_out)
        self.emp.refresh_from_db()
        self.vendor.refresh_from_db()
        reg.refresh_from_db()
        self.assertTrue(is_password_hashed(self.emp.password))
        self.assertTrue(is_password_hashed(self.vendor.password))
        self.assertTrue(is_password_hashed(reg.password))

        # Second run is idempotent
        second_out = StringIO()
        call_command("migrate_passwords", "--dry-run", stdout=second_out)
        self.assertIn("to_migrate=0", second_out.getvalue())

    # ------------------------------------------------------------------
    # Session Security
    # ------------------------------------------------------------------

    def test_session_rotation_fixation_and_logout_invalidation(self):
        # Pre-seed an anonymous session before login (fixation attempt)
        self._get_csrf_token(self.csrf_client)
        self.csrf_client.session["pre_login_marker"] = "attacker"
        self.csrf_client.session.save()
        pre_session_key = self.csrf_client.cookies["sessionid"].value

        login_res = self._login(self.csrf_client, self.emp.email, self.emp_password)
        self.assertEqual(login_res.status_code, 200)
        post_session_key = login_res.cookies["sessionid"].value
        self.assertNotEqual(pre_session_key, post_session_key)

        me_res = self.csrf_client.get("/api/auth/me/")
        self.assertEqual(me_res.status_code, 200)
        self.assertEqual(me_res.data["id"], self.emp.id)

        # Logout invalidates session
        csrf = self.csrf_client.cookies["csrftoken"].value
        logout_res = self.csrf_client.post("/api/auth/logout/", HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(logout_res.status_code, 200)

        # Replaying logged-out session cookie fails
        replay_client = APIClient(enforce_csrf_checks=True)
        replay_client.cookies["sessionid"] = post_session_key
        replay_res = replay_client.get("/api/auth/me/")
        self.assertIn(replay_res.status_code, (401, 403))

    def test_invalid_and_expired_session_rejected(self):
        bad_client = APIClient(enforce_csrf_checks=True)
        bad_client.cookies["sessionid"] = "tampered_session_id"
        res_bad = bad_client.get("/api/auth/me/")
        self.assertIn(res_bad.status_code, (401, 403))

        self._login(self.csrf_client, self.emp.email, self.emp_password)
        session_key = self.csrf_client.cookies["sessionid"].value
        Session.objects.filter(session_key=session_key).update(
            expire_date=timezone.now() - timedelta(hours=1)
        )
        res_exp = self.csrf_client.get("/api/auth/me/")
        self.assertIn(res_exp.status_code, (401, 403))

    def test_active_session_reflects_db_disable_role_and_org_changes(self):
        self._login(self.csrf_client, self.emp.email, self.emp_password)

        # Role change in DB immediately reflected
        self.emp.roleId = self.role_mgr
        self.emp.organization = self.org_b
        self.emp.save(update_fields=["roleId", "organization"])
        me_res = self.csrf_client.get("/api/auth/me/")
        self.assertEqual(me_res.status_code, 200)
        self.assertEqual(me_res.data["roleCode"], "MANAGER")
        self.assertEqual(me_res.data["organizationId"], self.org_b.id)

        # Disabling account invalidates active session immediately
        self.emp.accountStatus = False
        self.emp.save(update_fields=["accountStatus"])
        me_disabled = self.csrf_client.get("/api/auth/me/")
        self.assertIn(me_disabled.status_code, (401, 403))

    # ------------------------------------------------------------------
    # CSRF and Identity Header Spoofing Security
    # ------------------------------------------------------------------

    def test_csrf_enforced_on_login_and_authenticated_unsafe_requests(self):
        # Login without CSRF token
        res_no_csrf = self.csrf_client.post(
            "/api/auth/login/",
            {"email": self.emp.email, "password": self.emp_password},
            format="json",
        )
        self.assertEqual(res_no_csrf.status_code, 403)

        # Login with invalid CSRF token
        self._get_csrf_token(self.csrf_client)
        res_bad_csrf = self.csrf_client.post(
            "/api/auth/login/",
            {"email": self.emp.email, "password": self.emp_password},
            format="json",
            HTTP_X_CSRFTOKEN="invalid_token_123",
        )
        self.assertEqual(res_bad_csrf.status_code, 403)

        # Valid login, then unsafe logout without CSRF token
        self._login(self.csrf_client, self.emp.email, self.emp_password)
        res_logout_no_csrf = self.csrf_client.post("/api/auth/logout/")
        self.assertEqual(res_logout_no_csrf.status_code, 403)

    def test_identity_role_org_header_spoofing_ignored(self):
        # Unauthenticated spoofed headers rejected
        anon = APIClient(enforce_csrf_checks=True)
        res_anon = anon.get(
            "/api/auth/me/",
            HTTP_X_USER_ID="admin",
            HTTP_X_USER_ROLE="ADMIN",
            HTTP_X_ORGANIZATION_ID=self.org_b.id,
        )
        self.assertIn(res_anon.status_code, (401, 403))

        # Authenticated as Alice (Org A, EMPLOYEE) with spoofed headers -> still returns Alice
        self._login(self.csrf_client, self.emp.email, self.emp_password)
        res_spoof = self.csrf_client.get(
            "/api/auth/me/",
            HTTP_X_USER_ID=self.other_emp.id,
            HTTP_X_USER_ROLE="ADMIN",
            HTTP_X_ORGANIZATION_ID=self.org_b.id,
        )
        self.assertEqual(res_spoof.status_code, 200)
        self.assertEqual(res_spoof.data["id"], self.emp.id)
        self.assertEqual(res_spoof.data["roleCode"], "EMPLOYEE")
        self.assertEqual(res_spoof.data["organizationId"], self.org_a.id)

    def test_account_switching_rotates_session_and_clears_previous_data(self):
        res_a = self._login(self.csrf_client, self.emp.email, self.emp_password)
        self.assertEqual(res_a.status_code, 200)
        session_a = res_a.cookies["sessionid"].value

        # Switch directly to Vendor without explicit logout
        res_b = self._login(self.csrf_client, self.vendor.email, self.vendor_password)
        self.assertEqual(res_b.status_code, 200)
        session_b = res_b.cookies["sessionid"].value
        self.assertNotEqual(session_a, session_b)

        me_res = self.csrf_client.get("/api/auth/me/")
        self.assertEqual(me_res.status_code, 200)
        self.assertEqual(me_res.data["roleCode"], "VENDOR")
        self.assertEqual(me_res.data["id"], self.vendor.id)

    def test_password_change_revokes_existing_active_session(self):
        self._login(self.csrf_client, self.emp.email, self.emp_password)
        self.assertEqual(self.csrf_client.get("/api/auth/me/").status_code, 200)

        # Rotate password in another context
        other_client = APIClient(enforce_csrf_checks=True)
        self._login(other_client, self.emp.email, self.emp_password)
        csrf = other_client.cookies["csrftoken"].value
        res_pwd = other_client.post(
            f"/api/employees/{self.emp.id}/change_password/",
            {"new_password": "RotatedPass!789"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertEqual(res_pwd.status_code, 200)

        # Previous session is immediately invalidated
        res_stale = self.csrf_client.get("/api/auth/me/")
        self.assertIn(res_stale.status_code, (401, 403))

    @override_settings(LOGIN_MAX_ATTEMPTS=3, LOGIN_THROTTLE_SECONDS=60)
    def test_login_throttling_blocks_excessive_failures_and_preserves_db(self):
        original_hash = self.emp.password
        for _ in range(3):
            r = self._login(self.csrf_client, self.emp.email, "WrongPass!1")
            self.assertEqual(r.status_code, 401)

        r_blocked = self._login(self.csrf_client, self.emp.email, self.emp_password)
        self.assertEqual(r_blocked.status_code, 429)
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.password, original_hash)
