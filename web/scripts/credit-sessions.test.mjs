import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { stripTypeScriptTypes } from "node:module";
import test from "node:test";
import { createCreditStore } from "../src/lib/creditStore.ts";

const source = readFileSync(new URL("../src/lib/api.ts", import.meta.url), "utf8");
const js = stripTypeScriptTypes(source, { mode: "transform" });
const { api, send, sendOnce, sessionSignal, creditSignal, costConfirm, endWorkspaceRequests } =
  await import("data:text/javascript;base64," + Buffer.from(js).toString("base64"));

function deferred() {
  let resolve, reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}
function storeFixture() {
  const pending = [], seen = [];
  const store = createCreditStore(() => {
    const req = deferred();
    pending.push(req);
    return req.promise;
  });
  store.subscribe((v) => seen.push(v));
  store.setAllowed(true);
  return { pending, seen, store };
}
test("a page, header and chat joining the same read cause no second fetch", async () => {
  const { pending, seen, store } = storeFixture();
  const reads = [store.ensure(), store.ensure(), store.ensure()];
  pending[0].resolve(110);
  await Promise.all(reads);
  assert.equal(pending.length, 1);
  assert.deepEqual(seen, [110]);
});
test("an actual charge mid-read still requests one new statement", async () => {
  const { pending, seen, store } = storeFixture();
  const settled = store.ensure();
  store.noteEvent({ t: "done", credits: 2 });
  store.noteEvent({ t: "done", credits: 3 });
  pending[0].resolve(510);
  await new Promise((res) => setImmediate(res));
  assert.equal(pending.length, 2);
  pending[1].resolve(505);
  await settled;
  assert.deepEqual(seen, [510, 505]);
});
for (const outcome of ["success", "error"]) {
  test("a late " + outcome + " from A cannot replace B or queue an extra fetch", async () => {
    const { pending, seen, store } = storeFixture();
    const a = store.refresh();
    store.setAllowed(false);
    store.setAllowed(true);
    const b = store.ensure();
    assert.equal(pending.length, 2);
    pending[1].resolve(71);
    await b;
    if (outcome === "success") pending[0].resolve(971);
    else pending[0].reject(new Error("lost connection"));
    await a;
    assert.deepEqual(seen, [null, 71]);
    assert.equal(pending.length, 2);
    assert.equal(store.get(), 71);
  });
}

function reply(status, body) {
  const r = Response.json(body, { status, headers: { "X-Credits": "out" } });
  Object.defineProperty(r, "url", { value: "https://example.invalid/api/credits" });
  return r;
}
for (const status of [200, 401, 402]) {
  test("an old HTTP " + status + " cannot set a banner, sign out B or deliver A's data", async (t) => {
    let losses = 0;
    const remove = sessionSignal.sub(() => losses++);
    t.after(remove);
    const pending = deferred();
    t.mock.method(globalThis, "fetch", () => pending.promise);
    const reading = api("/api/credits");
    const update = send("PATCH", "/api/settings", { brand: "DEMO" });
    endWorkspaceRequests();
    creditSignal.set("low");
    pending.resolve(reply(status, { code: "out_of_credits", balance: 811 }));
    for (const result of [reading, update])
      await assert.rejects(result, (e) => e.status === 401 && !e.body);
    assert.equal(losses, 0);
    assert.equal(creditSignal.get(), "low");
    endWorkspaceRequests();
  });
}
test("a confirmation opened in A never posts under B", async (t) => {
  const confirm = deferred(), opened = deferred();
  costConfirm.set(() => { opened.resolve(); return confirm.promise; });
  t.after(() => costConfirm.set(null));
  const fetch = t.mock.method(globalThis, "fetch", async () => reply(409, { code: "confirm_cost", credits: 150 }));
  const sent = api("/api/generate", { text: "DEMO" });
  await opened.promise;
  endWorkspaceRequests();
  confirm.resolve(true);
  await assert.rejects(sent, (e) => e.status === 401);
  assert.equal(fetch.mock.callCount(), 1);
});
test("a retried message cannot cross a session boundary", async (t) => {
  const fetch = t.mock.method(globalThis, "fetch", async () => { throw new Error("offline"); });
  const sent = sendOnce("/api/messages", { client_id: "DEMO-01" }, endWorkspaceRequests);
  await assert.rejects(sent, (e) => e.status === 401);
  assert.equal(fetch.mock.callCount(), 1);
});
test("a failed header read is shared with a page that mounts later until manual retry", async () => {
  const { pending, seen, store } = storeFixture();
  const joined = store.ensure();
  pending[0].reject(new Error("unavailable"));
  await joined;
  const page = store.ensure();
  assert.equal(pending.length, 1);
  await page;
  assert.equal(store.get(), null);
  const retry = store.ensure(0);
  assert.equal(pending.length, 2);
  pending[1].resolve(212);
  await retry;
  assert.deepEqual(seen, [null, 212]);
});

for (const confirmFirst of [false, true]) {
  test("an unavailable quote never auto-resends " + (confirmFirst ? "after confirmation" : "before confirmation"), async (t) => {
    const sent = [];
    let dialogs = 0, retries = 0;
    costConfirm.set(async () => { dialogs++; return true; });
    t.after(() => costConfirm.set(null));
    t.mock.method(globalThis, "fetch", async (_url, options) => {
      const headers = new Headers(options.headers);
      sent.push(headers.get("X-Confirm-Credits"));
      if (confirmFirst && sent.length === 1) return reply(409, {code: "confirm_cost", credits: 160});
      return Response.json({code: "price_unavailable", detail: "We couldn't check the credit cost."}, {status: 503});
    });
    const request = sendOnce("/api/assistant/agent/threads", {client_id: "DEMO-quote", text: "DEMO"}, () => {
      retries++;
      throw new Error("Unexpected automatic retry");
    });
    await assert.rejects(request, (e) => e.status === 503 && e.body?.code === "price_unavailable");
    assert.equal(retries, 0);
    assert.equal(dialogs, Number(confirmFirst));
    assert.deepEqual(sent, confirmFirst ? [null, "160"] : [null]);
  });
}
