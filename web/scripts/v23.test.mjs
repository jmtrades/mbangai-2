import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import ts from "typescript";
import {assistantProse} from "../src/lib/scrub.ts";

const read = path => readFileSync(new URL("../src/" + path, import.meta.url), "utf8");
const agent = read("views/Agent.tsx");

test("old transcript blocks, offer schema and slide instructions disappear without losing adjacent copy", () => {
  const source = 'Opening\n- Approved terms (price_status: approved): {"price": 100}\n- outcomes.grand: unsure\n- one cta: FIX\n'
    + "**Sources (owner view)**\n- transcript\nprivate line\n\n## Close\nNotes: Use proof placeholder as instructed.\nBook a call.";
  const clean = assistantProse(source);
  assert.match(clean, /Opening/);
  assert.match(clean, /Book a call/);
  assert.doesNotMatch(clean, /transcript|private|price_status|\{|outcomes\.|FIX|placeholder/i);
});

test("contact slots are cleaned but real links survive", () => {
  for (const slot of ["Phone", "Phone Number", "Clinic Link", "Practice Link", "Reschedule Link"]) {
    assert.doesNotMatch(assistantProse("Use [" + slot + "] today."), /\[/);
    const link = "[" + slot + "](https://example.org/contact)";
    assert.equal(assistantProse(link), link);
  }
});

test("foreground recovery works with heartbeats but no done event, then disposes every timer", async () => {
  const body = agent.slice(agent.indexOf("function apply("), agent.indexOf("  const load = React.useCallback", agent.indexOf("function useThread("))) +
    "return { attach, stop }; }";
  const js = ts.transpile(body, {target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS});
  const timers = new Map(), listeners = new Set();
  let seq = 0, reads = 0, done = 0, stream, message = {id: 5, meta: {}, text: ""};
  const window = {
    setTimeout(fn, ms) { timers.set(++seq, {fn, ms}); return seq; },
    clearTimeout(id) { timers.delete(id); },
  };
  const document = {
    hidden: false, visibilityState: "visible",
    addEventListener(_, fn) { listeners.add(fn); }, removeEventListener(_, fn) { listeners.delete(fn); },
  };
  class EventSource {
    constructor() { stream = this; }
    addEventListener(name, callback) { this[name] = callback; }
    close() { this.closed = true; }
  }
  const React = {
    useRef: current => ({current}), useCallback: fn => fn,
    useState: value => [value, f => { if (typeof f === "function") message = f([message])[0]; }],
  };
  const env = {React, window, document, EventSource, A: "/chat", noteCreditEvent: () => true, timeLimit: p => p,
    api: async () => (++reads === 1 ? {text: "lagging", meta: {status: "running"}} : {text: "Finished", meta: {status: "done"}})};
  const hook = new Function(...Object.keys(env), js + ";return useThread;")(...Object.values(env));
  hook(3, () => done++).attach(3, 5);
  for (let i = 0; i < 2; ++i) {
    stream.heartbeat();
    const [id, timer] = [...timers].find(([,t]) => t.ms >= 3000 && t.ms <= 4000);
    timers.delete(id);
    await timer.fn();
    assert.equal(message.text, i ? "Finished" : "");
  }
  assert.equal(done, 1);
  assert.equal(stream.closed, true);
  assert.equal(timers.size + listeners.size, 0);
  assert.match(read("lib/api.ts"), /cache: .*messages.*"no-store"/);
});

test("memory and chat present durable details, a single build and one completion time", () => {
  assert.match(read("components/AgentExtras.tsx"), /durable=true/);
  assert.match(agent, /const shown = open \?\? false/);
  assert.match(agent, /visibleSteps.*coach/);
  assert.match(agent, /!inline && <Act onClick=\{toggle\}/);
  assert.equal(agent.match(/Answered in /g).length, 1);
  assert.doesNotMatch(agent, /Shimmer text=.*status.*"Working"/);
  const md = read("components/agent.tsx");
  assert.match(md, /<blockquote/);
  const sizes = md.match(/b.level === 1 \? "text-\[(\d+)px\]" : b.level === 2 \? "text-\[(\d+)px\]" : b.level === 3 \? "text-\[(\d+)px\]"/);
  assert.ok(+sizes[1] > +sizes[2] && +sizes[2] > +sizes[3]);
});

test("the offer filter preserves report data and removes embedded pricing internals", () => {
  const data = '{"refunds":0,"sales":2}';
  assert.equal(assistantProse(data), data);
  const cleaned = assistantProse('Review {"price_status":"approved","display":"£500"} before launch.');
  assert.doesNotMatch(cleaned, /price_status|display|[{}]/);
  assert.match(cleaned, /before launch/);
});
