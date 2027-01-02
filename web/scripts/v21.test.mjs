import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";
import React from "react";
import { renderToStaticMarkup } from "react-dom/server";

const read = path => readFileSync(new URL("../src/" + path, import.meta.url), "utf8");
function load(source, deps = {}) {
  const mod = {};
  const js = ts.transpile(source, {module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.React, target: ts.ScriptTarget.ES2022});
  new Function("exports", "require", js)(mod, id => deps[id] ?? {});
  return mod;
}

test("Queue clips nested descriptions without leaving an open parenthesis", () => {
  const {clipWords} = load(read("lib/format.ts"));
  for (const subject of ["Draft (new customers in town) to review", "Weekly follow-up (quotes (first visit) and bookings) in review", "Campaign (urgent) plan (review copies before launch)"]) {
    for (let n = 4; n < subject.length; n++) {
      const result = clipWords(subject, n);
      assert.ok(result.length <= n);
      assert.equal(result.split("(").length, result.split(")").length, result);
    }
  }
});

test("Report dates, unknown metrics and historic rate reasons are readable", () => {
  const {metricWords} = load(read("components/OpsKit.tsx").split("\n").find(s => s.startsWith("export const metricWords")));
  assert.equal(metricWords("today.ad_spend"), "Today ad spend");
  assert.equal(metricWords("week_to_date.book_rate"), "Week-to-date book rate");
  for (const reason of ["numerator has no record", "denominator has no record", "denominator is zero (calls): nothing to measure against"])
    assert.match(metricWords(reason), /Not enough data/);
});

test("Client memory uses the selected workspace and includes every commercial field", () => {
  const client = read("views/MyClients.tsx");
  for (const field of ["budget", "price", "channel", "location", "tools"]) assert.ok(client.includes('["' + field + '",'));
  assert.match(read("views/Agent.tsx"), /MemoryClient.Provider value=\{loadingClient \? null : forClient\}/);
  const extras = read("components/AgentExtras.tsx");
  assert.match(extras, /client_id=.*encodeURIComponent\(client\)/);
  assert.match(extras, /memory\?client=/);
  assert.match(read("views/Memory.tsx"), /loading && !rules/);
});

test("A failed or incomplete memory response always leaves loading and enables retry", async () => {
  for (const failure of [false, true]) {
    let state;
    const hooks = {useRef: () => ({current: null}), useState: v => [v, next => { state = next; }],
      useEffect: () => {}, useCallback: fn => fn};
    const {useRead} = load(read("lib/useRead.ts"), {react: hooks, "./api": {timeLimit: promise => promise}});
    let attempt = 0;
    const request = useRead(async () => {
      if (++attempt > 1) return [];
      if (failure) throw new Error("timeout");
      return undefined;
    }, []);
    await request.reload();
    assert.equal(state.loading, false);
    assert.ok(state.error);
    await request.reload();
    assert.deepEqual(state, {data: [], loading: false});
  }
});

test("Ads prefill scopes and cancels previous reads", () => {
  const code = read("views/AdsOps.tsx");
  assert.match(code, /ads_brief\?client=.*encodeURIComponent\(activeClient\)/);
  assert.match(code, /task.abort\(\)/);
  assert.match(code, /onClient=\{setActiveClient\}/);
});

test("Word counts without an attachment label have no separator", () => {
  const src = read("components/AgentExtras.tsx");
  const fragment = src.match(/\{x\.label \|\| \(x\.words .*? : null\)\}/)[0];
  const {Chip} = load("import * as React from \"react\"; export const Chip = ({x}) => <span>" + fragment + "</span>", {react: React});
  assert.match(renderToStaticMarkup(React.createElement(Chip, {x: {words: 32}})), />32 words</);
});

test("CRM shows internal-only permission text instead of the generic send toggle", () => {
  const src = read("components/ExecCards.tsx");
  assert.match(src, /ghl_full" \? "your CRM"/);
  assert.match(src, /ghl_full" \? <p>Standing permission can cover internal CRM changes only/);
});

test("Saved chat prose keeps links and removes internal report labels", async () => {
  const {assistantProse} = await import("../src/lib/scrub.ts");
  assert.equal(assistantProse("Built-in version (no AI used, no credits)"), "Draft · no credits used");
  const link = "https://mbangai.com/s/template-preview/watch";
  const text = assistantProse("Built-in version for cl_03adfe4931. Today.ad_spend week_to_date.leads. The numerator has no record. abc1234ftb:4-14 " + link);
  assert.ok(text.includes(link));
  assert.doesNotMatch(text, /built-in version|cl_|today\.|week_to_date|numerator|abc1234ftb/i);
  assert.match(assistantProse("today.ad_spend"), /Today ad spend/);
  const script = assistantProse("Loom Script (45 seconds – 108 words)\nHi, it's [Your Name] from here in York.");
  assert.match(script, /reaching out from here in York/);
  assert.doesNotMatch(script, /Script|words|\[Your Name\]/);
});
