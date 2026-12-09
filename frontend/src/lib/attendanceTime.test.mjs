import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { unlinkSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { tmpdir } from "node:os";
import { join } from "node:path";

const tmpOut = join(tmpdir(), `attendanceTime.test.${Date.now()}.mjs`);
buildSync({
  entryPoints: [new URL("./attendanceTime.ts", import.meta.url).pathname],
  bundle: true,
  format: "esm",
  platform: "node",
  outfile: tmpOut,
});

const { formatLocalAttendanceTime, getAttendanceElapsedMilliseconds } = await import(
  pathToFileURL(tmpOut).href
);

try {
  unlinkSync(tmpOut);
} catch {
  // Ignore cleanup errors if the temporary module is already removed.
}

describe("attendance time display", () => {
  it("formats server timestamps in the browser's local timezone", () => {
    assert.equal(
      formatLocalAttendanceTime("2026-12-09T06:56:38.523Z"),
      "12:26 PM",
    );
  });

  it("calculates elapsed time from the server timestamp, not its UTC clock text", () => {
    const now = Date.parse("2026-12-09T06:57:21.000Z");
    const elapsed = getAttendanceElapsedMilliseconds(
      "2026-12-09T06:56:38.523Z",
      null,
      now,
    );
    assert.equal(Math.floor(elapsed / 1000), 42);
  });

  it("preserves local time-only handling for legacy rows and overnight shifts", () => {
    const now = new Date(2026, 11, 9, 7, 0).getTime();
    assert.equal(
      getAttendanceElapsedMilliseconds("06:56", null, now),
      4 * 60 * 1000,
    );
    assert.equal(
      getAttendanceElapsedMilliseconds("22:00", "06:00", now),
      8 * 60 * 60 * 1000,
    );
  });
});
