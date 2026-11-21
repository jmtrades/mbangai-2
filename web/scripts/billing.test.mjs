// Billing v2 B12 component maths: outcomes, the confirm steps (nothing pre-ticked), pack member price, currency default.
// Run: node --test web/scripts/billing.test.mjs (Node strips the TypeScript types itself). tests/test_billing_ui.py runs it.
import test from "node:test";
import assert from "node:assert/strict";
import * as B from "../src/lib/billing.ts";

const actions = { funnel_build: { credits: 1000, unit: "build" }, coach_answer: { credits: 25, unit: "answer" }, image: { credits: 100, unit: "image" } };

test("outcomes come before credits and round down", () => {
  assert.deepEqual(B.outcomes(38_000, actions).map((o) => o.count), [38, 1520]);
  assert.equal(B.outcomeSentence(38_000, actions), "About 38 funnel builds, or 1,520 coaching answers");
  assert.equal(B.outcomes(999, actions)[0].label, "0 funnel builds");
  assert.equal(B.outcomes(1000, actions)[0].label, "1 funnel build");
  assert.equal(B.outcomes(-50, actions)[1].count, 0);
});

test("A20: no 'About 0 ...' line; a balance below one answer says so", () => {
  assert.equal(B.outcomeSentence(250, actions), "About 10 coaching answers, or 2 images");
  assert.equal(B.outcomeSentence(10, actions), "Not enough for one coaching answer yet");
});

test("confirm tiers: preview from 100, explicit 'I understand' from 1,000", () => {
  assert.equal(B.confirmTier(99), "none");
  assert.equal(B.confirmTier(100), "preview");
  assert.equal(B.confirmTier(999), "preview");
  assert.equal(B.confirmTier(1000), "understand");
  assert.equal(B.canConfirm("understand", false), false);
  assert.equal(B.canConfirm("understand", true), true);
  assert.equal(B.canConfirm("preview", false), true);
});

test("pack member price, annual monthly equivalent, currency default", () => {
  assert.equal(B.memberPrice(19, 15, true), 16.15);
  assert.equal(B.memberPrice(19, 15, false), 19);
  assert.equal(B.monthlyEquivalent(2970), 247.5);
  assert.equal(B.defaultCurrency("GB"), "gbp");
  assert.equal(B.defaultCurrency("US"), "usd");
  assert.equal(B.defaultCurrency(null), "usd");
});

test("A21: shortfall is what's missing, never a 'balance after 0'", () => {
  assert.equal(B.shortfall(1650, 230), 1420);
  assert.equal(B.shortfall(1650, 381), 1269);
  assert.equal(B.shortfall(80, 230), 0);
  assert.equal(B.shortfall(230, 230), 0);
  assert.equal(B.shortfall(100, -10), 110);
});
