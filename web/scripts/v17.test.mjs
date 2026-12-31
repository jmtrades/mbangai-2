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

test("unsupported outcomes leave grammatical sentences and CSV measurements remain", () => {
  for (const [raw, expected] of [
    ["This will return 3-5x your investment.", "This will help you measure the return on your spend."],
    ["Our system returns 3–5x on ad spend.", "Our system helps you measure the return on your spend."],
    ["You'll be pain free within 12 weeks.", "You'll work toward progress you can track."],
    ["You will be [a result you can prove].", "You will work toward progress you can track."],
    ["Get 37% more bookings.", "Get a simpler path from enquiry to booking."],
    ["Hit an extra £10k/month in revenue.", "Track changes in revenue."],
    ["Our CSV shows 6.25x ROAS.", "Our CSV shows 6.25x ROAS."],
  ]) assert.equal(assistantProse(raw), expected);
});

test("missing names and locations remove the whole introduction without damaging links", () => {
  const link = "[Open the preview](/s/abc)";
  for (const intro of ["Hi [Clinic Owner's First Name], it’s [Your Name] from [Your Company].",
    "This is [First Name],", "I'm [Your Name / Company]!"]) {
    assert.equal(assistantProse(intro + " We help practices in [your city] get bookings. " + link), "We help practices get bookings. " + link);
  }
  assert.equal(assistantProse("It's [Your Name]"), "");
});

test("standard drafts and example labels read naturally", () => {
  assert.equal(assistantProse("Use a template for your emails."), "Use an example for your emails.");
  assert.equal(assistantProse("A template for emails"), "An example for emails");
  assert.equal(assistantProse("Template: Discovery call script"), "Example: Discovery call script");
  assert.equal(assistantProse("Templates for outreach"), "Examples for outreach");
  assert.equal(assistantProse("This is the built-in template, not an AI draft"), "Standard draft (no credits used)");
  assert.match(assistantProse("Here is a first message for Jane, from the built-in template, not AI (AI is paused):"), /as a standard draft \(no credits used\)/);
});

test("Diagnostic starts from the workspace currency and honours explicit symbols", () => {
  const source = src("views/Diagnostic.tsx");
  const fn = source.match(/^const diagnosticCurrency = .+$/m)[0];
  const currency = new Function(ts.transpile(fn, {target:ts.ScriptTarget.ES2021}) + ";return diagnosticCurrency")();
  for (const [key, value] of [["GBP","£"], ["EUR","€"], ["£","£"], ["USD","$"], [undefined,"$"]]) {
    assert.equal(currency(key), value);
  }
  assert.match(source, /diagnosticCurrency\(me.currency\)/);
  assert.match(source, /diagnosticCurrency\(input.currency \|\| currency\)/);
});
