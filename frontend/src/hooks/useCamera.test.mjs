import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { writeFileSync, unlinkSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { tmpdir } from "node:os";
import { join } from "node:path";

// Bundle useCamera.ts pure helpers via already-installed esbuild so we test the exact TypeScript source.
const tmpOut = join(tmpdir(), `useCamera.test.${Date.now()}.mjs`);
buildSync({
  entryPoints: [new URL("./useCamera.ts", import.meta.url).pathname],
  bundle: true,
  format: "esm",
  platform: "node",
  outfile: tmpOut,
});

const {
  shouldMirrorCamera,
  isVideoElementReadyForCapture,
  hasLiveVideoTrack,
  resolveActualFacingMode,
  mapCameraError,
} = await import(pathToFileURL(tmpOut).href);

try {
  unlinkSync(tmpOut);
} catch {
  // ignore cleanup error
}

describe("useCamera helpers", () => {
  it("shouldMirrorCamera mirrors only front ('user') camera", () => {
    assert.equal(shouldMirrorCamera("user"), true);
    assert.equal(shouldMirrorCamera("environment"), false);
  });

  it("isVideoElementReadyForCapture requires dimensions, readyState >= 2, playing, and not ended", () => {
    assert.equal(isVideoElementReadyForCapture(null), false);
    assert.equal(
      isVideoElementReadyForCapture({ videoWidth: 0, videoHeight: 480, readyState: 4, paused: false, ended: false }),
      false
    );
    assert.equal(
      isVideoElementReadyForCapture({ videoWidth: 640, videoHeight: 480, readyState: 1, paused: false, ended: false }),
      false
    );
    assert.equal(
      isVideoElementReadyForCapture({ videoWidth: 640, videoHeight: 480, readyState: 2, paused: true, ended: false }),
      false
    );
    assert.equal(
      isVideoElementReadyForCapture({ videoWidth: 640, videoHeight: 480, readyState: 2, paused: false, ended: true }),
      false
    );
    assert.equal(
      isVideoElementReadyForCapture({ videoWidth: 640, videoHeight: 480, readyState: 2, paused: false, ended: false }),
      true
    );
  });

  it("hasLiveVideoTrack detects active vs ended tracks", () => {
    assert.equal(hasLiveVideoTrack(null), false);
    assert.equal(hasLiveVideoTrack({ getVideoTracks: () => [] }), false);
    assert.equal(hasLiveVideoTrack({ getVideoTracks: () => [{ readyState: "ended" }] }), false);
    assert.equal(hasLiveVideoTrack({ getVideoTracks: () => [{ readyState: "live" }] }), true);
  });

  it("resolveActualFacingMode trusts track getSettings().facingMode over requestedMode", () => {
    const streamReportingUser = {
      getVideoTracks: () => [{ getSettings: () => ({ facingMode: "user" }) }],
    };
    assert.equal(resolveActualFacingMode(streamReportingUser, "environment"), "user");

    const streamReportingEnv = {
      getVideoTracks: () => [{ getSettings: () => ({ facingMode: "environment" }) }],
    };
    assert.equal(resolveActualFacingMode(streamReportingEnv, "environment"), "environment");

    const streamWithoutFacing = {
      getVideoTracks: () => [{ getSettings: () => ({}) }],
    };
    assert.equal(resolveActualFacingMode(streamWithoutFacing, "environment"), "environment");
  });

  it("mapCameraError maps MediaDevices errors cleanly", () => {
    assert.match(mapCameraError({ name: "NotAllowedError" }), /permission was denied/i);
    assert.match(mapCameraError({ name: "NotFoundError" }), /no camera device/i);
    assert.match(mapCameraError({ name: "NotReadableError" }), /another application/i);
    assert.match(mapCameraError({ name: "OverconstrainedError" }), /not supported/i);
    assert.equal(mapCameraError(new Error("Custom error")), "Custom error");
  });
});
