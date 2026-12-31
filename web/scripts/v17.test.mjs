import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { assistantProse } from "../src/lib/scrub.ts";
import ts from "typescript";

const src = file => readFileSync(new URL("../src/" + file, import.meta.url), "utf8");

test("no transcript tails or editing instructions in saved copy", () => {
  const text = assistantProse('Check the next step. Use verified details.\n- "…3. [2:15–4:05] Private notes');
  assert.match(text, /next step/);
  assert.doesNotMatch(text, /2:15|Private notes|verified details/);
  assert.doesNotMatch(assistantProse("Offer:** Apex Summit"), /\*\*/);
  assert.equal(assistantProse("- **Offer:** Apex Summit"), "- **Offer:** Apex Summit");
});

test("personalisation gaps leave no stranded prepositions", () => {
  const text = assistantProse("Hi [Clinic Owner's First Name], it's _(add your name)_ from _(add your company)_. We help practices in _(add your city)_ get bookings.");
  assert.match(text, /practices get bookings/);
  assert.doesNotMatch(text, /from\s*\.|owner's|_\(add/i);
});

test("Diagnostic formats money using the chosen unit", () => {
  const source = src("views/Diagnostic.tsx");
  const fn = source.match(/^const money = .+$/m)[0];
  const money = new Function(ts.transpile(fn, {target:ts.ScriptTarget.ES2021}) + ";return money")();
  assert.equal(money(30, "£"), "£30.00");
  assert.equal(money(30, "€"), "€30.00");
  assert.match(source, /money\(a.your_target, currency\)/);
});

test("workspace chosen from the link scopes drafts, objections and chat", () => {
  assert.match(src("components/ClientScope.tsx"), /get\("client"\)/);
  for (const file of ["views/Practice.tsx", "components/VslFunnelCard.tsx"]) {
    assert.match(src(file), /<ClientScope/);
    assert.match(src(file), /for_client: client/);
  }
});

test("search follows the next page and stale polling cannot leave the message running", () => {
  const view = src("views/Agent.tsx");
  assert.match(view, /p.set\("offset", String\(page.next_offset\)\)/);
  assert.match(view, /if \(\+\+reads >= 20\) stale\(\)/);
  assert.match(view, /status: ended \? "done" : "error"/);
});
