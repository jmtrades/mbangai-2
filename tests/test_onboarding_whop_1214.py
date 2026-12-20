"""Master prompt 14 Dec 2026, bugs 9 and 10. Offline: no keys, no network, no real Whop call (webhooks are signed with a test secret
and posted to the local app only; nothing is ever posted to the live site).

Bug 9: onboarding with 4 of 28 fields counted as done, and the member was never asked for the rest. A finished setup that still lacks
a key fact (offer, audience, result, niche, pain) now carries a reminder that never blocks, and the first-run screen asks for all five
and saves all five.

Bug 10: a paid Whop member goes straight to onboarding. The signed webhook for our product (prod_tfpQBYjPXJ04W) unlocks the workspace
(no paywall), the return page sends them to setup, and setup opens. A retried delivery is applied once; a failed one can be retried."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from operator_ai import paywall, tenancy, whop_billing as W
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_whop_billing_20261203 import _pay, _plan, _post, _sign, secret  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
KEY = ("offer", "avatar", "result", "niche", "pain")
THIN = {"business": {"business_name": "DEMO Zorblax Fictional Coaching Test Co", "offer": "A 12-week coaching programme for fictional zorblax breeders"},
        "audience": {"avatar": "Fictional zorblax breeders"}, "goals": {"goal_90d": "5 new clients"}}


def _onb(c): r = c.get("/api/tenant/onboard"); assert r.status_code == 200, r.text; return r.json()
def _save(c, step, data=None):
    r = c.post("/api/tenant/onboard", json={"step": step, **({"data": data} if data is not None else {})}); assert r.status_code == 200, r.text; return r.json()


# ---- bug 9 ----

def test_bug9_a_thin_finished_profile_is_reminded_of_the_key_facts_and_is_never_blocked(app):  # noqa: F811
    c, _tid = owner(app)
    for step, data in THIN.items(): _save(c, step, data)          # the live account: 4 fields, then Finish
    st = _save(c, "done")
    assert st["done"] is True                                     # setup was finished: that is still true
    assert [m["id"] for m in st["key_missing"]] == ["result", "niche", "pain"], st["key_missing"]
    assert st["thin"] is True and st["complete"] is False         # but it is not complete, and the member is told what is missing
    assert st["needed"] is False                                  # never the blocking first-run screen again
    assert all(m["label"] for m in st["key_missing"])
    assert c.get("/api/credits").status_code == 200 and c.get("/api/assistant/clients").status_code == 200   # everything still works
    # filling them through the same screen clears the reminder
    _save(c, "audience", {"avatar": "Fictional zorblax breeders", "result": "10 new buyers a month"})
    st = _save(c, "yours", {"niche": "coaching for fictional zorblax breeders", "pain": "posting every day and nobody enquires"})
    assert st["key_missing"] == [] and st["thin"] is False and st["complete"] is True and st["done"] is True


def test_bug9_the_first_run_screen_asks_for_all_five_key_facts_and_saves_them(app):  # noqa: F811
    c, tid = owner(app)
    st = _onb(c)
    gate = st["gate"]
    asked = {f["id"]: f for g in gate for f in g["fields"]}
    for k in KEY: assert k in asked and asked[k]["required"] is True, k        # all five are asked for, as required, on the first run
    answers = {"business_name": "DEMO Zorblax Fictional Coaching Test Co", "offer": "A 12-week coaching programme", "avatar": "Fictional zorblax breeders",
               "result": "10 new buyers a month", "goal_90d": "5 new clients", "niche": "coaching for fictional zorblax breeders",
               "pain": "posting every day and nobody enquires"}
    for g in gate:                                                # exactly the saves the screen makes (Welcome.tsx: one POST per `saves` entry)
        for sv in g["saves"]: st = _save(c, sv["step"], {k: answers.get(k, "") for k in sv["fields"]})
    st = _save(c, "done")
    assert st["done"] is True and st["key_missing"] == [] and st["thin"] is False and st["complete"] is True
    for k in KEY: assert str(st["answers"][k]).strip() == answers[k], k
    from operator_ai import workers
    me = c.get("/api/me").json()
    with tenancy.use(tid):
        prof = workers.get_profile(me["user"]["username"])["data"]
    for k in KEY: assert prof.get(k) == answers[k], (k, prof.get(k))           # saved where the builders read them
    assert all(g["done"] for g in st["gate"])


def test_bug9_skipping_the_first_run_leaves_the_reminder_not_a_wall(app):  # noqa: F811
    c, _tid = owner(app)
    _save(c, "business", THIN["business"])
    st = _save(c, "skip")
    assert st["done"] is True and st["thin"] is True and st["needed"] is False
    assert {m["id"] for m in st["key_missing"]} == {"avatar", "result", "niche", "pain"}


def test_bug9_the_app_shows_the_reminder_with_its_own_later():
    src = (ROOT / "web/src/components/Welcome.tsx").read_text(encoding="utf-8")
    assert 'data-testid={showThin ? "onboard-thin"' in src and "s.thin" in src and "key_missing" in src
    assert "onboard_thin_later:" in src                           # closing it is remembered on its own; it never covers the screen
    start = src.index("const notice = showThin")
    block = src[start:src.index(") : null;", start)]
    assert "fixed" not in block and "inset-0" not in block
    assert '>{language.t("Later")}</button>' in block
    assert 'showThin ? setThinHide(true) : setHide(true)' in block
    # Each locale needs a dismissal label in the same slot as the English fallback.
    import re
    catalog = (ROOT / "web/src/components/ChatLanguage.tsx").read_text(encoding="utf-8")
    labels = {code: text.split("|") for code, text in re.findall(r'^  ([a-z]{2}): "([^"]+)"', catalog, re.M)}
    later = labels["en"].index("Later")
    assert len(labels) >= 13
    for code, entries in labels.items():
        assert len(entries) == len(labels["en"]) and entries[later].strip(), code
    for target in ["App.tsx", "views/Agent.tsx"]:
        assert "<SetupReminder />" in (ROOT / "web/src" / target).read_text(encoding="utf-8")


# ---- bug 10 ----

@pytest.fixture
def wall(monkeypatch):
    """The paywall as it is on the live site (the offline suite switches it off by default)."""
    monkeypatch.setenv("OPERATOR_PAYWALL", "1"); paywall.invalidate()
    yield
    paywall.invalidate()


def test_bug10_signed_webhook_unlocks_the_workspace_and_setup_opens(app, secret, wall):  # noqa: F811
    assert W.PRODUCT_ID == "prod_tfpQBYjPXJ04W"
    c, tid = owner(app)
    before = c.get("/api/me").json()["membership"]
    assert before["required"] is True and before["active"] is False                # not paid yet: the wall is up
    assert c.get("/api/tenant/onboard").status_code == 402 and c.get("/api/assistant/clients").status_code == 402
    login = tenancy.reg_exec("SELECT username FROM logins WHERE tid=?", (tid,), one=True)["username"]
    assert _plan(tid)[0] != "membership"
    ev, _mem = _pay(tid=tid, email=login)
    hook = TestClient(app)
    b = json.dumps(ev).encode(); h = _sign(b, mid="msg_bug10_once")
    # unsigned or wrongly signed: refused, nothing changes
    assert hook.post("/api/webhooks/whop", content=b, headers={"content-type": "application/json"}).status_code == 400
    assert hook.post("/api/webhooks/whop", content=b, headers=_sign(b, secret="ws_wrong_" + "cd" * 24)).status_code == 400
    assert _plan(tid)[0] != "membership"
    r = hook.post("/api/webhooks/whop", content=b, headers=h)
    assert r.status_code == 200 and r.json().get("changed") is True and r.json().get("tenant") == tid, r.text
    assert _plan(tid) == ("membership", 50000)
    # Whop retries: the same delivery again is acknowledged and applied once
    again = hook.post("/api/webhooks/whop", content=b, headers=h)
    assert again.status_code == 200 and again.json().get("duplicate") is True and _plan(tid) == ("membership", 50000)
    # what the return page waits for, then where it sends the member
    cr = c.get("/api/credits").json()
    assert cr.get("charged") is True and cr.get("plan") == "membership", {k: cr.get(k) for k in ("charged", "plan")}
    ret = TestClient(app).get("/checkout/whop/return?status=succeeded&plan=monthly").text
    assert "/#/agent" in ret and "setup" in ret.lower() and "membership" in ret.lower()
    # no paywall, and setup is the first thing they get
    me = c.get("/api/me").json()
    assert (me.get("membership") or {}).get("active") is True, me.get("membership")
    assert c.get("/api/assistant/clients").status_code == 200                      # the app is open to them
    st = _onb(c)
    assert st["needed"] is True and st["done"] is False and st["gate"] and st["gate"][0]["id"] == "business"
    src = (ROOT / "web/src/components/Welcome.tsx").read_text(encoding="utf-8")
    assert "HOME_HASH = /^#\\/?$|^#\\/(agent|start|home)" in src and "s?.needed && !hide && home && !money" in src   # /#/agent opens setup by itself
    assert "tries++ < 4" in src   # a just-paid landing retries the first onboard read


def test_bug10_a_failed_delivery_is_retried_and_another_product_is_ignored(app, secret, wall, monkeypatch):  # noqa: F811
    c, tid = owner(app)
    ev, _mem = _pay(tid=tid)
    real = W.handle; n = {"i": 0}
    def flaky(event, event_id):
        n["i"] += 1
        if n["i"] == 1: raise RuntimeError("deploy in progress")
        return real(event, event_id)
    monkeypatch.setattr(W, "handle", flaky)
    hook = TestClient(app, raise_server_exceptions=False)
    b = json.dumps(ev).encode(); h = _sign(b, mid="msg_bug10_retry")
    assert hook.post("/api/webhooks/whop", content=b, headers=h).status_code >= 500 and _plan(tid)[0] != "membership"
    second = hook.post("/api/webhooks/whop", content=b, headers=h)                 # Whop's retry of the same delivery
    assert second.status_code == 200 and second.json().get("changed") is True and _plan(tid)[0] == "membership"
    paywall.invalidate()
    assert c.get("/api/me").json()["membership"]["active"] is True and _onb(c)["needed"] is True   # paid after the retry: setup opens
    monkeypatch.setattr(W, "handle", real)
    c2, tid2 = owner(app)
    other, _m = _pay(tid=tid2, product="prod_someoneelse123")
    r = _post(TestClient(app), other)
    assert r.status_code == 200 and not r.json().get("changed") and _plan(tid2)[0] != "membership"
    assert (c2.get("/api/me").json().get("membership") or {}).get("active") is False and c2.get("/api/tenant/onboard").status_code == 402
