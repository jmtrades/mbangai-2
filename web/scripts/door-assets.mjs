// ux1: after `vite build`, list every file the public door entry (door.html) needs: its JS chunk, the chunks it imports
// (transitively, static imports only) and their CSS / fonts / images. The public proxy serves ONLY these asset files to visitors
// without a session, so the app's own screens, feature lists and route names never reach a non-member.
import { readFileSync, writeFileSync, rmSync, existsSync, statSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
const dist = fileURLToPath(new URL("../dist/", import.meta.url));   // not .pathname: that yields "/C:/..." on Windows
const mf = JSON.parse(readFileSync(join(dist, ".vite/manifest.json"), "utf8"));
const entry = Object.keys(mf).find((k) => k.endsWith("door.html"));
if (!entry) { console.error("door-assets: no door.html entry in the manifest"); process.exit(1); }
const seen = new Set(), files = new Set();
const walk = (k) => {
  if (seen.has(k) || !mf[k]) return; seen.add(k); const m = mf[k];
  if (m.file && m.file.startsWith("assets/")) files.add(m.file.slice(7));
  for (const f of [...(m.css || []), ...(m.assets || [])]) if (f.startsWith("assets/")) files.add(f.slice(7));
  for (const i of m.imports || []) walk(i);           // static imports only: dynamicImports would pull the app in
};
walk(entry);
for (const f of [...files].filter((x) => x.endsWith(".css"))) {   // fonts/images referenced from the door CSS via url(...)
  for (const m of readFileSync(join(dist, "assets", f), "utf8").matchAll(/url\(["']?\/preview\/assets\/([^"')?#]+)/g)) files.add(m[1]);
}
const appEntry = Object.keys(mf).find((k) => k.endsWith("index.html"));
// Verify both entry points and all referenced chunks before publishing the public list.
// Dynamic imports must exist, but must never be added to the anonymous allowlist.
function requireFile(path) {
  const details = statSync(join(dist, path), { throwIfNoEntry: false });
  if (!details?.isFile() || details.size === 0) throw new Error(`Incomplete web build. Missing or empty file ${path}`);
}
if (!files.size || !mf[entry].file) throw new Error("Incomplete public page build");
requireFile("door.html");
if (process.env.DOOR_ONLY !== "1") {
  if (!mf[appEntry]?.file) throw new Error("Missing workspace entry");
  requireFile("index.html");
}
for (const m of Object.values(mf)) {
  for (const ref of [...(m.imports || []), ...(m.dynamicImports || [])]) {
    if (!mf[ref]?.file) throw new Error(`Unresolved web import ${ref}`);
  }
  for (const file of [m.file, ...(m.css || []), ...(m.assets || [])]) requireFile(file);
}
for (const file of files) requireFile(join("assets", file));
const appOnly = mf[appEntry]?.file?.slice(7);
if (appOnly && files.has(appOnly)) { console.error("door-assets: the app entry leaked into the door closure"); process.exit(1); }
// the public door is neutral until the proxy says otherwise (/api/door): no owner name may be baked into a public file
// Addendum section 1 (8 Nov 2026): the product name "MBang AI" IS the public brand and may appear; any other mention of the
// programme owner as a person ("MBang's ...") or an outside author, or the "MBank" misspelling, still fails the build.
// v5 decision 1: the same rule file the server and check.mjs use (operator_ai/brand_rule.json). Minified bundles are
// case-sensitive here on purpose (identifiers such as "mbang" route keys are not text a visitor reads).
const brandRule = JSON.parse(readFileSync(fileURLToPath(new URL("../../operator_ai/brand_rule.json", import.meta.url)), "utf8"));
const owner = /Haynes|MBank|M-?Bang(?! AI\b)/;
const shared = brandRule.rules.filter((r) => ["misspelling", "internal"].includes(r.kind)).map((r) => new RegExp(r.pattern, ""));
const banned = (t) => owner.test(t) || shared.some((rx) => rx.test(t));
const leak = [...files].filter((f) => /\.(js|css|html)$/.test(f) && banned(readFileSync(join(dist, "assets", f), "utf8")));
if (leak.length) { console.error(`door-assets: owner name inside public door files: ${leak.join(", ")}`); process.exit(1); }
writeFileSync(join(dist, "door-assets.json"), JSON.stringify({ entry: mf[entry].file, assets: [...files].sort() }, null, 1));
rmSync(join(dist, ".vite"), { recursive: true, force: true });   // the full manifest lists every chunk name: don't ship it
console.log(`door-assets: ${files.size} public files`);
