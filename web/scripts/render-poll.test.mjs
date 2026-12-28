import test from "node:test";
import assert from "node:assert/strict";
import ts from "typescript";
import {readFileSync} from "node:fs";

const source = readFileSync(new URL("../src/lib/renderPoll.ts",import.meta.url),"utf8");
const js = ts.transpile(source,{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022});
const {pollRender, terminal} = await import("data:text/javascript;base64,"+Buffer.from(js).toString("base64"));

for (const status of [401,403,404,410]) {
  test("stop polling on " + status,async () => {
    assert.ok(terminal({status}));
    let calls=0, job={status:"queued"};
    while (job.status==="queued" && calls<3) {
      job=await pollRender(job,async () => { calls++; throw {status}; });
    }
    assert.equal(calls,1);
    assert.equal(job.status,"failed");
  });
}
test("transient retries respect the original deadline",async () => {
  const job = await pollRender({status:"generating"},async () => {throw {status:503};});
  assert.equal(job.status,"generating");
  assert.equal((await pollRender({...job,pollStart:0}, () => assert.fail("expired"))).status,"failed");
});
