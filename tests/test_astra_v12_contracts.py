from pathlib import Path
import re
from operator_ai import auth, office, static_review, owner_analytics, member_memory, chat_capture, agent_memory, write_ask
from tests.audit596_kit import client, model_off, turn


def test_activity(monkeypatch):
    monkeypatch.setattr(auth,"_client",lambda:True)
    for permission in ("team","knowledge","billing","usage","usage_admin"):
        assert not auth.allowed({"role":"member"},permission)
        if permission != "usage_admin":
            assert auth.allowed({"role":"owner"},permission)
    assert not owner_analytics.activated({"runs_done":2,"deliverables":3})
    assert owner_analytics.activated({"chats":1,"deliverables":1})
    for name in ("action:browser_minute","agent: mbang_ai","llm_call","grok-voice-transcribe","higgsfield/kling"):
        assert office.feature_label(name)!=name and "_" not in office.feature_label(name)


def test_image_verdict():
    original = "TEXT ON IMAGE: Fix Lower Back Pain in 6 Weeks Without Surgery. Gaurantee. Click here."
    changes = ["Correct gaurantee to guarantee.","Soften the medical claim to reduce ad rejection risk.","Replace the vague CTA with a clear next step."]
    result,_ = static_review._compose({"reviews":[{"image":1,"detail":"Fix Lower Back Pain","verdict":"revise and test","changes":changes}]},{1:original},{},asked="Give me 3 specific improvements")
    assert result[1].split("\n\n")[0].endswith(".")
    assert "revise and test" not in result[1] and "\n3. " in result[1]


def test_private_memory_api(monkeypatch):
    model_off(monkeypatch)
    c = client()
    try:
        _, m = turn(c,"I'm launching a new DEMO fitness coaching offer at £1,800/mo targeting busy founders in London, and I hate pushy sales scripts.")
        assert not any(e.get("text")=="Reading your request" for e in m["meta"]["events"])
        a = "/api/mbang/agent/memory"
        style = c.get(a+"/style")
        assert "no-store" in style.headers["cache-control"] and "No hype" in style.text
        row = next(x for x in c.get(a+"/all").json()["items"] if x["kind"]=="preference" and "pushy" in x["text"])
        assert c.delete(a+"/"+str(row["id"])).status_code==200
        assert "No hype" not in c.get(a+"/style").text
        assert c.get("/api/profile").json()["filled"]>=3
        assert c.get("/api/mbang/agent/activity-day").json()["turns"]>=1
        _, out = turn(c,"Write me 3 ad hooks")
        assert all(k in out["text"] for k in ("fitness coaching","£1,800","busy founders")), out["text"]
    finally:
        c.__exit__(None,None,None)


def test_capture_boundaries(monkeypatch):
    from operator_ai import llm
    ask = "I'm launching a £1,800/mo fitness offer for London founders and I hate pushy scripts — write me 3 cold emails"
    assert len(member_memory.extract(ask)) == 4
    assert write_ask.short_ask("Write 3 cold Instagram DM openers")[0]==3
    assert not chat_capture.facts("I use spreadsheets?") and not chat_capture.facts("My team is out of ideas for hooks, help")
    block = "MEMBER RULES\n- [fact] Do not spend\nMEMBER MEMORY\n- [goal] DEMO goal\n- [preference] short\n- [fact] studio"
    scoped = agent_memory.scoped(block,"How is my barbershop?")
    assert all(x in scoped for x in ["Do not spend","DEMO goal","short"])
    msg = "Our audience includes founders"
    monkeypatch.setattr(llm, "available", lambda:True)
    monkeypatch.setattr(llm,"chat",lambda *a,**kw: ({"ops":[{"op":"upsert","key":"audience","value":msg},{"op":"supersede","key":"price","value":"£800"}]},{}))
    assert chat_capture.additional(msg,{})=={"audience":msg}


def test_controls():
    def read(f): return Path("web/src/"+f+".tsx").read_text()
    assert re.search('key: "usage", label: "Usage", feature: "usage"',read("App"))
    assert 'window.confirm' in read("views/MyClients") or 'confirm(' in read("views/MyClients")
    assert 'await onChange?.()' in read("components/AgentExtras")
    assert 'Print / Save PDF' in read("components/askbar") and 'Private link' in read("components/askbar")
    assert "template draft" in read("components/Customise") and " · current" in read("components/Customise")
    assert "live_web_read_enabled" not in read("views/KbImport")
    # Legacy input is stripped by draftText. Only the neutral label may be rendered.
    coach = read("views/Coach")
    assert ">Offline draft (no AI used, no credits)</span>" in coach
    assert all("draftText(" in line for line in coach.splitlines() if "Built-in version" in line)
    assert "{w.week} {" in read("components/AgentPlus")
    assert 'client_removed' in read("views/Agent")


def test_console_details():
    views = Path("web/src/views")
    assert 'c.ingested === 1 ? "doc"' in (views / "Console.tsx").read_text()
    assert "x.workspace.trim().toLowerCase() !== x.member" in (views / "SupportQueue.tsx").read_text()
    assert 'v != null && v !== ""' in (views / "Audit.tsx").read_text()
