import math
from datetime import timedelta

from django.conf import settings
from django.utils import timezone


DEFAULT_ROUTE_QUALITY_POLICY = {
    "preferred_accuracy_meters": 50.0,
    "max_accuracy_meters": 100.0,
    "movement_threshold_meters": 25.0,
    "minimum_movement_interval_seconds": 10.0,
    "heartbeat_target_seconds": 300.0,
    "maximum_tracking_gap_seconds": 360.0,
    "maximum_plausible_speed_meters_per_second": 70.0,
    "maximum_observation_delay_hours": 24.0,
    "stale_after_seconds": 360.0,
}


def get_route_quality_policy():
    configured = getattr(settings, "GPS_ROUTE_QUALITY_POLICY", {})
    if not isinstance(configured, dict):
        raise ValueError("GPS_ROUTE_QUALITY_POLICY must be a mapping.")

    policy = {**DEFAULT_ROUTE_QUALITY_POLICY, **configured}
    for name, value in policy.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"GPS_ROUTE_QUALITY_POLICY.{name} must be a number.")
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"GPS_ROUTE_QUALITY_POLICY.{name} must be finite and positive.")
    if policy["preferred_accuracy_meters"] > policy["max_accuracy_meters"]:
        raise ValueError("Preferred route accuracy cannot exceed the route-quality maximum.")
    return policy


def haversine_meters(first, second):
    earth_radius_meters = 6_371_000
    lat1 = math.radians(first.latitude)
    lat2 = math.radians(second.latitude)
    delta_lat = lat2 - lat1
    delta_lng = math.radians(second.longitude - first.longitude)
    haversine = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lng / 2) ** 2
    )
    haversine = min(1.0, max(0.0, haversine))
    return earth_radius_meters * 2 * math.atan2(
        math.sqrt(haversine),
        math.sqrt(max(0.0, 1 - haversine)),
    )


def is_tracking_location_stale(tracking_entry, now=None):
    if tracking_entry.trackingType != "attendance_shift" or tracking_entry.checkOutTime is not None:
        return False
    acquired_at = tracking_entry.lastReliableLocationAcquiredAt
    if acquired_at is None:
        return True
    now = now or timezone.now()
    return (
        now - acquired_at
    ).total_seconds() > get_route_quality_policy()["stale_after_seconds"]


def recalculate_tracking_metrics(tracking_entry):
    from .models import TrackingPoint

    policy = get_route_quality_policy()
    points = list(
        TrackingPoint.objects.filter(trackingEntry=tracking_entry)
        .order_by("acquiredAt", "clientPointId")
    )
    anchor = None
    previous_reliable = None
    recorded_distance = 0.0
    has_tracking_gap = False
    for point in points:
        point.distanceIncluded = False
        point.qualityStatus = "accepted"
        point.exclusionReason = ""
        if point.accuracyMeters > policy["max_accuracy_meters"]:
            point.qualityStatus = "coarse"
            point.exclusionReason = "low_accuracy"
            anchor = None
            continue

        reliable_interval = (
            (point.acquiredAt - previous_reliable.acquiredAt).total_seconds()
            if previous_reliable is not None
            else None
        )
        if reliable_interval is not None and reliable_interval > policy["maximum_tracking_gap_seconds"]:
            has_tracking_gap = True
            point.exclusionReason = "tracking_gap"
            anchor = point
            previous_reliable = point
            continue
        previous_reliable_before_point = previous_reliable
        previous_reliable = point

        if anchor is None:
            anchor = point
            continue

        interval = (point.acquiredAt - anchor.acquiredAt).total_seconds()
        if interval <= 0:
            point.exclusionReason = "duplicate_timestamp"
            continue
        if interval > policy["maximum_tracking_gap_seconds"]:
            # Reliable fixes arrived on time, but the distance anchor was held
            # through stationary drift. Re-anchor without reporting a GPS gap.
            point.exclusionReason = "stationary_anchor_reset"
            anchor = point
            continue
        if interval < policy["minimum_movement_interval_seconds"]:
            point.exclusionReason = "minimum_interval"
            continue

        distance = haversine_meters(anchor, point)
        if distance < policy["movement_threshold_meters"]:
            point.exclusionReason = "stationary_drift"
            continue
        if distance / interval > policy["maximum_plausible_speed_meters_per_second"]:
            point.qualityStatus = "excluded"
            point.exclusionReason = "implausible_jump"
            anchor = None
            previous_reliable = previous_reliable_before_point
            continue

        point.distanceIncluded = True
        recorded_distance += distance
        anchor = point

    if points:
        TrackingPoint.objects.bulk_update(
            points,
            ("qualityStatus", "distanceIncluded", "exclusionReason"),
        )
        latest = max(
            points,
            key=lambda point: (point.acquiredAt, str(point.clientPointId)),
        )
        latest_received = max(points, key=lambda point: point.receivedAt)
        reliable = [
            point
            for point in points
            if point.accuracyMeters <= policy["max_accuracy_meters"]
            and point.qualityStatus == "accepted"
        ]
        latest_reliable = max(
            reliable,
            key=lambda point: (point.acquiredAt, str(point.clientPointId)),
            default=None,
        )
        tracking_entry.lastLocationAcquiredAt = latest.acquiredAt
        tracking_entry.lastLocationReceivedAt = latest_received.receivedAt
        tracking_entry.lastLocationAccuracyMeters = latest.accuracyMeters
        if latest_reliable:
            tracking_entry.lastReliableLocationLat = latest_reliable.latitude
            tracking_entry.lastReliableLocationLng = latest_reliable.longitude
            tracking_entry.lastReliableLocationAcquiredAt = latest_reliable.acquiredAt
        else:
            tracking_entry.lastReliableLocationLat = None
            tracking_entry.lastReliableLocationLng = None
            tracking_entry.lastReliableLocationAcquiredAt = None
        tracking_entry.acceptedPointCount = sum(
            point.qualityStatus == "accepted" for point in points
        )
        tracking_entry.excludedPointCount = sum(
            point.qualityStatus != "accepted" for point in points
        )
    else:
        tracking_entry.lastLocationAcquiredAt = None
        tracking_entry.lastLocationReceivedAt = None
        tracking_entry.lastLocationAccuracyMeters = None
        tracking_entry.lastReliableLocationLat = None
        tracking_entry.lastReliableLocationLng = None
        tracking_entry.lastReliableLocationAcquiredAt = None
        tracking_entry.acceptedPointCount = 0
        tracking_entry.excludedPointCount = 0

    tracking_entry.recordedDistanceMeters = round(recorded_distance, 2)
    tracking_entry.travelDistance = round(recorded_distance / 1000, 4)
    if tracking_entry.checkOutTime is not None:
        tracking_entry.trackingQualityStatus = (
            "interrupted"
            if has_tracking_gap
            else "complete"
            if tracking_entry.acceptedPointCount >= 2
            else "insufficient_quality"
        )
    elif (
        tracking_entry.lastReliableLocationAcquiredAt is None
        or (timezone.now() - tracking_entry.lastReliableLocationAcquiredAt).total_seconds()
        > policy["stale_after_seconds"]
    ):
        tracking_entry.trackingQualityStatus = "interrupted"
    elif tracking_entry.acceptedPointCount >= 2:
        tracking_entry.trackingQualityStatus = "recording"
    else:
        tracking_entry.trackingQualityStatus = "insufficient_quality"

    tracking_entry.save(
        update_fields=(
            "lastLocationAcquiredAt",
            "lastLocationReceivedAt",
            "lastLocationAccuracyMeters",
            "lastReliableLocationLat",
            "lastReliableLocationLng",
            "lastReliableLocationAcquiredAt",
            "acceptedPointCount",
            "excludedPointCount",
            "recordedDistanceMeters",
            "travelDistance",
            "trackingQualityStatus",
        )
    )


def observation_delay_expired(acquired_at, now=None):
    policy = get_route_quality_policy()
    now = now or timezone.now()
    maximum_delay = timedelta(hours=policy["maximum_observation_delay_hours"])
    return now - acquired_at > maximum_delay
