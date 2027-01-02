import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {assistantProse} from "../src/lib/scrub.ts";

test("remove reference holes without dropping the next sentence", () => {
  for (const prep of ["on", "in", "at", "for", "to", "from", "with"]) {
    const got = assistantProse(`This risks violating ad policies ${prep} [S1].\n1. [E2]\n- [S3]\nKeep the headline.`);
    assert.equal(got.replace(/\s+/g, " ").trim(), "This risks violating ad policies. Keep the headline.");
  }
});

test("no missing speaker or booking-link artifacts", () => {
  assert.equal(assistantProse("Hi, it's [Name] here from Acme Growth"), "Hi, reaching out from Acme Growth");
  assert.equal(assistantProse("Book directly here: [booking link]"), "Book directly on the booking page");
  assert.doesNotMatch(assistantProse("[time] [Expert] [specific result] [new times] [date] [day]"), /[[\]]/);
  assert.equal(assistantProse("[date](https://example.org/date)"), "[date](https://example.org/date)");
});

test("setup notices only show a distinct fix", () => {
  const cards = readFileSync(new URL("../src/components/ExecCards.tsx", import.meta.url), "utf8");
  const expression = cards.match(/\{(x\.error\.fix && [^{}]+?) && <p/)[1];
  const show = new Function("x", "return " + expression);
  const message = "Email is disconnected. Open Connections.";
  assert.equal(show({error: {message, fix: "open connections."}}), false);
  assert.equal(show({error: {message, fix: "Choose your provider."}}), true);
});
