import test from "node:test";
import assert from "node:assert/strict";
import { assistantProse, memberProgress } from "../src/lib/scrub.ts";

for (const clean of [assistantProse, memberProgress]) {
  test(clean.name + " repairs separators left by removed ad notes", () => {
    for (const tag of ["[cut: a claim you can't back up]", "[claim removed: unverified]", "[rewrite: offer]", "[method]"]) {
      assert.equal(clean("Show an empty pipeline. " + tag + "; Animated pipeline graphic shows deals moving."),
        "Show an empty pipeline. Animated pipeline graphic shows deals moving.");
      assert.equal(clean(tag + "; First. " + tag + " ; Next,; ; Last."), "First. Next; Last.");
      assert.equal(clean("Keep this; keep that."), "Keep this; keep that.");
    }
  });
}
