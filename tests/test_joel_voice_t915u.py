"""t915u (Junior, 4 Dec 2026): Joel Mbang and Jeremy Haynes both approved. MBang AI uses all of both men's training material, but every
member-facing answer speaks only in Joel's voice: Haynes material comes out as the method's own advice, never "Jeremy says", never a
Haynes persona, never a lesson or source name. Also: every Whop event maps to access (pay -> in, deactivate/cancel -> out) on live
signed fixtures, through the paywall, with no real payment.

1  A paid member workspace speaks in the programme voice (MBang AI identity + the mined voice defaults), not the neutral buyer voice.
2  The owner's explicit programme switch still wins; with the paywall off nothing changes for older suites.
3  Retrieval prompt: every note is taught in one voice (no LIBRARY tag, no "not MBang's own teaching" split), library notes allowed.
4  Output nets: a Haynes persona or attribution is removed before a member sees it.
5  Whop: payment.succeeded / membership.activated / membership.updated(active) unlock; membership.deactivated / membership.updated
   (canceled, expired) relock the same session at once; unsigned is refused."""
import pytest
from fastapi.testclient import TestClient

from operator_ai import console, member_method, paywall, tenancy, tools, voice_style
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_paywall_t909u import gate  # noqa: F401
from tests.test_whop_billing_20261203 import _pay, _post


def _ten(tid): return tenancy.get(tid)


def test_paid_member_speaks_in_programme_voice(app, gate):  # noqa: F811
    c, tid = owner(app)
    with tenancy.use(_ten(tid)):
        assert tenancy.is_programme() is False and tenancy.is_neutral()          # unpaid: (and the paywall refuses the app anyway)
    ev, mem = _pay(tid=tid); assert _post(TestClient(app), ev).json()["plan"] == "membership"
    paywall.invalidate()
    with tenancy.use(_ten(tid)):
        assert tenancy.is_programme() is True and not tenancy.is_neutral()
        p = tools.persona("coach")
        assert "AI assistant for members of MBang's programme" in p and "proven coaching-business methods" not in p
        assert console.personality()["speaking_style"] == voice_style.SPEAKING_STYLE   # the mined programme voice, not the neutral default
        assert voice_style.guard() == voice_style.PROGRAMME_GUARD


def test_owner_switch_wins_and_paywall_off_unchanged(app, gate, monkeypatch):  # noqa: F811
    c, tid = owner(app)
    ev, _ = _pay(tid=tid); _post(TestClient(app), ev); paywall.invalidate()
    tenancy.set_programme(tid, False, by="test")
    with tenancy.use(_ten(tid)): assert tenancy.is_programme() is False
    tenancy.set_programme(tid, None, by="test")
    with tenancy.use(_ten(tid)): assert tenancy.is_programme() is True
    monkeypatch.setenv("OPERATOR_PAYWALL", "0"); paywall.invalidate()
    with tenancy.use(_ten(tid)): assert tenancy.is_programme() is False   # older suites: neutral as before


def test_retrieval_prompt_is_one_voice():
    p = member_method.CITE_PROMPT
    assert "NOT MBang" not in p and "LIBRARY idea" not in p and "ONE voice" in p and "never name any person" in p
    s = member_method.fmt_cite([{"kind": "lesson", "title": "Offer stack", "text": "x", "_origin": "library_ads"}])
    assert "LIBRARY" not in s and "[S1] (lesson: Offer stack) x" in s
    assert member_method.LIBRARY_MAX >= 3


@pytest.mark.parametrize("bad", ["I'm Jeremy Haynes, and here's the move.", "Jeremy here. Run the ad.", "Hey, Jeremy Haynes here, test it.",
                                 "Jeremy's framework says test three hooks.", "As Haynes teaches, test three hooks."])
def test_haynes_persona_and_attribution_removed(bad):
    out = voice_style.no_source_persona(bad)
    assert "jeremy" not in out.lower() and "haynes" not in out.lower(), out


@pytest.mark.parametrize("typ,status,want", [("payment.succeeded", None, 200), ("membership.activated", "active", 200),
                                             ("membership.updated", "active", 200)])
def test_whop_unlock_events(app, gate, typ, status, want):  # noqa: F811
    c, tid = owner(app)
    assert c.get("/api/threads").status_code == 402
    if typ == "payment.succeeded": ev, mem = _pay(tid=tid)
    else:
        ev0, mem = _pay(tid=tid); _post(TestClient(app), ev0)   # map the membership to the workspace, then relock and replay the event
        off, _ = _pay(mem=mem, typ="membership.deactivated"); _post(TestClient(app), off); paywall.invalidate()
        assert c.get("/api/threads").status_code == 402
        ev, _ = _pay(mem=mem, typ=typ); ev["data"]["status"] = status
    _post(TestClient(app), ev); assert c.get("/api/threads").status_code == want


@pytest.mark.parametrize("typ,status", [("membership.deactivated", "canceled"), ("membership.updated", "canceled"), ("membership.updated", "expired")])
def test_whop_relock_events(app, gate, typ, status):  # noqa: F811
    c, tid = owner(app)
    ev, mem = _pay(tid=tid); _post(TestClient(app), ev)
    assert c.get("/api/threads").status_code == 200
    off, _ = _pay(mem=mem, typ=typ); off["data"]["status"] = status
    assert _post(TestClient(app), off).json()["plan"] == "free"
    r = c.get("/api/threads"); assert r.status_code == 402 and r.json()["code"] == "membership_required"


def test_whop_unsigned_refused(app, gate):  # noqa: F811
    ev, _ = _pay(tid="x")
    assert TestClient(app).post("/api/webhooks/whop", json=ev).status_code in (400, 401)
