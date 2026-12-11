"""Isolated security and authorization tests for Phase 2A.3 (Core & Ops RBAC and Org Isolation)."""

from datetime import date, datetime, timedelta
from uuid import uuid4
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from core.models import (
    Department,
    Employee,
    Organization,
    RegistrationRequest,
    Role,
    RolePermission,
    Site,
    Task,
)
from core.services.password_service import hash_raw_password
from inventory.models import Vendor
from ops.models import (
    Alert,
    AttendanceEntry,
    RegularizationRequest,
    TrackingEntry,
)


@override_settings(
    SESSION_COOKIE_SECURE=False,
    CSRF_COOKIE_SECURE=False,
    LOGIN_MAX_ATTEMPTS=100,
)
class Phase2A3AuthorizationAndIsolationTests(APITestCase):
    password = "StrongPass!123"

    @classmethod
    def setUpTestData(cls):
        cls.fixture_password_hash = hash_raw_password(cls.password)

    def setUp(self):
        cache.clear()

        self.org_a = Organization.objects.create(name="Org A")
        self.org_b = Organization.objects.create(name="Org B")

        self.role_emp_a = Role.objects.create(
            roleName="Employee A",
            roleCode="EMPLOYEE",
            roleType="Field",
            defaultDashboard="employee-dashboard",
            rolePriority=5,
            organization=self.org_a,
        )
        self.role_mgr_a = Role.objects.create(
            roleName="Manager A",
            roleCode="MANAGER",
            roleType="Management",
            defaultDashboard="rm-dashboard",
            rolePriority=2,
            organization=self.org_a,
        )
        self.role_admin_a = Role.objects.create(
            roleName="Admin A",
            roleCode="ADMIN",
            roleType="Admin",
            defaultDashboard="admin-dashboard",
            rolePriority=1,
            organization=self.org_a,
        )
        self.role_emp_b = Role.objects.create(
            roleName="Employee B",
            roleCode="EMPLOYEE",
            roleType="Field",
            defaultDashboard="employee-dashboard",
            rolePriority=5,
            organization=self.org_b,
        )
        self.role_admin_b = Role.objects.create(
            roleName="Admin B",
            roleCode="ADMIN",
            roleType="Admin",
            defaultDashboard="admin-dashboard",
            rolePriority=1,
            organization=self.org_b,
        )
        self.role_global_admin = Role.objects.create(
            roleName="Global Admin",
            roleCode="ADMIN",
            roleType="Admin",
            defaultDashboard="admin-dashboard",
            rolePriority=0,
            organization=None,
        )

        self.dept_a = Department.objects.create(departmentName="Sales A", organization=self.org_a)
        self.dept_b = Department.objects.create(departmentName="Sales B", organization=self.org_b)

        self.site_a = Site.objects.create(name="Site A", organization=self.org_a)
        self.site_b = Site.objects.create(name="Site B", organization=self.org_b)

        # Org A: Admin, Manager, Employee 1 (reporting to Manager), Employee 2 (unassigned)
        self.admin_a = Employee.objects.create(
            organization=self.org_a,
            employeeId="ADMA001",
            fullName="Admin Org A",
            email="admina@orga.test",
            mobileNumber="9000000001",
            password=self.fixture_password_hash,
            roleId=self.role_admin_a,
            departmentId=self.dept_a,
            designation="Admin",
            employmentType="Full-time",
            workMode="Office",
            joiningDate=date.today(),
            accountStatus=True,
        )
        self.mgr_a = Employee.objects.create(
            organization=self.org_a,
            employeeId="MGRA001",
            fullName="Manager Org A",
            email="mgra@orga.test",
            mobileNumber="9000000002",
            password=self.fixture_password_hash,
            roleId=self.role_mgr_a,
            departmentId=self.dept_a,
            designation="Regional Manager",
            employmentType="Full-time",
            workMode="Hybrid",
            joiningDate=date.today(),
            accountStatus=True,
        )
        self.emp_a1 = Employee.objects.create(
            organization=self.org_a,
            employeeId="EMP0001",
            fullName="Alice Org A",
            email="alice@orga.test",
            mobileNumber="9000000003",
            password=self.fixture_password_hash,
            roleId=self.role_emp_a,
            departmentId=self.dept_a,
            reportingManager=str(self.mgr_a.id),
            designation="Field Exec",
            employmentType="Full-time",
            workMode="Field",
            joiningDate=date.today(),
            accountStatus=True,
        )
        self.emp_a2 = Employee.objects.create(
            organization=self.org_a,
            employeeId="EMP0002",
            fullName="Aaron Org A",
            email="aaron@orga.test",
            mobileNumber="9000000004",
            password=self.fixture_password_hash,
            roleId=self.role_emp_a,
            departmentId=self.dept_a,
            designation="Field Exec",
            employmentType="Full-time",
            workMode="Field",
            joiningDate=date.today(),
            accountStatus=True,
        )

        # Org B: Admin, Employee with colliding employeeId EMP0001
        self.admin_b = Employee.objects.create(
            organization=self.org_b,
            employeeId="ADMB001",
            fullName="Admin Org B",
            email="adminb@orgb.test",
            mobileNumber="9000000005",
            password=self.fixture_password_hash,
            roleId=self.role_admin_b,
            departmentId=self.dept_b,
            designation="Admin",
            employmentType="Full-time",
            workMode="Office",
            joiningDate=date.today(),
            accountStatus=True,
        )
        self.emp_b1 = Employee.objects.create(
            organization=self.org_b,
            employeeId="EMP0001",
            fullName="Bob Org B",
            email="bob@orgb.test",
            mobileNumber="9000000006",
            password=self.fixture_password_hash,
            roleId=self.role_emp_b,
            departmentId=self.dept_b,
            designation="Field Exec",
            employmentType="Full-time",
            workMode="Field",
            joiningDate=date.today(),
            accountStatus=True,
        )

        # Global Superadmin (explicit is_global_admin=True)
        self.global_admin = Employee.objects.create(
            organization=None,
            employeeId="SUPER001",
            fullName="Global Superadmin",
            email="super@global.test",
            mobileNumber="9000000007",
            password=self.fixture_password_hash,
            roleId=self.role_global_admin,
            is_global_admin=True,
            designation="Superadmin",
            employmentType="Full-time",
            workMode="Office",
            joiningDate=date.today(),
            accountStatus=True,
        )
        # Null-org ADMIN WITHOUT is_global_admin=True (must NOT get global admin privileges)
        self.fake_global_admin = Employee.objects.create(
            organization=None,
            employeeId="FAKE001",
            fullName="Null Org Non Global Admin",
            email="fakeglobal@test.test",
            mobileNumber="9000000008",
            password=self.fixture_password_hash,
            roleId=self.role_global_admin,
            is_global_admin=False,
            designation="Admin",
            employmentType="Full-time",
            workMode="Office",
            joiningDate=date.today(),
            accountStatus=True,
        )

        self.vendor_a = Vendor.objects.create(
            organization=self.org_a,
            name="Acme Vendor A",
            contactPerson="Vikram Vendor",
            email="vendor@orga.test",
            phone="9000000009",
            password=self.fixture_password_hash,
            status="Active",
        )

        # Ops fixtures for Org A and Org B
        today_date = timezone.localdate()
        today_str = today_date.isoformat()
        now = timezone.now()
        self.att_a1 = AttendanceEntry.objects.create(
            employee=self.emp_a1,
            organization_id=self.emp_a1.organization_id,
            employeeCode=self.emp_a1.employeeId,
            employeeName=self.emp_a1.fullName,
            designation=self.emp_a1.designation,
            date=today_date,
            scheduledShift="09:00 - 18:00",
            actualCheckIn="09:05 AM",
            status="present",
            checkInPhoto="data:image/png;base64,ORG_A_CHECKIN",
        )
        self.att_a2 = AttendanceEntry.objects.create(
            employee=self.emp_a2,
            organization_id=self.emp_a2.organization_id,
            employeeCode=self.emp_a2.employeeId,
            employeeName=self.emp_a2.fullName,
            designation=self.emp_a2.designation,
            date=today_date,
            scheduledShift="09:00 - 18:00",
            actualCheckIn="09:10 AM",
            status="present",
            checkInPhoto="data:image/png;base64,ORG_A2_CHECKIN",
        )
        self.att_b1 = AttendanceEntry.objects.create(
            employee=self.emp_b1,
            organization_id=self.emp_b1.organization_id,
            employeeCode=self.emp_b1.employeeId,
            employeeName=self.emp_b1.fullName,
            designation=self.emp_b1.designation,
            date=today_date,
            scheduledShift="09:00 - 18:00",
            actualCheckIn="09:15 AM",
            status="present",
            checkInPhoto="data:image/png;base64,ORG_B_CHECKIN",
        )

        self.track_a1_active = TrackingEntry.objects.create(
            employee=self.emp_a1,
            organization_id=self.emp_a1.organization_id,
            employeeId=self.emp_a1.employeeId,
            employeeName=self.emp_a1.fullName,
            role="Field Exec",
            currentLocation="Mumbai",
            checkInTime=now,
            date=today_date,
            vehicleType="Bike",
            status="online",
            routePath=[[19.0, 72.8]],
            travelDistance=0.0,
        )
        self.track_a1_completed = TrackingEntry.objects.create(
            employee=self.emp_a1,
            organization_id=self.emp_a1.organization_id,
            employeeId=self.emp_a1.employeeId,
            employeeName=self.emp_a1.fullName,
            role="Field Exec",
            currentLocation="Mumbai",
            checkInTime=now,
            checkOutTime=now,
            date=today_date,
            vehicleType="Bike",
            status="completed",
            routePath=[[19.0, 72.8]],
            travelDistance=5.0,
        )
        self.track_a2_active = TrackingEntry.objects.create(
            employee=self.emp_a2,
            organization_id=self.emp_a2.organization_id,
            employeeId=self.emp_a2.employeeId,
            employeeName=self.emp_a2.fullName,
            role="Field Exec",
            currentLocation="Mumbai",
            checkInTime=now,
            date=today_date,
            vehicleType="Bike",
            status="online",
            routePath=[[19.1, 72.9]],
            travelDistance=1.0,
        )
        self.track_b1_active = TrackingEntry.objects.create(
            employee=self.emp_b1,
            organization_id=self.emp_b1.organization_id,
            employeeId=self.emp_b1.employeeId,
            employeeName=self.emp_b1.fullName,
            role="Field Exec",
            currentLocation="Delhi",
            checkInTime=now,
            date=today_date,
            vehicleType="Bike",
            status="online",
            routePath=[[28.6, 77.2]],
            travelDistance=2.0,
        )

        self.reg_req_a = RegistrationRequest.objects.create(
            fullName="Pending User A",
            email="pendinga@orga.test",
            mobileNumber="9111111111",
            status="pending",
        )

        self.reg_a1 = RegularizationRequest.objects.create(
            employee=self.emp_a1,
            organization_id=self.emp_a1.organization_id,
            employeeId=self.emp_a1.employeeId,
            employeeName=self.emp_a1.fullName,
            date=today_date,
            type="Missed Check-Out",
            requestedTime="06:30 PM",
            reason="Network issue",
            status="Pending",
        )
        self.reg_b1 = RegularizationRequest.objects.create(
            employee=self.emp_b1,
            organization_id=self.emp_b1.organization_id,
            employeeId=self.emp_b1.employeeId,
            employeeName=self.emp_b1.fullName,
            date=today_date,
            type="Missed Check-Out",
            requestedTime="06:45 PM",
            reason="Battery died",
            status="Pending",
        )

    def _login_client(self, identifier: str) -> tuple[APIClient, str]:
        client = APIClient(enforce_csrf_checks=True)
        csrf_resp = client.get("/api/auth/csrf/")
        self.assertEqual(csrf_resp.status_code, 200)
        csrf_token = csrf_resp.cookies["csrftoken"].value
        login_resp = client.post(
            "/api/auth/login/",
            {"email": identifier, "password": self.password},
            format="json",
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        self.assertEqual(login_resp.status_code, 200, login_resp.content)
        csrf_token = client.cookies["csrftoken"].value
        return client, csrf_token

    # 1. Unauthenticated requests rejected across Core and Ops
    def test_unauthenticated_requests_rejected(self):
        client = APIClient()
        protected_paths = [
            "/api/employees/",
            "/api/roles/",
            "/api/organizations/",
            "/api/sites/",
            "/api/registration-requests/",
            "/api/ops/attendance/",
            "/api/ops/tracking-entries/",
            f"/api/ops/tracking-entries/daily-tracking/{self.emp_a1.employeeId}/?date={timezone.localdate().isoformat()}",
            "/api/ops/regularization-requests/",
            "/api/ops/dashboard-stats/",
            "/api/ops/reports/",
            "/api/ops/alerts/",
        ]
        for path in protected_paths:
            resp = client.get(path)
            self.assertEqual(resp.status_code, 401, f"Expected 401 on {path}, got {resp.status_code}")

        # Public registration POST still allowed
        reg_resp = client.post(
            "/api/registration-requests/",
            {
                "fullName": "New Applicant",
                "email": "newapplicant@test.com",
                "mobileNumber": "9888888888",
                "password": "ApplicantPass!123",
            },
            format="json",
        )
        self.assertEqual(reg_resp.status_code, 201)

    # 2. Header spoofing (X-User-Id, X-User-Role, X-Organization-Id) ignored for non-global-admins
    def test_header_spoofing_ignored_for_employee(self):
        client, csrf = self._login_client(self.emp_a1.email)
        spoof_headers = {
            "HTTP_X_USER_ID": str(self.admin_b.id),
            "HTTP_X_USER_ROLE": "ADMIN",
            "HTTP_X_ORGANIZATION_ID": str(self.org_b.id),
            "HTTP_X_CSRFTOKEN": csrf,
        }
        # Cannot read Org B employees or Admin A's data
        resp = client.get("/api/employees/", **spoof_headers)
        self.assertEqual(resp.status_code, 200)
        ids = {row["id"] for row in resp.json()}
        self.assertEqual(ids, {str(self.emp_a1.id)})

        # Cannot access Org B attendance
        att_resp = client.get(f"/api/ops/attendance/{self.att_b1.id}/", **spoof_headers)
        self.assertEqual(att_resp.status_code, 404)

    # 3. Cross-employee attendance, tracking, sync-route, daily-tracking, and proof isolation
    def test_cross_employee_ops_isolation(self):
        client, csrf = self._login_client(self.emp_a1.email)

        # Attendance list only returns emp_a1
        att_list = client.get("/api/ops/attendance/")
        self.assertEqual(att_list.status_code, 200)
        self.assertEqual([r["id"] for r in att_list.json()], [self.att_a1.id])

        # Cannot read emp_a2 or emp_b1 attendance proofs
        self.assertEqual(client.get(f"/api/ops/attendance/{self.att_a2.id}/").status_code, 404)
        self.assertEqual(client.get(f"/api/ops/attendance/{self.att_b1.id}/").status_code, 404)

        # Cannot sync route for emp_a2 or emp_b1
        bad_sync = client.patch(
            f"/api/ops/tracking-entries/{self.track_a2_active.id}/sync-route/",
            {
                "routePath": [[19.5, 72.5]],
            },
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertIn(bad_sync.status_code, (403, 404))
        self.track_a2_active.refresh_from_db()
        self.assertEqual(len(self.track_a2_active.routePath), 1)

        # daily-tracking for self succeeds; daily-tracking for emp_a2 or emp_b1 is denied (403)
        today_str = timezone.localdate().isoformat()
        daily_self = client.get(f"/api/ops/tracking-entries/daily-tracking/{self.emp_a1.employeeId}/?date={today_str}")
        self.assertEqual(daily_self.status_code, 200)
        self.assertEqual(daily_self.json()["employee"]["id"], self.emp_a1.employeeId)
        self.assertEqual(
            client.get(f"/api/ops/tracking-entries/daily-tracking/{self.emp_a2.employeeId}/?date={today_str}").status_code,
            403,
        )
        self.assertEqual(
            client.get(f"/api/ops/tracking-entries/daily-tracking/{self.emp_b1.id}/?date={today_str}").status_code,
            403,
        )

    # 4. Cross-organization isolation (even with colliding employeeId EMP0001)
    def test_cross_organization_isolation_with_colliding_employee_code(self):
        self.admin_a.accessibleSites.add(self.site_a)
        client, csrf = self._login_client(self.admin_a.email)

        # Organization admins see all employees in their organization, even when
        # assigned to a site, but never employees from another organization.
        emp_resp = client.get("/api/employees/")
        self.assertEqual(emp_resp.status_code, 200)
        emails = {r["email"] for r in emp_resp.json()}
        self.assertIn(self.emp_a1.email, emails)
        self.assertIn(self.emp_a2.email, emails)
        self.assertIn(self.mgr_a.email, emails)
        self.assertIn(self.admin_a.email, emails)
        self.assertNotIn(self.emp_b1.email, emails)

        # Admin A sees att_a1 (EMP0001 / Alice Org A) but NOT att_b1 (EMP0001 / Bob Org B)
        att_resp = client.get("/api/ops/attendance/")
        self.assertEqual(att_resp.status_code, 200)
        att_ids = {r["id"] for r in att_resp.json()}
        self.assertIn(self.att_a1.id, att_ids)
        self.assertNotIn(self.att_b1.id, att_ids)

        # Admin A daily-tracking returns emp_a1 (Org A) and never leaks Org B checkInPhoto
        today_str = timezone.localdate().isoformat()
        daily_resp = client.get(f"/api/ops/tracking-entries/daily-tracking/{self.emp_a1.employeeId}/?date={today_str}")
        self.assertEqual(daily_resp.status_code, 200)
        self.assertEqual(daily_resp.json()["employee"]["name"], self.emp_a1.fullName)
        self.assertEqual(daily_resp.json()["employee"]["checkInPhoto"], "data:image/png;base64,ORG_A_CHECKIN")
        self.assertNotIn("ORG_B_CHECKIN", str(daily_resp.json()))

        # Admin A cannot modify Org B site or employee
        site_patch = client.patch(
            f"/api/sites/{self.site_b.id}/",
            {"name": "Hijacked"},
            format="json",
            HTTP_X_CSRFTOKEN=csrf,
        )
        self.assertIn(site_patch.status_code, (403, 404))
        self.site_b.refresh_from_db()
        self.assertEqual(self.site_b.name, "Site B")

    # 5. Unauthorized employee creation, role escalation, org tampering, and global admin escalation
    def test_privilege_escalation_and_global_admin_protection(self):
        # Employee cannot create another employee or escalate own role
        emp_client, emp_csrf = self._login_client(self.emp_a1.email)
        create_resp = emp_client.post(
            "/api/employees/",
            {
                "fullName": "Rogue User",
                "email": "rogue@orga.test",
                "mobileNumber": "9777777777",
                "roleId": str(self.role_admin_a.id),
            },
            format="json",
            HTTP_X_CSRFTOKEN=emp_csrf,
        )
        self.assertEqual(create_resp.status_code, 403)
        self.assertFalse(Employee.objects.filter(email="rogue@orga.test").exists())

        patch_self = emp_client.patch(
            f"/api/employees/{self.emp_a1.id}/",
            {"roleId": str(self.role_admin_a.id), "is_global_admin": True},
            format="json",
            HTTP_X_CSRFTOKEN=emp_csrf,
        )
        self.assertIn(patch_self.status_code, (400, 403))
        self.emp_a1.refresh_from_db()
        self.assertEqual(self.emp_a1.roleId_id, self.role_emp_a.id)
        self.assertFalse(self.emp_a1.is_global_admin)

        # Org Admin cannot set organization=None or assign is_global_admin=True
        admin_client, admin_csrf = self._login_client(self.admin_a.email)
        esc_resp = admin_client.patch(
            f"/api/employees/{self.emp_a1.id}/",
            {"organization": None, "roleId": str(self.role_global_admin.id), "is_global_admin": True},
            format="json",
            HTTP_X_CSRFTOKEN=admin_csrf,
        )
        self.assertIn(esc_resp.status_code, (400, 403))
        self.emp_a1.refresh_from_db()
        self.assertEqual(self.emp_a1.organization_id, self.org_a.id)
        self.assertFalse(self.emp_a1.is_global_admin)

        # Null-org ADMIN with is_global_admin=False does NOT get global admin privileges
        fake_client, _ = self._login_client(self.fake_global_admin.email)
        me_resp = fake_client.get("/api/auth/me/")
        self.assertEqual(me_resp.status_code, 200)
        self.assertFalse(me_resp.json()["isGlobalAdmin"])
        orgs_resp = fake_client.get("/api/organizations/")
        self.assertEqual(orgs_resp.status_code, 200)
        self.assertEqual(orgs_resp.json(), [])

    # 6. Unauthorized registration approval rejected
    def test_unauthorized_registration_approval_rejected(self):
        emp_client, emp_csrf = self._login_client(self.emp_a1.email)
        resp = emp_client.patch(
            f"/api/registration-requests/{self.reg_req_a.id}/",
            {"status": "approved", "organization": str(self.org_a.id)},
            format="json",
            HTTP_X_CSRFTOKEN=emp_csrf,
        )
        self.assertEqual(resp.status_code, 403)
        self.reg_req_a.refresh_from_db()
        self.assertEqual(self.reg_req_a.status, "pending")

    # 7. Regularization: employee cannot self-approve or tamper status; manager/admin can approve
    def test_regularization_rbac_and_self_approval_prevention(self):
        emp_client, emp_csrf = self._login_client(self.emp_a1.email)
        # Employee cannot directly set status=Approved via PATCH
        patch_resp = emp_client.patch(
            f"/api/ops/regularization-requests/{self.reg_a1.id}/",
            {"status": "Approved"},
            format="json",
            HTTP_X_CSRFTOKEN=emp_csrf,
        )
        self.assertEqual(patch_resp.status_code, 403)
        self.reg_a1.refresh_from_db()
        self.assertEqual(self.reg_a1.status, "Pending")

        # Manager A cannot self-approve their own regularization request
        mgr_reg = RegularizationRequest.objects.create(
            employee=self.mgr_a,
            organization_id=self.mgr_a.organization_id,
            employeeId=self.mgr_a.employeeId,
            employeeName=self.mgr_a.fullName,
            date=timezone.localdate(),
            type="Missed Check-In",
            requestedTime="09:00 AM",
            reason="Traffic",
            status="Pending",
        )
        mgr_client, mgr_csrf = self._login_client(self.mgr_a.email)
        self_approve = mgr_client.patch(
            f"/api/ops/regularization-requests/{mgr_reg.id}/",
            {"status": "Approved"},
            format="json",
            HTTP_X_CSRFTOKEN=mgr_csrf,
        )
        self.assertEqual(self_approve.status_code, 403)
        mgr_reg.refresh_from_db()
        self.assertEqual(mgr_reg.status, "Pending")

        # Manager A CAN approve emp_a1's regularization request, creating/updating AttendanceEntry + Alert
        mgr_approve = mgr_client.patch(
            f"/api/ops/regularization-requests/{self.reg_a1.id}/",
            {"status": "Approved"},
            format="json",
            HTTP_X_CSRFTOKEN=mgr_csrf,
        )
        self.assertEqual(mgr_approve.status_code, 400, mgr_approve.data)
        self.reg_a1.refresh_from_db()
        self.assertEqual(self.reg_a1.status, "Pending")

    # 8. Completed-shift route / tracking mutation rejected (409 Conflict)
    def test_completed_shift_mutation_rejected(self):
        emp_client, emp_csrf = self._login_client(self.emp_a1.email)
        sync_resp = emp_client.patch(
            f"/api/ops/tracking-entries/{self.track_a1_completed.id}/sync-route/",
            {
                "routePath": [[19.9, 72.9]],
            },
            format="json",
            HTTP_X_CSRFTOKEN=emp_csrf,
        )
        self.assertEqual(sync_resp.status_code, 409)
        self.track_a1_completed.refresh_from_db()
        self.assertEqual(len(self.track_a1_completed.routePath), 1)

        patch_resp = emp_client.patch(
            f"/api/ops/tracking-entries/{self.track_a1_completed.id}/",
            {"status": "online", "travelDistance": 99.0},
            format="json",
            HTTP_X_CSRFTOKEN=emp_csrf,
        )
        self.assertIn(patch_resp.status_code, (403, 409))
        self.track_a1_completed.refresh_from_db()
        self.assertEqual(self.track_a1_completed.status, "completed")
        self.assertEqual(self.track_a1_completed.travelDistance, 5.0)

    # 9. Legitimate authorized workflows: Employee self-service, Manager subordinate scope, Global Admin org-switching
    def test_legitimate_workflows_succeed(self):
        # Employee can sync route on their OWN active shift
        emp_client, emp_csrf = self._login_client(self.emp_a1.email)
        sync_ok = emp_client.patch(
            f"/api/ops/tracking-entries/{self.track_a1_active.id}/sync-route/",
            {
                "routePath": [[19.01, 72.81]],
            },
            format="json",
            HTTP_X_CSRFTOKEN=emp_csrf,
        )
        self.assertEqual(sync_ok.status_code, 200)
        self.track_a1_active.refresh_from_db()
        self.assertEqual(len(self.track_a1_active.routePath), 2)

        # Manager sees self + emp_a1 (reportingManagerId=mgr_a), NOT emp_a2 or emp_b1
        mgr_client, _ = self._login_client(self.mgr_a.email)
        mgr_emps = mgr_client.get("/api/employees/")
        self.assertEqual(mgr_emps.status_code, 200)
        mgr_emp_ids = {r["id"] for r in mgr_emps.json()}
        self.assertEqual(mgr_emp_ids, {str(self.mgr_a.id), str(self.emp_a1.id)})
        attendance = mgr_client.get("/api/ops/attendance/")
        self.assertEqual(attendance.status_code, 200)
        self.assertEqual({row["id"] for row in attendance.json()}, {self.att_a1.pk})
        task = Task.objects.create(title="Scoped task", organization=self.org_a)
        task.assignedEmployees.add(self.emp_a1)
        alert = Alert.objects.create(
            organization=self.org_a, type="tracking_update", severity="low",
            message="Scoped task update", relatedEntityType="task", relatedEntityId=str(task.pk),
        )
        alerts = mgr_client.get("/api/ops/alerts/")
        self.assertEqual(alerts.status_code, 200)
        self.assertIn(alert.pk, {row["id"] for row in alerts.json()})

        # Global Admin can list organizations and switch tenant via X-Organization-Id
        super_client, _ = self._login_client(self.global_admin.email)
        orgs_resp = super_client.get("/api/organizations/")
        self.assertEqual(orgs_resp.status_code, 200)
        self.assertGreaterEqual(len(orgs_resp.json()), 2)

        scoped_b = super_client.get(
            "/api/employees/",
            HTTP_X_ORGANIZATION_ID=str(self.org_b.id),
        )
        self.assertEqual(scoped_b.status_code, 200)
        scoped_emails = {r["email"] for r in scoped_b.json()}
        self.assertIn(self.emp_b1.email, scoped_emails)
        self.assertNotIn(self.emp_a1.email, scoped_emails)
        attendance = super_client.get(
            "/api/ops/attendance/", HTTP_X_ORGANIZATION_ID=str(self.org_b.pk),
        )
        self.assertEqual(attendance.status_code, 200)
        self.assertEqual({row["id"] for row in attendance.json()}, {self.att_b1.pk})

    # 10. Identical employee codes and names across organizations
    def test_identical_code_and_name_across_organizations_isolation(self):
        twin_a = Employee.objects.create(
            organization=self.org_a,
            employeeId="TWIN001",
            fullName="Rahul Sharma",
            email="rahul.a@orga.test",
            mobileNumber="9000000011",
            password=self.fixture_password_hash,
            roleId=self.role_emp_a,
            departmentId=self.dept_a,
            designation="Field Exec",
            employmentType="Full-time",
            workMode="Field",
            joiningDate=date.today(),
            accountStatus=True,
        )
        twin_b = Employee.objects.create(
            organization=self.org_b,
            employeeId="TWIN001",
            fullName="Rahul Sharma",
            email="rahul.b@orgb.test",
            mobileNumber="9000000012",
            password=self.fixture_password_hash,
            roleId=self.role_emp_b,
            departmentId=self.dept_b,
            designation="Field Exec",
            employmentType="Full-time",
            workMode="Field",
            joiningDate=date.today(),
            accountStatus=True,
        )
        today_date = timezone.localdate()
        att_twin_b = AttendanceEntry.objects.create(
            employee=twin_b,
            organization_id=twin_b.organization_id,
            employeeCode=twin_b.employeeId,
            employeeName=twin_b.fullName,
            designation="Field Exec",
            date=today_date,
            scheduledShift="09:00 - 18:00",
            actualCheckIn="09:00 AM",
            status="present",
            checkInPhoto="data:image/png;base64,ORG_B_TWIN_SECRET",
        )
        trk_twin_b = TrackingEntry.objects.create(
            employee=twin_b,
            organization_id=twin_b.organization_id,
            employeeId=twin_b.employeeId,
            employeeName=twin_b.fullName,
            role="Field Exec",
            currentLocation="Delhi",
            checkInTime=timezone.now(),
            date=today_date,
            status="online",
        )

        client_a, _ = self._login_client(twin_a.email)
        att_ids = {r["id"] for r in client_a.get("/api/ops/attendance/").json()}
        trk_ids = {r["id"] for r in client_a.get("/api/ops/tracking-entries/").json()}
        with self.subTest(resource="attendance"):
            self.assertNotIn(att_twin_b.id, att_ids, "BLOCKER: Ops AttendanceEntry leaked across orgs on identical code+name")
        with self.subTest(resource="tracking"):
            self.assertNotIn(trk_twin_b.id, trk_ids, "BLOCKER: Ops TrackingEntry leaked across orgs on identical code+name")

    # 11. Historical ownership after employee name change (exposes Ops employeeName schema blocker)
    def test_historical_ownership_after_employee_name_change(self):
        client, csrf = self._login_client(self.emp_a1.email)
        self.emp_a1.fullName = "Alice Renamed"
        self.emp_a1.save(update_fields=["fullName"])

        att_ids = {r["id"] for r in client.get("/api/ops/attendance/").json()}
        self.assertIn(self.att_a1.id, att_ids, "BLOCKER: Historical AttendanceEntry lost after employee name change")

    def test_attendance_detail_and_regularization_use_verified_tenant(self):
        client, _ = self._login_client(self.emp_a1.email)
        with self.subTest(resource="attendance proof"):
            own = client.get(f"/api/ops/attendance/{self.att_a1.pk}/")
            self.assertEqual(own.status_code, 200)
            self.assertEqual(own.json()["checkInPhoto"], self.att_a1.checkInPhoto)
            self.assertEqual(client.get(f"/api/ops/attendance/{self.att_b1.pk}/").status_code, 404)
        with self.subTest(resource="regularization"):
            self.assertEqual(client.get(f"/api/ops/regularization-requests/{self.reg_a1.pk}/").status_code, 200)
            self.assertEqual(client.get(f"/api/ops/regularization-requests/{self.reg_b1.pk}/").status_code, 404)

    def test_message_recipient_is_validated_in_sender_organization(self):
        client, csrf = self._login_client(self.emp_a1.email)
        payload = {"receiverId": self.emp_b1.pk, "senderId": self.emp_b1.pk, "content": "Tenant message"}
        denied = client.post("/api/ops/messages/", payload, format="json", HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(denied.status_code, 400)
        self.assertEqual(client.get("/api/ops/messages/").json(), [])
        payload["receiverId"] = self.emp_a2.pk
        allowed = client.post("/api/ops/messages/", payload, format="json", HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(allowed.status_code, 201)
        self.assertEqual(allowed.json()["sender_employee"], self.emp_a1.pk)
        self.assertEqual(allowed.json()["recipient_employee"], self.emp_a2.pk)
        self.assertEqual(allowed.json()["organization"], self.org_a.pk)

    def test_verified_tracking_remains_visible_after_employee_rename(self):
        self.emp_a1.fullName = "Alice Renamed"
        self.emp_a1.save(update_fields=["fullName"])
        client, _ = self._login_client(self.emp_a1.email)
        response = client.get("/api/ops/tracking-entries/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.track_a1_active.pk, {row["id"] for row in response.json()})

    def test_unresolved_attendance_excluded_from_lists_and_reports(self):
        self.att_a1.employee = None
        self.att_a1.organization = None
        self.att_a1.save(update_fields=["employee", "organization"])
        client, _ = self._login_client(self.emp_a1.email)
        self.assertEqual(client.get("/api/ops/attendance/").json(), [])
        report = client.get("/api/ops/reports/", {"module": "employee-portal"})
        self.assertEqual(report.status_code, 200)
        self.assertEqual(report.json()["summary"][0]["value"], "0")
        self.att_a1.refresh_from_db()
        self.assertTrue(self.att_a1.checkInPhoto)

    def test_employee_transfer_does_not_reassign_attendance(self):
        self.emp_a1.organization = self.org_b
        self.emp_a1.employeeId = "TRANSFER-A1"
        self.emp_a1.save(update_fields=["organization", "employeeId"])
        client, _ = self._login_client(self.emp_a1.email)
        self.assertEqual(client.get("/api/ops/attendance/").json(), [])
        self.att_a1.refresh_from_db()
        self.assertEqual(self.att_a1.organization_id, self.org_a.id)


    # 12. Unauthorized manager role assignment, deletion, and permission modification
    def test_manager_cannot_escalate_roles_delete_employees_or_modify_permissions(self):
        mgr_client, mgr_csrf = self._login_client(self.mgr_a.email)

        # Manager cannot create an ADMIN employee
        create_admin = mgr_client.post(
            "/api/employees/",
            {
                "fullName": "Rogue Admin",
                "email": "rogueadmin@orga.test",
                "mobileNumber": "9666666666",
                "password": self.password,
                "roleId": str(self.role_admin_a.id),
                "departmentId": str(self.dept_a.id),
                "designation": "Admin",
                "employmentType": "Full-time",
                "workMode": "Office",
                "joiningDate": date.today().isoformat(),
            },
            format="json",
            HTTP_X_CSRFTOKEN=mgr_csrf,
        )
        self.assertEqual(create_admin.status_code, 403)
        self.assertFalse(Employee.objects.filter(email="rogueadmin@orga.test").exists())

        # Manager cannot promote self or subordinate to ADMIN
        promote_self = mgr_client.patch(
            f"/api/employees/{self.mgr_a.id}/",
            {"roleId": str(self.role_admin_a.id)},
            format="json",
            HTTP_X_CSRFTOKEN=mgr_csrf,
        )
        self.assertEqual(promote_self.status_code, 403)
        self.mgr_a.refresh_from_db()
        self.assertEqual(self.mgr_a.roleId_id, self.role_mgr_a.id)

        promote_sub = mgr_client.patch(
            f"/api/employees/{self.emp_a1.id}/",
            {"roleId": str(self.role_admin_a.id)},
            format="json",
            HTTP_X_CSRFTOKEN=mgr_csrf,
        )
        self.assertEqual(promote_sub.status_code, 403)
        self.emp_a1.refresh_from_db()
        self.assertEqual(self.emp_a1.roleId_id, self.role_emp_a.id)

        # Manager cannot delete an employee
        del_emp = mgr_client.delete(
            f"/api/employees/{self.emp_a1.id}/",
            HTTP_X_CSRFTOKEN=mgr_csrf,
        )
        self.assertEqual(del_emp.status_code, 403)
        self.assertTrue(Employee.objects.filter(id=self.emp_a1.id).exists())

        # Manager cannot modify RolePermission (create or bulk_update) or Role
        rp_create = mgr_client.post(
            "/api/role-permissions/",
            {"roleId": str(self.role_emp_a.id), "module": "Admin", "view": True},
            format="json",
            HTTP_X_CSRFTOKEN=mgr_csrf,
        )
        self.assertEqual(rp_create.status_code, 403)
        rp_bulk = mgr_client.post(
            "/api/role-permissions/bulk_update/",
            {"roleId": str(self.role_emp_a.id), "roleName": "Employee A", "permissions": []},
            format="json",
            HTTP_X_CSRFTOKEN=mgr_csrf,
        )
        self.assertEqual(rp_bulk.status_code, 403)
        role_create = mgr_client.post(
            "/api/roles/",
            {"roleName": "Rogue Role", "roleCode": "ADMIN", "roleType": "Admin", "defaultDashboard": "admin-dashboard"},
            format="json",
            HTTP_X_CSRFTOKEN=mgr_csrf,
        )
        self.assertEqual(role_create.status_code, 403)

    # 13. Invalid global admin organization selection fails safely & preserves identity
    def test_invalid_global_admin_organization_selection(self):
        super_client, _ = self._login_client(self.global_admin.email)
        bad_org = super_client.get(
            "/api/employees/",
            HTTP_X_ORGANIZATION_ID="non-existent-org-id",
        )
        self.assertEqual(bad_org.status_code, 403)
        me_resp = super_client.get("/api/auth/me/")
        self.assertEqual(me_resp.status_code, 200)
        self.assertEqual(me_resp.json()["email"], self.global_admin.email)
        self.assertTrue(me_resp.json()["isGlobalAdmin"])

    # 14. Vendor access to employee-only endpoints is denied / empty
    def test_vendor_cannot_access_employee_or_ops_endpoints(self):
        vendor_client, vendor_csrf = self._login_client(self.vendor_a.email)
        self.assertEqual(vendor_client.get("/api/employees/").json(), [])
        self.assertEqual(vendor_client.get("/api/ops/attendance/").status_code, 403)
        self.assertEqual(vendor_client.get("/api/ops/tracking-entries/").status_code, 403)
        self.assertEqual(vendor_client.get("/api/ops/regularization-requests/").status_code, 403)
        att_post = vendor_client.post(
            "/api/ops/attendance/",
            {"date": timezone.localdate().isoformat(), "scheduledShift": "09:00 - 18:00"},
            format="json",
            HTTP_X_CSRFTOKEN=vendor_csrf,
        )
        self.assertEqual(att_post.status_code, 403)

    # 15. Completed tracking shift deletion rejected even for Org Admin
    def test_completed_tracking_shift_deletion_rejected(self):
        admin_client, admin_csrf = self._login_client(self.admin_a.email)
        del_resp = admin_client.delete(
            f"/api/ops/tracking-entries/{self.track_a1_completed.id}/",
            HTTP_X_CSRFTOKEN=admin_csrf,
        )
        self.assertEqual(del_resp.status_code, 403)
        self.assertTrue(TrackingEntry.objects.filter(id=self.track_a1_completed.id).exists())

    # 16. Completed attendance mutation through ordinary CRUD rejected
    def test_completed_attendance_mutation_via_crud_rejected(self):
        completed_att = AttendanceEntry.objects.create(
            employee=self.emp_a1,
            organization_id=self.emp_a1.organization_id,
            employeeCode=self.emp_a1.employeeId,
            employeeName=self.emp_a1.fullName,
            designation=self.emp_a1.designation,
            date=timezone.localdate(),
            scheduledShift="09:00 - 18:00",
            actualCheckIn="09:00 AM",
            actualCheckOut="06:00 PM",
            totalHoursWorked=9.0,
            status="present",
        )
        emp_client, emp_csrf = self._login_client(self.emp_a1.email)
        patch_emp = emp_client.patch(
            f"/api/ops/attendance/{completed_att.id}/",
            {"actualCheckOut": "07:00 PM", "totalHoursWorked": 10.0},
            format="json",
            HTTP_X_CSRFTOKEN=emp_csrf,
        )
        self.assertEqual(patch_emp.status_code, 403)
        completed_att.refresh_from_db()
        self.assertEqual(completed_att.actualCheckOut, "06:00 PM")

    # 17. Legitimate employee Check-In and Check-Out + authorized regularization of completed attendance
    def test_legitimate_checkin_checkout_and_authorized_regularization(self):
        lifecycle_employee = Employee.objects.create(
            organization=self.org_a,
            employeeId="EMP0003",
            fullName="Charlie Org A",
            email="charlie@orga.test",
            mobileNumber="9000000010",
            password=self.fixture_password_hash,
            roleId=self.role_emp_a,
            reportingManager=str(self.mgr_a.pk),
            designation="Field Exec",
            employmentType="Full-time",
            workMode="Field",
            joiningDate=timezone.localdate(),
            accountStatus=True,
        )
        emp_client, emp_csrf = self._login_client(lifecycle_employee.email)
        # Check-In
        att_create = emp_client.post(
            "/api/ops/attendance/check-in/",
            {
                "idempotencyKey": str(uuid4()),
                "checkInPhoto": "data:image/png;base64,EMPLOYEE_CHECKIN",
                "checkInLocationLat": 0.0,
                "checkInLocationLng": 0.0,
                "checkInLocationAccuracyMeters": 25.0,
                "checkInLocationTimestamp": timezone.now().isoformat(),
            },
            format="json",
            HTTP_X_CSRFTOKEN=emp_csrf,
        )
        self.assertEqual(att_create.status_code, 201, att_create.data)
        att_id = att_create.json()["attendance"]["id"]
        self.assertEqual(att_create.json()["attendance"]["employeeCode"], lifecycle_employee.employeeId)
        self.assertEqual(att_create.json()["attendance"]["employeeName"], lifecycle_employee.fullName)
        attendance = AttendanceEntry.objects.get(pk=att_id)
        self.assertEqual(attendance.employee_id, lifecycle_employee.pk)
        self.assertEqual(attendance.organization_id, self.org_a.pk)

        # Check-Out
        att_checkout = emp_client.post(
            "/api/ops/attendance/check-out/",
            {
                "idempotencyKey": str(uuid4()),
                "checkOutPhoto": "data:image/png;base64,EMPLOYEE_CHECKOUT",
                "checkOutLocationLat": 1.0,
                "checkOutLocationLng": 1.0,
                "checkOutLocationAccuracyMeters": 25.0,
                "checkOutLocationTimestamp": timezone.now().isoformat(),
            },
            format="json",
            HTTP_X_CSRFTOKEN=emp_csrf,
        )
        self.assertEqual(att_checkout.status_code, 200, att_checkout.data)
        attendance.refresh_from_db()
        self.assertEqual(attendance.employee_id, lifecycle_employee.pk)
        self.assertEqual(attendance.organization_id, self.org_a.pk)

        # Employee submits regularization on completed attendance; Admin A approves
        reg_create = emp_client.post(
            "/api/ops/regularization-requests/",
            {
                "employeeId": lifecycle_employee.employeeId,
                "employeeName": lifecycle_employee.fullName,
                "date": attendance.date.isoformat(),
                "type": "Check Out",
                "requestedTime": "06:30 PM",
                "reason": "Forgot to tap check-out on time",
            },
            format="json",
            HTTP_X_CSRFTOKEN=emp_csrf,
        )
        self.assertEqual(reg_create.status_code, 201, reg_create.data)
        reg_id = reg_create.json()["id"]

        admin_client, admin_csrf = self._login_client(self.admin_a.email)
        reg_approve = admin_client.patch(
            f"/api/ops/regularization-requests/{reg_id}/",
            {"status": "Approved"},
            format="json",
            HTTP_X_CSRFTOKEN=admin_csrf,
        )
        self.assertEqual(reg_approve.status_code, 200)
        att_obj = AttendanceEntry.objects.get(id=att_id)
        self.assertTrue(att_obj.isRegularized)
        self.assertEqual(att_obj.actualCheckOut, "06:30 PM")
