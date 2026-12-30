import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import ts from "typescript";
import { assistantProse, checkLabels } from "../src/lib/scrub.ts";

const src = path => readFileSync(new URL("../src/" + path, import.meta.url), "utf8");

test("client chat and upload context survive starting and sending a new conversation", () => {
  const chat = src("views/Agent.tsx");
  assert.match(chat,/if \(!id\) setNewClient\(forClient\)/);
  assert.match(chat,/label: f.label/);
  assert.match(src("components/OpsKit.tsx"),/option key=\{c.id\} value=\{c.id\}/);
});

test("historical labels, credits and version text", () => {
  const house = "house rule (ours, not from his SOPs)";
  assert.deepEqual(checkLabels([house, house, "Quality", "Quality"]), ["Built-in quality check", "Quality"]);
  assert.doesNotMatch(assistantProse("v1 · template draft esbupucpql:545-615 on the offer's method"), /template draft|545|method/i);
  assert.doesNotMatch(src("components/SiteCard.tsx"), /Template copy|AI writing was off/i);
});

// Exercise the actual hook without a DOM. Capture its state updates and
// effect cleanup, and shorten just the timer so hangs are deterministic.
function moduleAt(path, imports) {
  const code = ts.transpileModule(src(path), {compilerOptions:{module:ts.ModuleKind.CommonJS, target:ts.ScriptTarget.ES2022}}).outputText;
  const target = {};
  new Function("exports","require",code)(target, name => imports[name]);
  return target;
}
const { timeLimit } = moduleAt("lib/api.ts", {});
for (const path of ["components/OpsKit","components/AgentExtras","views/Memory","views/Goals","views/Sales","views/Flows","views/Inbox","views/Chain"]) {
  test(path + " releases loading on error or timeout and can retry", async () => {
    const view = src(path + ".tsx");
    assert.match(view,/useRead\(/);
    assert.match(view,/ErrorBox [^>]*onRetry=/);
    let state, cleanup;
    const react = {
      useState: init => [state = init, fn => { state = typeof fn === "function" ? fn(state) : fn; }],
      useEffect: fn => {cleanup = fn();},
      useRef: current => ({current}),
      useCallback: fn => fn,
    };
    const {useRead} = moduleAt("lib/useRead.ts",{react, "./api":{timeLimit:(p,m,msg) => timeLimit(p,5,msg)}});
    let n = 0, signal;
    const {reload} = useRead(async s => {
      signal = s;
      if (++n === 1) throw Error("unavailable");
      if (n === 3) return "ok";
      return new Promise(()=>{});
    }, []);
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(state.loading,false);
    assert.match(state.error.message,/unavailable/);
    await reload();
    assert.equal(state.loading,false);
    assert.ok(state.error && signal.aborted);
    await reload();
    assert.equal(state.data,"ok");
    const pending = reload();
    cleanup();
    assert.ok(signal.aborted);
    await pending;
    assert.equal(state.data,"ok");
  });
}

test("mail merge preview and word counts use the visible copy", () => {
  const preview = assistantProse("Hi [first name],\n\n**Hook 1:** Learn to [shape clay](https://example.org/lesson) [cut: claim] (28 words)");
  assert.doesNotMatch(preview, /first name|28 words/);
  assert.match(preview, /\(4 words\)/);
  assert.equal(assistantProse("Write up to 30 words."), "Write up to 30 words.");
});

test("training labels are removed and ordinary expressions survive", () => {
  assert.doesNotMatch(assistantProse("Module 2: Hidden title\nThe course is ready"), /course|Hidden title/i);
  assert.equal(assistantProse("Of course, in due course."), "Of course, in due course.");
});
