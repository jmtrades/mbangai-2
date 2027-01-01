import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import * as scrub from "../src/lib/scrub.ts";
import ts from "typescript";

const source = name => readFileSync(new URL("../src/components/" + name + ".tsx", import.meta.url), "utf8");
const code = ts.transpile(source("agent"), {
  jsx: ts.JsxEmit.React, target: ts.ScriptTarget.ES2021, module: ts.ModuleKind.CommonJS,
});
const deps = {react: React, "@/lib/scrub": scrub, "@/lib/utils": {cn: () => ""},
  "@/components/ui": {NeutralContext: React.createContext(true), useStaffSources: () => false}};
const agent = {};
new Function("exports", "require", code)(agent, key => deps[key] ?? {});

test("spaced numbered hooks render as a single ordered list", () => {
  const html = renderToStaticMarkup(React.createElement(agent.Md, {text: "1. One\n\n2. Two\n\n3. Three"}));
  assert.equal(html.match(/<ol\b/g)?.length, 1);
  assert.equal(html.match(/<li\b/g)?.length, 3);
});

test("old slide cues stay out of input requests", () => {
  const text = "_(add 0:00 - open with high energy)_\n_(add 0:05 – slow your pace)_\n_(add event date)_";
  assert.deepEqual(agent.gapItems(text), ["event date"]);
  const html = renderToStaticMarkup(React.createElement(agent.NeedsInput, {items: ["0:05 - slow your pace"]}));
  assert.equal(html, "");
});

test("report labels handle stored periods and missing data", () => {
  const line = source("OpsKit").split("\n").find(s => s.startsWith("export const metricWords"));
  const mod = {};
  new Function("exports", ts.transpile(line, {module: ts.ModuleKind.CommonJS}))(mod);
  for (const [input, expected] of [
    ["month_to_date.ad_spend", "Month-to-date ad spend"],
    ["rolling_90d.cash_per_client", "90-day cash per client"],
    ["no ad_spend record in month_to_date", "No ad spend recorded for this month"],
    ["no booked_calls record in rolling_90d", "No booked calls recorded in the last 90 days"],
  ]) assert.equal(mod.metricWords(input), expected);
});

test("standalone queue formatter keeps the product name and acronym intact", () => {
  const src = readFileSync(new URL("../src/lib/format.ts", import.meta.url), "utf8");
  const mod = {};
  new Function("exports", ts.transpile(src, {module: ts.ModuleKind.CommonJS}))(mod);
  assert.equal(mod.AGENT.mbang_ai, "MBang AI");
  assert.equal(mod.agentName("mbang_ai"), "MBang AI");
});
