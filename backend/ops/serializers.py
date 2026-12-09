import math

from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import serializers
from .models import Meeting, TrackingEntry, EmployeeTask, Alert, AttendanceEntry, GeoFenceAlert, LeaveBalance, PerformanceMetric, EmployeeWallet, WithdrawalRequest, LeaveRequest, Message, TravelExpense, RegularizationRequest, VehicleConfig
from .gps_policy import GPS_COORDINATE_FIELDS, GPS_EVENT_FIELDS, validate_gps_event
from .tracking_quality import is_tracking_location_stale

class OwnershipSerializer(serializers.ModelSerializer):
    def get_fields(self):
        fields = super().get_fields()
        for name in (
            "organization", "employee", "organizer_employee", "internal_attendees",
            "sender_employee", "recipient_employee", "subject_employee",
            "attendanceEntry",
        ):
            if name in fields:
                fields[name].read_only = True
                fields[name].required = False
        for name in ("employeeId", "employeeCode", "employeeName", "organizerId", "organizer", "senderId"):
            if name in fields:
                fields[name].required = False
        return fields


class GPSMetadataSerializer(OwnershipSerializer):
    checkInLocationAccuracyMeters = serializers.FloatField(required=False, allow_null=True, write_only=True)
    checkInLocationTimestamp = serializers.DateTimeField(required=False, allow_null=True, write_only=True)
    checkOutLocationAccuracyMeters = serializers.FloatField(required=False, allow_null=True, write_only=True)
    checkOutLocationTimestamp = serializers.DateTimeField(required=False, allow_null=True, write_only=True)

    def _validate_gps_event(self, event):
        validate_gps_event(self.initial_data, event)

class MeetingSerializer(OwnershipSerializer):
    class Meta:
        model = Meeting
        fields = '__all__'

class TrackingEntrySerializer(GPSMetadataSerializer):
    checkInLocationLat = serializers.JSONField(required=False, allow_null=True, write_only=True)
    checkInLocationLng = serializers.JSONField(required=False, allow_null=True, write_only=True)
    checkOutLocationLat = serializers.JSONField(required=False, allow_null=True, write_only=True)
    checkOutLocationLng = serializers.JSONField(required=False, allow_null=True, write_only=True)
    attendanceEntryId = serializers.SerializerMethodField()
    lastLocationStale = serializers.SerializerMethodField()
    trackingQualityStatus = serializers.SerializerMethodField()

    class Meta:
        model = TrackingEntry
        fields = '__all__'
        read_only_fields = (
            "trackingType",
            "attendanceEntry",
            "date",
            "recordedDistanceMeters",
            "acceptedPointCount",
            "excludedPointCount",
            "lastLocationAcquiredAt",
            "lastLocationReceivedAt",
            "lastLocationAccuracyMeters",
            "lastReliableLocationLat",
            "lastReliableLocationLng",
            "lastReliableLocationAcquiredAt",
            "trackingQualityStatus",
        )

    def get_attendanceEntryId(self, obj):
        return obj.attendanceEntry_id

    def get_lastLocationStale(self, obj):
        return is_tracking_location_stale(obj)

    def get_trackingQualityStatus(self, obj):
        if self.get_lastLocationStale(obj):
            return "interrupted"
        return obj.trackingQualityStatus

    def to_representation(self, instance):
        data = super().to_representation(instance)
        if (
            instance.trackingType == "attendance_shift"
            and instance.lastReliableLocationLat is not None
            and instance.lastReliableLocationLng is not None
        ):
            data["currentLocation"] = (
                f"{instance.lastReliableLocationLat:.6f}, "
                f"{instance.lastReliableLocationLng:.6f}"
            )
        return data

    def create(self, validated_data):
        for field in GPS_COORDINATE_FIELDS:
            validated_data.pop(field, None)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        for field in GPS_COORDINATE_FIELDS:
            validated_data.pop(field, None)
        return super().update(instance, validated_data)

    def validate(self, attrs):
        payload = self.initial_data
        if self.instance is None:
            if attrs.get("checkInTime") is None:
                raise serializers.ValidationError({"checkInTime": "A tracking shift requires a Check-In time."})
            self._validate_gps_event("checkIn")
            if attrs.get("checkOutTime") is not None or attrs.get("status") == "completed":
                self._validate_gps_event("checkOut")
            return attrs

        check_in_changed = (
            "checkInTime" in attrs and attrs["checkInTime"] != self.instance.checkInTime
        )
        check_in_metadata_supplied = any(
            field in payload for field in GPS_EVENT_FIELDS["checkIn"]
        )
        if check_in_changed or check_in_metadata_supplied:
            self._validate_gps_event("checkIn")

        check_out_transition = (
            attrs.get("checkOutTime") is not None and self.instance.checkOutTime is None
        ) or (attrs.get("status") == "completed" and self.instance.status != "completed")
        check_out_metadata_supplied = any(
            field in payload for field in GPS_EVENT_FIELDS["checkOut"]
        )
        if check_out_transition or check_out_metadata_supplied:
            self._validate_gps_event("checkOut")
        return attrs

class EmployeeTaskSerializer(OwnershipSerializer):
    class Meta:
        model = EmployeeTask
        fields = '__all__'

class AlertSerializer(OwnershipSerializer):
    class Meta:
        model = Alert
        fields = '__all__'

class AttendanceEntrySerializer(GPSMetadataSerializer):
    class Meta:
        model = AttendanceEntry
        fields = '__all__'
        read_only_fields = (
            "employeeName",
            "employeeCode",
            "designation",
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
            "checkOutLocationLat",
            "checkOutLocationLng",
            "isRegularized",
        )

    def validate(self, attrs):
        payload = self.initial_data
        if self.instance is None:
            if attrs.get("actualCheckIn") in (None, ""):
                raise serializers.ValidationError({"actualCheckIn": "A new attendance record requires Check-In."})
            self._validate_gps_event("checkIn")
            if attrs.get("actualCheckOut") not in (None, ""):
                self._validate_gps_event("checkOut")
            return attrs

        check_in_changed = (
            "actualCheckIn" in attrs and attrs["actualCheckIn"] != self.instance.actualCheckIn
        )
        check_in_metadata_supplied = any(
            field in payload for field in GPS_EVENT_FIELDS["checkIn"]
        )
        if check_in_changed or check_in_metadata_supplied:
            self._validate_gps_event("checkIn")

        check_out_transition = (
            attrs.get("actualCheckOut") not in (None, "")
            and self.instance.actualCheckOut in (None, "")
        )
        check_out_metadata_supplied = any(
            field in payload for field in GPS_EVENT_FIELDS["checkOut"]
        )
        if check_out_transition or check_out_metadata_supplied:
            self._validate_gps_event("checkOut")
        return attrs


class AttendanceCheckInSerializer(serializers.Serializer):
    idempotencyKey = serializers.UUIDField()
    checkInPhoto = serializers.CharField(allow_blank=False, trim_whitespace=False)
    checkInLocationLat = serializers.JSONField()
    checkInLocationLng = serializers.JSONField()
    checkInLocationAccuracyMeters = serializers.JSONField()
    checkInLocationTimestamp = serializers.JSONField()


class AttendanceCheckOutSerializer(serializers.Serializer):
    idempotencyKey = serializers.UUIDField()
    checkOutPhoto = serializers.CharField(allow_blank=False, trim_whitespace=False)
    checkOutLocationLat = serializers.JSONField()
    checkOutLocationLng = serializers.JSONField()
    checkOutLocationAccuracyMeters = serializers.JSONField()
    checkOutLocationTimestamp = serializers.JSONField()


class TrackingPointInputSerializer(serializers.Serializer):
    clientPointId = serializers.UUIDField()
    latitude = serializers.FloatField()
    longitude = serializers.FloatField()
    accuracyMeters = serializers.FloatField()
    acquiredAt = serializers.DateTimeField()
    speedMetersPerSecond = serializers.FloatField(required=False, allow_null=True)
    observationType = serializers.ChoiceField(choices=("movement", "heartbeat"))

    def validate(self, attrs):
        payload = self.initial_data
        for field in ("latitude", "longitude", "accuracyMeters"):
            value = payload.get(field)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise serializers.ValidationError({field: "Must be a finite number."})
        if not -90 <= attrs["latitude"] <= 90:
            raise serializers.ValidationError({"latitude": "Must be between -90 and 90 degrees."})
        if not -180 <= attrs["longitude"] <= 180:
            raise serializers.ValidationError({"longitude": "Must be between -180 and 180 degrees."})
        if attrs["accuracyMeters"] <= 0:
            raise serializers.ValidationError({"accuracyMeters": "Must be greater than 0 metres."})

        raw_timestamp = payload.get("acquiredAt")
        parsed_timestamp = parse_datetime(raw_timestamp) if isinstance(raw_timestamp, str) else None
        if parsed_timestamp is None or timezone.is_naive(parsed_timestamp):
            raise serializers.ValidationError(
                {"acquiredAt": "Provide an ISO-8601 timestamp with a timezone."}
            )
        if attrs["acquiredAt"] != parsed_timestamp:
            attrs["acquiredAt"] = parsed_timestamp

        speed = payload.get("speedMetersPerSecond")
        if speed is not None and (
            isinstance(speed, bool)
            or not isinstance(speed, (int, float))
            or not math.isfinite(speed)
            or speed < 0
        ):
            raise serializers.ValidationError(
                {"speedMetersPerSecond": "Must be a finite nonnegative number or null."}
            )
        return attrs

class GeoFenceAlertSerializer(OwnershipSerializer):
    class Meta:
        model = GeoFenceAlert
        fields = '__all__'

class LeaveBalanceSerializer(OwnershipSerializer):
    class Meta:
        model = LeaveBalance
        fields = '__all__'

class PerformanceMetricSerializer(OwnershipSerializer):
    class Meta:
        model = PerformanceMetric
        fields = '__all__'

class EmployeeWalletSerializer(OwnershipSerializer):
    class Meta:
        model = EmployeeWallet
        fields = '__all__'

class WithdrawalRequestSerializer(OwnershipSerializer):
    class Meta:
        model = WithdrawalRequest
        fields = '__all__'

class LeaveRequestSerializer(OwnershipSerializer):
    class Meta:
        model = LeaveRequest
        fields = '__all__'

class MessageSerializer(OwnershipSerializer):
    readBy = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = '__all__'

    def get_readBy(self, obj):
        val = obj.readBy
        if isinstance(val, list):
            return val
        return []

class TravelExpenseSerializer(OwnershipSerializer):
    class Meta:
        model = TravelExpense
        fields = '__all__'

class RegularizationRequestSerializer(OwnershipSerializer):
    class Meta:
        model = RegularizationRequest
        fields = '__all__'

class VehicleConfigSerializer(OwnershipSerializer):
    class Meta:
        model = VehicleConfig
        fields = '__all__'
