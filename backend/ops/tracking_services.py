import hashlib
import json
import math
from datetime import datetime, timezone as datetime_timezone
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError

from core.models import Employee
from .gps_policy import get_gps_policy, validate_gps_event
from .models import (
    Alert,
    AttendanceEntry,
    AttendanceLifecycleOperation,
    TrackingEntry,
    TrackingPoint,
)
from .tracking_quality import (
    get_route_quality_policy,
    observation_delay_expired,
    recalculate_tracking_metrics,
)


class LifecycleConflict(APIException):
    status_code = 409
    default_detail = "The attendance lifecycle request conflicts with the current shift state."
    default_code = "attendance_lifecycle_conflict"


class PayloadTooLarge(APIException):
    status_code = 413
    default_detail = "The GPS batch request exceeds the maximum permitted size."
    default_code = "tracking_payload_too_large"


def resolve_lifecycle_employee(ctx):
    if ctx.principal.principal_type != "employee" or ctx.principal.employee is None:
        raise PermissionDenied("An authenticated employee is required for attendance.")

    employee = ctx.principal.employee
    if (
        employee.organization_id is None
        or employee.is_deleted
        or not employee.accountStatus
        or str(employee.organization_id) != str(ctx.organization_id)
    ):
        raise PermissionDenied("Attendance is restricted to your verified active organization.")
    return employee


def _normalized_gps_for_hash(payload, event):
    prefix = "checkIn" if event == "checkIn" else "checkOut"
    values = {}
    for suffix in ("LocationLat", "LocationLng", "LocationAccuracyMeters"):
        key = f"{prefix}{suffix}"
        value = payload.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValidationError({key: "Must be a finite number."})
        values[key] = float(value)

    latitude = values[f"{prefix}LocationLat"]
    longitude = values[f"{prefix}LocationLng"]
    accuracy = values[f"{prefix}LocationAccuracyMeters"]
    if not -90 <= latitude <= 90:
        raise ValidationError({f"{prefix}LocationLat": "Must be between -90 and 90 degrees."})
    if not -180 <= longitude <= 180:
        raise ValidationError({f"{prefix}LocationLng": "Must be between -180 and 180 degrees."})
    if accuracy <= 0:
        raise ValidationError({f"{prefix}LocationAccuracyMeters": "Must be greater than 0 metres."})

    timestamp_key = f"{prefix}LocationTimestamp"
    timestamp_value = payload.get(timestamp_key)
    acquired_at = timestamp_value if isinstance(timestamp_value, datetime) else (
        parse_datetime(timestamp_value) if isinstance(timestamp_value, str) else None
    )
    if acquired_at is None or timezone.is_naive(acquired_at):
        raise ValidationError({timestamp_key: "Provide an ISO-8601 timestamp with a timezone."})
    values[timestamp_key] = acquired_at.astimezone(datetime_timezone.utc).isoformat()
    return values


def _lifecycle_request_hash(operation, payload, event):
    canonical = {
        "operation": operation,
        "photo": payload["checkInPhoto" if event == "checkIn" else "checkOutPhoto"],
        "gps": _normalized_gps_for_hash(payload, event),
    }
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _find_existing_operation(idempotency_key, employee, organization, operation, request_hash):
    existing = (
        AttendanceLifecycleOperation.objects.select_related("attendanceEntry", "trackingEntry")
        .filter(idempotencyKey=idempotency_key)
        .first()
    )
    if existing is None:
        return None
    if (
        existing.employee_id != employee.pk
        or existing.organization_id != organization.pk
    ):
        raise NotFound("No attendance operation exists for this employee.")
    if existing.operation != operation or existing.requestHash != request_hash:
        raise LifecycleConflict("The idempotency identifier was already used with different request data.")
    return existing


def _business_time(value):
    return timezone.localtime(value, ZoneInfo(settings.TIME_ZONE)).strftime("%H:%M")


def get_business_date(value=None):
    value = value or timezone.now()
    return timezone.localdate(value, timezone=ZoneInfo(settings.TIME_ZONE))


def _create_gps_point(tracking_entry, client_point_id, gps, observation_type):
    return TrackingPoint.objects.create(
        trackingEntry=tracking_entry,
        clientPointId=client_point_id,
        latitude=gps["latitude"],
        longitude=gps["longitude"],
        accuracyMeters=gps["accuracy_meters"],
        acquiredAt=gps["acquired_at"],
        observationType=observation_type,
    )


def _write_operation(idempotency_key, operation, request_hash, employee, organization, attendance, tracking):
    return AttendanceLifecycleOperation.objects.create(
        idempotencyKey=idempotency_key,
        operation=operation,
        requestHash=request_hash,
        employee=employee,
        organization=organization,
        attendanceEntry=attendance,
        trackingEntry=tracking,
    )


def _create_lifecycle_alert(employee, organization, event):
    checked_in = event == "check_in"
    Alert.objects.create(
        organization=organization,
        subject_employee=employee,
        type="tracking_update",
        message=(
            f"Employee {employee.fullName} checked in."
            if checked_in
            else f"Employee {employee.fullName} checked out."
        ),
        severity="medium" if checked_in else "low",
        relatedEntityId=employee.employeeId,
        relatedEntityType="employee",
    )


def _replay_or_conflict(idempotency_key, employee, organization, operation, request_hash):
    try:
        existing = _find_existing_operation(
            idempotency_key, employee, organization, operation, request_hash
        )
    except LifecycleConflict:
        raise
    if existing:
        return existing, True
    return None, False


def check_in(employee, payload):
    organization = employee.organization
    idempotency_key = payload["idempotencyKey"]
    request_hash = _lifecycle_request_hash("check_in", payload, "checkIn")

    existing, replayed = _replay_or_conflict(
        idempotency_key, employee, organization, "check_in", request_hash
    )
    if replayed:
        return existing.attendanceEntry, existing.trackingEntry, True

    gps = validate_gps_event(payload, "checkIn")
    now = timezone.now()
    business_date = get_business_date(now)

    try:
        with transaction.atomic():
            Employee.objects.select_for_update().get(pk=employee.pk)
            existing, replayed = _replay_or_conflict(
                idempotency_key, employee, organization, "check_in", request_hash
            )
            if replayed:
                return existing.attendanceEntry, existing.trackingEntry, True

            active_shift = TrackingEntry.objects.filter(
                employee=employee,
                organization=organization,
                trackingType="attendance_shift",
                checkOutTime__isnull=True,
            ).exists()
            if active_shift:
                raise LifecycleConflict("An attendance shift is already active.")

            unresolved_attendance = AttendanceEntry.objects.filter(
                employee=employee,
                organization=organization,
                actualCheckIn__isnull=False,
            ).exclude(actualCheckIn="").filter(
                Q(actualCheckOut__isnull=True) | Q(actualCheckOut="")
            ).exists()
            if unresolved_attendance:
                raise LifecycleConflict(
                    "An unclosed attendance record requires authorized reconciliation before Check-In."
                )

            attendance = AttendanceEntry.objects.create(
                employee=employee,
                organization=organization,
                employeeName=employee.fullName,
                employeeCode=employee.employeeId,
                designation=employee.designation or "Employee",
                date=business_date,
                scheduledShift="Not configured",
                actualCheckIn=_business_time(now),
                totalHoursWorked=0,
                status="present",
                checkInPhoto=payload["checkInPhoto"],
                checkInLocationLat=gps["latitude"],
                checkInLocationLng=gps["longitude"],
                checkInLocationAccuracyMeters=gps["accuracy_meters"],
                checkInLocationTimestamp=gps["acquired_at"],
            )
            tracking = TrackingEntry.objects.create(
                organization=organization,
                employee=employee,
                employeeId=employee.employeeId,
                employeeName=employee.fullName,
                role=employee.designation or "Employee",
                currentLocation=f"{gps['latitude']:.6f}, {gps['longitude']:.6f}",
                checkInTime=now,
                travelDistance=0,
                recordedDistanceMeters=0,
                purpose="Attendance shift",
                status="online",
                date=business_date,
                checkInPhoto=payload["checkInPhoto"],
                trackingType="attendance_shift",
                attendanceEntry=attendance,
                checkInLocationAccuracyMeters=gps["accuracy_meters"],
                checkInLocationTimestamp=gps["acquired_at"],
            )
            _create_gps_point(tracking, idempotency_key, gps, "initial")
            recalculate_tracking_metrics(tracking)
            _write_operation(
                idempotency_key,
                "check_in",
                request_hash,
                employee,
                organization,
                attendance,
                tracking,
            )
            _create_lifecycle_alert(employee, organization, "check_in")
            return attendance, tracking, False
    except IntegrityError as exc:
        existing, replayed = _replay_or_conflict(
            idempotency_key, employee, organization, "check_in", request_hash
        )
        if replayed:
            return existing.attendanceEntry, existing.trackingEntry, True
        if TrackingEntry.objects.filter(
            employee=employee,
            trackingType="attendance_shift",
            checkOutTime__isnull=True,
        ).exists():
            raise LifecycleConflict("An attendance shift is already active.") from exc
        raise

def check_out(employee, payload):
    organization = employee.organization
    idempotency_key = payload["idempotencyKey"]
    request_hash = _lifecycle_request_hash("check_out", payload, "checkOut")

    existing, replayed = _replay_or_conflict(
        idempotency_key, employee, organization, "check_out", request_hash
    )
    if replayed:
        return existing.attendanceEntry, existing.trackingEntry, True

    gps = validate_gps_event(payload, "checkOut")
    now = timezone.now()

    try:
        with transaction.atomic():
            tracking = (
                TrackingEntry.objects.select_for_update()
                .filter(
                    employee=employee,
                    organization=organization,
                    trackingType="attendance_shift",
                    checkOutTime__isnull=True,
                )
                .order_by("checkInTime", "pk")
                .first()
            )
            if tracking is None:
                existing, replayed = _replay_or_conflict(
                    idempotency_key, employee, organization, "check_out", request_hash
                )
                if replayed:
                    return existing.attendanceEntry, existing.trackingEntry, True
                raise LifecycleConflict("No active attendance shift is available to check out.")

            attendance = tracking.attendanceEntry
            if (
                attendance is None
                or attendance.employee_id != employee.pk
                or attendance.organization_id != organization.pk
                or attendance.actualCheckOut not in (None, "")
            ):
                raise LifecycleConflict("The active shift has no valid open attendance record.")
            if now < tracking.checkInTime:
                raise ValidationError({"checkOutLocationTimestamp": "Check-Out cannot precede Check-In."})
            if gps["acquired_at"] < tracking.checkInTime:
                raise ValidationError(
                    {"checkOutLocationTimestamp": "Check-Out location cannot predate Check-In."}
                )

            updated = TrackingEntry.objects.filter(
                pk=tracking.pk,
                employee=employee,
                organization=organization,
                trackingType="attendance_shift",
                checkOutTime__isnull=True,
            ).update(
                checkOutTime=now,
                status="completed",
                currentLocation=f"{gps['latitude']:.6f}, {gps['longitude']:.6f}",
                checkOutPhoto=payload["checkOutPhoto"],
                checkOutLocationAccuracyMeters=gps["accuracy_meters"],
                checkOutLocationTimestamp=gps["acquired_at"],
            )
            if updated != 1:
                raise LifecycleConflict("The attendance shift was completed by another request.")

            duration_hours = round(max(0, (now - tracking.checkInTime).total_seconds()) / 3600, 2)
            attendance.actualCheckOut = _business_time(now)
            attendance.totalHoursWorked = duration_hours
            attendance.checkOutPhoto = payload["checkOutPhoto"]
            attendance.checkOutLocationLat = gps["latitude"]
            attendance.checkOutLocationLng = gps["longitude"]
            attendance.checkOutLocationAccuracyMeters = gps["accuracy_meters"]
            attendance.checkOutLocationTimestamp = gps["acquired_at"]
            attendance.save(
                update_fields=(
                    "actualCheckOut",
                    "totalHoursWorked",
                    "checkOutPhoto",
                    "checkOutLocationLat",
                    "checkOutLocationLng",
                    "checkOutLocationAccuracyMeters",
                    "checkOutLocationTimestamp",
                )
            )

            tracking.refresh_from_db()
            _create_gps_point(tracking, idempotency_key, gps, "final")
            recalculate_tracking_metrics(tracking)
            _write_operation(
                idempotency_key,
                "check_out",
                request_hash,
                employee,
                organization,
                attendance,
                tracking,
            )
            _create_lifecycle_alert(employee, organization, "check_out")
            return attendance, tracking, False
    except IntegrityError as exc:
        existing, replayed = _replay_or_conflict(
            idempotency_key, employee, organization, "check_out", request_hash
        )
        if replayed:
            return existing.attendanceEntry, existing.trackingEntry, True
        if not TrackingEntry.objects.filter(
            pk=getattr(locals().get("tracking"), "pk", None),
            checkOutTime__isnull=True,
        ).exists():
            raise LifecycleConflict("The attendance shift was completed by another request.") from exc
        raise


def active_shift(employee, idempotency_key=None):
    operation = None
    if idempotency_key is not None:
        operation = (
            AttendanceLifecycleOperation.objects.select_related("attendanceEntry", "trackingEntry")
            .filter(idempotencyKey=idempotency_key)
            .first()
        )
        if operation and (
            operation.employee_id != employee.pk
            or operation.organization_id != employee.organization_id
        ):
            raise NotFound("No attendance operation exists for this employee.")

    tracking = (
        TrackingEntry.objects.filter(
            employee=employee,
            organization_id=employee.organization_id,
            trackingType="attendance_shift",
            checkOutTime__isnull=True,
        )
        .select_related("attendanceEntry")
        .order_by("checkInTime", "pk")
        .first()
    )
    if tracking is None:
        return None, None, operation
    return tracking.attendanceEntry, tracking, operation


def _point_matches(point, values):
    return (
        point.latitude == values["latitude"]
        and point.longitude == values["longitude"]
        and point.accuracyMeters == values["accuracyMeters"]
        and point.acquiredAt == values["acquiredAt"]
        and point.speedMetersPerSecond == values.get("speedMetersPerSecond")
        and point.observationType == values["observationType"]
    )


def ingest_tracking_points(tracking, employee, point_payloads):
    get_route_quality_policy()
    gps_policy = get_gps_policy()
    now = timezone.now()
    results = []
    saved_ids = []

    with transaction.atomic():
        locked_tracking = (
            TrackingEntry.objects.select_for_update()
            .filter(
                pk=tracking.pk,
                employee=employee,
                organization_id=employee.organization_id,
                trackingType="attendance_shift",
            )
            .first()
        )
        if locked_tracking is None:
            raise NotFound("Attendance tracking session not found.")

        for index, values in point_payloads:
            point_id = values["clientPointId"]
            acquired_at = values["acquiredAt"]
            existing = TrackingPoint.objects.filter(
                trackingEntry=locked_tracking,
                clientPointId=point_id,
            ).first()
            if existing is not None:
                if _point_matches(existing, values):
                    results.append((index, point_id, "duplicate", None))
                else:
                    results.append((index, point_id, "rejected", "conflicting_identifier"))
                continue
            if locked_tracking.checkOutTime is not None or locked_tracking.status == "completed":
                results.append((index, point_id, "rejected", "shift_completed"))
                continue
            if acquired_at < locked_tracking.checkInTime:
                results.append((index, point_id, "rejected", "outside_shift_interval"))
                continue
            future_skew = gps_policy["future_clock_skew_tolerance_ms"] / 1000
            if (acquired_at - now).total_seconds() > future_skew:
                results.append((index, point_id, "rejected", "future_timestamp"))
                continue
            if observation_delay_expired(acquired_at, now):
                results.append((index, point_id, "rejected", "observation_too_old"))
                continue

            try:
                with transaction.atomic():
                    point = TrackingPoint.objects.create(
                        trackingEntry=locked_tracking,
                        clientPointId=point_id,
                        latitude=values["latitude"],
                        longitude=values["longitude"],
                        accuracyMeters=values["accuracyMeters"],
                        acquiredAt=acquired_at,
                        speedMetersPerSecond=values.get("speedMetersPerSecond"),
                        observationType=values["observationType"],
                    )
            except IntegrityError:
                existing = TrackingPoint.objects.filter(
                    trackingEntry=locked_tracking,
                    clientPointId=point_id,
                ).first()
                if existing and _point_matches(existing, values):
                    results.append((index, point_id, "duplicate", None))
                else:
                    results.append((index, point_id, "rejected", "conflicting_identifier"))
                continue
            saved_ids.append(point.pk)
            results.append((index, point_id, "accepted", None))

        if saved_ids:
            locked_tracking.refresh_from_db()
            recalculate_tracking_metrics(locked_tracking)

        acknowledgements = []
        for index, point_id, status_value, reason in results:
            result = {
                "index": index,
                "clientPointId": str(point_id),
                "status": status_value,
            }
            if reason:
                result["reason"] = reason
            if status_value in ("accepted", "duplicate"):
                point = TrackingPoint.objects.filter(
                    trackingEntry=locked_tracking,
                    clientPointId=point_id,
                ).first()
                if point:
                    result["qualityStatus"] = point.qualityStatus
                    result["exclusionReason"] = point.exclusionReason or None
                    result["distanceIncluded"] = point.distanceIncluded
            acknowledgements.append(result)

    return {
        "trackingId": tracking.pk,
        "acknowledgements": acknowledgements,
        "recordedDistanceMeters": locked_tracking.recordedDistanceMeters,
        "acceptedPointCount": locked_tracking.acceptedPointCount,
        "excludedPointCount": locked_tracking.excludedPointCount,
        "trackingQualityStatus": locked_tracking.trackingQualityStatus,
    }
