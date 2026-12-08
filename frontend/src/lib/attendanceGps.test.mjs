import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { unlinkSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { tmpdir } from "node:os";
import { join } from "node:path";

const tmpOut = join(tmpdir(), `attendanceGps.test.${Date.now()}.mjs`);
buildSync({
  entryPoints: [new URL("./attendanceGps.ts", import.meta.url).pathname],
  bundle: true,
  format: "esm",
  platform: "node",
  outfile: tmpOut,
});

const {
  GeolocationAcquirer,
  GpsFailure,
  gpsEventPayload,
  isGpsLocationFresh,
  parseGpsPolicy,
  reverseGeocodeLocation,
  validateGpsLocation,
} = await import(pathToFileURL(tmpOut).href);

try {
  unlinkSync(tmpOut);
} catch {
  // Ignore cleanup errors if the temporary module is already removed.
}

const policy = {
  high_accuracy: true,
  timeout_ms: 20_000,
  max_location_age_ms: 15_000,
  preferred_accuracy_meters: 50,
  max_accuracy_meters: null,
  future_clock_skew_tolerance_ms: 30_000,
};
const strictPolicy = { ...policy, max_accuracy_meters: 100 };

const currentLocation = (overrides = {}) => ({
  lat: 0,
  lng: 0,
  accuracy: 25,
  timestamp: Date.now(),
  ...overrides,
});

describe("attendance GPS policy and validation", () => {
  it("accepts valid policies and rejects malformed policy payloads", () => {
    assert.deepEqual(parseGpsPolicy(policy), policy);
    assert.throws(() => parseGpsPolicy({ ...policy, timeout_ms: -1 }), /invalid attendance GPS policy/i);
    assert.throws(() => parseGpsPolicy(null), /invalid attendance GPS policy/i);
  });

  it("accepts valid zero coordinates and emits event-specific API metadata", () => {
    const now = Date.now();
    const location = currentLocation({ timestamp: now });
    assert.equal(validateGpsLocation(location, policy, now), location);
    assert.deepEqual(gpsEventPayload(location, "checkIn"), {
      checkInLocationLat: 0,
      checkInLocationLng: 0,
      checkInLocationAccuracyMeters: 25,
      checkInLocationTimestamp: new Date(now).toISOString(),
    });
  });

  it("accepts a fresh coarse location when no accuracy maximum is configured", () => {
    const location = currentLocation({ accuracy: 200_000 });
    assert.equal(validateGpsLocation(location, policy), location);
  });

  it("keeps validated coordinates usable when both reverse geocoders fail", async () => {
    const location = currentLocation({ lat: 12.34567, lng: -45.6789 });
    const label = await reverseGeocodeLocation(location, async () => {
      throw new Error("offline");
    });
    assert.equal(label, "12.3457, -45.6789");
  });

  it("rejects malformed, out-of-range, nonpositive, stale and excessively future locations", () => {
    const now = Date.now();
    const invalid = [
      [currentLocation({ lat: Number.NaN }), "invalid-coordinates"],
      [currentLocation({ lat: 90.01 }), "invalid-coordinates"],
      [currentLocation({ lng: -180.01 }), "invalid-coordinates"],
      [currentLocation({ accuracy: 0 }), "insufficient-accuracy"],
      [currentLocation({ timestamp: Number.NaN }), "invalid-timestamp"],
      [currentLocation({ timestamp: now - 15_001 }), "stale-location"],
      [currentLocation({ timestamp: now + 30_001 }), "future-timestamp"],
    ];
    for (const [location, code] of invalid) {
      assert.throws(
        () => validateGpsLocation(location, policy, now),
        (error) => error instanceof GpsFailure && error.code === code
      );
      assert.equal(isGpsLocationFresh(location, policy, now), false);
    }
  });
});

describe("browser location acquisition", () => {
  it("accepts the first fresh coarse fix when no accuracy maximum is configured", async () => {
    const acquirer = new GeolocationAcquirer();
    const location = await acquirer.acquire(
      {
        watchPosition: (onSuccess) => {
          onSuccess({
            coords: { latitude: 1, longitude: 2, accuracy: 200_000 },
            timestamp: Date.now(),
          });
          return 11;
        },
        clearWatch() {},
      },
      policy
    );
    assert.equal(location.accuracy, 200_000);
  });

  it("waits for an acceptable high-accuracy fix and shares an in-flight watch", async () => {
    let success;
    let calls = 0;
    let receivedOptions;
    const clearedWatchIds = [];
    const source = {
      watchPosition(onSuccess, _onError, options) {
        calls += 1;
        success = onSuccess;
        receivedOptions = options;
        return 12;
      },
      clearWatch(id) {
        clearedWatchIds.push(id);
      },
    };
    const acquirer = new GeolocationAcquirer();
    const first = acquirer.acquire(source, strictPolicy);
    const second = acquirer.acquire(source, strictPolicy);
    assert.equal(first, second);
    assert.equal(calls, 1);
    assert.deepEqual(receivedOptions, {
      enableHighAccuracy: true,
      timeout: 20_000,
      maximumAge: 0,
    });
    success({
      coords: { latitude: 0, longitude: 0, accuracy: 180 },
      timestamp: Date.now(),
    });
    let resolved = false;
    first.then(() => {
      resolved = true;
    });
    await Promise.resolve();
    assert.equal(resolved, false);

    success({
      coords: { latitude: 0, longitude: 0, accuracy: 25 },
      timestamp: Date.now(),
    });
    const location = await first;
    assert.equal(location.accuracy, 25);
    assert.deepEqual(clearedWatchIds, [12]);
  });

  it("maps denial and timeout, then allows a retry", async () => {
    const acquirer = new GeolocationAcquirer();
    const denied = acquirer.acquire(
      {
        watchPosition: (_success, error) => {
          error({ code: 1 });
          return 1;
        },
        clearWatch() {},
      },
      strictPolicy
    );
    await assert.rejects(denied, (error) => error.code === "permission-denied");

    const timedOut = acquirer.acquire(
      {
        watchPosition: (_success, error) => {
          error({ code: 3 });
          return 2;
        },
        clearWatch() {},
      },
      { ...strictPolicy, timeout_ms: 20 }
    );
    await assert.rejects(timedOut, (error) => error.code === "timeout");

    const retry = acquirer.acquire(
      {
        watchPosition: (onSuccess) => {
          onSuccess({
            coords: { latitude: 1, longitude: 2, accuracy: 30 },
            timestamp: Date.now(),
          });
          return 3;
        },
        clearWatch() {},
      },
      policy
    );
    assert.equal((await retry).lat, 1);
  });

  it("reports the best observed accuracy when no acceptable fix arrives", async () => {
    let success;
    const acquirer = new GeolocationAcquirer();
    const pending = acquirer.acquire(
      {
        watchPosition: (onSuccess) => {
          success = onSuccess;
          return 4;
        },
        clearWatch() {},
      },
      { ...strictPolicy, timeout_ms: 20 }
    );
    success({
      coords: { latitude: 1, longitude: 2, accuracy: 145 },
      timestamp: Date.now(),
    });
    await assert.rejects(
      pending,
      (error) => error.code === "insufficient-accuracy" && error.message.includes("±145 m")
    );
  });

  it("cancels the active request and ignores its late callback", async () => {
    let success;
    const clearedWatchIds = [];
    const acquirer = new GeolocationAcquirer();
    const pending = acquirer.acquire({
      watchPosition: (onSuccess) => {
        success = onSuccess;
        return 9;
      },
      clearWatch(id) {
        clearedWatchIds.push(id);
      },
    }, strictPolicy);
    const rejected = assert.rejects(pending, (error) => error.code === "cancelled");
    acquirer.cancel();
    success({
      coords: { latitude: 1, longitude: 2, accuracy: 30 },
      timestamp: Date.now(),
    });
    await rejected;
    assert.deepEqual(clearedWatchIds, [9]);
  });
});
