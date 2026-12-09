import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { unlinkSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { tmpdir } from "node:os";
import { join } from "node:path";

const tmpOut = join(tmpdir(), `attendanceTracking.test.${Date.now()}.mjs`);
buildSync({
  entryPoints: [new URL("./attendanceTrackingPure.ts", import.meta.url).pathname],
  bundle: true,
  format: "esm",
  platform: "node",
  outfile: tmpOut,
});

const { haversineMeters, trackingIdentityMatches } = await import(pathToFileURL(tmpOut).href);
unlinkSync(tmpOut);

describe("attendance tracking isolation and movement", () => {
  it("partitions queued observations by account, organization and shift", () => {
    const identity = { accountId: "a", organizationId: "o", shiftId: "s" };
    assert.equal(trackingIdentityMatches({ ...identity }, identity), true);
    assert.equal(trackingIdentityMatches({ ...identity, accountId: "b" }, identity), false);
    assert.equal(trackingIdentityMatches({ ...identity, organizationId: "other" }, identity), false);
    assert.equal(trackingIdentityMatches({ ...identity, shiftId: "other" }, identity), false);
  });

  it("uses genuine coordinates for movement distance without fabrication", () => {
    const start = { latitude: 12.0000, longitude: 77.0000 };
    const end = { latitude: 12.0010, longitude: 77.0000 };
    assert.ok(haversineMeters(start, end) > 100);
  });
});
