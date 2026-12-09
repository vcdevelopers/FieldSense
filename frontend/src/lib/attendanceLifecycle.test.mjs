import { describe, it } from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { unlinkSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { tmpdir } from "node:os";
import { join } from "node:path";

const tmpOut = join(tmpdir(), `attendanceLifecycle.test.${Date.now()}.mjs`);
buildSync({
  entryPoints: [new URL("./attendanceLifecycle.ts", import.meta.url).pathname],
  bundle: true,
  format: "esm",
  platform: "node",
  outfile: tmpOut,
});

const {
  clearPendingAttendanceRequest,
  readPendingAttendanceRequest,
  savePendingAttendanceRequest,
} = await import(pathToFileURL(tmpOut).href);

try {
  unlinkSync(tmpOut);
} catch {
  // Ignore cleanup errors if the temporary module is already removed.
}

function createStorage() {
  const values = new Map();
  return {
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => values.set(key, value),
    removeItem: (key) => values.delete(key),
  };
}

describe("attendance lifecycle retry storage", () => {
  it("preserves the same idempotency key and payload across retries", () => {
    const storage = createStorage();
    const request = {
      idempotencyKey: "9ee57c45-cc4c-44e1-9e3f-f58a48cf899d",
      payload: {
        idempotencyKey: "9ee57c45-cc4c-44e1-9e3f-f58a48cf899d",
        checkInPhoto: "proof",
        checkInLocationLat: 0,
      },
    };

    savePendingAttendanceRequest(storage, "employee-a", "check_in", request);

    assert.deepEqual(
      readPendingAttendanceRequest(storage, "employee-a", "check_in"),
      request
    );
    assert.equal(
      readPendingAttendanceRequest(storage, "employee-b", "check_in"),
      null
    );
  });

  it("removes a pending request after server acknowledgement", () => {
    const storage = createStorage();
    const request = {
      idempotencyKey: "9ee57c45-cc4c-44e1-9e3f-f58a48cf899d",
      payload: { checkOutPhoto: "proof" },
    };

    savePendingAttendanceRequest(storage, "employee-a", "check_out", request);
    clearPendingAttendanceRequest(storage, "employee-a", "check_out");

    assert.equal(
      readPendingAttendanceRequest(storage, "employee-a", "check_out"),
      null
    );
  });
});
