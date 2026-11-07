"""Per-member long-term memory (member_memory): durable rows in the member's own workspace DB, auto-saved from chats, recalled in a new
chat after logging out and in again, editable/deletable by the member, and strictly private (member A never sees member B)."""
import secrets, time
from pathlib import Path
from operator_ai import db, member_memory as MM, agent_memory
from tests.test_parity_v3 import client, _no_ai
from tests.test_agent import turn

A = "/api/mbang/agent"

def test_extract_picks_up_facts_goals_prefs_progress_not_questions():
    got = MM.extract("My niche is dental clinics in Leeds. I sell a £3k/month ads retainer. My goal is to sign 5 clinics by January. "
                     "I prefer short punchy copy. This week we booked 7 calls. What's my best hook? Build me a funnel.")
    kinds = [k for k, _, _ in got]; texts = " | ".join(t for _, t, _ in got)
    assert {"fact", "goal", "preference", "progress"} <= set(kinds), got
    assert "dental clinics" in texts and "£3k/month" in texts and "5 clinics" in texts and "booked 7 calls" in texts
    assert "best hook" not in texts and "funnel" not in texts
    assert MM.extract("my api key is sk-abcdefghijklmnop") == []

def test_crud_keyed_update_and_isolation_between_members_and_workspaces(tmp_path):
    a, b = "mm-a-" + secrets.token_hex(3), "mm-b-" + secrets.token_hex(3)
    with db.use(db.DB):
        i = MM.save(a, "fact", "My niche is roofers", key="my niche")
        MM.save(a, "fact", "My niche is plumbers", key="my niche")          # same key: replaced, not duplicated
        assert [r["text"] for r in MM.list_(a, ["fact"])] == ["My niche is plumbers"]
        assert MM.list_(b) == [] and MM.get(b, i) is None and MM.edit(b, i, "hacked") is None and MM.delete(b, i) is False
        assert MM.edit(a, i, "My niche is HVAC companies")["text"] == "My niche is HVAC companies"
        assert "HVAC" in MM.block(a, "how should I target my niche?") and MM.block(b, "how should I target my niche?") == ""
    other = tmp_path / "tenant_other.db"
    with db.use(str(other)):                                             # a different workspace database: A's rows don't exist there
        assert MM.list_(a) == []
        MM.save(a, "fact", "Other workspace fact")
    with db.use(db.DB):
        assert all("Other workspace" not in r["text"] for r in MM.list_(a))
        assert MM.delete(a, i) and MM.list_(a, ["fact"]) == []

def test_legacy_json_notes_are_imported_once(tmp_path, monkeypatch):
    u = "mm-legacy-" + secrets.token_hex(3)
    f = tmp_path / f"{u}.json"; f.write_text('[{"fact": "our price is 2000", "at": 1}]')
    monkeypatch.setattr(agent_memory, "_p", lambda user: f)
    with db.use(db.DB):
        assert [x["fact"] for x in agent_memory.items(u)] == ["our price is 2000"]
        assert not f.exists() and f.with_suffix(".json.migrated").exists()
        assert agent_memory.forget(u, "price") == 1 and agent_memory.items(u) == []

def test_memory_survives_logout_login_and_is_used_in_a_new_chat(monkeypatch):
    _no_ai(monkeypatch)
    s = client("student")
    tid1, m1 = turn(s, "Quick context about me. My niche is dental clinics in Leeds. My goal is to sign 5 clinics by January. I prefer short punchy copy.")
    # after_turn runs just after the turn's status flips to done, so give the chat summary a moment to land (pkg20: was a race)
    for _ in range(50):
        items = s.get(f"{A}/memory/all").json()["items"]
        if any(i["kind"] == "conversation" and i["thread_id"] == tid1 for i in items): break
        time.sleep(0.1)
    texts = " | ".join(i["text"] for i in items)
    assert "dental clinics" in texts and "5 clinics" in texts and "short punchy" in texts, texts
    assert any(i["kind"] == "conversation" and i["thread_id"] == tid1 for i in items)
    s.post("/api/auth/logout")
    s2 = client("student")                                               # a fresh session (new login)
    tid2, m2 = turn(s2, "What's my niche?")
    assert tid2 != tid1 and "dental clinics" in m2["text"], m2["text"]
    tid3, m3 = turn(s2, "What did we talk about last time?")
    assert "dental clinics" in m3["text"] and "Our recent chats" in m3["text"], m3["text"]
    # privacy: another member sees none of it, can't edit or delete it
    o = client("coach")
    assert all("dental" not in i["text"] for i in o.get(f"{A}/memory/all").json()["items"])
    nid = next(i["id"] for i in items if i["kind"] == "fact" and "dental" in i["text"])
    assert o.patch(f"{A}/memory/{nid}", json={"text": "x"}).status_code == 404 and o.delete(f"{A}/memory/{nid}").status_code == 404
    # the member edits and deletes their own
    assert s2.patch(f"{A}/memory/{nid}", json={"text": "My niche is orthodontists in Leeds"}).json()["item"]["text"].startswith("My niche is ortho")
    assert "orthodontists" in turn(s2, "What's my niche?")[1]["text"]
    assert s2.delete(f"{A}/memory/{nid}").json()["deleted"] == nid
    assert s2.post(f"{A}/memory/item", json={"kind": "fact", "text": "my password is hunter2"}).status_code == 400
    assert s2.delete(f"{A}/memory/all/everything").json()["removed"] >= 1 and s2.get(f"{A}/memory/all").json()["items"] == []
