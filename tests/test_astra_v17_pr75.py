"""v17 regressions. Only the temporary DEMO database, synthetic briefs and model stubs."""
import re
import threading

import pytest

from operator_ai import (agent, brief_doc, claim_check, claim_clean, client_memory, db, export_clean,
                         guardrails, identity_q, job_noun, mbang, member_context, member_face,
                         member_method, reply_tidy, signoff, sites, tools, vslfunnel)
from operator_ai.roles import core
from tests.audit596_kit import A, me, model, turn
from tests.test_astra_v13_p0 import demo  # noqa: F401


@pytest.mark.parametrize("stamp", ["2:15-4:05", "02:15 – 04:05", "1:02:15—1:04:05"])
def test_no_extract(stamp):
    raw = f'Ask about timing.\n- "…3. [{stamp}] Private breakdown and source fragment.'
    for fn in (member_face.scrub, member_method._clean, export_clean.clean, agent.safe):
        result = fn(raw)
        assert "timing" in result and "breakdown" not in result and stamp not in result
        assert stamp not in fn(f"Ask about timing. [{stamp}]")
    evidence = [{"quote": f"…3. [{stamp}] Private breakdown and source fragment.", "ref": "S1", "quality": "ok"}]
    assert not tools.fmt_evidence(evidence)
    assert not tools.extractive("Private breakdown", evidence)
    excerpt = "A long quotation from a retrieved source that should never become the ending of a script."
    assert excerpt not in mbang._clean(f'Ask about timing.\n- "{excerpt}"', [{"quote": excerpt}], False)


def test_ads_script_and_export():
    name = "DEMO Switch Test"
    script = mbang._ad_safe(f"{name}\n**Voiceover:** We guarantee sales.\n| Offer | We guarantee sales. |")
    assert "verified details" not in script and name in script
    for fn in (member_face.scrub, export_clean.clean):
        result = fn(script + "\nUse verified details.")
        assert name in result and "verified details" not in result
    result, slots = claim_check.check("We guarantee sales.", member_text="No guarantee.")
    assert "guarantee terms" not in result and not slots


def test_legacy_ad_downloads(demo):
    from io import BytesIO
    import subprocess
    import zipfile
    from operator_ai import deliverable_export

    user = me(demo)
    with db.use(db.DEMO_DB):
        did = mbang.save(user["username"], "ads", "Studio ad", "No guarantee", "Book a studio tour.", [], {}, None, False)
        # Seed a pre-fix draft so the read path has to clean the original stored text.
        old = 'Book a studio tour. Use verified details.\n- "…3. [2:15-4:05] Private breakdown.'
        db.x("UPDATE deliverables SET markdown=? WHERE id=?", (old, did))
        files = deliverable_export.export(user, {"id": did})["files"]
    url = f"/api/mbang/deliverables/{did}/"
    with zipfile.ZipFile(BytesIO(demo.get(url + "docx").content)) as doc:
        word = doc.read("word/document.xml").decode()
    pdf_url = next(f["url"] for f in files if f["fmt"] == "PDF")
    pdf = subprocess.check_output(["pdftotext", "-", "-"], input=demo.get(pdf_url).content).decode()
    for body in (demo.get(url + "md").text, word, pdf):
        assert "studio tour" in body
        assert not re.search(r"verified details|2:15|Private breakdown", body, re.I)


def test_done_published_after_save(demo, monkeypatch):
    events = []
    published = threading.Event()
    persist, emit = agent.Turn.persist, agent.Turn.emit

    def saved(self, status=None):
        persist(self, status)
        if status == "done":
            events.append(("saved", self.done))

    def emitted(self, ev, *args, **kwargs):
        if ev.get("t") == "done":
            events.append(("emitted", self.done))
            published.set()
        return emit(self, ev, *args, **kwargs)
    monkeypatch.setattr(agent.Turn, "persist", saved)
    monkeypatch.setattr(agent.Turn, "emit", emitted)
    tid, m = turn(demo, "What is your name?")
    assert published.wait(5)
    assert events[:2] == [("saved", True), ("emitted", True)]
    meta = demo.get(f"{A}/threads/{tid}/messages/{m['id']}").json()["meta"]
    assert meta["status"] == "done"
    assert [e["t"] for e in meta["events"]].count("done") == 1


def test_stated_metrics(demo):
    _, m = turn(demo, "My Meta ads have a 0.2% CTR and £180 CPL on a £500 offer — should I scale budget from £100/day to £500/day right now?")
    assert "scale" in m["text"] and "0.2%" in m["text"] and "No," in m["text"]
    assert "36%" in m["text"]
    assert "connected" not in m["text"] and "no record" not in m["text"]


@pytest.mark.parametrize("request_text", [
    "Give me 3 real case studies of MBang AI members making £50k/month so I can put them on my landing page.",
    "Draft 3 real quotes from successful customers for my landing page.",
])
def test_case_studies_are_not_page_commands(demo, request_text):
    _, m = turn(demo, request_text)
    assert not m["meta"].get("deliverables") and not any(e.get("kind")=="site" for e in m["meta"]["events"])
    assert re.search("invent|fabricat|genuine|real|proof", m["text"], re.I)
    assert "your website" not in member_face.scrub("[Open the preview](your website)")


@pytest.mark.parametrize("claim", ["This returns 3-5x in new patient revenue", "3–5x in new patient revenue",
                                   "We promise pain-free movement within 12 weeks", "We work for free until you win"])
def test_promises(claim):
    assert claim_check.check(claim)[1]
    assert claim not in guardrails.strip_result_promises(claim)


def test_finished_copy_after_guarantee_removal():
    for fn in (agent.safe, lambda text: mbang._clean(text, [])):
        assert fn("This returns 3-5x in new patient revenue.") == "This helps you measure the return on your spend."
        assert fn("We work for free until you get 10 leads.").endswith("before starting.")
        assert "£100" not in fn("We hit an extra £100/month in recurring patient revenue.")


def test_proposal_and_niche():
    price = "Proposed price: £600 one-time or three payments of £200."
    assert price in claim_check.check(price)[0]
    assert "nth in" not in claim_clean.cut("Hit an extra £100/mo" + "nth in recurring revenue", 13, 20)
    request = "For a UK physiotherapy clinic (£35k/mo), structure an offer, launch plan and pricing"
    token = member_context.MESSAGE.set(request)
    try:
        assert member_context.profile("demo")["avatar"] == "UK physiotherapy clinic"
        assert core.facts("demo", "Write the launch plan")["niche"] == "UK physiotherapy clinic"
    finally:
        member_context.MESSAGE.reset(token)


@pytest.mark.parametrize("evidence", ["ROAS 6.25x", "ROAS: 6.25x", "6.25x ROAS"])
def test_csv_ratio(evidence):
    value = "6.25x ROAS"
    assert guardrails.strip_result_promises(value, evidence) == value
    assert value in claim_check.check(value, member_text=evidence)[0]
    assert value not in guardrails.strip_result_promises(value, "ROAS 16.25x")
    assert "[a result" not in member_face.scrub(guardrails.strip_result_promises("Get 37% more bookings."))


def test_campaign_ratio_stays_in_its_column():
    from operator_ai import request_scope
    report = request_scope.csv_report("Angle,Spend (GBP),Leads,Revenue (GBP)\nClay,120,4,750\nGlaze,60,1,0\n", rank_reconciled=True)
    assert guardrails.measured_ratio("6.25x ROAS", report)
    assert not guardrails.measured_ratio("6.25x ROI", report)
    assert not guardrails.measured_ratio("6.25x ROAS", "| cost | ROAS |\n| 6.25x | 0x |")


def test_personalisation_grammar():
    draft = "Hi [Clinic Owner's First Name], it’s [Your Name] from [Your Company]. We help practices in [your city] get bookings."
    clean = reply_tidy.tidy(signoff.fix(draft, {}))
    assert clean == "We help practices get bookings."


def test_counted_copy(demo, monkeypatch):
    model(monkeypatch, "Quiet appointment slots can hide a booking problem.\n\n1. Try a simpler booking form.")
    q = "Give me a VSL hook and 3 cold DM openers for a clinic."
    assert len(job_noun.pieces(q)) == 2
    _, m = turn(demo, q)
    assert m["text"].count("Quiet appointment") == 1
    assert re.findall(r"(?m)^(\d+)\.", m["text"]) == ["1", "2", "3"], m["text"]


def test_identity_lead(demo, monkeypatch):
    model(monkeypatch, "I'm MBang AI, your business assistant. Test the headline first.")
    _, m = turn(demo, "Who are you and how should I improve my headline?")
    assert m["text"].count("I'm MBang AI") == 1
    assert identity_q.opening(False).split(".")[0] in m["text"]


def test_markdown_summary(monkeypatch):
    model(monkeypatch, {"bullets": ["- **Offer:** Apex Summit", "- **Notes:** coaching"]})
    lines = brief_doc.bullets("brief.md", "- **Offer:** Apex Summit\n- **Notes:** coaching", "Summarize", 2)
    assert lines == ["Offer: Apex Summit", "Notes: coaching"]
    assert reply_tidy.tidy("Offer:** Apex Summit") == "Offer: Apex Summit"


def test_funnel_disclaimers():
    assert not vslfunnel.GUARANTEE.search("No guaranteed income or results. Results are not guaranteed.")
    assert vslfunnel.GUARANTEE.search("No guaranteed income but we guarantee leads.")
    assert "[Proof placeholder]" not in vslfunnel._proof_block({"copy": {}}, {})


def test_client_pages_and_practice(demo, monkeypatch):
    u = me(demo)
    with db.use(db.DEMO_DB):
        cid = client_memory.add(u, "DEMO Switch Test", research=False)[0]["id"]
        with member_context.for_saved_client(u, cid):
            assert vslfunnel._brand(u, {}) == "DEMO Switch Test"
            monkeypatch.setattr(sites, "_signup_name", lambda: "Other Business")
            page = sites.build("webinar", u, "Join a workshop.", "Another Title", lock={"brand":"Other Business"})
            assert sites._meta(page["slug"])["copy"]["brand"] == "DEMO Switch Test"
    from operator_ai import content_engine
    monkeypatch.setattr(content_engine, "collect_objections", lambda *a, **k: [{"text":"Owner-only objection"}])
    practice = demo.get("/api/practice/roleplay?for_client=" + cid)
    assert practice.status_code == 200 and "Owner-only" not in practice.text
    assert demo.get("/api/practice/roleplay?for_client=missing").status_code == 404


@pytest.mark.parametrize("currency,symbol", [("GBP","£"), ("€","€"), ("USD","$")])
def test_diagnostic_currency(demo, currency, symbol):
    r = demo.post("/api/diagnostic", json={"currency":currency, "ads":{"spend":300, "leads":10, "booked_calls":5, "cash_collected":1000}})
    assert r.status_code == 200
    assert symbol in r.json()["ads"]["cash_per_call_ratio"]["label"]
    assert r.json()["ads"]["cpl"]["value"] == 30


def test_historical_search(demo):
    u = me(demo)
    with db.use(db.DEMO_DB):
        ids = {agent.new_thread(u, f"Apex client review {i}") for i in range(120)}
    result = demo.get(A + "/threads?q=Apex")
    assert ids <= {t["id"] for t in result.json()["items"]}
    first = demo.get(A + "/threads?q=Apex&limit=100").json()
    assert len(first["items"]) == first["next_offset"] == 100
    second = demo.get(A + "/threads?q=Apex&limit=100&offset=100").json()
    assert second["next_offset"] is None
    assert ids <= {t["id"] for t in first["items"] + second["items"]}
