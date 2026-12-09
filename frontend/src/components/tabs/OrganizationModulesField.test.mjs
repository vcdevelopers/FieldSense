import { after, it } from "node:test";
import assert from "node:assert/strict";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { buildSync } from "esbuild";
import { unlinkSync } from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";

const file = fileURLToPath(new URL(`./.OrganizationModulesField.test.${process.pid}.mjs`, import.meta.url));
after(() => unlinkSync(file));
buildSync({
  entryPoints: [fileURLToPath(new URL("./OrganizationModulesField.tsx", import.meta.url))],
  outfile: file, format: "esm", jsx: "automatic",
});
const { OrganizationModulesField } = await import(pathToFileURL(file).href);

it("offers the required module controls and preserves unrelated enabled modules on edit", () => {
  const options = ["Sales Executive", "Inventory Management"];
  const enabled = ["Reports", "sales_executive"];
  const changes = [];
  const props = { options, enabled, onChange: value => changes.push(value) };
  const markup = renderToStaticMarkup(React.createElement(OrganizationModulesField, props));
  assert.match(markup, /checked=""\s*\/>Sales Executive/);
  assert.match(markup, /class="rounded border-input"\/>Inventory Management/);

  const labels = OrganizationModulesField(props).props.children[1].props.children;
  labels[0].props.children[0].props.onChange({ currentTarget: { checked: false } });
  labels[1].props.children[0].props.onChange({ currentTarget: { checked: true } });
  assert.deepEqual(changes, [["Reports"], ["Reports", "sales_executive", "Inventory Management"]]);
});
