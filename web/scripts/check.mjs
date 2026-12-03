// Build checks for the preview UI: design rules + naming rules + provenance log. Run after `vite build` (npm run check).
import { readFileSync, readdirSync, statSync, existsSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));   // not .pathname: that yields "/C:/..." on Windows
const walk = (d) => readdirSync(d).flatMap((f) => { const p = join(d, f); return statSync(p).isDirectory() ? walk(p) : [p]; });
const src = walk(join(root, "src")).filter((f) => /\.(tsx?|css)$/.test(f));
const fail = [];
const rule = (ok, msg) => { if (!ok) fail.push(msg); };

const EMOJI = /[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{1F000}-\u{1F2FF}]/u;
const GRADIENT_UTIL = /\b(?:bg-gradient-|bg-linear-|bg-radial-|from-\w+-\d|via-\w+-\d)/;
const GLOW = /(?:shadow-\[0_0_\d+px|drop-shadow-\[|blur-(?:xl|2xl|3xl)|backdrop-blur-(?:lg|xl|2xl|3xl))/;
// v5 decision 1: one shared rule (operator_ai/brand_rule.json). The product name "MBang AI" is allowed in UI code;
// the person, the "MBank" misspelling, MGO, Megalodon, outside people and course brands are not.
const BRAND_RULE = JSON.parse(readFileSync(join(root, "..", "operator_ai", "brand_rule.json"), "utf8"));
const NAME_RULES = BRAND_RULE.rules.filter((r) => BRAND_RULE.ui_source_kinds.includes(r.kind)).map((r) => new RegExp(r.pattern, r.flags));
const NAMES = { test: (t) => NAME_RULES.some((rx) => rx.test(t)) };
for (const f of src) {
  const t = readFileSync(f, "utf8"), rel = relative(root, f).split("\\").join("/");   // forward slashes on Windows too, so the lib/ exemptions below match
  rule(!EMOJI.test(t), `${rel}: emoji character`);
  rule(!GRADIENT_UTIL.test(t), `${rel}: gradient utility class`);
  rule(!/linear-gradient\(|radial-gradient\(/.test(t), `${rel}: CSS gradient`);
  rule(!GLOW.test(t), `${rel}: glow/blur effect`);
  rule(!/@font-face|fonts\.googleapis|fonts\.gstatic/.test(t), `${rel}: web font from a CDN or inline @font-face (self-hosted @fontsource packages only)`);
  rule(!/\.method_internal|\["method_internal"\]/.test(t), `${rel}: renders meta.method_internal (internal source names)`);
  rule(!/AI budget at 0|\(no AI budget\)/i.test(t), `${rel}: hard-coded AI-off copy (A1: show the per-answer AI state from the response instead)`);
  if (!rel.endsWith("lib/scrub.ts") && !rel.endsWith("lib/brand.ts")) rule(!NAMES.test(t.replace(/\/\*[\s\S]*?\*\/|\/\/.*$/gm, "")), `${rel}: banned name in UI code`);
}
// Every screen that shows workspace data carries a DEMO label.
for (const v of readdirSync(join(root, "src/views")).filter((f) => f.endsWith(".tsx")).map((f) => f.replace(/\.tsx$/, ""))) {
  const p = join(root, "src/views", `${v}.tsx`);
  if (v === "Capabilities") continue; // static gallery of what the assistant can do: no workspace data on it
  // The user's OWN live work, never demo rows: the AI chat (its numbers card carries its own "Demo data" badge on the demo DB),
  // Home's build buttons, Watch it work (a real run's trace) and the owner's Get started / Team / Plan pages.
  // Office (Today/Usage/Pipeline/...) reads the workspace's own live tables and shows its own "Demo data" badge when api says demo.
  // Goals (the workspace's own goal runs) and Members (the owner's real community sign-ups) are live records, never demo rows.
  // OwnerCommand (owner command centre) lists real member workspaces live; each demo/sample workspace's rows carry their own "Demo data" tag.
  // Computer is the member's own sandbox: their real files and task history, never demo rows.
  // MyClients (P9 #15) is the member's own client list (client_memory), live records they typed, never demo rows.
  // OwnerInsights lists the community's real member accounts live (like Members); test accounts carry their own TestTag.
  // Security (e3), MyChannels (d3) and Autopilot (OB-3) are the signed-in person's own two-factor and channel links: live settings, never demo rows.
  if (["Agent", "Computer", "Start", "Watch", "OwnerWorkspace", "Office", "Goals", "Members", "OwnerCommand", "MyClients", "Security", "MyChannels", "Autopilot", "OwnerInsights"].includes(v)) continue;
  if (v === "Live" || v === "Beyond") { rule(/<LiveBadge\b/.test(readFileSync(p, "utf8")) && !/<Demo\b/.test(readFileSync(p, "utf8")), `views/${v}.tsx: needs the LIVE label and no DEMO label`); continue; }
  if (existsSync(p) && !/Coming next/.test(readFileSync(p, "utf8"))) rule(/<Demo\b/.test(readFileSync(p, "utf8")), `views/${v}.tsx: no DEMO label`);
}
// Provenance: every file taken from 21st.dev is logged in COMPONENTS.md with its catalogue id.
const log = readFileSync(join(root, "COMPONENTS.md"), "utf8");
for (const f of src) {
  const m = readFileSync(f, "utf8").match(/From 21st\.dev: "([^"]+)" by \S+ \(catalogue id (\d+)/);
  if (m) rule(log.includes(m[2]), `${relative(root, f)}: 21st component ${m[2]} missing from COMPONENTS.md`);
}
// Built output exists and has no external URLs to load at runtime.
const dist = join(root, "dist");
rule(existsSync(join(dist, "index.html")), "dist/index.html missing: run vite build");
if (existsSync(dist)) for (const f of walk(dist).filter((x) => /\.(js|css|html)$/.test(x))) {
  const t = readFileSync(f, "utf8");
  rule(!/https?:\/\/(?:fonts|cdn|unpkg|esm\.sh)[^"'\s)]*/.test(t), `${relative(root, f)}: loads from an external CDN`);
  // LB-13: any member can download every chunk, so no internal label, switch name or provider/model name is in the built bundle
  // (mock, mock_delivered, delivered_mock, uncollected, OPERATOR_, live_web_read_enabled, AI budget, Grok, xAI, model ids).
  const lb13 = t.match(/(?<![-\w])mock(?![-\w])|mock_delivered|delivered_mock|\buncollected\b|OPERATOR_|live_web_read_enabled|\bAI budget\b|\bGrok\b|\bxAI\b|\bOpenAI\b|\bAnthropic\b|\bClaude\b|\bgpt-\d|\bgrok-\d|\bclaude-\w|\bGemini\b|\bElevenLabs\b|\bHiggsfield\b/i);
  rule(!lb13, `${relative(root, f)}: LB-13 internal or provider wording in the bundle: "${lb13?.[0]}"`);
}
if (fail.length) { console.error("UI checks failed:\n- " + fail.join("\n- ")); process.exit(1); }
console.log(`UI checks passed (${src.length} source files).`);
