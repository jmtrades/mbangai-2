"""A fresh community MEMBER (buyer signup) gets the office chat cards end to end: pulse, plan my day, export, playbooks,
build me a tool. Their file links work for them, names never leak, and the AI-chat feature key survives the scrub. Offline."""
import json, re, time
from fastapi.testclient import TestClient
from tests.test_buyer_isolation import env, signup, LEAK, PW  # noqa: F401
from tests.test_parity_v3 import _no_ai  # noqa: F401

A = "/api/assistant/agent"

def turn(c, text, tid=None, t=90):
    r = c.post(f"{A}/threads/{tid}/messages" if tid else f"{A}/threads", json={"text": text}); assert r.status_code == 200, r.text
    j = r.json(); tid = tid or j["id"]; mid = j["message_id"]
    for _ in range(t * 5):
        m = c.get(f"{A}/threads/{tid}/messages/{mid}").json()
        if m["meta"].get("status") != "running": return tid, m
        time.sleep(0.2)
    raise AssertionError("turn did not finish")

def cards(m): return [e.get("kind") for e in m["meta"].get("events") or [] if e.get("t") == "card"]

def test_member_office_cards(env):
    from operator_ai import llm
    llm._OFF.on = True
    c, tid_ = signup(env, env["codes"][2], "Delta Coaching", "delta-boss")
    me = c.get("/api/me").json(); assert "assistant" in me["features"], me["features"]
    out = {}
    for ask in ("Give me my business pulse", "Plan my day", "Export my pipeline as a PDF", "Show me my playbooks", "Build me an ROI calculator for my coaching clients"):
        _, m = turn(c, ask); out[ask] = m
        blob = json.dumps(m); assert not LEAK.search(blob), (ask, LEAK.search(blob).group(0))
        assert m["meta"].get("status") in ("done", None), (ask, m["meta"].get("status"))
    assert "pulse" in cards(out["Give me my business pulse"])
    assert "dayplan" in cards(out["Plan my day"])
    assert any(k in ("files", "file") for k in cards(out["Export my pipeline as a PDF"])), cards(out["Export my pipeline as a PDF"])
    assert any(k and k.startswith("playbook") for k in cards(out["Show me my playbooks"])), cards(out["Show me my playbooks"])
    tool = json.dumps(out["Build me an ROI calculator for my coaching clients"])
    s = re.search(r"/s/([a-z0-9]+)/app", tool); assert s, tool[:800]
    r = TestClient(env["app"]).get(s.group(0)); assert r.status_code == 200 and "sandbox" in r.headers.get("content-security-policy", "")
    links = set(re.findall(r'"(/api/(?:office|assistant|mbang)/[^"]*export[^"]*)"', json.dumps(out)))
    assert links, "no export links"
    for u in links:
        r = c.get(u); assert r.status_code == 200, (u, r.status_code)

def test_member_ad_image_is_made_in_house_and_viewable(env):
    from operator_ai import llm
    llm._OFF.on = True
    from operator_ai import buyer
    c, _ = signup(env, buyer.new_invite("test", 7, "test"), "Echo Fitness", "echo-boss")
    # t966u: "Make me a Facebook ad image ..." has started the ads builder (an ad pack) since 3 Dec 2026 (ads_intent, test_launch_wizard_ads_web);
    # a plain image ask still goes to the image tool, which is what this test is about: made in-house, no Higgsfield wording, viewable.
    _, m = turn(c, "Make me an image for my 12-week online coaching programme")
    ev = [e for e in m["meta"].get("events") or [] if e.get("t") == "card" and e.get("kind") == "creative"]
    assert ev, json.dumps(m)[:600]
    j = ev[-1]["job"]; assert j.get("source") == "inhouse" and "Higgsfield credits" not in (m.get("text") or "")
    for _ in range(300):
        j = c.get(f"/api/assistant/creatives/jobs/{j['id']}").json()
        if j.get("status") not in ("queued", "generating", "checking"): break
        time.sleep(1)
    assert j["status"] == "done", j
    assert c.get(j["url"]).status_code == 200
    o, _ = signup(env, buyer.new_invite("test", 7, "test"), "Foxtrot Yoga", "fox-boss")
    assert o.get(j["url"]).status_code == 404                                    # another member never sees it
