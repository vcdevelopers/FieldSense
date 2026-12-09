import math
from datetime import datetime

from django.conf import settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import ValidationError


DEFAULT_GPS_POLICY = {
    "high_accuracy": True,
    "timeout_ms": 20_000,
    "max_location_age_ms": 15_000,
    "preferred_accuracy_meters": 50,
    "max_accuracy_meters": None,
    "future_clock_skew_tolerance_ms": 30_000,
}

GPS_EVENT_FIELDS = {
    "checkIn": (
        "checkInLocationLat",
        "checkInLocationLng",
        "checkInLocationAccuracyMeters",
        "checkInLocationTimestamp",
    ),
    "checkOut": (
        "checkOutLocationLat",
        "checkOutLocationLng",
        "checkOutLocationAccuracyMeters",
        "checkOutLocationTimestamp",
    ),
}

GPS_COORDINATE_FIELDS = tuple(
    field for event_fields in GPS_EVENT_FIELDS.values() for field in event_fields[:2]
)
GPS_METADATA_FIELDS = tuple(
    field for event_fields in GPS_EVENT_FIELDS.values() for field in event_fields[2:]
)


def get_gps_policy():
    configured = getattr(settings, "ATTENDANCE_GPS_POLICY", {})
    if not isinstance(configured, dict):
        raise ValueError("ATTENDANCE_GPS_POLICY must be a mapping.")

    policy = {**DEFAULT_GPS_POLICY, **configured}
    integer_fields = (
        "timeout_ms",
        "max_location_age_ms",
        "preferred_accuracy_meters",
        "future_clock_skew_tolerance_ms",
    )
    for field in integer_fields:
        value = policy[field]
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"ATTENDANCE_GPS_POLICY.{field} must be an integer.")
        if value < 0 or (field != "future_clock_skew_tolerance_ms" and value == 0):
            raise ValueError(f"ATTENDANCE_GPS_POLICY.{field} must be positive.")
    max_accuracy = policy["max_accuracy_meters"]
    if max_accuracy is not None and (
        isinstance(max_accuracy, bool)
        or not isinstance(max_accuracy, int)
        or max_accuracy <= 0
    ):
        raise ValueError("ATTENDANCE_GPS_POLICY.max_accuracy_meters must be a positive integer or None.")
    if max_accuracy is not None and policy["preferred_accuracy_meters"] > max_accuracy:
        raise ValueError("Preferred GPS accuracy cannot exceed the maximum accepted accuracy.")
    if not isinstance(policy["high_accuracy"], bool):
        raise ValueError("ATTENDANCE_GPS_POLICY.high_accuracy must be a boolean.")
    from .tracking_quality import get_route_quality_policy
    route_policy = get_route_quality_policy()
    policy.update({
        "movement_threshold_meters": route_policy["movement_threshold_meters"],
        "minimum_movement_interval_seconds": route_policy["minimum_movement_interval_seconds"],
        "heartbeat_target_seconds": route_policy["heartbeat_target_seconds"],
        "maximum_tracking_gap_seconds": route_policy["maximum_tracking_gap_seconds"],
        "stale_after_seconds": route_policy["stale_after_seconds"],
        "maximum_observation_delay_hours": route_policy["maximum_observation_delay_hours"],
        "reliable_route_accuracy_max_meters": route_policy["max_accuracy_meters"],
    })
    return policy


def validate_gps_event(payload, event, now=None):
    """Validate one check-in or check-out location payload without trusting the browser."""
    try:
        latitude_key, longitude_key, accuracy_key, timestamp_key = GPS_EVENT_FIELDS[event]
    except KeyError as exc:
        raise ValueError(f"Unknown GPS event: {event}") from exc

    policy = get_gps_policy()
    errors = {}
    values = {}
    for key in (latitude_key, longitude_key, accuracy_key, timestamp_key):
        value = payload.get(key)
        if value is None:
            errors[key] = "This GPS value is required."
        else:
            values[key] = value
    if errors:
        raise ValidationError(errors)

    latitude = values[latitude_key]
    longitude = values[longitude_key]
    accuracy = values[accuracy_key]
    for key, value, minimum, maximum in (
        (latitude_key, latitude, -90, 90),
        (longitude_key, longitude, -180, 180),
    ):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            errors[key] = "Must be a finite number."
            continue
        if value < minimum or value > maximum:
            errors[key] = f"Must be between {minimum} and {maximum} degrees."

    if isinstance(accuracy, bool) or not isinstance(accuracy, (int, float)) or not math.isfinite(accuracy):
        errors[accuracy_key] = "Must be a finite number."
    elif accuracy <= 0:
        errors[accuracy_key] = "Must be greater than 0 metres."
    elif policy["max_accuracy_meters"] is not None and accuracy > policy["max_accuracy_meters"]:
        errors[accuracy_key] = (
            f"Must be no more than {policy['max_accuracy_meters']} metres."
        )

    timestamp_value = values[timestamp_key]
    if isinstance(timestamp_value, datetime):
        acquired_at = timestamp_value
    elif isinstance(timestamp_value, str):
        acquired_at = parse_datetime(timestamp_value)
    else:
        acquired_at = None

    if acquired_at is None or timezone.is_naive(acquired_at):
        errors[timestamp_key] = "Provide a valid ISO-8601 timestamp with a timezone."
    else:
        now = now or timezone.now()
        age_ms = (now - acquired_at).total_seconds() * 1000
        if age_ms > policy["max_location_age_ms"]:
            errors[timestamp_key] = "Location is stale. Acquire a fresh location and retry."
        elif age_ms < -policy["future_clock_skew_tolerance_ms"]:
            errors[timestamp_key] = "Location timestamp is too far in the future."

    if errors:
        raise ValidationError(errors)

    return {
        "latitude": float(latitude),
        "longitude": float(longitude),
        "accuracy_meters": float(accuracy),
        "acquired_at": acquired_at,
    }
