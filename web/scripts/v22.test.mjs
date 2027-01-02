import assert from "node:assert/strict";
import test from "node:test";
import {readFileSync} from "node:fs";
import ts from "typescript";
import {assistantProse} from "../src/lib/scrub.ts";

test("grounded report, arithmetic and offer language survive presentation", () => {
  const report = "We spent £950 and booked 12 calls. 3.67x ROAS. 15% of £10,000 = £1,500.";
  assert.equal(assistantProse(report), report);
  assert.equal(assistantProse("The .txt includes a summary from the .md file."), "The .txt includes a summary from the .md file.");
});

test("legacy slide labels do not leak internal codes or change destinations", () => {
  const link = "[View](https://mbangai.com/s/final_close)";
  const text = assistantProse("BIG_BELIEF (secret_2_rule1) FINAL_CLOSE [PROOF: insert a story] " + link);
  assert.ok(text.includes(link), text);
  assert.doesNotMatch(text.replace(link, ""), /_|PROOF:/);
});

test("spoken intros keep real places and avoid orphan prepositions", () => {
  for (const intro of ["Hi, it's", "Hey, this is", "Hello, I’m"]) {
    for (const name of ["[Your Name]", "[Name]", "[First Name]"]) {
      const text = assistantProse(intro + " " + name + " here in Brighton.");
      assert.match(text, /reaching out from Brighton/);
      assert.doesNotMatch(text, /here in|\[/);
    }
  }
  assert.equal(assistantProse("Hi, I'm Sam."), "Hi, I'm Sam.");
  assert.doesNotMatch(assistantProse("Hi, this is [Your Name], The reason for calling."), /Hi, The/);
  assert.equal(assistantProse("Voice note by [Your Name] explaining the visit."), "Voice note explaining the visit.");
});

test("hero rewrite, calendar links and comparison labels", () => {
  assert.match(assistantProse("Get back to pain-free running in 6 weeks"), /back to more comfortable movement/);
  for (const item of ["Calendly", "Scheduling", "Call"]) {
    assert.equal(assistantProse("Book: [" + item + " link]"), "Book: the booking page");
  }
  for (const comparison of ["GoHighLevel (GHL)", "HighLevel / GHL"]) {
    assert.equal(assistantProse(comparison), "CRM");
  }
});

// Run the real stream attachment with a scheduler that can pause animation frames.
function thread() {
  const file = readFileSync(new URL("../src/views/Agent.tsx", import.meta.url), "utf8");
  const source = file.slice(file.indexOf("function apply("), file.indexOf("  const load = React.useCallback", file.indexOf("function useThread("))) +
    "return { attach, stop }; }";
  const js = ts.transpile(source, {target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS});
  let message = {id: 4, text: "", meta: {}}, stream, reads = 0, done = 0, seq = 0;
  const timers = new Map(), frames = new Map(), listeners = new Set();
  const window = {
    requestAnimationFrame(fn) { frames.set(++seq, fn); return seq; },
    cancelAnimationFrame(id) { frames.delete(id); },
    setTimeout(fn, ms) { timers.set(++seq, {fn, ms}); return seq; },
    clearTimeout(id) { timers.delete(id); },
  };
  const document = {
    hidden: false, visibilityState: "visible",
    addEventListener(type, fn) { if (type === "visibilitychange") listeners.add(fn); },
    removeEventListener(type, fn) { if (type === "visibilitychange") listeners.delete(fn); },
  };
  const React = {
    useRef: current => ({current}), useCallback: fn => fn,
    useState: value => [value, f => { if (typeof f === "function") message = f([message])[0]; }],
  };
  class EventSource {
    constructor() { stream = this; }
    addEventListener() {}
    close() { this.closed = true; }
  }
  const env = {React, document, window, EventSource, A: "/chat", timeLimit: x => x,
    api: async path => {
      assert.equal(path, "/chat/threads/3/messages/4");
      reads++;
      return {id: 4, text: "", meta: {status: "error"}};
    }, noteCreditEvent: () => true};
  const hook = new Function(...Object.keys(env), js + ";return useThread;")(...Object.values(env));
  const live = hook(3, () => { done++; });
  live.attach(3, 4);
  return {
    change(hidden) {
      document.hidden = hidden;
      document.visibilityState = hidden ? "hidden" : "visible";
      return Promise.all([...listeners].map(fn => fn()));
    },
    delta(text) { stream.onmessage({data: JSON.stringify({t: "delta", text})}); },
    tick() { for (const [id, {fn, ms}] of timers) if (ms < 1000) { timers.delete(id); fn(); } },
    get state() { return {message, reads, done, listeners: listeners.size, timers: timers.size, frames: frames.size}; },
    stop: live.stop,
  };
}

test("hidden tab flushes without animation frames and resumes a status-only completion once", async () => {
  const t = thread();
  t.delta("First");
  await t.change(true);
  t.tick();
  assert.equal(t.state.message.text, "First");
  t.delta(" second");
  await Promise.all([t.change(false), t.change(false)]);
  assert.equal(t.state.message.text, "First second");
  assert.equal(t.state.message.meta.status, "error");
  assert.equal(t.state.reads, 1);
  assert.equal(t.state.done, 1);
  assert.equal(t.state.listeners + t.state.timers + t.state.frames, 0);
});

test("switching threads invalidates a pending focus refresh and removes timers", async () => {
  const t = thread();
  await t.change(true);
  t.delta("Pending");
  const read = t.change(false);
  t.stop();
  await read;
  assert.equal(t.state.done, 0);
  assert.equal(t.state.listeners + t.state.timers + t.state.frames, 0);
});
