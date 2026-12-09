import { after, describe, it } from "node:test";
import assert from "node:assert/strict";
import { buildSync } from "esbuild";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const folder = mkdtempSync(join(tmpdir(), "fieldsense-report-test-"));
after(() => rmSync(folder, { recursive: true, force: true }));
const file = join(folder, "report.mjs");
buildSync({ entryPoints: [fileURLToPath(new URL("./scopedReport.ts", import.meta.url))], outfile: file, format: "esm" });
const { fetchScopedReport } = await import(pathToFileURL(file).href);

describe("scoped report data", () => {
  it("preserves server-authorized subordinate rows and uses the selected employee UUID", async (t) => {
    const signal = new AbortController().signal;
    const subordinate = { employee: "Other employee name", empId: "ACC0003", target: 1000 };
    const manager = { employee: "Manager name", empId: "ACC0002", target: 0 };
    const summary = [{ label: "Target", value: "1000" }];
    const mock = t.mock.method(globalThis, "fetch", async (url, options) => {
      const parsed = new URL(url, "https://fieldsense.example.test");
      assert.equal(parsed.pathname, "/api/ops/reports/");
      assert.equal(parsed.searchParams.get("employee"), "employee-uuid-42");
      assert.equal(options.signal, signal);
      return Response.json({ data: [subordinate, manager], summary });
    });
    assert.deepEqual(await fetchScopedReport({
      module: "sales-executive", employee: "employee-uuid-42",
    }, signal), { data: [subordinate, manager], summary });
    assert.equal(mock.mock.callCount(), 1);
  });

  it("surfaces permission denial instead of presenting it as a report", async (t) => {
    t.mock.method(globalThis, "fetch", async () => new Response(null, { status: 403 }));
    await assert.rejects(fetchScopedReport({ module: "inventory" }, new AbortController().signal), {
      message: "Your account cannot view this report.",
    });
  });
});
