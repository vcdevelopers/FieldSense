from datetime import timedelta

from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase
from uuid import uuid4

from core.authentication import SESSION_AUTH_KEY
from core.models import Employee, Organization, Role
from core.services.password_service import compute_password_fingerprint
from ops.gps_policy import DEFAULT_GPS_POLICY
from ops.models import AttendanceEntry, TrackingEntry
from ops.serializers import AttendanceEntrySerializer


class AttendanceGpsEnforcementTests(APITestCase):
    def setUp(self):
        self.organization = Organization.objects.create(name="GPS Test Org")
        role = Role.objects.create(
            organization=self.organization,
            roleCode="EMPLOYEE",
            roleName="Employee",
            roleType="Operational",
            rolePriority=5,
        )
        self.employee = Employee.objects.create(
            organization=self.organization,
            employeeId="GPS001",
            fullName="GPS Test Employee",
            email="gps@example.test",
            mobileNumber="9000000000",
            password="test-password",
            roleId=role,
            joiningDate=timezone.localdate(),
            accountStatus=True,
        )
        session = self.client.session
        session[SESSION_AUTH_KEY] = {
            "principal_type": "employee",
            "principal_id": str(self.employee.pk),
            "pwd_fp": compute_password_fingerprint(self.employee.password),
        }
        session.save()
        self.csrf = self.client.get("/api/auth/csrf/").cookies["csrftoken"].value

    def _gps(self, event="checkIn", **overrides):
        prefix = "checkIn" if event == "checkIn" else "checkOut"
        data = {
            f"{prefix}LocationLat": 0.0,
            f"{prefix}LocationLng": 0.0,
            f"{prefix}LocationAccuracyMeters": 25.0,
            f"{prefix}LocationTimestamp": timezone.now().isoformat(),
        }
        data.update(overrides)
        return data

    def _attendance_payload(self, **overrides):
        payload = {
            "employeeCode": self.employee.employeeId,
            "designation": "Field Executive",
            "date": timezone.localdate().isoformat(),
            "scheduledShift": "09:00 - 18:00",
            "actualCheckIn": "09:00 AM",
            "status": "present",
            **self._gps(),
        }
        payload.update(overrides)
        return payload

    def _post_attendance(self, payload):
        lifecycle_payload = {
            "idempotencyKey": str(uuid4()),
            "checkInPhoto": "data:image/jpeg;base64,test-proof",
            **{
                field: payload[field]
                for field in (
                    "checkInLocationLat",
                    "checkInLocationLng",
                    "checkInLocationAccuracyMeters",
                    "checkInLocationTimestamp",
                )
                if field in payload
            },
        }
        return self.client.post(
            "/api/ops/attendance/check-in/",
            lifecycle_payload,
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )

    def test_policy_endpoint_returns_configured_server_policy(self):
        response = self.client.get("/api/ops/attendance/gps-policy/")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        for key, value in DEFAULT_GPS_POLICY.items():
            self.assertEqual(payload[key], value)
        self.assertEqual(payload["movement_threshold_meters"], 25.0)
        self.assertEqual(payload["minimum_movement_interval_seconds"], 10.0)
        self.assertEqual(payload["heartbeat_target_seconds"], 300.0)
        self.assertEqual(payload["maximum_tracking_gap_seconds"], 360.0)
        self.assertEqual(payload["stale_after_seconds"], 360.0)
        self.assertEqual(payload["maximum_observation_delay_hours"], 24.0)
        self.assertEqual(payload["reliable_route_accuracy_max_meters"], 100.0)

    def test_valid_checkin_accepts_zero_coordinates_and_persists_coordinates(self):
        response = self._post_attendance(self._attendance_payload())
        self.assertEqual(response.status_code, 201, response.data)
        entry = AttendanceEntry.objects.get(pk=response.data["attendance"]["id"])
        self.assertEqual(entry.checkInLocationLat, 0.0)
        self.assertEqual(entry.checkInLocationLng, 0.0)
        self.assertNotIn("checkInLocationAccuracyMeters", response.data)
        self.assertNotIn("checkInLocationTimestamp", response.data)

    def test_checkin_accepts_coarse_accuracy_when_no_maximum_is_configured(self):
        response = self._post_attendance(
            self._attendance_payload(checkInLocationAccuracyMeters=200_000.0)
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(AttendanceEntry.objects.count(), 1)

    @override_settings(ATTENDANCE_GPS_POLICY={"max_accuracy_meters": 100})
    def test_configured_accuracy_maximum_is_still_enforced(self):
        response = self._post_attendance(
            self._attendance_payload(checkInLocationAccuracyMeters=101.0)
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(AttendanceEntry.objects.count(), 0)

    def test_checkin_requires_every_gps_field(self):
        for field in (
            "checkInLocationLat",
            "checkInLocationLng",
            "checkInLocationAccuracyMeters",
            "checkInLocationTimestamp",
        ):
            with self.subTest(field=field):
                payload = self._attendance_payload()
                payload.pop(field)
                response = self._post_attendance(payload)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(AttendanceEntry.objects.count(), 0)

    def test_checkin_rejects_malformed_coordinates_and_accuracy(self):
        invalid_values = (
            ("checkInLocationLat", "0"),
            ("checkInLocationLat", 90.01),
            ("checkInLocationLat", "Infinity"),
            ("checkInLocationLng", -180.01),
            ("checkInLocationLng", True),
            ("checkInLocationAccuracyMeters", 0),
            ("checkInLocationAccuracyMeters", "NaN"),
        )
        for field, value in invalid_values:
            with self.subTest(field=field, value=value):
                response = self._post_attendance(self._attendance_payload(**{field: value}))
                self.assertEqual(response.status_code, 400)
                self.assertEqual(AttendanceEntry.objects.count(), 0)

    def test_serializer_rejects_nonfinite_numeric_values(self):
        for field, value in (
            ("checkInLocationLat", float("inf")),
            ("checkInLocationAccuracyMeters", float("nan")),
        ):
            with self.subTest(field=field):
                serializer = AttendanceEntrySerializer(
                    data=self._attendance_payload(**{field: value})
                )
                self.assertFalse(serializer.is_valid())

    def test_checkin_rejects_stale_invalid_and_excessively_future_timestamps(self):
        invalid_timestamps = (
            "not-a-date",
            timezone.now().replace(tzinfo=None).isoformat(),
            (timezone.now() - timedelta(seconds=16)).isoformat(),
            (timezone.now() + timedelta(seconds=31)).isoformat(),
        )
        for timestamp in invalid_timestamps:
            with self.subTest(timestamp=timestamp):
                response = self._post_attendance(
                    self._attendance_payload(checkInLocationTimestamp=timestamp)
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(AttendanceEntry.objects.count(), 0)

    def test_checkout_requires_fresh_gps_and_keeps_attendance_open_on_failure(self):
        created = self._post_attendance(self._attendance_payload())
        self.assertEqual(created.status_code, 201, created.data)
        entry_id = created.data["attendance"]["id"]

        rejected = self.client.post(
            "/api/ops/attendance/check-out/",
            {
                "idempotencyKey": str(uuid4()),
                "checkOutPhoto": "data:image/jpeg;base64,test-proof",
            },
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(rejected.status_code, 400)
        entry = AttendanceEntry.objects.get(pk=entry_id)
        self.assertIsNone(entry.actualCheckOut)

        accepted = self.client.post(
            "/api/ops/attendance/check-out/",
            {
                "idempotencyKey": str(uuid4()),
                "checkOutPhoto": "data:image/jpeg;base64,test-proof",
                **self._gps("checkOut"),
            },
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(accepted.status_code, 200, accepted.data)
        entry.refresh_from_db()
        self.assertEqual(entry.checkOutLocationLat, 0.0)
        self.assertEqual(entry.checkOutLocationLng, 0.0)

    def test_generic_attendance_lifecycle_update_is_blocked(self):
        created = self._post_attendance(self._attendance_payload())
        self.assertEqual(created.status_code, 201, created.data)
        response = self.client.patch(
            f"/api/ops/attendance/{created.data['attendance']['id']}/",
            {"totalHoursWorked": 1.5},
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(response.status_code, 403, response.data)
        self.assertEqual(
            AttendanceEntry.objects.get(pk=created.data["attendance"]["id"]).totalHoursWorked,
            0,
        )

    def test_generic_trip_creation_and_completion_require_gps(self):
        tracking_payload = {
            "employeeId": self.employee.employeeId,
            "employeeName": self.employee.fullName,
            "role": "Field Executive",
            "currentLocation": "Start",
            "checkInTime": timezone.now().isoformat(),
            "date": timezone.localdate().isoformat(),
            "status": "online",
        }
        rejected = self.client.post(
            "/api/ops/tracking-entries/",
            tracking_payload,
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(TrackingEntry.objects.count(), 0)

        created = self.client.post(
            "/api/ops/tracking-entries/",
            {**tracking_payload, **self._gps()},
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(created.status_code, 201, created.data)
        tracking_id = created.data["id"]
        rejected_checkout = self.client.patch(
            f"/api/ops/tracking-entries/{tracking_id}/",
            {"checkOutTime": timezone.now().isoformat(), "status": "completed"},
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(rejected_checkout.status_code, 400)
        tracking = TrackingEntry.objects.get(pk=tracking_id)
        self.assertIsNone(tracking.checkOutTime)
        self.assertEqual(tracking.status, "online")

        accepted_checkout = self.client.patch(
            f"/api/ops/tracking-entries/{tracking_id}/",
            {
                "checkOutTime": timezone.now().isoformat(),
                "status": "completed",
                **self._gps("checkOut"),
            },
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(accepted_checkout.status_code, 200, accepted_checkout.data)

