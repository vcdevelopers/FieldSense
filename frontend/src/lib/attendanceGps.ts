export interface GpsPolicy {
  high_accuracy: boolean;
  timeout_ms: number;
  max_location_age_ms: number;
  preferred_accuracy_meters: number;
  max_accuracy_meters: number | null;
  future_clock_skew_tolerance_ms: number;
  movement_threshold_meters?: number;
  minimum_movement_interval_seconds?: number;
  heartbeat_target_seconds?: number;
  maximum_tracking_gap_seconds?: number;
  stale_after_seconds?: number;
  maximum_observation_delay_hours?: number;
  reliable_route_accuracy_max_meters?: number;
}

export interface GpsLocation {
  lat: number;
  lng: number;
  accuracy: number;
  timestamp: number;
}

export type GpsFailureCode =
  | "permission-denied"
  | "unavailable"
  | "timeout"
  | "unsupported"
  | "insecure-context"
  | "invalid-coordinates"
  | "insufficient-accuracy"
  | "stale-location"
  | "future-timestamp"
  | "invalid-timestamp"
  | "cancelled"
  | "unexpected";

export class GpsFailure extends Error {
  constructor(
    readonly code: GpsFailureCode,
    message: string
  ) {
    super(message);
    this.name = "GpsFailure";
  }
}

const GPS_MESSAGES: Record<GpsFailureCode, string> = {
  "permission-denied":
    "Location access is required to record attendance. Enable location permission in your browser settings and try again.",
  unavailable:
    "Your location is unavailable. Check your device location settings and try again.",
  timeout: "We couldn't obtain your location in time. Please check your location settings and try again.",
  unsupported: "Location is not supported by this browser.",
  "insecure-context": "Location requires a secure HTTPS connection. Open FieldSense using its secure address and try again.",
  "invalid-coordinates": "The browser returned invalid coordinates. Please retry location acquisition.",
  "insufficient-accuracy": "Your current location is not accurate enough. Move to an open area and retry.",
  "stale-location": "Your location is too old. Acquire a fresh location and retry.",
  "future-timestamp": "Your device location timestamp is in the future. Check the device clock and retry.",
  "invalid-timestamp": "The browser returned an invalid location timestamp. Please retry location acquisition.",
  cancelled: "Location request was cancelled.",
  unexpected: "We couldn't obtain your location. Check your location settings and retry.",
};

export function gpsFailureMessage(code: GpsFailureCode): string {
  return GPS_MESSAGES[code];
}

export function parseGpsPolicy(value: unknown): GpsPolicy {
  if (!value || typeof value !== "object") {
    throw new Error("The server returned an invalid attendance GPS policy.");
  }
  const policy = value as Partial<GpsPolicy>;
  const integerFields: (keyof GpsPolicy)[] = [
    "timeout_ms",
    "max_location_age_ms",
    "preferred_accuracy_meters",
    "future_clock_skew_tolerance_ms",
  ];
  if (typeof policy.high_accuracy !== "boolean") {
    throw new Error("The server returned an invalid attendance GPS policy.");
  }
  for (const field of integerFields) {
    const number = policy[field];
    if (typeof number !== "number" || !Number.isInteger(number) || number < 0) {
      throw new Error("The server returned an invalid attendance GPS policy.");
    }
    if (field !== "future_clock_skew_tolerance_ms" && number === 0) {
      throw new Error("The server returned an invalid attendance GPS policy.");
    }
  }
  const maxAccuracy = policy.max_accuracy_meters;
  if (
    maxAccuracy !== null &&
    (typeof maxAccuracy !== "number" ||
      !Number.isInteger(maxAccuracy) ||
      maxAccuracy <= 0)
  ) {
    throw new Error("The server returned an invalid attendance GPS policy.");
  }
  if (
    maxAccuracy !== null &&
    policy.preferred_accuracy_meters! > maxAccuracy
  ) {
    throw new Error("The server returned an invalid attendance GPS policy.");
  }
  return policy as GpsPolicy;
}

export function validateGpsLocation(
  location: GpsLocation,
  policy: GpsPolicy,
  now = Date.now()
): GpsLocation {
  const failure = getGpsLocationFailure(location, policy, now);
  if (failure) throw failure;
  return location;
}

export function getGpsLocationFailure(
  location: GpsLocation,
  policy: GpsPolicy,
  now = Date.now()
): GpsFailure | null {
  const { lat, lng, accuracy, timestamp } = location;
  if (
    typeof lat !== "number" ||
    !Number.isFinite(lat) ||
    lat < -90 ||
    lat > 90 ||
    typeof lng !== "number" ||
    !Number.isFinite(lng) ||
    lng < -180 ||
    lng > 180
  ) {
    return new GpsFailure("invalid-coordinates", gpsFailureMessage("invalid-coordinates"));
  }
  if (typeof timestamp !== "number" || !Number.isFinite(timestamp) || timestamp <= 0) {
    return new GpsFailure("invalid-timestamp", gpsFailureMessage("invalid-timestamp"));
  }
  const age = now - timestamp;
  if (age > policy.max_location_age_ms) {
    return new GpsFailure("stale-location", gpsFailureMessage("stale-location"));
  }
  if (age < -policy.future_clock_skew_tolerance_ms) {
    return new GpsFailure("future-timestamp", gpsFailureMessage("future-timestamp"));
  }
  if (
    typeof accuracy !== "number" ||
    !Number.isFinite(accuracy) ||
    accuracy <= 0 ||
    (policy.max_accuracy_meters !== null &&
      accuracy > policy.max_accuracy_meters)
  ) {
    return new GpsFailure("insufficient-accuracy", gpsFailureMessage("insufficient-accuracy"));
  }
  return null;
}

function mapGeolocationError(error: GeolocationPositionError | unknown): GpsFailure {
  const candidate = error as { code?: number; name?: string; message?: string };
  if (candidate?.code === 1 || candidate?.name === "NotAllowedError") {
    return new GpsFailure("permission-denied", gpsFailureMessage("permission-denied"));
  }
  if (candidate?.code === 2 || candidate?.name === "PositionUnavailableError") {
    return new GpsFailure("unavailable", gpsFailureMessage("unavailable"));
  }
  if (candidate?.code === 3 || candidate?.name === "TimeoutError") {
    return new GpsFailure("timeout", gpsFailureMessage("timeout"));
  }
  if (candidate?.name === "SecurityError") {
    return new GpsFailure("insecure-context", gpsFailureMessage("insecure-context"));
  }
  return new GpsFailure("unexpected", gpsFailureMessage("unexpected"));
}

export class GeolocationAcquirer {
  private requestId = 0;
  private pending:
    | {
        id: number;
        promise: Promise<GpsLocation>;
        cancel: () => void;
      }
    | undefined;

  acquire(geolocation: Geolocation, policy: GpsPolicy): Promise<GpsLocation> {
    if (this.pending) return this.pending.promise;

    const id = ++this.requestId;
    let resolveRequest!: (location: GpsLocation) => void;
    let rejectRequest!: (error: GpsFailure) => void;
    const promise = new Promise<GpsLocation>((resolve, reject) => {
      resolveRequest = resolve;
      rejectRequest = reject;
    });
    let watchId: number | undefined;
    let timeoutId: ReturnType<typeof setTimeout> | undefined;
    let bestLocation: GpsLocation | undefined;
    let lastGeolocationError: GpsFailure | undefined;
    const stopWatching = () => {
      if (timeoutId !== undefined) clearTimeout(timeoutId);
      if (watchId !== undefined) geolocation.clearWatch(watchId);
    };
    const request = {
      id,
      promise,
      cancel: () => {
        stopWatching();
        rejectRequest(new GpsFailure("cancelled", gpsFailureMessage("cancelled")));
      },
    };
    this.pending = request;

    const finish = (callback: () => void) => {
      if (this.pending !== request || id !== this.requestId) return;
      this.pending = undefined;
      stopWatching();
      callback();
    };

    const options: PositionOptions = {
      enableHighAccuracy: policy.high_accuracy,
      timeout: policy.timeout_ms,
      maximumAge: 0,
    };
    const toLocation = (position: GeolocationPosition): GpsLocation => ({
      lat: position.coords.latitude,
      lng: position.coords.longitude,
      accuracy: position.coords.accuracy,
      timestamp: position.timestamp,
    });
    const onPosition = (position: GeolocationPosition) => {
      const location = toLocation(position);
      const failure = getGpsLocationFailure(location, policy);
      if (!failure) {
        finish(() => resolveRequest(location));
      } else if (
        failure.code === "insufficient-accuracy" &&
        Number.isFinite(location.accuracy) &&
        policy.max_accuracy_meters !== null &&
        location.accuracy > policy.max_accuracy_meters &&
        (!bestLocation || location.accuracy < bestLocation.accuracy)
      ) {
        bestLocation = location;
      }
    };
    const onError = (error: GeolocationPositionError) => {
      const mapped = mapGeolocationError(error);
      if (mapped.code === "permission-denied" || mapped.code === "insecure-context") {
        finish(() => rejectRequest(mapped));
      } else {
        lastGeolocationError = mapped;
      }
    };

    try {
      if (
        typeof geolocation.watchPosition === "function" &&
        typeof geolocation.clearWatch === "function"
      ) {
        timeoutId = setTimeout(() => {
          finish(() => {
            if (bestLocation) {
              const failure = getGpsLocationFailure(bestLocation, policy);
              rejectRequest(
                failure?.code === "stale-location"
                  ? failure
                  : new GpsFailure(
                      "insufficient-accuracy",
                      `Best location accuracy was ±${Math.round(bestLocation.accuracy)} m; the configured maximum is ${policy.max_accuracy_meters === null ? "unlimited" : `${policy.max_accuracy_meters} m`}. Move to an open area, enable precise location, and retry.`
                    )
              );
            } else {
              rejectRequest(
                lastGeolocationError ??
                  new GpsFailure("timeout", gpsFailureMessage("timeout"))
              );
            }
          });
        }, policy.timeout_ms);
        watchId = geolocation.watchPosition(onPosition, onError, options);
        if (this.pending !== request) geolocation.clearWatch(watchId);
      } else {
        geolocation.getCurrentPosition(
          (position) => {
            finish(() => {
              try {
                resolveRequest(validateGpsLocation(toLocation(position), policy));
              } catch (error) {
                rejectRequest(
                  error instanceof GpsFailure
                    ? error
                    : new GpsFailure("unexpected", gpsFailureMessage("unexpected"))
                );
              }
            });
          },
          (error) => finish(() => rejectRequest(mapGeolocationError(error))),
          options
        );
      }
    } catch (error) {
      finish(() => rejectRequest(mapGeolocationError(error)));
    }
    return promise;
  }

  cancel(): void {
    const request = this.pending;
    this.pending = undefined;
    this.requestId += 1;
    request?.cancel();
  }
}

export function isGpsLocationFresh(
  location: GpsLocation,
  policy: GpsPolicy,
  now = Date.now()
): boolean {
  return getGpsLocationFailure(location, policy, now) === null;
}

export function gpsEventPayload(location: GpsLocation, event: "checkIn" | "checkOut") {
  const prefix = event === "checkIn" ? "checkIn" : "checkOut";
  return {
    [`${prefix}LocationLat`]: location.lat,
    [`${prefix}LocationLng`]: location.lng,
    [`${prefix}LocationAccuracyMeters`]: location.accuracy,
    [`${prefix}LocationTimestamp`]: new Date(location.timestamp).toISOString(),
  };
}

export async function reverseGeocodeLocation(
  location: GpsLocation,
  fetcher: typeof fetch = fetch
): Promise<string> {
  const fallback = `${location.lat.toFixed(4)}, ${location.lng.toFixed(4)}`;
  let lookupError: unknown;

  try {
    const response = await fetcher(
      `https://nominatim.openstreetmap.org/reverse?format=json&lat=${location.lat}&lon=${location.lng}`
    );
    if (response.ok) {
      const data = await response.json();
      if (typeof data?.display_name === "string" && data.display_name.trim()) {
        return data.display_name;
      }
    } else {
      lookupError = new Error(`Nominatim returned HTTP ${response.status}.`);
    }
  } catch (error) {
    lookupError = error;
  }

  try {
    const response = await fetcher(
      `https://api.bigdatacloud.net/data/reverse-geocode-client?latitude=${location.lat}&longitude=${location.lng}&localityLanguage=en`
    );
    if (response.ok) {
      const data = await response.json();
      const parts = [
        data?.locality || data?.city,
        data?.principalSubdivision,
        data?.countryName,
      ].filter((part) => typeof part === "string" && part.trim());
      if (parts.length > 0) return parts.join(", ");
    } else {
      lookupError = new Error(`Fallback geocoder returned HTTP ${response.status}.`);
    }
  } catch (error) {
    lookupError = error;
  }

  if (lookupError) console.warn("Reverse geocoding failed; showing validated coordinates.", lookupError);
  return fallback;
}
