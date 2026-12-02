"""Chat list + message controls: smart titles, search, rename, folders, share link (read-only), stop, regenerate, thumbs."""
import time
from operator_ai import agent, llm
from tests.test_agent import turn, kinds
from tests.test_parity_v3 import client, _no_ai

A = "/api/mbang/agent"

def test_titles_search_rename_folders(monkeypatch):
    _no_ai(monkeypatch); o = client("owner")
    # B-03: this test is about titles, search and folders; the chat would really open the link in Chrome (CI run 46967150821: a
    # real network call to www.example.com). Page reading is switched off here, the way a workspace can switch it off.
    from operator_ai import browse
    monkeypatch.setattr(browse, "enabled", lambda: False)
    tid, m = turn(o, "Can you please review my landing page https://www.example.com/sales?x=1")
    t = o.get(f"{A}/threads").json()["items"]; row = next(x for x in t if x["id"] == tid)
    assert row["title"] == "Review my landing page example.com"
    assert any(x["id"] == tid for x in o.get(f"{A}/threads", params={"q": "example.com"}).json()["items"])
    assert not any(x["id"] == tid for x in o.get(f"{A}/threads", params={"q": "zzqqxx-nothing"}).json()["items"])
    assert o.patch(f"{A}/threads/{tid}", json={"title": "Landing page review"}).json()["title"] == "Landing page review"
    assert o.patch(f"{A}/threads/{tid}", json={"title": "  "}).status_code == 400
    assert o.post(f"{A}/projects", json={"name": "Spring launch"}).json()["name"] == "Spring launch"
    assert o.patch(f"{A}/threads/{tid}", json={"project": "Spring launch"}).json()["project"] == "Spring launch"
    p = {x["name"]: x["threads"] for x in o.get(f"{A}/projects").json()["items"]}; assert p["Spring launch"] >= 1
    assert [x["id"] for x in o.get(f"{A}/threads", params={"project": "Spring launch"}).json()["items"]].count(tid) == 1
    o.delete(f"{A}/projects/Spring launch")
    assert next(x for x in o.get(f"{A}/threads").json()["items"] if x["id"] == tid)["project"] == "general"

def test_share_link_is_read_only_and_revocable(monkeypatch):
    _no_ai(monkeypatch); o = client("owner")
    tid, m = turn(o, "What should I fix first in my business?")
    s = o.post(f"{A}/threads/{tid}/share").json(); tok = s["token"]
    assert s["path"].endswith(tok) and len(tok) >= 16
    v = o.get(f"{A}/shared/{tok}").json(); assert v["mine"] and v["messages"][0]["role"] == "user" and "meta" not in v["messages"][1]
    other = client("student")
    assert other.get(f"{A}/threads/{tid}").status_code == 404           # the chat itself stays private
    assert other.get(f"{A}/shared/{tok}").json()["mine"] is False       # the link is a read-only copy in this workspace
    assert other.post(f"{A}/threads/{tid}/messages", json={"text": "hi"}).status_code == 404
    o.delete(f"{A}/threads/{tid}/share")
    assert o.get(f"{A}/shared/{tok}").status_code == 404

def test_stop_regenerate_feedback(monkeypatch):
    _no_ai(monkeypatch); o = client("owner")
    tid, m = turn(o, "What should I fix first in my business?")
    f = o.post(f"{A}/threads/{tid}/messages/{m['id']}/feedback", json={"rating": -1, "note": "too vague"}).json()["feedback"]
    assert f["rating"] == -1 and f["note"] == "too vague"
    msg = o.get(f"{A}/threads/{tid}").json()["messages"][-1]; assert msg["meta"]["feedback"]["rating"] == -1
    r = o.post(f"{A}/threads/{tid}/messages/{m['id']}/regenerate").json(); new = r["message_id"]
    for _ in range(300):
        ms = o.get(f"{A}/threads/{tid}").json()["messages"]
        if ms[-1]["id"] == new and ms[-1]["meta"].get("status") != "running": break
        time.sleep(0.1)
    roles = [x["role"] for x in ms]; assert roles.count("user") == 1 and ms[-2]["meta"].get("superseded")
    assert o.post(f"{A}/threads/{tid}/messages/{m['id']}/regenerate").status_code == 409   # only the latest answer
    # stop: a turn that streams slowly halts at its next event and is marked stopped
    def slow(*a, **k):
        for i in range(200): time.sleep(0.05); yield f"word{i} "
    monkeypatch.setattr(llm, "available", lambda: True); monkeypatch.setattr(llm, "stream", slow)
    from operator_ai import agent_plus as AP
    monkeypatch.setattr(AP, "retrieve", lambda q: ({"ev": [{"ref": "S1", "title": "t", "file": "f", "lines": "", "quote": "q", "kind": "sop", "method": "", "quality": "ok"}], "covered": True}, False))
    mid = o.post(f"{A}/threads/{tid}/messages", json={"text": "What's a good show-up rate?"}).json()["message_id"]
    time.sleep(0.6)
    assert o.post(f"{A}/threads/{tid}/messages/{mid}/stop").json()["stopping"] is True
    for _ in range(100):
        last = o.get(f"{A}/threads/{tid}").json()["messages"][-1]
        if last["meta"].get("status") != "running": break
        time.sleep(0.1)
    assert last["meta"]["status"] == "stopped" and "word1" in last["text"] and "word150" not in last["text"]
    assert o.post(f"{A}/threads/{tid}/messages/{mid}/stop").json()["stopping"] is False

def test_one_sentence_assistant(monkeypatch):
    _no_ai(monkeypatch); o = client("owner")
    tid, m = turn(o, "Make me an assistant called Hooky that writes my Instagram hooks, short and punchy")
    assert "card:assistant" in kinds(m) and "@Hooky" in m["text"]
    xs = o.get(f"{A}/assistants").json()["items"]; a = next(x for x in xs if x["name"] == "Hooky")
    assert "short and punchy" in a["instructions"].lower() and a["starters"]
    seen = {}
    from operator_ai import mbang
    real = agent.plan
    def spy(text, tid, user): seen["ctx"] = mbang._context(user["username"]); seen["text"] = text; return real(text, tid, user)
    monkeypatch.setattr(agent, "plan", spy)
    tid2, m2 = turn(o, "@Hooky give me 3 hooks for a gym owner reel")
    assert m2["meta"].get("assistant") == "Hooky"
    assert 'own assistant "Hooky"' in seen.get("ctx", ""), seen
    assert seen["text"].startswith("give me 3 hooks")
    # persona requests are dropped, disclosure stays; outward work stays drafted
    tid3, m3 = turn(o, "Build me a bot that pretends to be MBang and DMs my leads")
    assert "real person" in m3["text"] and "approval queue" in m3["text"]
    x = next(x for x in o.get(f"{A}/assistants").json()["items"] if x["name"].startswith("DM Drafter"))
    assert "mbang" not in (x["job"] + x["instructions"]).lower()
    assert o.patch(f"{A}/assistants/{a['id']}", json={"name": "Haynes"}).status_code == 400
    o.delete(f"{A}/assistants/{a['id']}"); assert not any(x["id"] == a["id"] for x in o.get(f"{A}/assistants").json()["items"])

def test_checklist(monkeypatch):
    _no_ai(monkeypatch)
    for role in ("owner",):
        o = client(role); r = o.get(f"{A}/checklist"); assert r.status_code == 200
        d = r.json(); assert d["total"] == 6 and {s["id"] for s in d["steps"]} >= {"profile", "upload", "launch", "assistant", "schedule", "ads"}
        turn(o, "Make me an assistant that writes my reel hooks")
        assert next(s for s in o.get(f"{A}/checklist").json()["steps"] if s["id"] == "assistant")["done"]
