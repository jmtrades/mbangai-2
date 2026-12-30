import test from "node:test";
import assert from "node:assert/strict";
import { assistantProse, memberProgress, neutral } from "../src/lib/scrub.ts";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { DiagnosticRate, libraryQuery, percent, slotPrompt } from "../src/lib/viewFormat.ts";
import { readFileSync } from "node:fs";

test("only server-matched spans survive the guard", () => {
  const quote = "Drop 15 lbs in 90 Days Without Giving Up Family Dinners";
  const spans = [{ start: 2, end: 2 + quote.length, text: quote }];
  assert.equal(assistantProse("🎞 " + quote + " [method]", spans).trim(), "🎞 " + quote);
  assert.equal(assistantProse("🎞 [method]", spans).trim(), "🎞");
});

test("diagnostic percentages, historical copy and interval boundaries", () => {
  const stage = { display_pct: 66.6667, rate_pct: 66.6667, benchmark: { min_pct: 70 } };
  assert.equal(renderToStaticMarkup(createElement(DiagnosticRate, { stage })), "66.7%");
  assert.equal(percent(45.0) + "%", "45%");
  assert.equal(percent(1.96, 2) + "%", "1.9%");
  assert.equal(percent(null), null);
  assert.doesNotMatch(neutral("His material gives no MBang benchmark"), /material/i);
});

test("ordinary course idioms remain intact", () => {
  for (const s of ["In due course.", "Of course, yes.", "Yes, of course.", "Over the course of the webinar.", "A course of action."]) {
    assert.equal(memberProgress(s), s);
    assert.equal(assistantProse(s), s);
  }
  assert.doesNotMatch(memberProgress("The course teaches this."), /course/);
});

test("library separates client, skill and search", () => {
  for (const key of ["client", "for_client"]) {
    const params = new URLSearchParams({ [key]: "cl_DEMO" });
    assert.deepEqual(Object.fromEntries(libraryQuery(params, "copy", "pitch & notes")),
      { collapse: "1", for_client: "cl_DEMO", skill: "copy", q: "pitch & notes" });
  }
  assert.equal(libraryQuery(new URLSearchParams(), "", "").toString(), "collapse=1&for_client=");
});

test("slot and launch allowance guidance", () => {
  assert.equal(slotPrompt("the real figure"), "Before sending, add the real figure.");
  const source = readFileSync(new URL("../src/components/LaunchGrants.tsx", import.meta.url), "utf8");
  assert.match(source, /Publish allowances/);
  assert.doesNotMatch(source, /6,?500/);
});
