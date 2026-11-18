"""FINAL A6: a goal build goes through the same draft-until-'publish it' gate as chat, and the owner can list every published page
(to find the test webinar page published before the gate; this never unpublishes anything)."""
import inspect, json, time
from operator_ai import goals, sites

def test_goal_build_passes_the_goal_text_as_the_publish_ask():
    src = inspect.getsource(goals._build_funnel_billed)
    assert "sites.go_live(" in src and "ask=run[\"goal\"]" in src
    assert "go_live(s_, u)" not in src                     # never the ungated form

def test_every_go_live_caller_passes_the_ask():
    import pathlib, re
    root = pathlib.Path(sites.__file__).parent
    for f in root.rglob("*.py"):
        for m in re.finditer(r"(?<![A-Za-z0-9_])go_live\(([^)]*)\)", f.read_text(encoding="utf-8")):
            if f.name == "sites.py" and m.group(1).startswith("site, user, ask"): continue
            assert "ask=" in m.group(1), f"{f.name}: go_live({m.group(1)}) without the publish ask"

def test_gate_keeps_a_goal_build_as_a_draft(monkeypatch):
    called = []
    monkeypatch.setattr(sites, "publish_hosted", lambda *a, **k: called.append(a) or "x")
    monkeypatch.setattr(sites, "_meta", lambda slug: {"slug": slug})
    site = {"slug": "abc", "kind": "site"}
    assert sites.go_live(site, {"username": "m"}, ask="Get me 10 booked calls this month with a funnel") == site
    assert not called

def test_gate_publishes_only_on_an_explicit_ask():
    assert sites.asked_to_publish("build my funnel and publish it")
    assert not sites.asked_to_publish("build my funnel")
    assert not sites.asked_to_publish("build my funnel but don't publish it yet")

def _site(root, slug, tenant, published):
    d = root / slug; d.mkdir(parents=True)
    m = {"slug": slug, "tenant": tenant, "kind": "webr", "title": "T " + slug, "username": "u"}
    if published: m["published"] = {"at": time.time(), "by": "u", "where": "hosted", "url": f"https://x/s/{slug}/register"}
    (d / "site.json").write_text(json.dumps(m))

def test_owner_list_shows_every_published_page_across_workspaces(tmp_path, monkeypatch):
    monkeypatch.setattr(sites, "root", lambda: tmp_path)
    _site(tmp_path, "aaa1", "qa-livetest-2026-11-4015", True); _site(tmp_path, "bbb2", "main", True); _site(tmp_path, "ccc3", "t2", False)
    rows = sites.published_all()
    assert {r["slug"] for r in rows} == {"aaa1", "bbb2"}
    assert {r["tenant"] for r in rows} == {"qa-livetest-2026-11-4015", "main"} and all(r["url"] for r in rows)

def test_owner_endpoint_is_owner_only_and_read_only():
    from operator_ai import api_usage
    src = inspect.getsource(api_usage.published_pages)
    assert "_owner_only()" in src and "usage_admin" in src and "unpublish(" not in src
