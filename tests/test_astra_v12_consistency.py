from operator_ai import chat_capture, grok_web, member_face, member_memory
from tests.audit596_kit import client, model_off, turn
from tests.test_astra_v12_memory import LAUNCH


def test_multiple_attributes():
    facts = chat_capture.facts("We're based in London and use DEMO Studio. We sell DEMO coaching for founders at £900/mo.")
    assert facts["location"] == "Location: London"
    assert "DEMO Studio" in facts["tools"]
    assert "DEMO coaching" in facts["offer"]
    assert facts["price"] == "Price: £900/mo"
    assert facts["audience"] == "Audience: founders"


def test_generated_prose():
    assert grok_web.source_title("DEMO offerexample.invalid", "https://example.invalid/") == "DEMO offer · example.invalid"
    assert member_face.scrub("Simple. Simple. What's the gap?Follow-up 3") == "Simple. What's the gap? Follow-up 3"


def test_fresh_thread_hooks(monkeypatch):
    model_off(monkeypatch)
    c = client()
    try:
        turn(c, LAUNCH)
        turn(c, "Actually I raised my DEMO fitness coaching offer price from £1,800/mo to £2,200/mo.")
        _, message = turn(c, "Write me 3 ad hooks")
        for word in ("fitness coaching", "busy founders in London", "£2,200/mo", "3."):
            assert word in message["text"]
        assert "1,800" not in message["text"]
        user = c.get("/api/me").json()["user"]["username"]
        assert len([r for r in member_memory.list_(user, ["fact"]) if r["key"] == "price"]) == 1
    finally:
        c.__exit__(None,None,None)


def test_member_denied(monkeypatch):
    from operator_ai import auth
    model_off(monkeypatch)
    c = client()
    try:
        current = auth.current
        monkeypatch.setattr(auth, "current", lambda request: {**current(request), "role":"member"})
        for path in ("/api/office/usage", "/api/owner/members", "/api/kb", "/api/credits/billing"):
            assert c.get(path).status_code == 403, path
    finally:
        c.__exit__(None,None,None)


def test_version_exports(monkeypatch):
    from io import BytesIO
    import subprocess
    import zipfile
    from operator_ai import deliverable_export, mbang
    from tests.audit596_kit import me
    model_off(monkeypatch)
    c = client()
    try:
        u = me(c)
        ids = []
        for n in (1,2):
            meta = {"version":n, "ai":False}
            if ids:
                meta.update(root=ids[0],edited_from=ids[0])
            md = f"# DEMO draft {n}\n\nJoin the DEMO coaching programme.\n\n_AI-generated draft by MBang AI. Check it before you use it._"
            did = mbang.save(u["username"], "email", f"DEMO draft {n}", "DEMO email", md, [], meta, None, False)
            ids.append(did)
            prefix = f"/api/mbang/deliverables/{did}/"
            def download(path):
                r = c.get(path)
                assert r.status_code == 200
                return r.content
            printed = download(prefix+"print").decode()
            assert f"v{n} ·" in printed
            files = deliverable_export.export(u, {"id":did})["files"]
            pdf = download(next(f["url"] for f in files if f["fmt"]=="PDF"))
            with zipfile.ZipFile(BytesIO(download(prefix+"docx"))) as doc:
                word = doc.read("word/document.xml").decode()
            for body in (printed, download(prefix+"md").decode(), word,
                         subprocess.check_output(["pdftotext","-","-"],input=pdf).decode()):
                assert "DEMO" in body
                assert "programme" not in body.lower()
                assert "AI-generated draft" not in body
        rows = c.get(prefix+"versions").json()["items"]
        assert [x["id"] for x in rows] == ids
        assert rows[0]["created"] < rows[1]["created"]
    finally:
        c.__exit__(None,None,None)


def test_final_output():
    from operator_ai import agent, voice_style
    legacy = voice_style.depersonalise("I built my agency.")
    assert "programme" not in member_face.scrub(legacy).lower()
    assert "programme" not in agent.safe("Join the DEMO coaching programme.").lower()
    for label in ("Higgsfield", "Kling", "Claude", "GPT", "Grok", "Anthropic", "OpenAI", "xAI", "ffmpeg", "Haynes"):
        assert label.casefold() not in agent.safe(f"Draft created by {label}.").casefold()


def test_price_context_needs_a_subject_for_creative_titles():
    from operator_ai.agent_memory import scoped
    price = "MEMBER MEMORY\n- [fact] Price: £900"
    assert "£900" not in scoped(price, "Suggest two subject lines")
    assert "£900" in scoped(price, "Include the price in the subject line")
    assert "£900" in scoped(price+"\n- [fact] Offer: DEMO coaching", "Write a title")
    assert "No hype" in scoped(price+"\n- [preference] No hype", "Write a title")
