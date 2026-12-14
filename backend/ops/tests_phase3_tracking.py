from datetime import date, datetime, timedelta, timezone as datetime_timezone
from unittest.mock import patch
from uuid import uuid4

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient, APITestCase

from core.authentication import SESSION_AUTH_KEY
from core.models import Employee, Organization, Role
from core.services.password_service import compute_password_fingerprint
from .models import (
    Alert,
    AttendanceEntry,
    AttendanceLifecycleOperation,
    TrackingEntry,
    TrackingPoint,
)
from .serializers import TrackingEntrySerializer
from .tracking_services import check_in, get_business_date
from .tracking_quality import recalculate_tracking_metrics


class Phase3AttendanceLifecycleTests(APITestCase):
    def setUp(self):
        self.organization = Organization.objects.create(name="Phase 3 Test Org")
        role = Role.objects.create(
            organization=self.organization,
            roleCode="EMPLOYEE",
            roleName="Employee",
            roleType="Operational",
            rolePriority=5,
        )
        self.employee = Employee.objects.create(
            organization=self.organization,
            employeeId="PHASE3001",
            fullName="Phase Three Employee",
            email="phase3@example.test",
            mobileNumber="9000000000",
            password="test-password",
            roleId=role,
            joiningDate=timezone.localdate(),
            accountStatus=True,
        )
        self.client = self._client_for(self.employee)
        self.csrf = self.client.get("/api/auth/csrf/").cookies["csrftoken"].value

    def _client_for(self, employee):
        client = APIClient()
        session = client.session
        session[SESSION_AUTH_KEY] = {
            "principal_type": "employee",
            "principal_id": str(employee.pk),
            "pwd_fp": compute_password_fingerprint(employee.password),
        }
        session.save()
        return client

    def _gps(self, event="checkIn", timestamp=None):
        prefix = "checkIn" if event == "checkIn" else "checkOut"
        return {
            f"{prefix}LocationLat": 12.0,
            f"{prefix}LocationLng": 77.0,
            f"{prefix}LocationAccuracyMeters": 20.0,
            f"{prefix}LocationTimestamp": (timestamp or timezone.now()).isoformat(),
        }

    def _check_in(self, key=None, **overrides):
        payload = {
            "idempotencyKey": str(key or uuid4()),
            "checkInPhoto": "data:image/jpeg;base64,check-in",
            **self._gps(),
            **overrides,
        }
        return self.client.post(
            "/api/ops/attendance/check-in/",
            payload,
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        ), payload

    def test_check_in_replay_is_idempotent_and_creates_one_atomic_lifecycle(self):
        key = uuid4()
        response, payload = self._check_in(key)
        self.assertEqual(response.status_code, 201, response.data)
        replay = self.client.post(
            "/api/ops/attendance/check-in/",
            payload,
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(replay.status_code, 200, replay.data)
        self.assertTrue(replay.data["replayed"])
        self.assertEqual(replay.data["attendance"]["id"], response.data["attendance"]["id"])
        self.assertEqual(AttendanceEntry.objects.count(), 1)
        self.assertEqual(TrackingEntry.objects.count(), 1)
        self.assertEqual(TrackingPoint.objects.count(), 1)
        self.assertEqual(AttendanceLifecycleOperation.objects.count(), 1)
        self.assertEqual(Alert.objects.count(), 1)

    def test_reused_key_with_changed_payload_and_second_active_checkin_conflict(self):
        key = uuid4()
        response, _ = self._check_in(key)
        self.assertEqual(response.status_code, 201, response.data)

        changed, _ = self._check_in(key, checkInLocationLat=12.1)
        self.assertEqual(changed.status_code, 409, changed.data)

        second, _ = self._check_in()
        self.assertEqual(second.status_code, 409, second.data)
        self.assertEqual(AttendanceEntry.objects.count(), 1)
        self.assertEqual(TrackingEntry.objects.count(), 1)

    def test_tracking_and_attendance_lists_support_date_ranges_and_all_time(self):
        created, _ = self._check_in()
        self.assertEqual(created.status_code, 201, created.data)
        tracking = TrackingEntry.objects.get(pk=created.data["tracking"]["id"])
        historical_date = timezone.localdate() - timedelta(days=45)
        tracking.date = historical_date
        tracking.save(update_fields=("date",))
        attendance = tracking.attendanceEntry
        attendance.date = historical_date
        attendance.save(update_fields=("date",))

        for endpoint, expected_id in (
            ("/api/ops/tracking-entries/", str(tracking.pk)),
            ("/api/ops/attendance/", str(attendance.pk)),
        ):
            range_response = self.client.get(
                endpoint,
                {
                    "start_date": historical_date.isoformat(),
                    "end_date": historical_date.isoformat(),
                },
            )
            self.assertEqual(range_response.status_code, 200, range_response.data)
            self.assertEqual(
                [item["id"] for item in range_response.data],
                [expected_id],
            )

            all_time_response = self.client.get(
                endpoint,
                {"end_date": timezone.localdate().isoformat()},
            )
            self.assertEqual(all_time_response.status_code, 200, all_time_response.data)
            self.assertEqual(
                [item["id"] for item in all_time_response.data],
                [expected_id],
            )

    def test_tracking_and_attendance_lists_reject_reversed_date_ranges(self):
        query = {
            "start_date": (timezone.localdate() + timedelta(days=1)).isoformat(),
            "end_date": timezone.localdate().isoformat(),
        }
        for endpoint in ("/api/ops/tracking-entries/", "/api/ops/attendance/"):
            response = self.client.get(endpoint, query)
            self.assertEqual(response.status_code, 400, response.data)

    def test_failure_after_writes_rolls_back_the_entire_checkin(self):
        payload = {
            "idempotencyKey": uuid4(),
            "checkInPhoto": "data:image/jpeg;base64,check-in",
            **self._gps(),
        }
        with patch("ops.tracking_services._create_lifecycle_alert", side_effect=RuntimeError("alert failure")):
            with self.assertRaisesRegex(RuntimeError, "alert failure"):
                check_in(self.employee, payload)

        self.assertEqual(AttendanceEntry.objects.count(), 0)
        self.assertEqual(TrackingEntry.objects.count(), 0)
        self.assertEqual(TrackingPoint.objects.count(), 0)
        self.assertEqual(AttendanceLifecycleOperation.objects.count(), 0)

    def test_check_out_closes_attendance_and_tracking_as_one_operation(self):
        created, _ = self._check_in()
        self.assertEqual(created.status_code, 201, created.data)

        payload = {
            "idempotencyKey": str(uuid4()),
            "checkOutPhoto": "data:image/jpeg;base64,check-out",
            **self._gps("checkOut"),
        }
        response = self.client.post(
            "/api/ops/attendance/check-out/",
            payload,
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNotNone(response.data["attendance"]["actualCheckOut"])
        self.assertIsNotNone(response.data["tracking"]["checkOutTime"])
        self.assertEqual(response.data["tracking"]["status"], "completed")
        self.assertEqual(AttendanceLifecycleOperation.objects.count(), 2)

        replay = self.client.post(
            "/api/ops/attendance/check-out/",
            payload,
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(replay.status_code, 200, replay.data)
        self.assertTrue(replay.data["replayed"])
        self.assertEqual(TrackingPoint.objects.count(), 2)

    def test_check_out_rejects_a_fix_acquired_before_shift_start(self):
        created, _ = self._check_in()
        self.assertEqual(created.status_code, 201, created.data)
        tracking = TrackingEntry.objects.get(pk=created.data["tracking"]["id"])
        payload = {
            "idempotencyKey": str(uuid4()),
            "checkOutPhoto": "data:image/jpeg;base64,check-out",
            **self._gps("checkOut", timestamp=tracking.checkInTime - timedelta(seconds=1)),
        }
        response = self.client.post(
            "/api/ops/attendance/check-out/",
            payload,
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(response.status_code, 400, response.data)
        tracking.refresh_from_db()
        tracking.attendanceEntry.refresh_from_db()
        self.assertIsNone(tracking.checkOutTime)
        self.assertIsNone(tracking.attendanceEntry.actualCheckOut)
        self.assertEqual(AttendanceLifecycleOperation.objects.count(), 1)

    def test_point_ingestion_is_idempotent_and_reports_server_distance(self):
        created, _ = self._check_in()
        self.assertEqual(created.status_code, 201, created.data)
        tracking_id = created.data["tracking"]["id"]
        check_in_time = timezone.now() + timedelta(seconds=2)
        points = [
            {
                "clientPointId": str(uuid4()),
                "latitude": 12.0,
                "longitude": 77.0,
                "accuracyMeters": 10,
                "acquiredAt": check_in_time.isoformat(),
                "observationType": "movement",
            },
            {
                "clientPointId": str(uuid4()),
                "latitude": 12.001,
                "longitude": 77.0,
                "accuracyMeters": 10,
                "acquiredAt": (check_in_time + timedelta(seconds=11)).isoformat(),
                "observationType": "movement",
            },
        ]
        url = f"/api/ops/tracking-entries/{tracking_id}/points/"
        response = self.client.post(
            url,
            {"points": points},
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual([item["status"] for item in response.data["acknowledgements"]], ["accepted", "accepted"])
        self.assertGreater(response.data["recordedDistanceMeters"], 100)

        replay = self.client.post(
            url,
            {"points": points},
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(replay.status_code, 200, replay.data)
        self.assertEqual([item["status"] for item in replay.data["acknowledgements"]], ["duplicate", "duplicate"])
        self.assertEqual(TrackingPoint.objects.count(), 3)

        checkout = self.client.post(
            "/api/ops/attendance/check-out/",
            {
                "idempotencyKey": str(uuid4()),
                "checkOutPhoto": "data:image/jpeg;base64,check-out",
                **self._gps("checkOut"),
            },
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(checkout.status_code, 200, checkout.data)
        late_point = {
            "clientPointId": str(uuid4()),
            "latitude": 12.002,
            "longitude": 77.0,
            "accuracyMeters": 10,
            "acquiredAt": timezone.now().isoformat(),
            "observationType": "movement",
        }
        rejected = self.client.post(
            url,
            {"points": [late_point]},
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(rejected.status_code, 200, rejected.data)
        self.assertEqual(rejected.data["acknowledgements"][0]["reason"], "shift_completed")
        self.assertEqual(TrackingPoint.objects.count(), 4)

    @override_settings(TIME_ZONE="America/Los_Angeles")
    def test_business_date_uses_configured_timezone_not_utc_date(self):
        instant = datetime(2026, 1, 1, 1, 0, tzinfo=datetime_timezone.utc)
        self.assertEqual(get_business_date(instant).isoformat(), "2025-12-31")

    def test_shift_specific_journey_returns_proof_and_server_route_metadata(self):
        created, _ = self._check_in()
        self.assertEqual(created.status_code, 201, created.data)
        tracking_id = created.data["tracking"]["id"]
        tracking = TrackingEntry.objects.get(pk=tracking_id)
        tracking.purpose = "SYNTHETIC TEST DATA"
        tracking.save(update_fields=("purpose",))
        TrackingPoint.objects.create(
            trackingEntry=tracking,
            clientPointId=uuid4(),
            latitude=12.001,
            longitude=77.001,
            accuracyMeters=20,
            acquiredAt=timezone.now() + timedelta(seconds=11),
            observationType="movement",
        )
        coarse_point = TrackingPoint.objects.create(
            trackingEntry=tracking,
            clientPointId=uuid4(),
            latitude=12.002,
            longitude=77.002,
            accuracyMeters=250,
            acquiredAt=timezone.now() + timedelta(seconds=22),
            observationType="heartbeat",
            qualityStatus="coarse",
            exclusionReason="low_accuracy",
        )
        tracking.refresh_from_db()

        journey = self.client.get(
            f"/api/ops/tracking-entries/{tracking_id}/journey/?date={tracking.date.isoformat()}",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(journey.status_code, 200, journey.data)
        self.assertEqual(journey.data["trackingId"], tracking_id)
        self.assertEqual(journey.data["trackingType"], "attendance_shift")
        self.assertEqual(journey.data["purpose"], "SYNTHETIC TEST DATA")
        self.assertEqual(journey.data["attendanceEntryId"], tracking.attendanceEntry_id)
        self.assertIsNotNone(journey.data["checkIn"]["photo"])
        self.assertEqual(journey.data["checkOut"]["time"], None)
        self.assertEqual(len(journey.data["observations"]), 3)
        self.assertEqual(journey.data["observations"][-1]["clientPointId"], str(coarse_point.clientPointId))
        self.assertEqual(journey.data["observations"][-1]["qualityStatus"], "coarse")
        route_points = [
            point
            for segment in journey.data["routeSegments"]
            for point in segment
        ]
        self.assertFalse(any(point["clientPointId"] == str(coarse_point.clientPointId) for point in route_points))

    def test_attendance_shift_stale_location_is_serialized_as_interrupted(self):
        created, _ = self._check_in()
        self.assertEqual(created.status_code, 201, created.data)
        tracking = TrackingEntry.objects.get(pk=created.data["tracking"]["id"])
        now = timezone.now()
        tracking.lastLocationAcquiredAt = now
        tracking.lastLocationAccuracyMeters = 200
        tracking.lastReliableLocationAcquiredAt = now - timedelta(minutes=3)
        tracking.save(update_fields=(
            "lastLocationAcquiredAt",
            "lastLocationAccuracyMeters",
            "lastReliableLocationAcquiredAt",
        ))

        with override_settings(GPS_ROUTE_QUALITY_POLICY={"stale_after_seconds": 120}):
            serialized = TrackingEntrySerializer(tracking).data
        self.assertTrue(serialized["lastLocationStale"])
        self.assertEqual(serialized["trackingQualityStatus"], "interrupted")

    def test_journey_reports_gap_between_reliable_points(self):
        created, _ = self._check_in()
        self.assertEqual(created.status_code, 201, created.data)
        tracking = TrackingEntry.objects.get(pk=created.data["tracking"]["id"])
        first_point = TrackingPoint.objects.get(trackingEntry=tracking)
        next_time = first_point.acquiredAt + timedelta(seconds=361)
        TrackingPoint.objects.create(
            trackingEntry=tracking,
            clientPointId=uuid4(),
            latitude=12.001,
            longitude=77.001,
            accuracyMeters=20,
            acquiredAt=next_time,
            observationType="heartbeat",
        )

        journey = self.client.get(
            f"/api/ops/tracking-entries/{tracking.pk}/journey/?date={tracking.date.isoformat()}",
            HTTP_X_CSRFTOKEN=self.csrf,
        )

        self.assertEqual(journey.status_code, 200, journey.data)
        self.assertEqual(len(journey.data["trackingGaps"]), 1)
        gap = journey.data["trackingGaps"][0]
        self.assertEqual(gap["durationSeconds"], 361)
        self.assertEqual(gap["from"], first_point.acquiredAt.isoformat())
        self.assertEqual(gap["to"], next_time.isoformat())

        tracking.checkOutTime = next_time + timedelta(seconds=39)
        tracking.status = "completed"
        tracking.save(update_fields=("checkOutTime", "status"))
        with patch("ops.tracking_quality.timezone.now", return_value=tracking.checkOutTime):
            recalculate_tracking_metrics(tracking)
        tracking.refresh_from_db()
        self.assertEqual(tracking.trackingQualityStatus, "interrupted")

    def test_active_journey_reports_ongoing_gap_after_last_reliable_fix(self):
        created, _ = self._check_in()
        self.assertEqual(created.status_code, 201, created.data)
        tracking = TrackingEntry.objects.get(pk=created.data["tracking"]["id"])
        last_point = TrackingPoint.objects.get(trackingEntry=tracking)
        now = last_point.acquiredAt + timedelta(seconds=420)

        with patch("ops.views.timezone.now", return_value=now):
            journey = self.client.get(
                f"/api/ops/tracking-entries/{tracking.pk}/journey/?date={tracking.date.isoformat()}",
                HTTP_X_CSRFTOKEN=self.csrf,
            )

        self.assertEqual(journey.status_code, 200, journey.data)
        self.assertEqual(journey.data["trackingQualityStatus"], "interrupted")
        self.assertEqual(journey.data["activeTrackingGap"]["from"], last_point.acquiredAt.isoformat())
        self.assertIsNone(journey.data["activeTrackingGap"]["to"])
        self.assertEqual(journey.data["activeTrackingGap"]["durationSeconds"], 420)

    def test_distance_does_not_bridge_an_unreliable_gps_point(self):
        created, _ = self._check_in()
        self.assertEqual(created.status_code, 201, created.data)
        tracking = TrackingEntry.objects.get(pk=created.data["tracking"]["id"])
        initial = TrackingPoint.objects.get(trackingEntry=tracking)
        first_reliable = TrackingPoint.objects.create(
            trackingEntry=tracking,
            clientPointId=uuid4(),
            latitude=12.001,
            longitude=77.0,
            accuracyMeters=20,
            acquiredAt=initial.acquiredAt + timedelta(seconds=30),
            observationType="heartbeat",
        )
        TrackingPoint.objects.create(
            trackingEntry=tracking,
            clientPointId=uuid4(),
            latitude=12.002,
            longitude=77.0,
            accuracyMeters=250,
            acquiredAt=initial.acquiredAt + timedelta(seconds=60),
            observationType="heartbeat",
        )
        after_unreliable = TrackingPoint.objects.create(
            trackingEntry=tracking,
            clientPointId=uuid4(),
            latitude=12.003,
            longitude=77.0,
            accuracyMeters=20,
            acquiredAt=initial.acquiredAt + timedelta(seconds=90),
            observationType="heartbeat",
        )

        recalculate_tracking_metrics(tracking)

        tracking.refresh_from_db()
        first_reliable.refresh_from_db()
        after_unreliable.refresh_from_db()
        self.assertAlmostEqual(
            tracking.recordedDistanceMeters,
            111.2,
            delta=1.0,
        )
        self.assertTrue(first_reliable.distanceIncluded)
        self.assertFalse(after_unreliable.distanceIncluded)

    def test_regular_stationary_fixes_do_not_create_a_tracking_gap(self):
        created, _ = self._check_in()
        self.assertEqual(created.status_code, 201, created.data)
        tracking = TrackingEntry.objects.get(pk=created.data["tracking"]["id"])
        initial = TrackingPoint.objects.get(trackingEntry=tracking)
        for seconds in (300, 600):
            TrackingPoint.objects.create(
                trackingEntry=tracking,
                clientPointId=uuid4(),
                latitude=12.0,
                longitude=77.0,
                accuracyMeters=20,
                acquiredAt=initial.acquiredAt + timedelta(seconds=seconds),
                observationType="heartbeat",
            )
        tracking.checkOutTime = initial.acquiredAt + timedelta(seconds=610)
        tracking.status = "completed"
        tracking.save(update_fields=("checkOutTime", "status"))

        recalculate_tracking_metrics(tracking)

        tracking.refresh_from_db()
        self.assertEqual(tracking.recordedDistanceMeters, 0)
        self.assertEqual(tracking.trackingQualityStatus, "complete")

    def test_legacy_trip_journey_returns_saved_route_points_without_fabricated_metadata(self):
        started = timezone.now() - timedelta(days=45)
        tracking = TrackingEntry.objects.create(
            organization=self.organization,
            employee=self.employee,
            employeeId=self.employee.employeeId,
            employeeName=self.employee.fullName,
            role="Employee",
            currentLocation="12.001, 77.001",
            checkInTime=started,
            checkOutTime=started + timedelta(hours=1),
            trackingType="trip",
            travelDistance=3.2,
            status="completed",
            date=get_business_date() - timedelta(days=45),
            routePath=[
                [12.0, 77.0],
                {
                    "latitude": 12.001,
                    "longitude": 77.001,
                    "timestamp": (started + timedelta(minutes=5)).isoformat(),
                },
            ],
        )

        response = self.client.get(
            f"/api/ops/tracking-entries/{tracking.pk}/journey/?date={tracking.date.isoformat()}",
            HTTP_X_CSRFTOKEN=self.csrf,
        )

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["trackingType"], "trip")
        self.assertEqual(response.data["distanceSource"], "legacy_recorded")
        self.assertEqual(response.data["recordedDistanceMeters"], 3200)
        self.assertEqual(len(response.data["observations"]), 2)
        self.assertIsNone(response.data["observations"][0]["acquiredAt"])
        self.assertEqual(response.data["observations"][0]["qualityStatus"], "unknown")
        self.assertEqual(len(response.data["routeSegments"]), 1)

    def test_attendance_shift_serializes_latest_reliable_location(self):
        created, _ = self._check_in()
        self.assertEqual(created.status_code, 201, created.data)
        tracking = TrackingEntry.objects.get(pk=created.data["tracking"]["id"])
        tracking.lastReliableLocationLat = 13.1234567
        tracking.lastReliableLocationLng = 78.7654321
        tracking.save(update_fields=("lastReliableLocationLat", "lastReliableLocationLng"))

        serialized = TrackingEntrySerializer(tracking).data

        self.assertEqual(serialized["currentLocation"], "13.123457, 78.765432")

    def test_generic_attendance_writes_are_blocked_and_foreign_shift_is_hidden(self):
        created, _ = self._check_in()
        self.assertEqual(created.status_code, 201, created.data)
        denied = self.client.post(
            "/api/ops/attendance/",
            {
                "employeeCode": self.employee.employeeId,
                "date": timezone.localdate().isoformat(),
                "actualCheckIn": "09:00",
            },
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(denied.status_code, 403, denied.data)

        other_org = Organization.objects.create(name="Other Phase 3 Org")
        other_role = Role.objects.create(
            organization=other_org,
            roleCode="EMPLOYEE",
            roleName="Employee",
            roleType="Operational",
            rolePriority=5,
        )
        other_employee = Employee.objects.create(
            organization=other_org,
            employeeId="PHASE3002",
            fullName="Other Employee",
            email="other-phase3@example.test",
            mobileNumber="9000000001",
            password="test-password",
            roleId=other_role,
            joiningDate=timezone.localdate(),
            accountStatus=True,
        )
        other_tracking = TrackingEntry.objects.create(
            organization=other_org,
            employee=other_employee,
            employeeId=other_employee.employeeId,
            employeeName=other_employee.fullName,
            role="Employee",
            currentLocation="12, 77",
            checkInTime=timezone.now(),
            date=timezone.localdate(),
            status="online",
            trackingType="trip",
        )
        hidden = self.client.post(
            f"/api/ops/tracking-entries/{other_tracking.pk}/points/",
            {"points": []},
            format="json",
            HTTP_X_CSRFTOKEN=self.csrf,
        )
        self.assertEqual(hidden.status_code, 404, hidden.data)


class Phase3TrackingMigrationTests(TransactionTestCase):
    before = ("ops", "0035_wallet_display_codes")
    after = ("ops", "0036_phase3_tracking_engine")

    def migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.migrate([target])
        return executor.loader.project_state([target]).apps

    def test_forward_and_reverse_preserve_legacy_tracking_data(self):
        self.addCleanup(self.migrate, self.after)
        before_apps = self.migrate(self.before)
        legacy_model = before_apps.get_model("ops", "TrackingEntry")
        legacy = legacy_model.objects.create(
            employeeId="HISTORIC0036",
            employeeName="Historical employee",
            role="Employee",
            currentLocation="Legacy location",
            checkInTime="2026-01-02T09:00:00Z",
            date=date(2026, 1, 2),
            status="completed",
            routePath=[[12.0, 77.0]],
            checkInPhoto="legacy-proof",
        )

        after_apps = self.migrate(self.after)
        migrated = after_apps.get_model("ops", "TrackingEntry").objects.get(pk=legacy.pk)
        self.assertEqual(migrated.trackingType, "legacy")
        self.assertIsNone(migrated.employee_id)
        self.assertIsNone(migrated.organization_id)
        self.assertEqual(migrated.routePath, [[12.0, 77.0]])
        self.assertEqual(migrated.checkInPhoto, "legacy-proof")

        reverse_apps = self.migrate(self.before)
        reversed_row = reverse_apps.get_model("ops", "TrackingEntry").objects.get(pk=legacy.pk)
        self.assertEqual(reversed_row.routePath, [[12.0, 77.0]])
        self.assertEqual(reversed_row.checkInPhoto, "legacy-proof")
