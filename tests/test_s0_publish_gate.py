"""S0 (14 Nov incident): a build can never go public without the member's 'publish it', the QA score AND an approval item.
Every shortcut is tried here and must fail: goal builds, go_live on webinar/VSL funnels, the publish route with a failing QA, the
member-settable fields, and an anonymous request for a draft. Offline."""
import inspect
import pytest
from fastapi import HTTPException


def test_go_live_never_publishes_a_webinar_or_vsl_funnel_even_when_asked(monkeypatch):
    from operator_ai import sites
    called = []
    monkeypatch.setattr(sites, "publish_hosted", lambda *a, **k: called.append(a))
    for kind in ("webr", "vslf", "tool"):
        site = {"slug": "abcdefabcdef", "kind": kind}
        assert sites.go_live(site, {"username": "m"}, ask="build it and publish it now") is site
    assert called == []


def test_goal_builds_pass_the_goal_as_the_ask_and_stay_drafts(monkeypatch):
    from operator_ai import goals, sites
    assert 'sites.go_live(s_, u, ask=run["goal"])' in inspect.getsource(goals._build_funnel_billed)
    called = []
    monkeypatch.setattr(sites, "publish_hosted", lambda *a, **k: called.append(a))
    site = {"slug": "abcdefabcdef", "kind": "vsl"}
    assert sites.go_live(site, {"username": "m"}, ask="Get me 20 booked calls with a VSL funnel for TEST DELETE ME") is site and called == []


def test_no_call_site_publishes_a_plain_site_without_an_ask():
    import pathlib, re
    root = pathlib.Path(__file__).resolve().parents[1] / "operator_ai"
    bad = []
    for f in root.rglob("*.py"):
        for n, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if re.search(r"\bsites\.go_live\(", line) and "ask=" not in line: bad.append(f"{f.name}:{n}")
    assert bad == [], f"go_live without the member's ask: {bad}"


class _Fake:
    def __init__(self): self.enq, self.dec = [], []


@pytest.mark.parametrize("modname", ["vslfunnel", "webinarrun"])
def test_publish_refused_below_the_qa_bar_and_nothing_is_queued(monkeypatch, modname):
    import importlib
    mod = importlib.import_module(f"operator_ai.{modname}")
    f = _Fake()
    monkeypatch.setattr(mod, "own", lambda slug, u: {"slug": slug, "title": "TEST DELETE ME", "copy": {"web": {"title": "TEST DELETE ME"}}, "event": {"starts": 0}})
    monkeypatch.setattr(mod, "qa_score", lambda m: {"can_publish": False, "score": 40, "hard_fails": [{"label": "brand missing"}]})
    monkeypatch.setattr(mod.db, "enqueue", lambda *a, **k: f.enq.append(a) or 1)
    monkeypatch.setattr(mod.db, "decide", lambda *a, **k: f.dec.append(a) or {"status": "approved"})
    monkeypatch.setattr(mod.db, "q", lambda *a, **k: None)
    with pytest.raises(HTTPException) as e: mod.request_publish("abcdefabcdef", {"username": "m"})
    assert e.value.status_code == 400 and "Not ready to go live" in e.value.detail and f.enq == [] and f.dec == []


@pytest.mark.parametrize("modname,kind", [("vslfunnel", "funnel-publish"), ("webinarrun", "webinar-publish")])
def test_publish_goes_through_an_approval_item(monkeypatch, modname, kind):
    import importlib
    mod = importlib.import_module(f"operator_ai.{modname}")
    f = _Fake()
    m = {"slug": "abcdefabcdef", "title": "TEST DELETE ME", "copy": {"web": {"title": "TEST DELETE ME"}}, "event": {"starts": 0}}
    monkeypatch.setattr(mod, "own", lambda slug, u: m)
    monkeypatch.setattr(mod, "qa_score", lambda m: {"can_publish": True, "score": 90, "hard_fails": []})
    monkeypatch.setattr(mod.db, "enqueue", lambda *a, **k: f.enq.append(a) or 7)
    monkeypatch.setattr(mod.db, "decide", lambda *a, **k: f.dec.append(a) or {"status": "held"})   # the safety check holds it
    monkeypatch.setattr(mod.db, "q", lambda *a, **k: None)
    if hasattr(mod, "phase"): monkeypatch.setattr(mod, "phase", lambda m: "upcoming")
    if hasattr(mod, "content_hash"): monkeypatch.setattr(mod, "content_hash", lambda m: "h")
    with pytest.raises(HTTPException) as e: mod.request_publish("abcdefabcdef", {"username": "m"})
    assert e.value.status_code == 400 and "held by the safety check" in e.value.detail
    assert len(f.enq) == 1 and f.enq[0][2] == kind and f.dec[0][0] == 7     # an approval item was made, and a held one publishes nothing


def test_members_cannot_set_published_through_settings():
    from operator_ai import webinarrun, vslfunnel
    for k in ("published", "unpublished", "lifecycle", "demo", "tenant", "username"):
        assert k not in webinarrun.SETTABLE and k not in vslfunnel.SETTABLE


def test_a_draft_is_404_to_a_stranger(monkeypatch):
    from operator_ai import sites, auth
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)
    monkeypatch.setattr(auth, "current", lambda req: None)
    for kind in ("webr", "vslf", "vsl", "webinar"):
        with pytest.raises(HTTPException) as e: sites.draft_gate({"slug": "abcdefabcdef", "kind": kind, "tenant": "t1", "published": None}, None)
        assert e.value.status_code == 404
