import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { test } from "node:test";
import { runInNewContext } from "node:vm";

const worker = readFileSync(new URL("../public/sw.js", import.meta.url), "utf8");
const origin = "https://app.example";
const path = "/preview/assets/shared-01234567.css";
const ok = { "cache-control": "public, max-age=31536000, immutable", "content-type": "text/css" };

function start() {
  const handlers = {};
  const stores = new Map([["coach-shell-v2", new Map()], ["other-app", new Map()]]);
  const network = [];
  const caches = {
    delete: async k => stores.delete(k),
    async open(k) {
      if (!stores.has(k)) stores.set(k, new Map());
      const entries = stores.get(k);
      return {
        keys: async () => [...entries.keys()].map(url => ({ url })),
        delete: async req => entries.delete(req.url),
        match: async req => entries.get(req.url)?.clone(),
        put: async (req, res) => entries.set(req.url, res),
      };
    },
  };
  runInNewContext(worker, {
    location: { origin }, URL, Response, caches,
    self: { addEventListener: (key, f) => { handlers[key] = f; }, skipWaiting() {}, clients: { claim() {} } },
    fetch: async () => {
      if (!network.length) throw Error("offline");
      return network.shift();
    },
  });
  return {
    network, stores, caches,
    dispatch(type, url = path, init = {}) {
      let answer;
      const reply = p => { answer = p; };
      handlers[type]({
        request: { method: "GET", url: new URL(url, origin).href, headers: new Headers(), ...init },
        waitUntil: reply, respondWith: reply,
      });
      return answer;
    },
  };
}

test("activation clears only the app's old caches and never downloads the session page", async () => {
  const w = start();
  await w.dispatch("install");
  await w.dispatch("activate");
  assert.deepEqual([...w.stores.keys()], ["other-app"]);
});

test("a transient error is retried on the next request, then the public file works offline", async () => {
  const w = start();
  w.network.push(new Response("temporary", { status: 503, headers: ok }), new Response("good", { headers: ok }));
  assert.equal((await w.dispatch("fetch")).status, 503);
  assert.equal(await (await w.dispatch("fetch")).text(), "good");
  assert.equal(await (await w.dispatch("fetch")).text(), "good");
});

for (const [title, headers] of Object.entries({
  private: { "cache-control": "private, immutable" },
  cookie: { ...ok, vary: "Cookie, Accept-Encoding" },
  auth: { ...ok, vary: "Authorization" },
  unknown: {},
  html: { ...ok, "content-type": "text/html" },
  noStore: { ...ok, "cache-control": "public, immutable, no-store" },
  revalidate: { ...ok, "cache-control": "public, no-cache, immutable" },
})) {
  test("never persist " + title + " responses", async () => {
    const w = start();
    w.network.push(new Response("one", { headers }), new Response("two", { headers }));
    assert.equal(await (await w.dispatch("fetch")).text(), "one");
    assert.equal(await (await w.dispatch("fetch")).text(), "two");
    assert.ok([...w.stores.values()].every(entries => entries.size === 0));
  });
}

test("a storage failure cannot break an online load", async () => {
  const w = start();
  w.caches.open = async () => { throw Error("disabled"); };
  w.network.push(new Response("asset", { headers: ok }));
  assert.equal(await (await w.dispatch("fetch")).text(), "asset");
});

test("navigations never replay an earlier account, and preserve sign-in and permission errors", async () => {
  const w = start();
  const navigate = () => w.dispatch("fetch", "/preview/", { mode: "navigate" });
  w.network.push(new Response("private member html"), new Response("forbidden", { status: 403 }), new Response("gateway error", { status: 502 }));
  assert.equal(await (await navigate()).text(), "private member html");
  assert.equal((await navigate()).status, 403);
  for (const res of [await navigate(), await navigate()]) {
    assert.equal(res.status, 503);
    assert.equal(res.headers.get("cache-control"), "no-store");
    assert.match(res.headers.get("content-security-policy"), /default-src 'none'/);
    const text = await res.text();
    assert.doesNotMatch(text, /private member|gateway error|<script/i);
    assert.match(text, /refresh this page/);
  }
});

test("leave account reads, private links, range requests and mutations to the browser", () => {
  const w = start();
  for (const url of ["/api/me", "/preview/media/video.mp4", path + "?code=x", "/preview/", "https://outside.example" + path]) {
    assert.equal(w.dispatch("fetch", url), undefined);
  }
  for (const init of [{ method: "POST" }, { method: "DELETE" }, { headers: new Headers({ range: "bytes=0-1" }) }, { cache: "reload" }, { cache: "no-store" }]) {
    assert.equal(w.dispatch("fetch", path, init), undefined);
  }
});

test("old public builds do not grow storage without a limit", async () => {
  const w = start();
  for (let i = 0; i < 66; i++) {
    w.network.push(new Response("shared", { headers: ok }));
    await w.dispatch("fetch", path.replace("shared", "shared" + i));
  }
  const stored = w.stores.get("coach-shell-v3");
  assert.equal(stored.size, 64);
  assert.ok(!stored.has(origin + path.replace("shared", "shared0")));
  assert.ok(stored.has(origin + path.replace("shared", "shared65")));
});
