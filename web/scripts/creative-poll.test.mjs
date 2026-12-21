import assert from "node:assert/strict";
import test from "node:test";
import { activeCreative, checkCreatives, mergeCreativeQueue, generatedMediaLabel, renderMessage, renderWallet } from "../src/lib/creativePoll.ts";

const queued = (id = "DEMO-1") => ({ id, status: "queued", kind: "video" });
const signal = new AbortController().signal;
const fail = async (status = 502) => { throw Object.assign(new Error("private provider detail"), { status }); };

for (const code of [401, 403, 404, 410]) {
  test(`HTTP ${code} stops polling after one read without claiming a refund`, async () => {
    let job = queued(), reads = 0;
    for (let i = 0; i < 14; ++i) {
      const batch = await checkCreatives([job], () => { reads++; return fail(code); }, signal);
      job = batch.get(job) ?? job;
    }
    assert.equal(reads, 1);
    assert.equal(job.status, "unconfirmed");
    assert.match(job.message, /before starting another one/);
    assert.doesNotMatch(job.message, /private|refund|charged|delivered/i);
  });
}

test("a missing status stays isolated from another completed ad and duplicate cards share a read", async () => {
  const a = queued(), b = queued("DEMO-2"), duplicate = { ...a };
  const reads = [];
  const updates = await checkCreatives([a, b, duplicate, queued(""), { ...queued(), status: "done" }], async id => {
    reads.push(id);
    return id === a.id ? fail(404) : { id, status: "done", url: "/demo.mp4" };
  }, signal);
  assert.deepEqual(reads, [a.id, b.id]);
  assert.equal(updates.size, 3);
  for (const job of [a, duplicate]) assert.equal(updates.get(job).status, "unconfirmed");
  assert.equal(updates.get(b).url, "/demo.mp4");
  assert.equal(updates.get(b).kind, "video");
  assert.equal(updates.has(queued(a.id)), false, "a replacement job is never overwritten");
});

test("three consecutive temporary failures stop reads, a valid response resets the streak", async () => {
  let job = queued();
  for (const [index, status] of [502, 503, 200, 502, 503, 429].entries()) {
    const updates = await checkCreatives([job], id => status === 200 ? { id, status: "checking" } : fail(status), signal);
    job = updates.get(job);
    assert.equal(activeCreative(job), index !== 5);
  }
  assert.equal(job.status, "unconfirmed");
});

test("a mismatched id, incomplete delivery or invalid response cannot display a file", async () => {
  let job = queued();
  for (const response of [{id:"other",status:"done",url:"/unrelated.mp4"}, {id:job.id,status:"done"}, null]) {
    job = (await checkCreatives([job], async () => response, signal)).get(job);
    assert.notEqual(job.status, "done");
    assert.equal(job.url, undefined);
  }
  assert.equal(job.status, "unconfirmed");
});

test("changing screen cancels reads and discards late results", async () => {
  const ctrl = new AbortController();
  let notify;
  const pending = checkCreatives([queued()], (id, s) => new Promise(resolve => {
    notify = () => { assert.equal(s.aborted, true); resolve({id,status:"done",url:"/demo.mp4"}); };
  }), ctrl.signal);
  ctrl.abort();
  notify();
  assert.equal((await pending).size, 0);
  assert.equal((await checkCreatives([queued()], () => assert.fail(), ctrl.signal)).size, 0);
});

test("a nonresponsive read is aborted and a permanently queued job reaches a visible stopping point", async t => {
  t.mock.timers.enable({apis:["Date","setTimeout"], now:1});
  let job = queued();
  const pending = checkCreatives([job], (_, s) => new Promise((_, reject) => {
    s.addEventListener("abort", () => reject(new Error("timeout")));
  }), signal);
  t.mock.timers.tick(15_000);
  job = (await pending).get(job);
  assert.equal(job.status, "queued");
  t.mock.timers.tick(60 * 60_000);
  let requests = 0;
  job = (await checkCreatives([job], () => {requests++;}, signal)).get(job);
  assert.equal(requests, 0);
  assert.equal(job.status, "unconfirmed");
});

test("a stale queue cannot revive a completed job or reset a sibling’s retry counter", async () => {
  const snapshot = [queued("DEMO-A"), queued("DEMO-B")];
  let current = snapshot, readsA = 0, readsB = 0;
  for (let n = 0; n < 6; n++) {
    const updates = await checkCreatives(current, id => {
      if (id === "DEMO-A") { readsA++; return { id, status: "done", url: "/edited.mp4" }; }
      readsB++; return fail(503);
    }, signal);
    current = mergeCreativeQueue(current.map(job => updates.get(job) ?? job), structuredClone(snapshot), []);
  }
  assert.equal(readsA, 1);
  assert.equal(readsB, 3);
  assert.equal(current[0].url, "/edited.mp4");
  assert.equal(current[1].status, "unconfirmed");
  assert.deepEqual(mergeCreativeQueue(current, snapshot, [current[0]]), [current[1]]);
  assert.deepEqual(mergeCreativeQueue(current, [], []), [current[1]]);
});

test("a replacement video remains a video regardless of the rendering source", () => {
  for (const kind of ["video", "presenter"]) assert.equal(generatedMediaLabel(kind), "AI video");
  assert.equal(generatedMediaLabel("image"), "AI image");
});

test("old cards never reveal upstream billing, including during a real workspace pause", () => {
  for (const status of ["needs_quote", "needs_credits", "needs_choice", "paused_for_credits"]) {
    const message = "You have 402 MBang AI credits. Check your balance.";
    assert.equal(renderMessage({ status, message }), message);
    for (const issue of ["Payment required", "Insufficient_funds", "Higgsfield credits exhausted", "HTTP 402"]) {
      assert.equal(renderMessage({ status, message: issue }), "Review the price and your MBang AI balance before continuing.");
    }
  }
  assert.equal(renderMessage({ status: "checking", stage: "Supplier funds low" }, true), "Preparing your ad…");
  assert.equal(renderMessage({ status: "failed", error: { text: "HTTP 402" } }), "This render couldn't finish. Try again later.");
});

for (const status of ["needs_choice", "needs_credits", "paused_for_credits"]) {
  test(status + " compares the saved estimate with this session's spendable credits", () => {
    const job = { status, need_credits: 402, message: "You have 20 credits. Buy more credits." };
    const current = { charged: true, available: 500 };
    const refreshed = renderWallet(job, current);
    assert.equal(refreshed.topUp, false);
    assert.match(refreshed.text, /500 MBang AI credits available now/);
    assert.doesNotMatch(refreshed.text, /20 credits|buy more/i);
    assert.equal(renderWallet(job, { ...current, available: 402 }).topUp, false);
    const low = renderWallet(job, { charged: true, available: 101, balance: 500, reserved: 399 });
    assert.equal(low.topUp, true);
    assert.match(low.text, /101 MBang AI credits/);
    for (const state of [null, {charged:false}, {charged:true, balance:500, reserved:450},
                         {charged:true, available:NaN}, {charged:true, available:0, unlimited:true}]) {
      const row = renderWallet(job, state);
      assert.equal(row.topUp, false);
      assert.doesNotMatch(row.text, /20 credits|buy more|NaN/i);
    }
    assert.equal(renderWallet({status, message:job.message}, {charged:true,available:10}).topUp, false);
    assert.equal(renderWallet({...job,status:"failed"}, current), null);
    assert.equal(job.message,"You have 20 credits. Buy more credits.");
  });
}

test("in-house progress reflects the current job and hides stale supplier messages", () => {
  const job = { source: "inhouse", kind: "video", stage: "Professional renderer offline", reason: "no_credits" };
  assert.equal(renderMessage({ ...job, status: "queued" }, true), "Waiting for a render slot.");
  assert.equal(renderMessage({ ...job, status: "generating" }, true), "Preparing your video and captions.");
  assert.equal(renderMessage({ ...job, kind: "image", status: "generating" }, true), "Fitting your copy to the layout.");
  assert.equal(renderMessage({ ...job, status: "checking" }, true), "Checking the export.");
  assert.equal(renderMessage({ ...job, status: "needs_credits", stage: "Check your MBang AI credits." }, true), "Check your MBang AI credits.");
  assert.equal(renderMessage({ source: "inhouse", status: "unconfirmed", message: "Check Your ads." }), "Check Your ads.");
});
