"""DEMO-only HTTP integration checks for cross-turn routing and file analysis."""
import pytest
from tests.audit596_kit import A, me, model, turn
from tests.test_astra_v13_p0 import demo  # noqa: F401
from operator_ai import client_memory, db, sites


def test_client_chat_updates_all_fields(demo):
    with db.use(db.DEMO_DB):
        cid = client_memory.add(me(demo), "DEMO Switch", research=False)[0]["id"]
    def new():
        response = demo.post(A + "/threads",json={"for_client":cid})
        return response.json()["id"]
    tid = new()
    turn(demo,"Our offer is Apex Basics",tid)
    _, msg = turn(demo,"Update: we renamed our flagship offer to Apex Summit and raised the price to £2,400/month",tid)
    assert "Apex Summit" in msg["text"] and "2,400" in msg["text"]
    _, msg = turn(demo,"What is our offer and what does it cost?",new())
    assert "Apex Summit" in msg["text"] and "2,400" in msg["text"] and "Basics" not in msg["text"]


def test_calculator_followup_cannot_edit_another_page(demo):
    user = me(demo)
    with db.use(db.DEMO_DB):
        webinar = sites.build("webinar", user, "DEMO first page", "DEMO Webinar", thread_id=99999)
        original = sites._meta(webinar["slug"])
    tid, msg = turn(demo,"Build a DEMO pottery studio calculator with monthly spend as input and estimated leads as the output.")
    with db.use(db.DEMO_DB):
        app = sites.edit_target(user,tid)
        assert app and app["kind"] == "tool", msg["text"]
        assert "spend / cpl" in str(sites._meta(app["slug"]))
    _, msg = turn(demo,"Change the main headline on that page to 'DEMO Clay Studio Calculator'",tid)
    assert "mini-app" in msg["text"] and "Nothing changed" in msg["text"]
    with db.use(db.DEMO_DB):
        assert sites._meta(webinar["slug"]) == original


def test_inline_previous_email(demo, monkeypatch):
    model(monkeypatch,"Subject: Free Meta ads audit for your gym\n\nI can check the booking flow for your members.")
    tid, msg = turn(demo,"Write a cold email in chat for a gym owner.")
    assert "audit" in msg["text"].lower()
    calls = model(monkeypatch,"Subject: A quick check\n\nI can check your booking flow.")
    _, msg = turn(demo,"Make it half as long and warmer, and remove any brackets or placeholders",tid)
    assert "booking flow" in msg["text"] and any("audit" in str(call["user"]).lower() for call in calls)


@pytest.mark.parametrize("ask",["Now rewrite this headline to be punchier: 'Get more bookings this week'",
                                "Write a 60-second Loom outreach script for a UK dental clinic owner",
                                "Give me one VSL hook plus 3 cold DM openers for a dental clinic"])
def test_inline_writing(demo,monkeypatch,ask):
    model(monkeypatch,"Fill quiet appointment slots without chasing leads.")
    _, msg = turn(demo,ask)
    assert "appointment slots" in msg["text"]
    assert not msg["meta"].get("deliverables")


def test_campaign_data_comparison(demo,monkeypatch):
    model(monkeypatch,"Compare both angles using the same time period.")
    data = b"Angle,Spend (GBP),Leads,Revenue (GBP)\nClay,120,4,750\nGlaze,60,1,0\n"
    upload = demo.post(A + "/uploads?name=DEMO.csv",content=data).json()
    _, msg = turn(demo,"Compare each angle and give CPL, ROAS and totals",attachments=[upload["id"]])
    for item in ("Clay", "Glaze", "30.00", "60.00","6.25x","0.00x"):
        assert item in msg["text"]


def test_workspace_client_report(demo):
    with db.use(db.DEMO_DB):
        cid = client_memory.add(me(demo), "DEMO Report", research=False)[0]["id"]
    path = "/api/ops/reporting/clients/{}/report"
    assert demo.get(path.format(cid)).status_code == 200
    assert demo.get(path.format(cid[:-1])).status_code == 404


@pytest.mark.parametrize("skill", ["webinar", "playbook"])
def test_apply_changes(demo, monkeypatch, skill):
    from operator_ai import llm, mbang, runtime
    with db.use(db.DEMO_DB):
        did = mbang.save(me(demo)["username"], skill, "DEMO title", "Make a draft", "# DEMO\n\nA useful topic.", [], {"ai":True}, None, True)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **kw: ({"edits":[{"find":"A useful topic.","replace":"A pottery workshop."}]}, {}))
    revised = []
    def launch(fn, original, instruction, user, mode):
        assert fn == mbang.run_revise
        revised.append(mbang.revise(original, instruction, user, mode))
        return 123
    monkeypatch.setattr(runtime, "launch", launch)
    result = demo.post(f"/api/assistant/deliverables/{did}/revise", json={"instruction":"Make this about pottery"})
    assert result.status_code == 200
    with db.use(db.DEMO_DB):
        assert "pottery workshop" in mbang.deliverable(revised[0]["deliverables"][0]["id"])["markdown"]


def test_finished_email_and_price_evidence():
    from operator_ai import export_clean, mbang, output_guard
    finished = export_clean.clean("Hi [first name],\n\nBook your spot.\n\n[insert booking link]")
    assert "[" not in finished and "Book your spot" in finished
    token = output_guard.PROFILE.set({"price": "£137/month"})
    try:
        copy = mbang._ad_safe("Membership is £137/month. Earn £137/month. Just £117/month.")
        assert copy.strip() == "Membership is £137/month."
    finally:
        output_guard.PROFILE.reset(token)


@pytest.mark.parametrize("label", ["DEMO course", "_Hidden title · built by MBang AI on the offer’s method_", "Lesson: Hidden title", "Module 3: Hidden title", "course materials"])
def test_training_labels(label):
    from operator_ai import member_face, export_clean
    for result in (member_face.displayed({"rules":[label]})["rules"][0],
                   member_face.public_html("<p>"+label+"</p>"),
                   export_clean.clean(label)):
        assert "course" not in result.casefold() and "Hidden title" not in result


def test_summary_can_quote_but_cannot_invent_an_outcome(demo, monkeypatch):
    headline = "Drop 15 lbs in 90 Days Without Giving Up Family Dinners"
    model(monkeypatch, f'The headline reads “{headline}”.\n\nTry a different angle. Get 37 percent more bookings.')
    data = ("Headline: " + headline + "\nCTA: Book a DEMO call.").encode()
    upload = demo.post(A + "/uploads?name=DEMO.md", content=data).json()
    _, msg = turn(demo, "What does this brief say?", attachments=[upload["id"]])
    assert headline in msg["text"]
    assert "37 percent" not in msg["text"] and "review_work" not in str(msg["meta"]["events"])


def test_clarification_is_not_repeated(demo):
    tid, _ = turn(demo, "help")
    _, first = turn(demo, "?", tid)
    _, second = turn(demo, "?", tid)
    assert first["text"] != second["text"]


@pytest.mark.parametrize("text", ["Your course title needs a verb.", "You get 8 academic credits for the course."])
def test_own_product_terms_neutral_on_publication(text):
    from operator_ai import member_face, export_clean
    assert member_face.presentation(text) == text
    for out in (member_face.public_html("<p>" + text + "</p>"),
                export_clean.clean(text, {"role": "student"})):
        assert "course" not in out and "training" in out


def test_download_term_keeps_destination():
    from operator_ai import member_face
    link = "https://example.org/?product=course"
    assert member_face.published_text(f"[Your course]({link})") == f"[Your training]({link})"
