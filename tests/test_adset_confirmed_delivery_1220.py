"""20 Dec: a confirmed ad set (Go ahead on the cost card) charged for its image renders but showed nothing. The confirmed run used a
headless turn that threw every creative card away, and the chat and the Library both read creative cards from the saved chat message.

Now: the cards are saved on the message that showed the cost card and follow their render to the finished file; with no message to
put them on nothing is rendered or charged; a render whose card could not be saved is dropped and its hold given back. The "no image
model is connected" line only shows when nothing on the server can render an image."""
import json
import threading

import pytest

from operator_ai import agent, creative_jobs, credits, db, full_build, mbang, paused_builds, showwork, threads, workers

USER = {"username": "mia@shop.example", "role": "student"}
PKG = [{"angle": a, "hook": f"Hook {a} that works.", "headline": f"Headline {a}", "aspect": "4:5"} for a in ("Pain", "Plan", "Proof")] + [
    {"kind": "video", "angle": "Motion", "hook": "Motion hook.", "headline": "Motion"}]


class Turn:
    mid = 7
    def __init__(self, tid): self.tid, self.cards = tid, []
    def step(self, sid, **k): pass
    def emit(self, ev): self.cards.append(ev); return {"at": 1.0}


def _settle():
    """Wait for the card watchers the confirmed run started."""
    for t in threading.enumerate():
        if t.name.startswith("watch-ad-"): t.join(20)


@pytest.fixture
def env(monkeypatch):
    db.init(); threads.init()
    jobs, ran = {}, []
    monkeypatch.setattr(agent, "_render_credits", lambda: 60.0)
    monkeypatch.setattr(agent, "client", lambda: True)
    monkeypatch.setattr(agent, "_hf_route", lambda user: (True, True, None))   # an approved member workspace: professional renders
    monkeypatch.setattr(mbang, "deliverable", lambda did: {"meta": {"ad_package": {"dir": "k"}}})
    monkeypatch.setattr(full_build, "ad_package", lambda key: [dict(x) for x in PKG])
    monkeypatch.setattr(workers, "get_profile", lambda u: {"data": {"offer": "Piano Plan", "niche": "piano teachers"}})
    monkeypatch.setattr(credits, "balance", lambda: {"charged": True, "balance": 1000.0})

    def start(kind, asp, prompt, **k):
        jid = f"ad-{len(jobs) + 1}"
        jobs[jid] = {"id": jid, "status": "generating", "source": "pro", "kind": kind, "aspect": asp}
        return dict(jobs[jid])
    monkeypatch.setattr(creative_jobs, "start", start)
    monkeypatch.setattr(creative_jobs, "run_inhouse", lambda jid: ran.append(jid))
    # the render "finishes" by the time the watcher looks: images deliver a file, the motion ad fails (as it did live)
    def get(jid):
        j = jobs[jid]
        return {**j, "status": "failed", "message": "Not charged"} if j["kind"] == "video" else {**j, "status": "done", "url": f"/api/assistant/creatives/{jid}.png"}
    monkeypatch.setattr(creative_jobs, "get", get)
    monkeypatch.setattr(agent.time, "sleep", lambda s: None)

    tid = threads.create(USER, "Ads for my offer", source=agent.SOURCE)
    threads.add_message(tid, "user", "Make me ads for my offer")
    return {"tid": tid, "jobs": jobs, "ran": ran}


def _ask(env, did="d1"):
    """The turn that shows the cost card, saved the way a real turn saves it."""
    t = Turn(env["tid"]); out = agent._render_ad_set(t, "s1", did, USER)
    assert out["awaiting_confirm"] and env["jobs"] == {}
    mid = threads.add_message(env["tid"], "assistant", "Here is your ad set.", meta={"events": t.cards})
    return out["id"], mid


def _events(mid):
    return json.loads(db.q("SELECT meta FROM messages WHERE id=?", (mid,), one=True)["meta"])["events"]


def test_confirmed_renders_land_on_the_chat_message_and_in_the_library(env):
    pid, mid = _ask(env)
    assert [x for x in agent.library(USER) if x["type"] == "creative"] == []
    r = paused_builds.confirm(pid, USER, background=False); _settle()
    assert r["status"] == "done", paused_builds.get(pid)["error"]
    cards = [e for e in _events(mid) if e.get("kind") == "creative"]
    # every creative is on the message twice: once as it starts, once with its final state (the web shows the latest per job)
    assert {e["job"]["id"] for e in cards} == set(env["jobs"]) and len(cards) == 8
    last = {e["job"]["id"]: e for e in cards}
    done = [e for e in last.values() if e["job"]["status"] == "done"]
    assert len(done) == 3 and all(e["job"]["kind"] == "image" and e["job"]["url"] and e["late"] for e in done)
    lib = [x for x in agent.library(USER) if x["type"] == "creative"]
    assert len(lib) == 3 and all(x["kind"] == "image" and x["status"] == "done" and x["url"] and x["message_id"] == mid for x in lib)   # the failed motion ad isn't "made"


def test_cards_go_on_the_cost_card_message_not_a_later_reply(env):
    pid, mid = _ask(env)
    later = threads.add_message(env["tid"], "assistant", "Anything else?", meta={"events": []})
    paused_builds.confirm(pid, USER, background=False); _settle()
    assert len([e for e in _events(mid) if e.get("kind") == "creative"]) == 8 and _events(later) == []


def test_no_chat_message_means_nothing_renders_or_is_charged(env):
    pid, mid = _ask(env)
    db.x("DELETE FROM messages WHERE thread_id=?", (env["tid"],))
    r = paused_builds.confirm(pid, USER, background=False)
    assert r["status"] == "failed" and paused_builds.get(pid)["error"] == "AdSetUndeliverable"
    assert env["jobs"] == {} and env["ran"] == []
    # a card with no chat at all (or somebody else's chat) is the same
    assert agent._adset_card_message(None, USER) is None and agent._adset_card_message("th1", USER) is None
    assert agent._adset_card_message(env["tid"], {"username": "other@shop.example"}) is None


def test_a_card_that_cannot_be_saved_marks_its_render_undeliverable(env, monkeypatch):
    pid, mid = _ask(env)
    real, marked = agent._late_event, []
    def flaky(m, ev):   # the second creative's card fails to save
        if (ev.get("job") or {}).get("id") == "ad-2": raise RuntimeError("database is locked")
        return real(m, ev)
    monkeypatch.setattr(agent, "_late_event", flaky)
    monkeypatch.setattr(creative_jobs, "undeliverable", lambda jid: marked.append(jid))
    paused_builds.confirm(pid, USER, background=False); _settle()
    assert marked == ["ad-2"]
    assert "ad-2" not in {e["job"]["id"] for e in _events(mid) if e.get("kind") == "creative"}   # never shown, so never followed


@pytest.fixture
def store(monkeypatch, tmp_path):
    monkeypatch.setattr(creative_jobs, "JOBS", tmp_path / "live_jobs.json")
    monkeypatch.setattr(creative_jobs.C, "ROOT", tmp_path)
    monkeypatch.setattr(creative_jobs.C, "FILES", tmp_path / "files")
    monkeypatch.setattr(creative_jobs, "_VIEW", {"k": None, "d": {}})
    return tmp_path


def test_undeliverable_inhouse_render_never_runs(store):
    creative_jobs._save({"ad-1": {"id": "ad-1", "kind": "image", "aspect": "4:5", "status": "queued", "source": "inhouse"}})
    assert creative_jobs.undeliverable("ad-1") and not creative_jobs.undeliverable("ad-404")
    j = creative_jobs._load()["ad-1"]
    assert j["status"] == "failed" and j["charged"] == 0 and j["stage"] == "Not charged" and "Nothing was charged" in j["message"]
    creative_jobs._run_inhouse("ad-1")   # even if something starts it: no stand-in file, no charge
    assert creative_jobs._load()["ad-1"]["status"] == "failed" and creative_jobs._load()["ad-1"].get("file") is None


def test_undeliverable_professional_render_gives_the_hold_back(store, monkeypatch):
    """The render passes the quality gate, but its card was never saved: the passing attempt is finished as NOT used (the member's
    hold comes back, like the failed video), the file is removed and the job says it wasn't charged."""
    from operator_ai import creative_gate, media_approval
    (store / "files").mkdir()
    creative_jobs._save({"ad-9": {"id": "ad-9", "kind": "image", "aspect": "1:1", "status": "queued", "source": "pro", "route": "member_pro",
                                  "brief": "A piano on a stage", "fallback": True, "tenant": "t1", "user": "mia@shop.example"}})
    finished = []
    monkeypatch.setattr(creative_jobs.M, "finish_job", lambda sub, ok, why=None: finished.append((sub["request_id"], ok)))
    monkeypatch.setattr(media_approval, "record", lambda: {"max_attempts_per_ad": 1})
    monkeypatch.setattr(media_approval, "params", lambda kind: {"resolution": "2k", "quality": "high"})
    out = store / "files" / "ad-9_1.png"

    def run_with_retries(gen, kind, aspect, *a, **k):
        out.write_bytes(b"png"); creative_jobs.undeliverable("ad-9")   # the card failed to save while it rendered
        return {"ok": True, "path": str(out), "job_id": "req-1", "attempts": [{"job_id": "req-1", "ok": True, "reasons": []}]}
    monkeypatch.setattr(creative_gate, "run_with_retries", run_with_retries)
    ran = []
    monkeypatch.setattr(creative_jobs, "run_inhouse", lambda *a, **k: ran.append(a))
    creative_jobs._run_hf("ad-9")
    j = creative_jobs._load()["ad-9"]
    assert j["status"] == "failed" and j["charged"] == 0 and j["stage"] == "Not charged" and j.get("file") is None
    assert not out.exists() and ran == []   # no file kept, no in-house stand-in charged in its place
    assert all(ok is False for _, ok in finished)


def test_delivered_professional_render_is_still_charged(store, monkeypatch):
    from operator_ai import creative_gate, media_approval
    (store / "files").mkdir()
    creative_jobs._save({"ad-8": {"id": "ad-8", "kind": "image", "aspect": "1:1", "status": "queued", "source": "pro", "route": "member_pro",
                                  "brief": "A piano on a stage", "fallback": True, "tenant": "t1", "user": "mia@shop.example"}})
    monkeypatch.setattr(media_approval, "record", lambda: {"max_attempts_per_ad": 1})
    monkeypatch.setattr(media_approval, "params", lambda kind: {"resolution": "2k", "quality": "high"})
    out = store / "files" / "ad-8_1.png"
    def run_with_retries(gen, kind, aspect, *a, **k):
        out.write_bytes(b"png")
        return {"ok": True, "path": str(out), "job_id": "req-1", "attempts": [{"job_id": "req-1", "ok": True, "reasons": []}]}
    monkeypatch.setattr(creative_gate, "run_with_retries", run_with_retries)
    creative_jobs._run_hf("ad-8")
    j = creative_jobs._load()["ad-8"]
    assert j["status"] == "done" and j["charged"] == 1 and j["file"] == "ad-8_1.png" and out.exists()


def test_late_event_is_safe_when_renders_finish_together(env):
    mid = threads.add_message(env["tid"], "assistant", "Here.", meta={"events": []})
    ts = [threading.Thread(target=agent._late_event, args=(mid, {"t": "card", "kind": "creative", "job": {"id": f"ad-{i}"}})) for i in range(12)]
    assert agent._late_event(987654321, {"t": "card"}) is None   # no such message
    for t in ts: t.start()
    for t in ts: t.join()
    got = _events(mid)
    assert sorted(e["job"]["id"] for e in got) == sorted(f"ad-{i}" for i in range(12)) and all(e["late"] and e["at"] == len("Here.") for e in got)


WORK = {"client": "Piano teachers", "market": "music lessons", "pains": [], "angles": [], "image_briefs": [{"ad": "Ad 1", "format": "static", "visual": "A piano"}]}

def test_no_image_model_line_only_without_any_renderer(monkeypatch):
    monkeypatch.setattr(showwork, "image_renderer_on", lambda: True)
    md = showwork.section("ads", dict(WORK))
    assert "no image model is connected" not in md and "not generated" not in md and "**Image creatives (briefs):**" in md and "Visual: A piano" in md
    monkeypatch.setattr(showwork, "image_renderer_on", lambda: False)
    md = showwork.section("ads", dict(WORK))
    assert "**Image creatives (briefs, not generated):** no image model is connected" in md and "Visual: A piano" in md


def test_image_renderer_on_follows_what_is_really_available(monkeypatch):
    from operator_ai import inhouse_ad, media_providers
    import importlib.util
    monkeypatch.setattr(media_providers, "configured", lambda: False)
    monkeypatch.setattr(media_providers, "xai_image_on", lambda: False)
    monkeypatch.setattr(inhouse_ad, "chrome_ok", lambda: False)
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: None)
    assert showwork.image_renderer_on() is False
    monkeypatch.setattr(media_providers, "configured", lambda: True)
    assert showwork.image_renderer_on() is True
    monkeypatch.setattr(media_providers, "configured", lambda: False); monkeypatch.setattr(inhouse_ad, "chrome_ok", lambda: True)
    assert showwork.image_renderer_on() is True


def test_paid_orders_only_dispatch_after_their_card_is_saved(env, monkeypatch):
    pid, mid = _ask(env)
    create, persist = creative_jobs.start, agent._late_event
    dispatched, held = [], []

    def pending(*args, **kwargs):
        held.append(kwargs.get("wait_for_card"))
        return {**create(*args, **kwargs), "status": "queued"}

    def dispatch(jid):
        assert jid in {e["job"]["id"] for e in _events(mid) if e.get("kind") == "creative"}
        dispatched.append(jid)

    def save(m, ev):
        if (ev.get("job") or {}).get("id") == "ad-2":
            return None
        return persist(m, ev)

    monkeypatch.setattr(creative_jobs, "start", pending)
    monkeypatch.setattr(creative_jobs, "card_saved", dispatch)
    monkeypatch.setattr(creative_jobs, "undeliverable", lambda *_: True)
    monkeypatch.setattr(agent, "_late_event", save)
    paused_builds.confirm(pid, USER, background=False)
    _settle()
    # Each order has two events, its initial card and the watcher update.
    assert len(env["jobs"]) == len(PKG) == 4 and held == [True] * len(PKG)
    assert dispatched == ["ad-1", "ad-3", "ad-4"]
    assert len([e for e in _events(mid) if e.get("kind") == "creative"]) == 2 * len(dispatched)
