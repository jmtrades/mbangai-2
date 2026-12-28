// Run from web/ with node scripts/v11-cards.test.mjs.
import {build} from "esbuild";
import {spawnSync} from "node:child_process";
import assert from "node:assert/strict";

const suite = await build({
  stdin: {resolveDir:process.cwd(), loader:"tsx", contents:`
    import assert from "node:assert/strict";
    import {renderToStaticMarkup as render} from "react-dom/server";
    import {ExTableCard, ExConnectCard} from "./src/components/ExecCards";
    import {ScalingPlanCard, ScalingForm} from "./src/components/AgentPlus";
    import {Inline} from "./src/components/agent";

    const cols = ["When", "Channel", "Message"];
    const values = ["Day 1", "EMAIL", "DEMO invitation"];
    for (const c of [
      {cols, rows: [values]},
      {cols: cols.map(k => [k.toLowerCase(), k]), rows: [{when:values[0], channel:values[1], message:values[2]}]}
    ]) {
      const html = render(<ExTableCard c={c}/>);
      for (const word of [...cols,...values]) assert.ok(html.includes(">" + word + "<"), word);
    }
    const label = "Booking calendar id (optional)";
    const form = render(<ExConnectCard c={{can_edit:true, area:{id:"demo", fields:[{id:"calendar", label}], standing:{}, gated_ops:[]}}}/>);
    assert.ok(form.includes(label) && !form.includes("(optional) (optional)"));
    const plan = {tied_constraints:["close","calls"], levers:[], weeks:[], mistake:"DEMO",
                  constraint:{label:"Close", from:20, to:25, unit:"%", uplift:3750}};
    const result = render(<ScalingPlanCard c={{plan}}/>);
    for (const word of ["Mistake to avoid", "Planning targets, not promises", "Top tied constraints", "3,750"]) {
      assert.equal(result.split(word).length, 2, word);
    }
    assert.match(render(<ScalingForm c={{}} submittedBefore/>), /Numbers submitted/);
    const href = "https://example.invalid/demo";
    const title = "DEMO research (overview) ".repeat(5);
    const link = render(<Inline text={"[" + title + "](" + href + ")"}/>);
    assert.ok(link.includes('href="' + href + '"') && link.includes(title) && !link.includes("]("));
  `},
  alias:{"@":process.cwd()+"/src"}, bundle:true, write:false, platform:"node", format:"cjs",
  jsx:"automatic", define:{"import.meta.env":"{}"}
});
const run = spawnSync(process.execPath, ["-"], {input:suite.outputFiles[0].text, encoding:"utf8"});
assert.equal(run.status, 0, run.stderr.slice(-1200));
