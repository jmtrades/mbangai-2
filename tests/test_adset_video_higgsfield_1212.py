"""t1147u: an ad set's motion ad uses Higgsfield when keys are on (owner workspace, or a member inside the approved daily cap).
No key, a full cap, or a busy renderer falls back to the in-house 12 s ad. Member-facing labels never name Higgsfield, Kling, xAI or GPT."""
import json
import re

from operator_ai import agent, creative_jobs, full_build, mbang, media_approval, whitelabel, provider_scrub

VENDOR = re.compile(r"higgsfield|kling|gpt[\s_-]?image|\bxai\b", re.I)
PKG = [{"angle": a, "hook": f"Hook {a} that works.", "headline": f"Headline {a}", "aspect": "4:5"} for a in ("Pain", "Plan")] + [
    {"kind": "video", "angle": "Motion", "hook": "Motion hook.", "headline": "Motion"}]


class Turn:
    tid = "th1"; mid = None
    def __init__(self): self.cards, self.steps = [], []
    def step(self, sid, **k): self.steps.append(k)
    def emit(self, ev): self.cards.append(ev); return {"at": 1.0}


def _wire(monkeypatch, *, client=True, configured=True, active=True):
    calls = []
    monkeypatch.setattr(agent, "_render_credits", lambda: 10.0)   # under the confirm threshold, so the set renders now
    monkeypatch.setattr(agent, "client", lambda: client)
    monkeypatch.setattr(mbang, "deliverable", lambda did: {"meta": {"ad_package": {"dir": "k"}}})
    monkeypatch.setattr(full_build, "ad_package", lambda key: [dict(x) for x in PKG])
    monkeypatch.setattr(agent.member_context, "profile", lambda user: {"offer": "Piano Plan", "niche": "piano teachers"})
    monkeypatch.setattr(creative_jobs.M, "configured", lambda: configured)
    monkeypatch.setattr(media_approval, "active", lambda: active)
    monkeypatch.setattr(creative_jobs, "run_inhouse", lambda jid: None)
    monkeypatch.setattr(agent, "_watch_creative", lambda *a, **k: None)

    def start(kind, asp, prompt, **k):
        calls.append((kind, dict(k)))
        if kind == "video" and not k.get("inhouse") and k.get("_busy"):
            return {"id": "busy", "status": "busy", "source": "higgsfield", "kind": "video"}
        if k.get("inhouse"):
            return {"id": f"j{len(calls)}", "status": "queued", "source": "inhouse", "kind": kind}
        return {"id": f"j{len(calls)}", "status": "queued", "source": "pro" if k.get("pro") else "higgsfield", "kind": kind}
    monkeypatch.setattr(creative_jobs, "start", start)
    return calls, start


def _video(calls):
    return [k for kind, k in calls if kind == "video"]


def test_member_motion_ad_uses_the_professional_renderer(monkeypatch):
    calls, _ = _wire(monkeypatch, client=True, configured=True, active=True)
    t = Turn()
    n = agent._render_ad_set(t, "s", "d1", {"username": "mia@shop.example", "role": "owner"})
    assert n == 3
    vid = _video(calls)
    assert len(vid) == 1 and vid[0]["inhouse"] is False and vid[0]["pro"] is True and vid[0]["fallback"] is True
    stills = [k for kind, k in calls if kind == "image"]
    assert stills and all(k.get("inhouse") for k in stills)   # stills stay in-house; only the motion ad moves
    card = [c for c in t.cards if (c.get("job") or {}).get("kind") == "video"][0]
    assert card["spec"] == "Professional render" and card["job"]["source"] == "pro"
    blob = json.dumps({"steps": t.steps, "cards": t.cards})
    assert not VENDOR.search(blob), blob


def test_owner_motion_ad_uses_higgsfield_not_the_member_tier(monkeypatch):
    calls, _ = _wire(monkeypatch, client=False, configured=True, active=True)
    agent._render_ad_set(Turn(), "s", "d2", {"username": "owner", "role": "owner"})
    vid = _video(calls)
    assert len(vid) == 1 and vid[0]["inhouse"] is False and vid[0].get("pro") is False and vid[0]["fallback"] is True


def test_no_key_or_approval_or_student_stays_in_house(monkeypatch):
    calls, _ = _wire(monkeypatch, client=True, configured=False, active=True)
    agent._render_ad_set(Turn(), "s", "d3", {"username": "mia@shop.example", "role": "owner"})
    assert _video(calls)[0]["inhouse"] is True
    calls.clear()
    monkeypatch.setattr(creative_jobs.M, "configured", lambda: True)
    monkeypatch.setattr(media_approval, "active", lambda: False)
    agent._render_ad_set(Turn(), "s", "d4", {"username": "mia@shop.example", "role": "owner"})
    assert _video(calls)[0]["inhouse"] is True
    calls.clear()
    monkeypatch.setattr(media_approval, "active", lambda: True)
    agent._render_ad_set(Turn(), "s", "d5", {"username": "sam@shop.example", "role": "student"})
    assert _video(calls)[0]["inhouse"] is True


def test_busy_renderer_falls_back_in_house(monkeypatch):
    calls, start = _wire(monkeypatch, client=True, configured=True, active=True)
    real = start
    def start_busy(kind, asp, prompt, **k):
        if kind == "video" and not k.get("inhouse"):
            calls.append((kind, dict(k)))
            return {"id": "busy", "status": "busy", "source": "higgsfield", "kind": "video"}
        return real(kind, asp, prompt, **k)
    monkeypatch.setattr(creative_jobs, "start", start_busy)
    t = Turn()
    agent._render_ad_set(t, "s", "d6", {"username": "mia@shop.example", "role": "owner"})
    vid = _video(calls)
    assert len(vid) == 2 and vid[0]["inhouse"] is False and vid[1]["inhouse"] is True
    card = [c for c in t.cards if (c.get("job") or {}).get("kind") == "video"][0]
    assert card["spec"] == "Designed in-house" and card["job"]["source"] == "inhouse"


def test_member_scrub_strips_provider_names_from_ad_set_copy():
    """The same scrub the chat applies to a member: a motion-ad line must not keep Higgsfield, Kling, GPT or xAI."""
    raw = "The motion ad is rendering on Higgsfield now (Kling 3.0, GPT Image, via xAI). If it can't, I build it in-house."
    out = provider_scrub.scrub(whitelabel.text(raw))
    assert not VENDOR.search(out), out
    assert "in-house" in out or "professional" in out.lower()
