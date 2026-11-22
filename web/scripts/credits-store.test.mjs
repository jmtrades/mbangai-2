// P1-7 (fix-all 81b79317): every balance display reads ONE store, so a charge shows the same number everywhere (header pill, chat-page
// pill, "Your balance" under a cost line, the Credits page). P2-8: a role without the "usage" feature never fetches /api/credits.
// Run: node --test web/scripts/credits-store.test.mjs (Node strips the TypeScript types itself). tests/test_cm_p1_7_credit_store.py runs it.
import test from "node:test";
import assert from "node:assert/strict";
import { createCreditStore } from "../src/lib/creditStore.ts";

function server(balance) {
  const s = { balance, calls: 0 };
  s.fetch = async () => { s.calls++; await new Promise((r) => setTimeout(r, 5)); return { charged: true, balance: s.balance }; };
  return s;
}
/** A balance element on screen: it shows whatever the store last told it. */
function display(store) { const el = { text: "" }; store.subscribe((c) => { el.text = c ? String(c.balance) : ""; }); return el; }

test("a mocked charge event updates every balance element to the same number", async () => {
  const api = server(1000);
  const store = createCreditStore(api.fetch);
  const els = { headerPill: display(store), chatPill: display(store), costLine: display(store), creditsPage: display(store) };
  store.setAllowed(true);
  await store.refresh();
  for (const [k, el] of Object.entries(els)) assert.equal(el.text, "1000", k);
  api.balance = 988;                                                  // the turn was charged 12 credits server-side
  assert.equal(store.noteEvent({ t: "done", status: "done", credits: 12 }), true);
  await new Promise((r) => setTimeout(r, 40));                        // nothing else is called: the event alone refetches
  for (const [k, el] of Object.entries(els)) assert.equal(el.text, "988", k);
  assert.equal(store.get().balance, 988);
});

test("only a done event that carries credits refetches", async () => {
  const api = server(500);
  const store = createCreditStore(api.fetch);
  display(store); store.setAllowed(true); await store.refresh();
  const n = api.calls;
  assert.equal(store.noteEvent({ t: "delta", text: "hi" }), false);
  assert.equal(store.noteEvent({ t: "done", status: "done" }), false);
  assert.equal(store.noteEvent(null), false);
  assert.equal(api.calls, n);
  assert.equal(store.noteEvent({ t: "done", credits: 0 }), true);      // a free turn still says what it cost: refetch
  await store.refresh();
  assert.ok(api.calls > n);
});

test("parallel refreshes are coalesced: one request in flight, one more queued", async () => {
  const api = server(10);
  const store = createCreditStore(api.fetch);
  display(store); store.setAllowed(true);
  await Promise.all([store.refresh(), store.refresh(), store.refresh(), store.refresh()]);
  assert.ok(api.calls <= 2, `calls ${api.calls}`);
});

test("P2-8: without the usage feature nothing is fetched and nothing is shown", async () => {
  const api = server(77);
  const store = createCreditStore(api.fetch);
  const el = display(store);
  await store.refresh(); store.noteEvent({ t: "done", credits: 5 }); await store.ensure();
  assert.equal(api.calls, 0);
  assert.equal(el.text, "");
  assert.equal(store.get(), null);
  store.setAllowed(true); await store.refresh();
  assert.equal(el.text, "77");
  store.setAllowed(false);                                             // signed out / switched to a team login: the number goes
  assert.equal(el.text, ""); assert.equal(store.get(), null);
});
