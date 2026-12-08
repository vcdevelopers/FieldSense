from rest_framework import serializers
from .models import Meeting, TrackingEntry, EmployeeTask, Alert, AttendanceEntry, GeoFenceAlert, LeaveBalance, PerformanceMetric, EmployeeWallet, WithdrawalRequest, LeaveRequest, Message, TravelExpense, RegularizationRequest, VehicleConfig
from .gps_policy import GPS_COORDINATE_FIELDS, GPS_EVENT_FIELDS, GPS_METADATA_FIELDS, validate_gps_event

class OwnershipSerializer(serializers.ModelSerializer):
    def get_fields(self):
        fields = super().get_fields()
        for name in (
            "organization", "employee", "organizer_employee", "internal_attendees",
            "sender_employee", "recipient_employee", "subject_employee",
        ):
            if name in fields:
                fields[name].read_only = True
                fields[name].required = False
        for name in ("employeeId", "employeeCode", "employeeName", "organizerId", "organizer", "senderId"):
            if name in fields:
                fields[name].required = False
        return fields


class GPSMetadataSerializer(OwnershipSerializer):
    checkInLocationAccuracyMeters = serializers.JSONField(required=False, allow_null=True, write_only=True)
    checkInLocationTimestamp = serializers.JSONField(required=False, allow_null=True, write_only=True)
    checkOutLocationAccuracyMeters = serializers.JSONField(required=False, allow_null=True, write_only=True)
    checkOutLocationTimestamp = serializers.JSONField(required=False, allow_null=True, write_only=True)

    def _validate_gps_event(self, event):
        validate_gps_event(self.initial_data, event)

    @staticmethod
    def _discard_unpersisted_gps_metadata(validated_data):
        for field in GPS_METADATA_FIELDS:
            validated_data.pop(field, None)
        return validated_data

    def create(self, validated_data):
        return super().create(self._discard_unpersisted_gps_metadata(validated_data))

    def update(self, instance, validated_data):
        return super().update(instance, self._discard_unpersisted_gps_metadata(validated_data))


class MeetingSerializer(OwnershipSerializer):
    class Meta:
        model = Meeting
        fields = '__all__'

class TrackingEntrySerializer(GPSMetadataSerializer):
    checkInLocationLat = serializers.JSONField(required=False, allow_null=True, write_only=True)
    checkInLocationLng = serializers.JSONField(required=False, allow_null=True, write_only=True)
    checkOutLocationLat = serializers.JSONField(required=False, allow_null=True, write_only=True)
    checkOutLocationLng = serializers.JSONField(required=False, allow_null=True, write_only=True)

    class Meta:
        model = TrackingEntry
        fields = '__all__'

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

    def create(self, validated_data):
        for field in GPS_COORDINATE_FIELDS:
            validated_data.pop(field, None)
        return super().create(validated_data)

    def update(self, instance, validated_data):
        for field in GPS_COORDINATE_FIELDS:
            validated_data.pop(field, None)
        return super().update(instance, validated_data)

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
