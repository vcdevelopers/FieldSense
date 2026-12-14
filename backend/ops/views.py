from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from django.db import transaction
from django.db.models import Q, Sum
from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from datetime import date, datetime, timedelta
import math
import uuid
from .models import (
    Meeting, TrackingEntry, EmployeeTask, Alert, AttendanceEntry,
    GeoFenceAlert, LeaveBalance, PerformanceMetric, EmployeeWallet, TrackingPoint,
    WithdrawalRequest, LeaveRequest, Message, TravelExpense, RegularizationRequest, VehicleConfig
)
from core.authentication import EmployeeSessionAuthentication
from core.authorization import (
    get_authorized_employee_queryset,
    is_admin_or_global,
    is_manager_or_admin,
    resolve_auth_context,
)
from core.models import Employee
from .ownership import employee_target, scope_alerts, scope_employee, scope_organization
from .gps_policy import get_gps_policy
from .tracking_quality import is_tracking_location_stale
from core.permissions import IsAuthenticatedPrincipal, IsEmployeePrincipal


class SecuredOpsViewSet(viewsets.ModelViewSet):
    """Base ViewSet for Ops resources enforcing server-side session authentication."""

    authentication_classes = [EmployeeSessionAuthentication]
    permission_classes = [IsAuthenticatedPrincipal, IsEmployeePrincipal]

    @transaction.atomic
    def perform_create(self, serializer):
        ctx = resolve_auth_context(self.request)
        model = serializer.Meta.model
        if hasattr(model, "employee"):
            self.save_employee_record(serializer, ctx)
        else:
            if not ctx.organization_id or not is_admin_or_global(ctx.principal):
                raise PermissionDenied("An administrator in a verified organization is required.")
            serializer.save(organization_id=ctx.organization_id)

    def save_employee_record(self, serializer, ctx, **values):
        model = serializer.Meta.model
        fields = {field.name for field in model._meta.fields}
        code = "employeeCode" if "employeeCode" in fields else "employeeId"
        target = employee_target(ctx, serializer.validated_data.get(code))
        values.update(employee=target, organization_id=target.organization_id)
        values[code] = target.employeeId
        if "employeeName" in fields:
            values["employeeName"] = target.fullName
        return serializer.save(**values)

    def perform_update(self, serializer):
        instance = serializer.instance
        fields = ("employeeId", "employeeCode", "employeeName", "organizerId",
                  "organizer", "senderId", "receiverId", "groupName", "managerId")
        serializer.save(**{field: getattr(instance, field) for field in fields if hasattr(instance, field)})


from .serializers import (
    MeetingSerializer, TrackingEntrySerializer, EmployeeTaskSerializer, AlertSerializer,
    AttendanceEntrySerializer, GeoFenceAlertSerializer, LeaveBalanceSerializer, PerformanceMetricSerializer,
    EmployeeWalletSerializer, WithdrawalRequestSerializer, LeaveRequestSerializer, MessageSerializer, TravelExpenseSerializer, RegularizationRequestSerializer, VehicleConfigSerializer,
    AttendanceCheckInSerializer, AttendanceCheckOutSerializer, TrackingPointInputSerializer,
)
from .tracking_services import (
    LifecycleConflict,
    PayloadTooLarge,
    active_shift as get_active_shift,
    check_in as run_check_in,
    check_out as run_check_out,
    get_business_date,
    ingest_tracking_points,
    resolve_lifecycle_employee,
)
from .tracking_quality import is_tracking_location_stale

def _apply_date_filters(queryset, query_params, default_start_date):
    exact_date_value = query_params.get("date")
    start_date_value = query_params.get("start_date")
    end_date_value = query_params.get("end_date")

    if not any((exact_date_value, start_date_value, end_date_value)):
        return queryset.filter(date__gte=default_start_date)

    parsed_dates = {}
    for field, value in (
        ("date", exact_date_value),
        ("start_date", start_date_value),
        ("end_date", end_date_value),
    ):
        if not value:
            continue
        try:
            parsed_dates[field] = date.fromisoformat(value)
        except ValueError as exc:
            raise ValidationError({field: "Date must use YYYY-MM-DD format."}) from exc

    if (
        parsed_dates.get("start_date")
        and parsed_dates.get("end_date")
        and parsed_dates["start_date"] > parsed_dates["end_date"]
    ):
        raise ValidationError({"end_date": "End date must be on or after start date."})

    if "date" in parsed_dates:
        queryset = queryset.filter(date=parsed_dates["date"])
    if "start_date" in parsed_dates:
        queryset = queryset.filter(date__gte=parsed_dates["start_date"])
    if "end_date" in parsed_dates:
        queryset = queryset.filter(date__lte=parsed_dates["end_date"])
    return queryset


class MeetingViewSet(SecuredOpsViewSet):
    queryset = Meeting.objects.all()
    serializer_class = MeetingSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        # PERFORMANCE: Default to last 30 days unless specific dates are requested
        if not self.request.query_params.get('start_date') and not self.request.query_params.get('date'):
            thirty_days_ago = timezone.now().date() - timedelta(days=30)
            queryset = queryset.filter(date__gte=thirty_days_ago)

        ctx = resolve_auth_context(self.request)
        organized = scope_employee(ctx, queryset, "organizer_employee")
        invited = scope_organization(ctx, queryset).filter(
            organizer_employee__isnull=False,
            internal_attendees=ctx.user_id,
            internal_attendees__organization_id=ctx.organization_id,
        )
        return queryset.filter(Q(pk__in=organized.values("pk")) | Q(pk__in=invited.values("pk")))

    def save_meeting(self, serializer, organizer, organization_id):
        attendees = serializer.validated_data.get("attendees")
        participants = []
        if attendees is not None:
            if not isinstance(attendees, list):
                raise ValidationError({"attendees": "Expected a list of attendees."})
            for attendee in attendees:
                if not isinstance(attendee, dict):
                    raise ValidationError({"attendees": "Invalid attendee."})
                if attendee.get("type") in ("external", "guest"):
                    continue
                identifier = attendee.get("id")
                if not isinstance(identifier, str):
                    raise ValidationError({"attendees": "An internal attendee identifier is required."})
                employees = Employee.objects.select_for_update().filter(
                    organization_id=organization_id, is_deleted=False,
                )
                employee = employees.filter(pk=identifier).first() or employees.filter(employeeId=identifier).first()
                if not employee:
                    raise ValidationError({"attendees": "An internal attendee is outside the organization."})
                participants.append(employee)
        meeting = serializer.save(
            organizer_employee=organizer, organization_id=organization_id,
            organizerId=organizer.employeeId, organizer=organizer.fullName,
        )
        if attendees is not None:
            meeting.internal_attendees.set(participants)

    @transaction.atomic
    def perform_create(self, serializer):
        ctx = resolve_auth_context(self.request)
        organizer = employee_target(ctx, serializer.validated_data.get("organizerId"))
        self.save_meeting(serializer, organizer, organizer.organization_id)

    @transaction.atomic
    def perform_update(self, serializer):
        instance = serializer.instance
        ctx = resolve_auth_context(self.request)
        if not scope_employee(ctx, Meeting.objects.filter(pk=instance.pk), "organizer_employee").exists():
            raise PermissionDenied("Only the organizer or an authorized manager can edit this meeting.")
        self.save_meeting(serializer, instance.organizer_employee, instance.organization_id)

    def perform_destroy(self, instance):
        ctx = resolve_auth_context(self.request)
        if not scope_employee(ctx, Meeting.objects.filter(pk=instance.pk), "organizer_employee").exists():
            raise PermissionDenied("Only the organizer or an authorized manager can delete this meeting.")
        instance.delete()


class TravelExpenseViewSet(SecuredOpsViewSet):
    queryset = TravelExpense.objects.all().order_by('-timestamp')
    serializer_class = TravelExpenseSerializer

    def perform_create(self, serializer):
        with transaction.atomic():
            ctx = resolve_auth_context(self.request)
            instance = self.save_employee_record(serializer, ctx)
            Alert.objects.create(
                organization_id=instance.organization_id,
                subject_employee_id=instance.employee_id,
                type='expense_approval',
                message=f"Employee {instance.employeeName} submitted an expense.",
                severity='medium',
                relatedEntityId=instance.employee.employeeId,
                relatedEntityType='employee',
            )

    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        queryset = scope_employee(ctx, super().get_queryset())
        employee_id = self.request.query_params.get('employeeId')
        status_param = self.request.query_params.get('status')
        if employee_id:
            queryset = queryset.filter(Q(employee_id=employee_id) | Q(employeeId=employee_id) | Q(employee__employeeId=employee_id))
        if status_param:
            queryset = queryset.filter(status=status_param)
        return queryset

class TrackingEntryViewSet(SecuredOpsViewSet):
    queryset = TrackingEntry.objects.all()
    serializer_class = TrackingEntrySerializer

    def _check_tracking_write_access(self, ctx, instance):
        if not scope_employee(ctx, type(instance).objects.filter(pk=instance.pk)).exists():
            raise PermissionDenied("This record is outside your authorized scope.")

    def perform_create(self, serializer):
        with transaction.atomic():
            ctx = resolve_auth_context(self.request)
            instance = self.save_employee_record(
                serializer,
                ctx,
                trackingType="trip",
                date=get_business_date(),
            )
            if instance.status != 'online':
                return
            Alert.objects.create(
                organization_id=instance.organization_id,
                subject_employee_id=instance.employee_id,
                type='travel_start',
                message=f"Employee {instance.employeeName} started tracking.",
                severity='low',
                relatedEntityId=instance.employee.employeeId,
                relatedEntityType='employee',
            )

    def perform_update(self, serializer):
        instance = serializer.instance
        self._check_tracking_write_access(resolve_auth_context(self.request), instance)
        if instance.trackingType == "attendance_shift":
            raise PermissionDenied("Attendance shifts can only be changed through lifecycle endpoints.")
        if instance.status == 'completed' or instance.checkOutTime is not None:
            raise PermissionDenied("Completed tracking shifts cannot be modified or reopened.")
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        ctx = resolve_auth_context(self.request)
        if not is_admin_or_global(ctx.principal):
            raise PermissionDenied("Only administrators can delete tracking entries.")
        self._check_tracking_write_access(ctx, instance)
        if instance.trackingType == "attendance_shift":
            raise PermissionDenied("Attendance shifts are protected from ordinary deletion.")
        if instance.status == 'completed' or instance.checkOutTime is not None:
            raise PermissionDenied("Completed tracking shifts cannot be deleted.")
        instance.delete()

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action == "list":
            queryset = _apply_date_filters(
                queryset,
                self.request.query_params,
                get_business_date() - timedelta(days=30),
            )

        employee_id = self.request.query_params.get('employeeId')
        if employee_id:
            queryset = queryset.filter(Q(employee_id=employee_id) | Q(employeeId=employee_id) | Q(employee__employeeId=employee_id))

        ordering = self.request.query_params.get('ordering')
        if ordering in ('date', '-date', 'checkInTime', '-checkInTime'):
            queryset = queryset.order_by(ordering)

        ctx = resolve_auth_context(self.request)
        queryset = scope_employee(ctx, queryset)

        limit = self.request.query_params.get('limit')
        if self.action == 'list' and limit and limit.isdigit():
            queryset = queryset[:int(limit)]

        return queryset

    @action(detail=True, methods=['patch'], url_path='sync-route')
    def sync_route(self, request, pk=None):
        ctx = resolve_auth_context(request)
        tracking = self.get_object()
        self._check_tracking_write_access(ctx, tracking)

        if tracking.trackingType == "attendance_shift":
            return Response(
                {'error': 'Attendance-shift routes are recorded through GPS point ingestion.'},
                status=status.HTTP_409_CONFLICT,
            )
        if tracking.status == 'completed' or tracking.checkOutTime is not None:
            return Response(
                {'error': 'Cannot synchronize route for a completed shift.'},
                status=status.HTTP_409_CONFLICT,
            )

        try:
            new_route = request.data.get('routePath', [])
            if new_route:
                if not isinstance(tracking.routePath, list):
                    tracking.routePath = []
                valid_coords = []
                for pt in new_route:
                    if isinstance(pt, list) and len(pt) == 2:
                        valid_coords.append(pt)
                tracking.routePath.extend(valid_coords)
                tracking.save(update_fields=['routePath'])
            return Response({'status': 'success'})
        except Exception as e:
            return Response({'error': str(e)}, status=400)

    @action(detail=True, methods=['post'], url_path='points')
    def ingest_points(self, request, pk=None):
        tracking = self.get_object()
        ctx = resolve_auth_context(request)
        employee = resolve_lifecycle_employee(ctx)
        if tracking.employee_id != employee.pk or tracking.organization_id != employee.organization_id:
            raise PermissionDenied("GPS points may only be submitted for your own attendance shift.")
        if tracking.trackingType != "attendance_shift":
            raise LifecycleConflict("GPS point ingestion is only available for attendance shifts.")
        if len(request.body) > 256 * 1024:
            raise PayloadTooLarge()

        payload = request.data
        point_items = payload.get("points") if isinstance(payload, dict) else None
        if not isinstance(point_items, list) or not point_items:
            raise ValidationError({"points": "Provide a non-empty list of GPS observations."})
        if len(point_items) > 100:
            raise ValidationError({"points": "A GPS batch may contain at most 100 observations."})

        valid_points = []
        acknowledgements = []
        for index, item in enumerate(point_items):
            point_serializer = TrackingPointInputSerializer(data=item)
            if not point_serializer.is_valid():
                client_point_id = item.get("clientPointId") if isinstance(item, dict) else None
                acknowledgements.append({
                    "index": index,
                    "clientPointId": client_point_id,
                    "status": "rejected",
                    "errors": point_serializer.errors,
                })
                continue
            valid_points.append((index, point_serializer.validated_data))

        result = ingest_tracking_points(tracking, employee, valid_points)
        acknowledgements.extend(result.pop("acknowledgements"))
        acknowledgements.sort(key=lambda item: item["index"])
        result["acknowledgements"] = acknowledgements
        return Response(result)

    @action(detail=True, methods=['get'], url_path='journey')
    def journey(self, request, pk=None):
        tracking = self.get_object()
        ctx = resolve_auth_context(request)
        if not scope_employee(ctx, TrackingEntry.objects.filter(pk=tracking.pk)).exists():
            raise PermissionDenied("This journey is outside your authorized scope.")

        policy = get_gps_policy()
        if tracking.trackingType != "attendance_shift":
            legacy_observations = []
            legacy_segments = []
            current_segment = []
            tracking_gaps = []
            previous_timestamp = None
            for index, raw_point in enumerate(tracking.routePath if isinstance(tracking.routePath, list) else []):
                if isinstance(raw_point, dict):
                    latitude = raw_point.get("lat", raw_point.get("latitude"))
                    longitude = raw_point.get("lng", raw_point.get("longitude"))
                    raw_timestamp = raw_point.get("timestamp") or raw_point.get("acquiredAt")
                    accuracy = raw_point.get("accuracyMeters")
                elif isinstance(raw_point, list) and len(raw_point) == 2:
                    latitude, longitude = raw_point
                    raw_timestamp = None
                    accuracy = None
                else:
                    continue

                if (
                    isinstance(latitude, bool)
                    or not isinstance(latitude, (int, float))
                    or not math.isfinite(latitude)
                    or latitude < -90
                    or latitude > 90
                    or isinstance(longitude, bool)
                    or not isinstance(longitude, (int, float))
                    or not math.isfinite(longitude)
                    or longitude < -180
                    or longitude > 180
                ):
                    continue

                try:
                    acquired_at = parse_datetime(raw_timestamp) if isinstance(raw_timestamp, str) else None
                except ValueError:
                    acquired_at = None
                if acquired_at and timezone.is_naive(acquired_at):
                    acquired_at = timezone.make_aware(acquired_at)
                if acquired_at and previous_timestamp:
                    duration_seconds = (acquired_at - previous_timestamp).total_seconds()
                    if duration_seconds > policy["maximum_tracking_gap_seconds"]:
                        if current_segment:
                            legacy_segments.append(current_segment)
                        current_segment = []
                        tracking_gaps.append({
                            "from": previous_timestamp.isoformat(),
                            "to": acquired_at.isoformat(),
                            "durationSeconds": int(duration_seconds),
                        })
                accuracy_value = (
                    float(accuracy)
                    if isinstance(accuracy, (int, float))
                    and not isinstance(accuracy, bool)
                    and math.isfinite(accuracy)
                    and accuracy > 0
                    else None
                )
                quality_status = (
                    "unknown"
                    if accuracy_value is None
                    else "coarse"
                    if accuracy_value > policy["reliable_route_accuracy_max_meters"]
                    else "accepted"
                )
                point = {
                    "lat": latitude,
                    "lng": longitude,
                    "timestamp": acquired_at.isoformat() if acquired_at else None,
                    "accuracyMeters": accuracy_value,
                    "clientPointId": str(raw_point.get("clientPointId", f"legacy-{index}"))
                    if isinstance(raw_point, dict)
                    else f"legacy-{index}",
                }
                current_segment.append(point)
                legacy_observations.append({
                    "clientPointId": point["clientPointId"],
                    "latitude": latitude,
                    "longitude": longitude,
                    "accuracyMeters": accuracy_value,
                    "acquiredAt": acquired_at.isoformat() if acquired_at else None,
                    "receivedAt": raw_point.get("receivedAt") if isinstance(raw_point, dict) else None,
                    "observationType": (
                        raw_point.get("observationType", "legacy")
                        if isinstance(raw_point, dict)
                        else "legacy"
                    ),
                    "speedMetersPerSecond": (
                        raw_point.get("speedMetersPerSecond")
                        if isinstance(raw_point, dict)
                        else None
                    ),
                    "qualityStatus": quality_status,
                    "distanceIncluded": bool(
                        raw_point.get("distanceIncluded", False)
                        if isinstance(raw_point, dict)
                        else False
                    ),
                    "exclusionReason": (
                        raw_point.get("exclusionReason") if isinstance(raw_point, dict) else None
                    ),
                })
                if acquired_at:
                    previous_timestamp = acquired_at
            if current_segment:
                legacy_segments.append(current_segment)

            legacy_distance = tracking.recordedDistanceMeters
            if legacy_distance <= 0 and tracking.travelDistance > 0:
                legacy_distance = tracking.travelDistance * 1000
            return Response({
                "trackingId": tracking.pk,
                "trackingType": tracking.trackingType,
                "purpose": tracking.purpose,
                "attendanceEntryId": tracking.attendanceEntry_id,
                "employee": {
                    "id": str(tracking.employee_id),
                    "employeeId": tracking.employeeId,
                    "name": tracking.employeeName,
                },
                "checkIn": {
                    "time": tracking.checkInTime.isoformat(),
                    "latitude": None,
                    "longitude": None,
                    "accuracyMeters": tracking.checkInLocationAccuracyMeters,
                    "timestamp": tracking.checkInLocationTimestamp.isoformat()
                    if tracking.checkInLocationTimestamp else None,
                    "photo": tracking.checkInPhoto,
                },
                "checkOut": {
                    "time": tracking.checkOutTime.isoformat() if tracking.checkOutTime else None,
                    "latitude": None,
                    "longitude": None,
                    "accuracyMeters": tracking.checkOutLocationAccuracyMeters,
                    "timestamp": tracking.checkOutLocationTimestamp.isoformat()
                    if tracking.checkOutLocationTimestamp else None,
                    "photo": tracking.checkOutPhoto,
                },
                "workingDurationSeconds": (
                    max(0, int((tracking.checkOutTime - tracking.checkInTime).total_seconds()))
                    if tracking.checkOutTime else None
                ),
                "recordedDistanceMeters": legacy_distance,
                "travelDistance": legacy_distance / 1000,
                "distanceSource": "legacy_recorded",
                "trackingQualityStatus": "legacy_unverified",
                "acceptedPointCount": sum(
                    point["qualityStatus"] == "accepted" for point in legacy_observations
                ),
                "excludedPointCount": sum(
                    point["qualityStatus"] == "coarse" for point in legacy_observations
                ),
                "routeSegments": legacy_segments,
                "trackingGaps": tracking_gaps,
                "observations": legacy_observations,
            })

        points = list(
            TrackingPoint.objects.filter(trackingEntry=tracking)
            .order_by("acquiredAt", "clientPointId")
        )
        route_segments = []
        current_segment = []
        previous = None
        reliable_max = policy["reliable_route_accuracy_max_meters"]
        for point in points:
            reliable = (
                point.accuracyMeters <= reliable_max
                and point.qualityStatus == "accepted"
            )
            if reliable:
                gap = (
                    0
                    if previous is None
                    else (point.acquiredAt - previous.acquiredAt).total_seconds()
                )
                if previous is not None and gap > policy["maximum_tracking_gap_seconds"]:
                    if current_segment:
                        route_segments.append(current_segment)
                    current_segment = []
                current_segment.append({
                    "lat": point.latitude,
                    "lng": point.longitude,
                    "timestamp": point.acquiredAt.isoformat(),
                    "accuracyMeters": point.accuracyMeters,
                    "clientPointId": str(point.clientPointId),
                })
                previous = point
            else:
                previous = None
                if current_segment:
                    route_segments.append(current_segment)
                    current_segment = []
        if current_segment:
            route_segments.append(current_segment)

        reliable_points = [
            point
            for point in points
            if point.accuracyMeters <= reliable_max and point.qualityStatus == "accepted"
        ]
        tracking_gaps = []
        for previous, following in zip(reliable_points, reliable_points[1:]):
            duration_seconds = (following.acquiredAt - previous.acquiredAt).total_seconds()
            if duration_seconds > policy["maximum_tracking_gap_seconds"]:
                tracking_gaps.append({
                    "from": previous.acquiredAt.isoformat(),
                    "to": following.acquiredAt.isoformat(),
                    "durationSeconds": int(duration_seconds),
                })
        active_tracking_gap = None
        if tracking.checkOutTime is None and reliable_points:
            latest_reliable = reliable_points[-1]
            duration_seconds = (timezone.now() - latest_reliable.acquiredAt).total_seconds()
            if duration_seconds > policy["maximum_tracking_gap_seconds"]:
                active_tracking_gap = {
                    "from": latest_reliable.acquiredAt.isoformat(),
                    "to": None,
                    "durationSeconds": int(duration_seconds),
                    "ongoing": True,
                }

        observations = [
            {
                "clientPointId": str(point.clientPointId),
                "latitude": point.latitude,
                "longitude": point.longitude,
                "accuracyMeters": point.accuracyMeters,
                "acquiredAt": point.acquiredAt.isoformat(),
                "receivedAt": point.receivedAt.isoformat(),
                "observationType": point.observationType,
                "speedMetersPerSecond": point.speedMetersPerSecond,
                "qualityStatus": point.qualityStatus,
                "distanceIncluded": point.distanceIncluded,
                "exclusionReason": point.exclusionReason or None,
            }
            for point in points
        ]
        attendance = tracking.attendanceEntry
        return Response({
            "trackingId": tracking.pk,
            "trackingType": tracking.trackingType,
            "purpose": tracking.purpose,
            "attendanceEntryId": tracking.attendanceEntry_id,
            "employee": {
                "id": str(tracking.employee_id),
                "employeeId": tracking.employeeId,
                "name": tracking.employeeName,
            },
            "checkIn": {
                "time": tracking.checkInTime.isoformat(),
                "latitude": attendance.checkInLocationLat if attendance else None,
                "longitude": attendance.checkInLocationLng if attendance else None,
                "accuracyMeters": tracking.checkInLocationAccuracyMeters,
                "timestamp": tracking.checkInLocationTimestamp.isoformat()
                if tracking.checkInLocationTimestamp else None,
                "photo": tracking.checkInPhoto or (attendance.checkInPhoto if attendance else None),
            },
            "checkOut": {
                "time": tracking.checkOutTime.isoformat() if tracking.checkOutTime else None,
                "latitude": attendance.checkOutLocationLat if attendance else None,
                "longitude": attendance.checkOutLocationLng if attendance else None,
                "accuracyMeters": tracking.checkOutLocationAccuracyMeters,
                "timestamp": tracking.checkOutLocationTimestamp.isoformat()
                if tracking.checkOutLocationTimestamp else None,
                "photo": tracking.checkOutPhoto or (attendance.checkOutPhoto if attendance else None),
            },
            "workingDurationSeconds": (
                max(0, int((tracking.checkOutTime - tracking.checkInTime).total_seconds()))
                if tracking.checkOutTime else None
            ),
            "recordedDistanceMeters": tracking.recordedDistanceMeters,
            "travelDistance": tracking.travelDistance,
            "distanceSource": "gps_trace",
            "trackingQualityStatus": (
                "interrupted"
                if is_tracking_location_stale(tracking)
                else tracking.trackingQualityStatus
            ),
            "acceptedPointCount": tracking.acceptedPointCount,
            "excludedPointCount": tracking.excludedPointCount,
            "routeSegments": route_segments,
            "trackingGaps": tracking_gaps,
            "activeTrackingGap": active_tracking_gap,
            "observations": observations,
        })

    @action(detail=False, url_path='daily-tracking/(?P<employee_id>[^/.]+)')
    def daily_tracking(self, request, employee_id=None):
        ctx = resolve_auth_context(request)
        date = request.query_params.get('date')
        if not date:
            return Response({"error": "Date is required"}, status=400)
        try:
            date_obj = datetime.strptime(date, '%Y-%m-%d').date()
        except ValueError:
            return Response({"error": "Date must use YYYY-MM-DD format"}, status=400)

        # Verify target employee is within the caller's authorized scope
        authorized_qs = get_authorized_employee_queryset(ctx)
        employee = authorized_qs.filter(pk=employee_id).first()
        if employee is None and ctx.organization_id:
            employee = authorized_qs.filter(employeeId=employee_id).first()

        if not employee:
            exists_anywhere = Employee.objects.filter(
                Q(employeeId=employee_id) | Q(id=employee_id),
                is_deleted=False,
            ).exists()
            if exists_anywhere:
                raise PermissionDenied("Not authorized to view this employee's daily tracking.")
            return Response({"error": "Employee not found"}, status=404)

        if not employee.organization_id:
            raise PermissionDenied("A verified organization is required.")
        emp_uuid = str(employee.id)
        emp_code = employee.employeeId
        emp_name = employee.fullName
        emp_role = employee.designation
        emp_dept = employee.departmentId.departmentName if employee.departmentId else ""

        tasks = EmployeeTask.objects.filter(
            employee_id=emp_uuid, organization_id=employee.organization_id,
            deadline=date
        )
        
        task_data = []
        
        total_distance = 0
        total_fuel = 0
        total_food = 0
        
        for t in tasks:
            total_distance += t.distance
            total_fuel += t.fuelExpense
            total_food += t.foodExpense
            task_data.append({
                "id": t.id,
                "taskName": t.taskTitle,
                "taskType": t.taskType,
                "startTime": t.startTime.strftime('%I:%M %p') if t.startTime else None,
                "endTime": t.endTime.strftime('%I:%M %p') if t.endTime else None,
                "status": t.status.title() if t.status else "Pending",
                "proofSubmitted": t.proofUploaded,
                "proofUrl": t.proofUrl,
                "notes": t.notes,
                "location": t.location,
                "coordinates": {"lat": t.latitude, "lng": t.longitude} if t.latitude and t.longitude else None,
                "distance": t.distance,
                "fuelExpense": t.fuelExpense,
                "foodExpense": t.foodExpense,
                "expenseStatus": t.expenseStatus,
            })
            
        fuel_receipts = []
        food_receipts = []
        
        # Pull receipts from tasks
        for t in tasks:
            if t.proofUrl and t.fuelExpense > 0:
                 fuel_receipts.append({"id": str(t.id) + "-fuel", "preview": t.proofUrl, "amount": t.fuelExpense, "vendor": t.taskTitle, "time": t.startTime.strftime('%I:%M %p') if t.startTime else ""})
            if t.proofUrl and t.foodExpense > 0:
                 food_receipts.append({"id": str(t.id) + "-food", "preview": t.proofUrl, "amount": t.foodExpense, "vendor": t.taskTitle, "time": t.startTime.strftime('%I:%M %p') if t.startTime else ""})
                 
        # Pull receipts from standalone TravelExpenses
        expenses = TravelExpense.objects.filter(
            employee_id=emp_uuid,
            organization_id=employee.organization_id,
            timestamp__date=date_obj,
        )
        for exp in expenses:
            if exp.type.lower() == 'fuel':
                total_fuel += exp.amount
                fuel_receipts.append({"id": str(exp.id), "preview": exp.photo, "amount": exp.amount, "vendor": "Direct Expense", "time": exp.timestamp.strftime('%I:%M %p')})
            elif exp.type.lower() == 'food':
                total_food += exp.amount
                food_receipts.append({"id": str(exp.id), "preview": exp.photo, "amount": exp.amount, "vendor": "Direct Expense", "time": exp.timestamp.strftime('%I:%M %p')})

        tracking_queryset = TrackingEntry.objects.filter(
            employee_id=emp_uuid,
            organization_id=employee.organization_id,
            date=date_obj,
        ).select_related("attendanceEntry").order_by("checkInTime", "pk")
        requested_tracking_id = request.query_params.get("trackingId")
        if requested_tracking_id:
            tracking = tracking_queryset.filter(pk=requested_tracking_id).first()
            if tracking is None:
                return Response({"error": "Tracking session not found for this employee and date"}, status=404)
        else:
            tracking = (
                tracking_queryset.filter(trackingType="attendance_shift")
                .order_by("-checkInTime", "-pk")
                .first()
            )
            if tracking is None:
                tracking = tracking_queryset.order_by("-checkInTime", "-pk").first()

        attendance_records = list(
            AttendanceEntry.objects.filter(
                employee_id=emp_uuid,
                organization_id=employee.organization_id,
                date=date_obj,
            ).order_by("actualCheckIn", "pk")
        )
        if tracking and tracking.trackingType == "attendance_shift":
            attendance = tracking.attendanceEntry
        elif requested_tracking_id:
            attendance = None
        else:
            attendance = attendance_records[0] if len(attendance_records) == 1 else None

        check_in_loc = None
        check_out_loc = None
        check_in_photo = None
        check_out_photo = None
        if attendance:
            check_in = attendance.actualCheckIn
            check_out = attendance.actualCheckOut
            check_in_photo = attendance.checkInPhoto
            check_out_photo = attendance.checkOutPhoto
            if attendance.checkInLocationLat is not None and attendance.checkInLocationLng is not None:
                check_in_loc = f"{attendance.checkInLocationLat},{attendance.checkInLocationLng}"
            if attendance.checkOutLocationLat is not None and attendance.checkOutLocationLng is not None:
                check_out_loc = f"{attendance.checkOutLocationLat},{attendance.checkOutLocationLng}"
        elif tracking:
            check_in = tracking.checkInTime.strftime('%I:%M %p') if tracking.checkInTime else None
            check_out = tracking.checkOutTime.strftime('%I:%M %p') if tracking.checkOutTime else None
            check_in_photo = tracking.checkInPhoto
            check_out_photo = tracking.checkOutPhoto
        else:
            check_in = None
            check_out = None

        last_location_stale = is_tracking_location_stale(tracking) if tracking else False
        curr_status = (
            "Completed"
            if check_out
            else "Interrupted"
            if last_location_stale
            else tracking.status.title()
            if tracking and tracking.status
            else "Offline"
        )
        idle = tracking.idleTime if tracking else 0
        pva = tracking.planVsActual if tracking else 0
        reliable_location = None
        if tracking and tracking.lastReliableLocationLat is not None and tracking.lastReliableLocationLng is not None:
            reliable_location = {
                "lat": tracking.lastReliableLocationLat,
                "lng": tracking.lastReliableLocationLng,
                "acquiredAt": tracking.lastReliableLocationAcquiredAt.isoformat()
                if tracking.lastReliableLocationAcquiredAt
                else None,
                "stale": last_location_stale,
            }
        tracking_sessions = [
            {
                "id": item.pk,
                "trackingType": item.trackingType,
                "attendanceEntryId": item.attendanceEntry_id,
                "checkInTime": item.checkInTime.isoformat() if item.checkInTime else None,
                "checkOutTime": item.checkOutTime.isoformat() if item.checkOutTime else None,
                "status": item.status,
                "travelDistance": item.travelDistance,
                "recordedDistanceMeters": item.recordedDistanceMeters,
                "trackingQualityStatus": item.trackingQualityStatus,
                "acceptedPointCount": item.acceptedPointCount,
                "excludedPointCount": item.excludedPointCount,
                "checkInPhoto": item.checkInPhoto,
                "checkOutPhoto": item.checkOutPhoto,
                "routePath": item.routePath,
            }
            for item in tracking_queryset
        ]
        attendance_data = [
            {
                "id": item.pk,
                "date": item.date.isoformat(),
                "actualCheckIn": item.actualCheckIn,
                "actualCheckOut": item.actualCheckOut,
                "checkInPhoto": item.checkInPhoto,
                "checkOutPhoto": item.checkOutPhoto,
                "isRegularized": item.isRegularized,
                "trackingEntryId": (
                    item.tracking_shifts.order_by("checkInTime", "pk")
                    .values_list("pk", flat=True)
                    .first()
                ),
            }
            for item in attendance_records
        ]

        tasks_list = list(tasks)
        journey_route_segments = []
        journey_observations = []
        if tracking:
            journey_points = list(
                TrackingPoint.objects.filter(trackingEntry=tracking)
                .order_by("acquiredAt", "clientPointId")
            )
            route_policy = get_gps_policy()
            reliable_max = route_policy["reliable_route_accuracy_max_meters"]
            segment = []
            previous = None
            for point in journey_points:
                reliable = point.accuracyMeters <= reliable_max and point.qualityStatus == "accepted"
                if reliable:
                    gap = 0 if previous is None else (point.acquiredAt - previous.acquiredAt).total_seconds()
                    if previous is not None and gap > route_policy["maximum_tracking_gap_seconds"]:
                        if segment:
                            journey_route_segments.append(segment)
                        segment = []
                    segment.append({
                        "lat": point.latitude,
                        "lng": point.longitude,
                        "timestamp": point.acquiredAt.isoformat(),
                        "accuracyMeters": point.accuracyMeters,
                    })
                    previous = point
                else:
                    previous = None
                    if segment:
                        journey_route_segments.append(segment)
                        segment = []
            if segment:
                journey_route_segments.append(segment)
            journey_observations = [
                {
                    "clientPointId": str(point.clientPointId),
                    "latitude": point.latitude,
                    "longitude": point.longitude,
                    "accuracyMeters": point.accuracyMeters,
                    "acquiredAt": point.acquiredAt.isoformat(),
                    "observationType": point.observationType,
                    "qualityStatus": point.qualityStatus,
                    "distanceIncluded": point.distanceIncluded,
                    "exclusionReason": point.exclusionReason or None,
                }
                for point in journey_points
            ]
        return Response({
            "recordedDistanceMeters": tracking.recordedDistanceMeters if tracking else 0,
            "acceptedPointCount": tracking.acceptedPointCount if tracking else 0,
            "excludedPointCount": tracking.excludedPointCount if tracking else 0,
            "trackingQualityStatus": tracking.trackingQualityStatus if tracking else "insufficient_quality",
            "employee": {
                "id": employee_id,
                "name": tracking.employeeName if tracking and tracking.employeeName else emp_name,
                "role": tracking.role if tracking and tracking.role else emp_role,
                "department": emp_dept,
                "checkInTime": check_in,
                "checkOutTime": check_out,
                "checkInLocation": check_in_loc,
                "checkOutLocation": check_out_loc,
                "checkInPhoto": check_in_photo,
                "checkOutPhoto": check_out_photo,
                "workMode": "Field",
                "currentStatus": curr_status,
                "currentLocation": reliable_location,
                "trackingId": tracking.pk if tracking else None,
                "attendanceEntryId": (
                    tracking.attendanceEntry_id
                    if tracking and tracking.trackingType == "attendance_shift"
                    else None
                ),
            },
            "tasks": task_data,
            "trackingSessions": tracking_sessions,
            "attendanceRecords": attendance_data,
            "fuelReceipts": fuel_receipts,
            "foodReceipts": food_receipts,
            "routePath": tracking.routePath if tracking else [],
            "routeSegments": journey_route_segments,
            "journeyObservations": journey_observations,
            "metrics": {
                "totalDistance": total_distance,
                "idleTime": idle,
                "planVsActual": pva,
                "tasksCompleted": sum(1 for t in tasks_list if t.status == 'completed'),
                "totalTasks": len(tasks_list),
                "avgTaskDuration": 0,
                "punctualityScore": 100
            },
            "dailyExpenses": {
                "foodAllowance": 300,
                "totalFuelExpense": total_fuel,
                "totalFoodExpense": total_food,
                "miscExpense": 0,
                "totalExpense": total_fuel + total_food
            }
        })

class EmployeeTaskViewSet(SecuredOpsViewSet):
    queryset = EmployeeTask.objects.all().order_by('-deadline')
    serializer_class = EmployeeTaskSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        # PERFORMANCE: Default to last 30 days
        if not self.request.query_params.get('start_date') and not self.request.query_params.get('date'):
            thirty_days_ago = timezone.now().date() - timedelta(days=30)
            queryset = queryset.filter(assignedDate__gte=thirty_days_ago)

        ctx = resolve_auth_context(self.request)
        queryset = scope_employee(ctx, queryset)

        emp_id = self.request.query_params.get('employeeId')
        if emp_id:
            queryset = queryset.filter(Q(employee_id=emp_id) | Q(employeeId=emp_id))
        return queryset

    @action(detail=True, methods=['post'])
    def approve_expense(self, request, pk=None):
        ctx = resolve_auth_context(request)
        if not is_manager_or_admin(ctx.principal):
            raise PermissionDenied("Only managers or administrators can approve expenses.")
        task = self.get_object()
        task.expenseStatus = 'approved'
        task.save(update_fields=['expenseStatus'])
        return Response({"status": "expense approved"})

    @action(detail=True, methods=['post'])
    def reject_expense(self, request, pk=None):
        ctx = resolve_auth_context(request)
        if not is_manager_or_admin(ctx.principal):
            raise PermissionDenied("Only managers or administrators can reject expenses.")
        task = self.get_object()
        task.expenseStatus = 'rejected'
        task.save(update_fields=['expenseStatus'])
        return Response({"status": "expense rejected"})

class AlertViewSet(SecuredOpsViewSet):
    queryset = Alert.objects.all().order_by('-timestamp')
    serializer_class = AlertSerializer

    def get_queryset(self):
        return scope_alerts(resolve_auth_context(self.request), super().get_queryset())

    @transaction.atomic
    def perform_create(self, serializer):
        ctx = resolve_auth_context(self.request)
        kind = serializer.validated_data.get("relatedEntityType")
        identifier = serializer.validated_data.get("relatedEntityId")
        if kind == "employee" and identifier:
            employee = employee_target(ctx, identifier)
            if identifier not in {employee.pk, employee.employeeId}:
                raise PermissionDenied("The alert subject is outside your scope.")
            serializer.save(
                organization_id=employee.organization_id, subject_employee=employee,
                relatedEntityId=employee.employeeId, resolved=False,
            )
            return
        if kind or identifier:
            raise ValidationError({"relatedEntityId": "Related alerts must be created by a verified workflow."})
        super().perform_create(serializer)

    def perform_update(self, serializer):
        serializer.save(
            relatedEntityId=serializer.instance.relatedEntityId,
            relatedEntityType=serializer.instance.relatedEntityType,
            type=serializer.instance.type, severity=serializer.instance.severity,
            message=serializer.instance.message,
        )

    @action(detail=False, methods=['post'], url_path='check-mom-compliance')
    def check_mom_compliance(self, request):
        ctx = resolve_auth_context(request)
        if not is_manager_or_admin(ctx.principal):
            raise PermissionDenied("Only managers or administrators can run compliance checks.")
        from .models import Meeting
        threshold_time = timezone.now() - timedelta(hours=24)
        completed_meetings = scope_employee(ctx, Meeting.objects.all(), 'organizer_employee').filter(
            status='completed', actualEndTime__lt=threshold_time,
        )
        created_count = 0
        for meeting in completed_meetings:
            if not meeting.momData or not meeting.momData.get('agenda'):
                if not Alert.objects.filter(organization_id=meeting.organization_id, type='compliance', relatedEntityType='meeting', relatedEntityId=meeting.id).exists():
                    Alert.objects.create(
                        organization_id=meeting.organization_id,
                        subject_employee_id=meeting.organizer_employee_id,
                        type='compliance',
                        message=f"MOM pending for meeting '{meeting.title}' (Employee: {meeting.organizer}). It has been over 24 hours.",
                        severity='high',
                        relatedEntityId=meeting.id,
                        relatedEntityType='meeting'
                    )
                    created_count += 1
        return Response({'status': 'ok', 'alerts_created': created_count})

class AttendanceEntryViewSet(SecuredOpsViewSet):
    queryset = AttendanceEntry.objects.all().order_by('-date')
    serializer_class = AttendanceEntrySerializer

    @action(detail=False, methods=['get'], url_path='gps-policy')
    def gps_policy(self, request):
        return Response(get_gps_policy())

    @action(detail=False, methods=['post'], url_path='check-in')
    def lifecycle_check_in(self, request):
        serializer = AttendanceCheckInSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        employee = resolve_lifecycle_employee(resolve_auth_context(request))
        attendance, tracking, replayed = run_check_in(employee, serializer.validated_data)
        return Response(
            {
                "attendance": AttendanceEntrySerializer(attendance).data,
                "tracking": TrackingEntrySerializer(tracking).data,
                "replayed": replayed,
            },
            status=status.HTTP_200_OK if replayed else status.HTTP_201_CREATED,
        )

    @action(detail=False, methods=['post'], url_path='check-out')
    def lifecycle_check_out(self, request):
        serializer = AttendanceCheckOutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        employee = resolve_lifecycle_employee(resolve_auth_context(request))
        attendance, tracking, replayed = run_check_out(employee, serializer.validated_data)
        return Response(
            {
                "attendance": AttendanceEntrySerializer(attendance).data,
                "tracking": TrackingEntrySerializer(tracking).data,
                "replayed": replayed,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=False, methods=['get'], url_path='active-shift')
    def active_shift(self, request):
        employee = resolve_lifecycle_employee(resolve_auth_context(request))
        key_value = request.query_params.get("idempotencyKey")
        try:
            idempotency_key = uuid.UUID(key_value) if key_value else None
        except ValueError as exc:
            raise ValidationError({"idempotencyKey": "Provide a valid UUID."}) from exc

        attendance, tracking, operation = get_active_shift(employee, idempotency_key)
        operation_data = None
        if operation:
            operation_data = {
                "idempotencyKey": str(operation.idempotencyKey),
                "operation": operation.operation,
                "attendance": AttendanceEntrySerializer(operation.attendanceEntry).data,
                "tracking": TrackingEntrySerializer(operation.trackingEntry).data,
            }
        return Response(
            {
                "businessDate": get_business_date().isoformat(),
                "businessTimezone": settings.TIME_ZONE,
                "active": tracking is not None,
                "attendance": AttendanceEntrySerializer(attendance).data if attendance else None,
                "tracking": TrackingEntrySerializer(tracking).data if tracking else None,
                "operation": operation_data,
            }
        )

    @action(detail=False, methods=['get'], url_path='business-date')
    def business_date(self, request):
        ctx = resolve_auth_context(request)
        if not ctx.is_global_admin:
            resolve_lifecycle_employee(ctx)
        return Response({
            "businessDate": get_business_date().isoformat(),
            "businessTimezone": settings.TIME_ZONE,
        })

    def create(self, request, *args, **kwargs):
        raise PermissionDenied("Use the atomic Check-In lifecycle endpoint.")

    def _check_attendance_write_access(self, ctx, instance):
        if not scope_employee(ctx, type(instance).objects.filter(pk=instance.pk)).exists():
            raise PermissionDenied("This record is outside your authorized scope.")

    def perform_create(self, serializer):
        raise PermissionDenied("Use the atomic Check-In lifecycle endpoint.")

    def perform_update(self, serializer):
        instance = serializer.instance
        ctx = resolve_auth_context(self.request)
        self._check_attendance_write_access(ctx, instance)
        lifecycle_fields = {
            "date",
            "scheduledShift",
            "actualCheckIn",
            "actualCheckOut",
            "totalHoursWorked",
            "status",
            "checkInPhoto",
            "checkOutPhoto",
            "checkInLocationLat",
            "checkInLocationLng",
            "checkInLocationAccuracyMeters",
            "checkInLocationTimestamp",
            "checkOutLocationLat",
            "checkOutLocationLng",
            "checkOutLocationAccuracyMeters",
            "checkOutLocationTimestamp",
            "isRegularized",
        }
        if lifecycle_fields.intersection(self.request.data.keys()):
            raise PermissionDenied("Attendance lifecycle fields require an authorized lifecycle workflow.")
        if instance.actualCheckOut:
            raise PermissionDenied("Completed attendance records cannot be modified via ordinary CRUD; use regularization.")
        serializer.save(
            employeeCode=instance.employeeCode,
            employeeName=instance.employeeName,
            isRegularized=instance.isRegularized,
        )

    def perform_destroy(self, instance):
        ctx = resolve_auth_context(self.request)
        if not is_admin_or_global(ctx.principal):
            raise PermissionDenied("Only administrators can delete attendance records.")
        self._check_attendance_write_access(ctx, instance)
        if instance.tracking_shifts.exists():
            raise PermissionDenied("Attendance records linked to tracking shifts are protected.")
        instance.delete()

    def get_queryset(self):
        queryset = super().get_queryset()
        queryset = _apply_date_filters(
            queryset,
            self.request.query_params,
            get_business_date() - timedelta(days=30),
        )

        ctx = resolve_auth_context(self.request)
        queryset = scope_employee(ctx, queryset)

        employee_id = self.request.query_params.get('employeeId')
        if employee_id:
            queryset = queryset.filter(Q(employee_id=employee_id) | Q(employeeCode=employee_id))
        return queryset

class GeoFenceAlertViewSet(SecuredOpsViewSet):
    queryset = GeoFenceAlert.objects.all()
    serializer_class = GeoFenceAlertSerializer

    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        return scope_employee(ctx, super().get_queryset())

class LeaveBalanceViewSet(SecuredOpsViewSet):
    queryset = LeaveBalance.objects.all()
    serializer_class = LeaveBalanceSerializer

    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        queryset = scope_employee(ctx, super().get_queryset())
        employee_id = self.request.query_params.get('employeeId')
        if employee_id:
            queryset = queryset.filter(Q(employee_id=employee_id) | Q(employeeId=employee_id) | Q(employee__employeeId=employee_id))
        return queryset

class PerformanceMetricViewSet(SecuredOpsViewSet):
    queryset = PerformanceMetric.objects.all()
    serializer_class = PerformanceMetricSerializer

    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        return scope_employee(ctx, super().get_queryset())

class EmployeeWalletViewSet(SecuredOpsViewSet):
    queryset = EmployeeWallet.objects.all()
    serializer_class = EmployeeWalletSerializer

    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        queryset = scope_employee(ctx, super().get_queryset())
        employee_id = self.request.query_params.get('employeeId')
        if employee_id:
            queryset = queryset.filter(Q(employee_id=employee_id) | Q(employeeId=employee_id) | Q(employee__employeeId=employee_id))
        return queryset

class WithdrawalRequestViewSet(SecuredOpsViewSet):
    queryset = WithdrawalRequest.objects.all()
    serializer_class = WithdrawalRequestSerializer

    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        queryset = scope_employee(ctx, super().get_queryset())
        employee_id = self.request.query_params.get('employeeId')
        status_param = self.request.query_params.get('status')
        if employee_id:
            queryset = queryset.filter(Q(employee_id=employee_id) | Q(employeeId=employee_id) | Q(employee__employeeId=employee_id))
        if status_param:
            queryset = queryset.filter(status=status_param)
        return queryset

class LeaveRequestViewSet(SecuredOpsViewSet):
    queryset = LeaveRequest.objects.all().order_by('-requestDate')
    serializer_class = LeaveRequestSerializer

    def perform_create(self, serializer):
        with transaction.atomic():
            ctx = resolve_auth_context(self.request)
            instance = self.save_employee_record(serializer, ctx, status='pending', managerId=None)
            Alert.objects.create(
                organization_id=instance.organization_id,
                subject_employee_id=instance.employee_id,
                type='pending_approval',
                message=f"Employee {instance.employee.fullName} submitted a leave request.",
                severity='medium',
                relatedEntityId=instance.employee.employeeId,
                relatedEntityType='employee',
            )

    def perform_update(self, serializer):
        ctx = resolve_auth_context(self.request)
        if not is_manager_or_admin(ctx.principal):
            raise PermissionDenied("Only managers or administrators can update leave requests.")
        super().perform_update(serializer)
        instance = serializer.instance
        Alert.objects.create(
            organization_id=instance.organization_id,
            subject_employee_id=instance.employee_id,
            type='tracking_update',
            message=f"Leave request for {instance.employee.fullName} was {instance.status}.",
            severity='low',
            relatedEntityId=instance.employee.employeeId,
            relatedEntityType='employee'
        )

    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        queryset = scope_employee(ctx, super().get_queryset())
        employee_id = self.request.query_params.get('employeeId')
        status_param = self.request.query_params.get('status')
        if employee_id:
            queryset = queryset.filter(Q(employee_id=employee_id) | Q(employeeId=employee_id) | Q(employee__employeeId=employee_id))
        if status_param:
            queryset = queryset.filter(status=status_param)
        return queryset

class MessageViewSet(SecuredOpsViewSet):
    queryset = Message.objects.all().order_by('timestamp')
    serializer_class = MessageSerializer

    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        queryset = scope_organization(ctx, super().get_queryset()).filter(sender_employee__isnull=False)
        queryset = queryset.filter(Q(recipient_employee__isnull=False) | (Q(receiverId__isnull=True) & Q(groupName__isnull=False)))
        if not ctx.is_global_admin:
            role_groups = ['all', ctx.role_code.lower()]
            if is_manager_or_admin(ctx.principal):
                role_groups.append('managers')
            queryset = queryset.filter(
                Q(sender_employee_id=ctx.user_id) | Q(recipient_employee_id=ctx.user_id)
                | Q(recipient_employee__isnull=True, groupName__in=role_groups)
            )
        group = self.request.query_params.get('groupName')
        return queryset.filter(groupName=group) if group else queryset

    @transaction.atomic
    def perform_create(self, serializer):
        ctx = resolve_auth_context(self.request)
        sender = employee_target(ctx)
        identifier = serializer.validated_data.get("receiverId")
        group = serializer.validated_data.get("groupName")
        if bool(identifier) == bool(group):
            raise ValidationError("Specify one message recipient or group.")
        recipient = None
        if identifier:
            recipient = Employee.objects.select_for_update().filter(
                organization_id=sender.organization_id, is_deleted=False, pk=identifier,
            ).first()
            if recipient is None:
                raise ValidationError({"receiverId": "Recipient is outside the organization."})
        serializer.save(
            organization_id=sender.organization_id, sender_employee=sender,
            recipient_employee=recipient, senderId=sender.pk,
            receiverId=recipient.pk if recipient else None, readBy=[],
        )

    def perform_update(self, serializer):
        if serializer.instance.sender_employee_id != resolve_auth_context(self.request).user_id:
            raise PermissionDenied("Only the sender can edit the message.")
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        if instance.sender_employee_id != resolve_auth_context(self.request).user_id:
            raise PermissionDenied("Only the sender can delete the message.")
        instance.delete()

    @action(detail=True, methods=['post'])
    def mark_read(self, request, pk=None):
        ctx = resolve_auth_context(request)
        message = self.get_object()
        user_id = ctx.user_id

        # Normalize readBy — it may be a string in older records
        read_by = message.readBy if isinstance(message.readBy, list) else []

        if any(r.get('userId') == user_id for r in read_by):
            return Response({"status": "already read"})

        read_by.append({
            "userId": user_id,
            "readAt": datetime.now().isoformat()
        })
        message.readBy = read_by
        message.save(update_fields=['readBy'])
        return Response({"status": "marked read"})


class RegularizationRequestViewSet(SecuredOpsViewSet):
    queryset = RegularizationRequest.objects.all().order_by('-timestamp')
    serializer_class = RegularizationRequestSerializer

    def get_queryset(self):
        ctx = resolve_auth_context(self.request)
        queryset = scope_employee(ctx, super().get_queryset())
        employeeId = self.request.query_params.get('employeeId')
        status_param = self.request.query_params.get('status')
        if employeeId:
            queryset = queryset.filter(Q(employee_id=employeeId) | Q(employeeId=employeeId))
        if status_param:
            queryset = queryset.filter(status=status_param)
        return queryset

    def perform_create(self, serializer):
        with transaction.atomic():
            self.save_employee_record(serializer, resolve_auth_context(self.request), status='Pending')

    @transaction.atomic
    def perform_update(self, serializer):
        ctx = resolve_auth_context(self.request)
        instance = serializer.instance

        if not is_manager_or_admin(ctx.principal):
            raise PermissionDenied("Employees cannot approve, deny, or modify regularization status.")

        req_emp = ctx.principal.employee
        if req_emp and instance.employee_id == req_emp.pk and not ctx.is_global_admin:
            raise PermissionDenied("Self-approval of regularization requests is not permitted.")

        target_emp = get_authorized_employee_queryset(ctx).select_related(None).select_for_update().filter(
            pk=instance.employee_id,
            organization_id=instance.organization_id,
        ).first()
        if not target_emp:
            raise PermissionDenied("Target employee is outside your authorized scope.")

        new_status = serializer.validated_data.get('status', instance.status)
        if new_status not in ('Pending', 'Approved', 'Denied'):
            raise ValidationError({"status": "Invalid regularization status."})

        with transaction.atomic():
            updated = serializer.save(
                employeeId=instance.employeeId,
                employeeName=instance.employeeName,
                date=instance.date,
                type=instance.type,
                requestedTime=instance.requestedTime,
                reason=instance.reason,
            )

            Alert.objects.create(
                type='tracking_update',
                message=(
                    f"Regularization for {updated.employeeName} ({updated.date}) "
                    f"marked {updated.status} by {ctx.principal.full_name} at {timezone.now().isoformat()}."
                ),
                severity='low',
                organization_id=updated.organization_id,
                subject_employee_id=updated.employee_id,
                relatedEntityId=updated.employeeId,
                relatedEntityType='employee',
            )

            if updated.status == 'Approved':
                attendance_matches = list(AttendanceEntry.objects.filter(
                    employee=target_emp,
                    organization_id=updated.organization_id,
                    date=updated.date,
                ).order_by("actualCheckIn", "pk")[:2])
                if len(attendance_matches) > 1:
                    raise ValidationError(
                        {"date": "Multiple attendance records exist for this date; select the correct shift before regularizing."}
                    )
                att = attendance_matches[0] if attendance_matches else None

                if not att:
                    att = AttendanceEntry.objects.create(
                        employee=target_emp,
                        organization_id=updated.organization_id,
                        employeeName=target_emp.fullName,
                        employeeCode=target_emp.employeeId,
                        designation=target_emp.designation or 'Employee',
                        date=updated.date,
                        scheduledShift="09:00 - 18:00",
                        status="present",
                    )

                if updated.type == 'Check In':
                    att.actualCheckIn = updated.requestedTime
                    att.actualCheckOut = None
                    att.totalHoursWorked = 0.0
                elif updated.type == 'Check Out':
                    att.actualCheckOut = updated.requestedTime
                elif updated.type == 'Both':
                    times = updated.requestedTime.split(' - ')
                    if len(times) == 2:
                        att.actualCheckIn = times[0].strip()
                        att.actualCheckOut = times[1].strip()

                att.isRegularized = True

                if att.actualCheckIn:
                    trk = att.tracking_shifts.order_by("checkInTime", "pk").first()
                    if trk is None:
                        legacy_tracking_matches = list(TrackingEntry.objects.filter(
                            employee=target_emp,
                            organization_id=updated.organization_id,
                            date=updated.date,
                            trackingType="legacy",
                        ).order_by("checkInTime", "pk")[:2])
                        if len(legacy_tracking_matches) > 1:
                            raise ValidationError(
                                {"date": "Multiple unlinked legacy tracking sessions exist; regularization cannot choose one safely."}
                            )
                        trk = legacy_tracking_matches[0] if legacy_tracking_matches else None

                    def parse_time_for_trk(time_str):
                        for fmt in ["%H:%M", "%I:%M %p", "%I:%M%p"]:
                            try:
                                t = datetime.strptime(time_str.strip(), fmt).time()
                                dt = datetime.combine(updated.date, t)
                                return timezone.make_aware(dt) if timezone.is_aware(timezone.now()) else dt
                            except ValueError:
                                continue
                        return None

                    check_in_dt = parse_time_for_trk(att.actualCheckIn)
                    check_out_dt = parse_time_for_trk(att.actualCheckOut) if att.actualCheckOut else None

                    if not trk and check_in_dt:
                        TrackingEntry.objects.create(
                            employee=target_emp,
                            organization_id=updated.organization_id,
                            employeeId=target_emp.employeeId,
                            employeeName=target_emp.fullName,
                            role=target_emp.designation or 'Employee',
                            currentLocation='Regularized',
                            checkInTime=check_in_dt,
                            checkOutTime=check_out_dt,
                            status='online' if not check_out_dt else 'completed',
                            date=updated.date,
                            trackingType='legacy',
                        )
                    elif trk:
                        if check_in_dt:
                            trk.checkInTime = check_in_dt
                        if updated.type == 'Check In':
                            if (
                                trk.trackingType == "attendance_shift"
                                and TrackingEntry.objects.filter(
                                    employee=target_emp,
                                    trackingType="attendance_shift",
                                    checkOutTime__isnull=True,
                                ).exclude(pk=trk.pk).exists()
                            ):
                                raise ValidationError(
                                    {"date": "Another attendance shift is already active for this employee."}
                                )
                            trk.checkOutTime = None
                            trk.status = 'online'
                        elif check_out_dt:
                            trk.checkOutTime = check_out_dt
                            trk.status = 'completed'
                        trk.save()

                if att.actualCheckIn and att.actualCheckOut:
                    try:
                        def parse_time(time_str):
                            for fmt in ["%H:%M", "%I:%M %p", "%I:%M%p"]:
                                try:
                                    return datetime.strptime(time_str.strip(), fmt)
                                except ValueError:
                                    continue
                            raise ValueError(f"Time data '{time_str}' does not match any format")

                        in_time = parse_time(att.actualCheckIn)
                        out_time = parse_time(att.actualCheckOut)
                        diff = (out_time - in_time).total_seconds() / 3600.0
                        if diff < 0:
                            diff += 24.0
                        att.totalHoursWorked = round(diff, 2)
                    except Exception:
                        pass
                att.save()

class VehicleConfigViewSet(SecuredOpsViewSet):
    queryset = VehicleConfig.objects.all()
    serializer_class = VehicleConfigSerializer

    def get_queryset(self):
        return scope_organization(resolve_auth_context(self.request), super().get_queryset())

    def perform_update(self, serializer):
        if not is_admin_or_global(resolve_auth_context(self.request).principal):
            raise PermissionDenied("Only administrators can edit vehicle settings.")
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        if not is_admin_or_global(resolve_auth_context(self.request).principal):
            raise PermissionDenied("Only administrators can delete vehicle settings.")
        instance.delete()



class DashboardStatsView(APIView):
    authentication_classes = [EmployeeSessionAuthentication]
    permission_classes = [IsAuthenticatedPrincipal, IsEmployeePrincipal]
    """
    PERFORMANCE: Single aggregated endpoint that returns all KPI dashboard metrics.
    """
    def get(self, request):
        from core.models import Project
        ctx = resolve_auth_context(request)
        today = timezone.now().date()

        emp_qs = get_authorized_employee_queryset(ctx).filter(accountStatus=True)

        total_employees = emp_qs.count()
        tracking_qs = scope_employee(ctx, TrackingEntry.objects.all()).filter(date=today)
        online_count = tracking_qs.filter(status='online').count()
        site_visits_today = tracking_qs.count()
        total_distance = round(tracking_qs.aggregate(total=Sum('travelDistance'))['total'] or 0, 1)

        alerts = scope_alerts(ctx, Alert.objects.all())
        alert_qs = alerts.filter(resolved=False)
        total_alerts = alert_qs.count()
        high_priority_alerts = alert_qs.filter(severity='high').count()
        alerts_today = alerts.filter(timestamp__date=today).count()

        projects = scope_organization(ctx, Project.objects.filter(is_deleted=False))
        active_projects = projects.filter(status__in=['Active', 'In Progress', 'in-progress']).count()
        delayed_projects = projects.filter(status__iexact='Delayed').count()
        pending_expenses = scope_employee(ctx, TravelExpense.objects.all()).filter(status='pending').count()
        pending_leaves = scope_employee(ctx, LeaveRequest.objects.all()).filter(status__iexact='pending').count()
        attendance_today = scope_employee(ctx, AttendanceEntry.objects.all()).filter(date=today).count()

        return Response({
            'totalEmployees': total_employees,
            'onlineCount': online_count,
            'siteVisitsToday': site_visits_today,
            'totalDistanceToday': total_distance,
            'totalAlerts': total_alerts,
            'highPriorityAlerts': high_priority_alerts,
            'alertsToday': alerts_today,
            'activeProjects': active_projects,
            'delayedProjects': delayed_projects,
            'pendingExpenses': pending_expenses,
            'pendingLeaves': pending_leaves,
            'attendanceToday': attendance_today,
        })
