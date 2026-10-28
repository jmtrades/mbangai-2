"""Full public ingest lanes (21 Oct 16:47 order): the newsletter lane takes public posts only and labels them licence_pending;
the YouTube catalogue never uses cookies, proxies or a bot-check bypass. Offline: network calls are faked."""
import importlib.util, json, tempfile
from pathlib import Path
from operator_ai import config, kb_sources

ROOT = Path(__file__).resolve().parents[1]

def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

def test_newsletter_takes_public_posts_only(monkeypatch):
    ki = _load("kb_ingest"); d = Path(tempfile.mkdtemp(prefix="opai_nl_"))
    monkeypatch.setattr(config, "KB_DIR", d); (Path(config.DATA_DIR) / "logs").mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(ki.throttle, "wait", lambda *a, **k: None)
    monkeypatch.setattr(ki.time, "sleep", lambda s: None)
    archive = [dict(slug="open-post", title="Open post", audience="everyone", post_date="2024-01-01"),
               dict(slug="paid-post", title="Paid post", audience="only_paid", post_date="2024-01-02")]
    fetched = []
    def fake_get(url):
        fetched.append(url)
        if "/api/v1/archive" in url: return json.dumps(archive if "offset=0" in url else [])
        if url.endswith("/posts/open-post"): return json.dumps(dict(body_html="<p>" + "webinar close stack offer " * 60 + "</p>"))
        raise AssertionError(f"unexpected fetch {url}")
    monkeypatch.setattr(ki, "_get", fake_get)
    assert ki.ingest_newsletter("ref_webinars_newsletter", 10, 0) == 1
    assert not any("paid-post" in u for u in fetched)                       # gated post never requested
    m = {r["id"]: r for r in kb_sources.read_manifest("ref_webinars_newsletter")}
    assert m["open-post"]["status"] == "ok" and m["paid-post"]["status"] == "skipped_gated"
    assert all(r["licence_status"] == "licence_pending" for r in m.values())

def test_newsletter_corpus_is_third_party_and_neutral():
    c = kb_sources.CORPORA["ref_webinars_newsletter"]
    assert kb_sources.is_third_party(c["licence_status"]) and "fladlien" not in c["method_label"].lower()

def test_yt_catalog_never_bypasses():
    src = (ROOT / "scripts" / "yt_catalog.py").read_text()
    for banned in ("cookies", "proxy", "add_cookies", "storage_state", "yt-dlp", "yt_dlp"):
        assert banned not in src.lower().replace("no cookies", "").replace("no proxy", "")
    assert "blocked_bot_check" in src
