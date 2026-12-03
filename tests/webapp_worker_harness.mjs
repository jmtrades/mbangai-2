// Runs a generated src/worker.js against a D1-compatible shim over node:sqlite, for tests/test_webapps_domains.py.
// usage: node webapp_worker_harness.mjs <worker.mjs> <schema.sql>   (scenario JSON on stdin; results JSON on stdout)
import { DatabaseSync } from "node:sqlite";
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const [workerPath, schemaPath] = process.argv.slice(2);
const db = new DatabaseSync(":memory:");
db.exec("PRAGMA foreign_keys = ON;");
db.exec(readFileSync(schemaPath, "utf8"));
const norm = (v) => (typeof v === "bigint" ? Number(v) : v);
const rowOut = (r) => (r ? Object.fromEntries(Object.entries(r).map(([k, v]) => [k, norm(v)])) : null);
const D1 = {
  prepare(sql) {
    let args = [];
    const st = {
      bind(...a) { args = a; return st; },
      async first() { return rowOut(db.prepare(sql).get(...args)) ?? null; },
      async all() { return { results: db.prepare(sql).all(...args).map(rowOut) }; },
      async run() { const r = db.prepare(sql).run(...args); return { meta: { last_row_id: norm(r.lastInsertRowid), changes: norm(r.changes) } }; },
    };
    return st;
  },
};
const worker = (await import(pathToFileURL(workerPath).href)).default;
const steps = JSON.parse(readFileSync(0, "utf8"));
const tokens = {};
const out = [];
for (const s of steps) {
  const headers = {};
  if (s.body !== undefined && s.body !== null) headers["content-type"] = "application/json";
  if (s.as && tokens[s.as]) headers.authorization = "Bearer " + tokens[s.as];
  const req = new Request("https://app.example/api/" + s.path, { method: s.method, headers, body: s.body == null ? undefined : JSON.stringify(s.body) });
  const res = await worker.fetch(req, { DB: D1 });
  const body = await res.json();
  if (s.save && body.token) tokens[s.save] = body.token;
  out.push([res.status, body]);
}
process.stdout.write(JSON.stringify(out));
