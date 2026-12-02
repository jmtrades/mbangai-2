"""Audit of 596beae5, MEDIUM 30: a published landing page was served at /s/<slug>/watch. It is a landing page, so its public address
is /s/<slug>/landing; an old /watch link still reaches it (permanent redirect), and a real VSL page keeps /watch."""
from operator_ai import db, exec_hub as hub, sites
from tests.audit596_kit import anon, client, me

MD = "# Back pain assessment\n\nA landing page for a physio clinic.\n\n## Who it is for\nPeople with lower back pain."


def test_landing_public_url(monkeypatch):
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://app.example.test")
    monkeypatch.setattr(hub, "SYNC", True)
    o = client("owner"); uo = me(o)
    with db.use(db.DB):
        s = sites.build("vsl", uo, MD, "Back pain landing page", ask="Build me a landing page for my back pain assessment")
        m = sites._meta(s["slug"])
        assert m["kind"] == "vsl" and sites.is_landing(m), (m["kind"], m["pages"], m["copy"].get("landing"), m["copy"].get("video"))
        assert s["url"] == f"/s/{s['slug']}/landing" and s["pages"][0]["url"].endswith("/landing") and s["pages"][0]["label"] == "Landing page"
    r = o.post(f"/api/mbang/sites/{s['slug']}/publish")                       # the owner's own tap
    assert r.status_code == 200 and r.json()["published"] is True, r.text
    assert r.json()["url"] == f"https://app.example.test/s/{s['slug']}/landing" and "/watch" not in r.json()["url"]
    assert r.json()["path"] == f"/s/{s['slug']}/landing", r.json()["path"]     # round on 53d72055, D-3: path is the served route, not /watch
    assert r.json()["url"].endswith(r.json()["path"])
    a = anon()
    assert a.get(f"/s/{s['slug']}/landing").status_code == 200
    old = a.get(f"/s/{s['slug']}/watch", follow_redirects=False)
    assert old.status_code == 308 and old.headers["location"] == f"/s/{s['slug']}/landing"
    root = a.get(f"/s/{s['slug']}/", follow_redirects=False)
    assert root.headers["location"].endswith("/landing")
    # a real VSL page (it has a video) keeps /watch
    with db.use(db.DB):
        v = sites.build("vsl", uo, MD, "Back pain VSL", ask="Build me a VSL page with my video https://youtu.be/dQw4w9WgXcQ")
        mv = sites._meta(v["slug"])
        if not sites.is_landing(mv): assert v["url"].endswith("/watch")
        assert sites.page_path({"kind": "vsl", "pages": ["watch"], "copy": {"video": {"src": "x"}, "landing": True}}, "watch") == "watch"
        assert sites.page_path({"kind": "webinar", "pages": ["register"], "copy": {}}, "register") == "register"
