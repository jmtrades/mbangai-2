"""Retest 29b01706 (20 Nov 2026): items 4 (A16 invented client details, placeholders; Loom/unfetchable links), 5 (G3/G16 funnel URL
review) and 7 (G19 Pipeline "Draft follow-up"). No network (every fetch is faked), no model calls."""
import json, uuid

import pytest

from operator_ai import review_guard as RG, review_input as RI

VSL = ("Most dads I talk to want to get fit but think they need two hours a day. My 12-week programme takes 20 minutes, three times a week. "
       "Book a call and I'll show you how it works.")


# ---- item 4: no invented client situations, no visible placeholders ---------------------------------------------------------
def test_rewrite_drops_invented_client_situation_and_leaves_no_slot():
    rw = ("Between a full-time job and the kids' activities, you never get time to train. "
          "My 12-week programme takes 20 minutes, three times a week. Book a call and I'll show you how it works.")
    out = RG.clean_rewrite(rw, VSL, {})
    assert "full-time job" not in out and "kids" not in out
    assert "_(add" not in out and "real situation" not in out and "[" not in out
    assert "20 minutes, three times a week" in out


def test_saved_profile_facts_are_allowed():
    rw = "Between a full-time job and the kids' activities, you never get time to train. Twenty minutes fits."
    prof = {"audience": "dads with a full-time job and young kids"}
    assert "full-time job" in RG.clean_rewrite(rw, VSL, prof)


def test_scenario_lines_are_dropped_not_slotted():
    out = RG.clean_rewrite("You've tried quick apps and weekend bursts. You grind through meetings, come home wrecked. Train 20 minutes.", VSL, {})
    assert "quick apps" not in out and "come home wrecked" not in out and RG.SCENE_SLOT not in out and "_(add" not in out
    assert "Train 20 minutes." in out


def test_first_name_and_insert_placeholders_never_show():
    rw = "Hi [First Name], here's the plan. [Insert a real, verifiable result here]. Book here: [Booking Link]. Train 20 minutes [E2]."
    out = RG.clean_rewrite(rw, VSL, {})
    assert out.startswith("Hi there,") and "[First Name]" not in out and "Insert" not in out and "_(add" not in out
    assert "your booking link" in out and "Train 20 minutes" in out and "[E2]" not in out
    assert "https://cal.example/dad" in RG.clean_rewrite("Book: [Booking Link]", VSL, {"booking_link": "https://cal.example/dad"})


def test_clean_review_covers_findings_verdict_and_deep_fixes():
    out = RG.clean_review({"criteria": [{"quote": "", "issue": "It ignores the full-time job squeeze. Hook is weak.", "fix": "Lead with the 20 minutes."}],
                           "summary": "Solid offer. Speak to their kids' activities.", "top_fixes": ["Name the 20 minutes [E1]."], "rewrite": "",
                           "deep": {"verdict": "Good bones. Your client juggles a full-time job.", "rewrite": "[First Name], train 20 minutes.",
                                    "fixes": [{"title": "Hook", "after": "Between work and kids, you have 20 minutes.", "why": "Specific."},
                                              {"title": "CTA", "after": "Book a call.", "why": "One ask."}],
                                    "next_moves": ["Add _(add your client's real situation, in their words)_.", "Film it this week."]}}, VSL, {})
    blob = json.dumps(out)
    for bad in ("full-time", "kids", "_(add", "[First Name]", "real situation"):
        assert bad not in blob, bad
    assert out["criteria"][0]["issue"] == "Hook is weak." and [f["title"] for f in out["deep"]["fixes"]] == ["CTA"]
    assert out["deep"]["next_moves"] == ["Film it this week."] and "Name the 20 minutes" in out["top_fixes"][0] and "[E1]" not in out["top_fixes"][0]


# ---- item 4/5: links are fetched, unfetchable links are never scored or charged --------------------------------------------
def test_link_of_tells_a_link_review_from_pasted_copy():
    assert RI.link_of("https://www.loom.com/share/abc123") == "https://www.loom.com/share/abc123"
    assert RI.link_of("Review my VSL please https://www.loom.com/share/abc123.") == "https://www.loom.com/share/abc123"
    assert RI.link_of("https://example.com") == "https://example.com"
    long_ask = "Can you review my funnel page and tell me what to fix on the hook, the offer, the proof and the form " * 2 + "https://example.com/vsl"
    assert RI.link_of(long_ask) == "https://example.com/vsl"
    copy = ("You want to get fit. You don't have time. You've tried everything. You need a plan that fits your week. " * 4) + "Book: https://cal.example/x"
    assert RI.link_of(copy) is None and RI.link_of(VSL) is None
    assert RI.is_video("https://www.loom.com/share/abc") and not RI.is_video("https://example.com")


def test_resolve_video_failure_is_unfetchable(monkeypatch):
    from operator_ai import agent_ops
    def boom(url, max_secs=600): raise FileNotFoundError("yt-dlp")
    monkeypatch.setattr(agent_ops, "fetch_transcript", boom)
    with pytest.raises(RI.Unfetchable) as e:
        RI.resolve("https://www.loom.com/share/abc123")
    assert e.value.msg.startswith("I couldn't open this - paste the transcript") and "no credits" in e.value.msg


def test_resolve_video_with_a_transcript(monkeypatch):
    from operator_ai import agent_ops
    monkeypatch.setattr(agent_ops, "fetch_transcript", lambda url, max_secs=600: {"text": VSL, "duration": 40})
    got = RI.resolve("https://www.loom.com/share/abc123")
    assert got["kind"] == "video" and "20 minutes" in got["text"]


EXAMPLE = {"final_url": "https://example.com/", "status": 200, "title": "Example Domain", "wall": None,
           "text": "Example Domain. This domain is for use in illustrative examples in documents. You may use this domain in literature without prior coordination or asking for permission. More information..."}


def test_resolve_page_uses_the_guarded_fetch(monkeypatch):
    from operator_ai import browser_service as BS
    monkeypatch.setattr(BS, "fetch", lambda url, **k: dict(EXAMPLE))
    got = RI.resolve("https://example.com")
    assert got["kind"] == "page" and "illustrative examples" in got["text"] and got["title"] == "Example Domain"


@pytest.mark.parametrize("page", [None, {**EXAMPLE, "wall": "login_wall"}, {**EXAMPLE, "status": 404}, {**EXAMPLE, "text": "Loading..."}])
def test_resolve_page_failures_are_unfetchable(monkeypatch, page):
    from operator_ai import browser_service as BS
    def fetch(url, **k):
        if page is None: raise BS.BrowseError("That page didn't answer.", "network")
        return dict(page)
    def read_page(url, **k): raise BS.BrowseError("no browser here", "error")
    monkeypatch.setattr(BS, "fetch", fetch); monkeypatch.setattr(BS, "read_page", read_page)
    with pytest.raises(RI.Unfetchable) as e:
        RI.resolve("https://example.com")
    assert e.value.msg.startswith("I couldn't open this")


def test_private_addresses_stay_blocked():
    with pytest.raises(RI.Unfetchable):
        RI.resolve("http://127.0.0.1/admin")
    with pytest.raises(RI.Unfetchable):
        RI.resolve("http://169.254.169.254/latest/meta-data")


@pytest.fixture
def no_charge(monkeypatch):
    from operator_ai import credits, app as A
    calls = []
    monkeypatch.setattr(credits, "debit", lambda *a, **k: calls.append(("debit", a)) or 0)
    monkeypatch.setattr(credits, "charge", lambda *a, **k: calls.append(("charge", a)) or 0)
    launched = []
    monkeypatch.setattr(A, "launch", lambda fn, *a, **k: launched.append(a) or 4242)
    return calls, launched


def test_api_review_loom_link_unfetchable_is_not_scored_or_charged(monkeypatch, no_charge):
    from tests.test_v2 import client
    from operator_ai import agent_ops
    calls, launched = no_charge
    def boom(url, max_secs=600): raise ValueError("That video link didn't open")
    monkeypatch.setattr(agent_ops, "fetch_transcript", boom)
    c = client("owner")
    r = c.post("/api/review", json={"text": "https://www.loom.com/share/0123456789abcdef", "kind": "vsl"})
    assert r.status_code == 422 and r.json()["detail"].startswith("I couldn't open this - paste the transcript")
    assert launched == [] and calls == []


def test_api_review_funnel_url_fetches_the_page_and_reviews_its_text(monkeypatch, no_charge):
    from tests.test_v2 import client
    from operator_ai import browser_service as BS
    calls, launched = no_charge
    seen = []
    monkeypatch.setattr(BS, "fetch", lambda url, **k: seen.append(url) or dict(EXAMPLE))
    c = client("owner")
    r = c.post("/api/review", json={"text": "https://example.com", "kind": "funnel_page"})   # 19 characters: used to be refused
    assert r.status_code == 200 and r.json()["run_id"] == 4242 and r.json()["fetched"]["url"] == "https://example.com/"
    text, kind = launched[0][0], launched[0][1]
    assert "illustrative examples" in text and "https://example.com" not in text.split("\n")[0] and kind == "funnel_page"
    assert seen == ["https://example.com"]


def test_api_review_funnel_url_unfetchable_is_honest(monkeypatch, no_charge):
    from tests.test_v2 import client
    from operator_ai import browser_service as BS
    calls, launched = no_charge
    def fetch(url, **k): raise BS.BrowseError("That page didn't answer.", "network")
    def read_page(url, **k): raise BS.BrowseError("no browser here", "error")
    monkeypatch.setattr(BS, "fetch", fetch); monkeypatch.setattr(BS, "read_page", read_page)
    c = client("owner")
    r = c.post("/api/review", json={"text": "https://example.com", "kind": "funnel_page"})
    assert r.status_code == 422 and r.json()["detail"].startswith("I couldn't open this") and launched == [] and calls == []


def test_reviewer_never_scores_a_bare_link(monkeypatch):
    from tests.test_v2 import client
    from operator_ai import fallback
    from operator_ai.agents import reviewer
    client("owner")
    voided = []
    monkeypatch.setattr(fallback, "void_charge", lambda: voided.append(1) or True)
    out = reviewer.run("https://www.loom.com/share/0123456789abcdef", "vsl", None)
    assert out["score"] is None and out["criteria"] == [] and out["unfetchable"] and out["rewrite"] == "" and voided
    assert out["answer"].startswith("I couldn't open this - paste the transcript")


class Turn:
    def __init__(self, text, tid="t-retest-29b"):
        self.user_text, self.tid, self.steps, self.cards, self.said = text, tid, [], [], []
    def step(self, sid, label="", status="", detail="", **k): self.steps.append({"label": label, "status": status, "detail": detail})
    def emit(self, ev, save=True): self.cards.append(ev); return {"at": len(self.cards)}
    def say(self, s): self.said.append(s)
    def question(self, q, opts): self.said.append(q)


def test_chat_review_of_a_loom_link_is_honest_and_free(monkeypatch):
    from tests.test_v2 import client
    from operator_ai import agent, agent_ops, fallback
    from operator_ai.agents import reviewer
    client("owner")
    def boom(url, max_secs=600): raise FileNotFoundError("yt-dlp")
    monkeypatch.setattr(agent_ops, "fetch_transcript", boom)
    voided = []
    monkeypatch.setattr(fallback, "void_charge", lambda: voided.append(1) or True)
    monkeypatch.setattr(reviewer, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not score")))
    t = Turn("Can you review my VSL? It's for busy dads who want to get fit, I'd love feedback on the hook and close https://www.loom.com/share/0123456789abcdef")
    r = agent.t_review_work(t, "s1", {"kind": "vsl"}, {"username": "owner_demo"})
    assert r["unfetchable"] and r["credits"] == 0 and voided
    assert t.said == [RI.VIDEO_MSG] and not any(c.get("kind") == "review" for c in t.cards)


# ---- item 7: Pipeline "Draft follow-up" creates ONE queued draft ------------------------------------------------------------
def test_pipeline_draft_followup_creates_one_queued_draft_and_sends_nothing():
    from tests.test_v2 import client
    from operator_ai import db
    c = client("owner")
    name = f"Test Lead {uuid.uuid4().hex[:5]}"
    deal = c.post("/api/office/deals", json={"name": name, "company": "Acme", "value": 900, "stage": "contacted"}).json()
    sent = db.q("SELECT COUNT(*) n FROM queue WHERE status='sent'", one=True)["n"]
    r = c.post("/api/inbox/draft", json={"deal_id": deal["id"]})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["ok"] and j["sent"] is False and j["draft"]["status"] in ("pending", "blocked_guardrail") and "Approval queue" in j["message"]
    row = db.q("SELECT * FROM queue WHERE id=?", (j["draft"]["id"],), one=True)
    meta = json.loads(row["meta"])
    assert row["kind"] == "follow-up" and row["recipient"] == name and meta["deal_id"] == deal["id"] and meta["draft_only"]
    # fix-all 81b79317 P1-5: "Test Lead …" is not a person's name, so the greeting is "Hi there," (never "Hi Test," / "Hi Lead,")
    assert row["body"].startswith("Hi there,") and "Acme" not in row["body"] and "[" not in row["body"]
    again = c.post("/api/inbox/draft", json={"deal_id": deal["id"]}).json()
    assert again["existing"] and again["draft"]["id"] == j["draft"]["id"]
    assert db.q("SELECT COUNT(*) n FROM queue WHERE status='sent'", one=True)["n"] == sent


def test_pipeline_draft_followup_uses_the_real_email_and_refuses_closed_deals():
    from tests.test_v2 import client
    from operator_ai import db
    c = client("owner")
    em = f"lead.{uuid.uuid4().hex[:6]}@example.invalid"
    deal = c.post("/api/office/deals", json={"name": "Sam Lee", "email": em, "stage": "proposal"}).json()
    j = c.post("/api/inbox/draft", json={"deal_id": deal["id"]}).json()
    row = db.q("SELECT * FROM queue WHERE id=?", (j["draft"]["id"],), one=True)
    assert row["recipient"] == em and "proposal" in row["body"] and em in j["message"]
    won = c.post("/api/office/deals", json={"name": "Done Deal", "stage": "won"}).json()
    assert c.post("/api/inbox/draft", json={"deal_id": won["id"]}).status_code == 400
    assert c.post("/api/inbox/draft", json={"deal_id": "nope"}).status_code == 404


def test_chat_draft_followup_ask_is_written_to_the_queue_not_refused():
    from tests.test_v2 import client
    from operator_ai import agent, db, api_member_areas as AMA
    c = client("owner")
    name = f"Chat Lead {uuid.uuid4().hex[:5]}"
    c.post("/api/office/deals", json={"name": name, "stage": "lead"})
    ask = f"Draft a short follow-up message for {name} at Acme. They're at the lead stage. Don't send it."
    assert agent.DRAFT_FOLLOWUP.search(ask).group("who") == name and agent.DRAFT_ASK.match(ask)
    assert not agent.DRAFT_ASK.match("Write and send an email to Sam now")
    before = db.q("SELECT COUNT(*) n FROM queue WHERE kind='follow-up' AND recipient=?", (name,), one=True)["n"]
    t = Turn(ask)
    assert AMA.chat_followup_draft(t, ask, {"username": "owner_demo"}) is True
    assert db.q("SELECT COUNT(*) n FROM queue WHERE kind='follow-up' AND recipient=?", (name,), one=True)["n"] == before + 1
    assert "Approval queue" in t.said[-1] and "I don't send" not in " ".join(t.said)
    assert AMA.chat_followup_draft(Turn("x"), "Draft a follow-up for Nobody Known Here", {"username": "owner_demo"}) is False
