// 14 Dec real-user round: the progress lines a member sees under "Working". Run: node --test web/scripts/progress.test.mjs
// (Node strips the TypeScript types itself). tests/test_realuser_replay_1214.py runs it.
import test from "node:test";
import assert from "node:assert/strict";
import { memberProgress } from "../src/lib/scrub.ts";

const BANNED = /\b(?:claude|gpt|grok|anthropic|openai|xai|lessons?|modules?|cited|citations?|sops?|gohighlevel|highlevel|ghl|haynes)\b/i;

test("the coach step never reads 'Finding the right' with the noun cut off", () => {
  const got = memberProgress("Finding the right lessons");
  assert.equal(got, "Finding what applies");
  assert.ok(!/Finding the right$/.test(got));
});

test("the two internal trace notes are plain words or gone", () => {
  const off = memberProgress("AI off: answered from the programme framework 'Pre-call nurture and show-rate stack', 2 lesson citation(s) checked at the cited line.");
  assert.equal(off, "Answered from your programme material.");
  assert.equal(memberProgress("Programme method: the answer rests on 1 method note(s); marked partial coverage (provenance: method), charged as a coach answer."), "");
});

test("no progress line a member sees names a banned word or leaves an empty bracket", () => {
  for (const s of ["Finding the right lessons", "Picking the best passages", "Check citations, claims and voice", "Pulling the playbook from the SOPs and lessons",
    "AI off: answered from the programme framework 'Outcome-based offer'.", "3 passages checked at the cited line", "Reading module 4 with Claude"]) {
    const got = memberProgress(s);
    assert.ok(!BANNED.test(got), `${s} -> ${got}`);
    assert.ok(!/\(\s*s?\s*\)/.test(got), `${s} -> ${got}`);
  }
});

test("ordinary progress lines are left as written", () => {
  for (const s of ["Understanding your question", "Writing your follow-up email", "Building your files"]) assert.equal(memberProgress(s), s);
});

test("legacy progress stays readable", () => {
  for (const label of ["Checking the programme's lessons", "Checking the programme's takeaways", "Checking the programme’s lessons more deeply"]) {
    assert.equal(memberProgress(label), "Thinking it through");
  }
  assert.equal(memberProgress("Writing the answer from the lessons"), "Writing your answer");
  assert.equal(memberProgress("Writing the answer from the"), "Writing your answer");
});
