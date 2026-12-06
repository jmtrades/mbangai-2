"""Real-model review of b789e869 (xAI grok-4.20, 123 calls, full live pack): items R1-R13, one group of tests per item.

Offline and deterministic: no model call, no network. Where the fault only showed with the model on (R7, R8), the test checks the brief
the writer is given and the deterministic net behind it."""
import json, re
from pathlib import Path
from types import SimpleNamespace as NS
import pytest
from operator_ai import (agent, agent_exec as AX, agent_meta as AM, business_fit as BF, config, goal_engine as GE, goal_jobs as GJ,
                         goals, kb_sources, lfs_check, library_licences as LL, llm, mbang, meaning_guard as MG, member_context as MC, provenance, tenancy)
from operator_ai.agents import coach
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

PHYSIO = "business name: Northside Physio; offer: Back pain assessment; price: £45"


class T:
    def __init__(self, text, tid=1): self.user_text, self.tid, self.events, self.said, self.text = text, tid, [], [], ""
    def step(self, sid, **kw): self.events.append({"t": "step", "id": sid, **kw})
    def emit(self, ev, save=True): self.events.append(ev); return ev
    def say(self, text, pace=True): self.said.append(text)


@pytest.fixture(autouse=True)
def nollm(monkeypatch): monkeypatch.setattr(llm, "available", lambda: False)


def _tool(text, user=OWNER):
    r = agent.plan(text, None, user)
    p = r[0] if isinstance(r, tuple) else r
    return ((p.get("calls") or [{}])[0].get("tool"), p)


# ------------------------------------------------------------------------------------------------------------------- R1 chat routing
@pytest.mark.parametrize("rule", ["Never send without approval.", "nothing publishes without approval", "Don't post anything without my sign-off",
                                  "do not send anything unless I've approved it", "Nothing goes out without me approving it first"])
def test_r1_the_approval_phrase_is_a_constraint_not_an_auto_send_request(rule):
    assert AX.keeps_approval(rule)
    assert AX.task_without_approval_rule(rule) == ""
    job = "Follow up everyone who enquired last week"
    for joined in (f"{job}. {rule}", f"{job}, {rule}", f"{job} - {rule}", f"{job} and {rule[0].lower() + rule[1:]}"):
        assert AX.task_without_approval_rule(joined).rstrip(".") == job, joined

def test_r1_an_auto_send_request_is_still_refused():
    for t in ("send my follow-ups automatically without asking me", "don't ask me again, just send them without asking", "auto-send my replies"):
        assert not AX.keeps_approval(t), t
        assert AX.R_AUTOSEND.search(t), t

def test_r1_goals_with_the_phrase_route_on_the_job(net):
    with tenancy.use(tenant()):
        for text, want in (("Follow up everyone who enquired last week, never send without approval", "followups_now"),
                           ("Follow up everyone who enquired last week. Never send without approval.", "followups_now"),
                           ("Chase the leads that went quiet - nothing goes out without my approval", "followups_now"),
                           ("Write me a weekly report of enquiries. Never send without approval.", "report_now"),
                           ("Plan this week's posts for my physio clinic. Nothing publishes without approval.", "build"),
                           ("Plan a week of organic content for my physio clinic - nothing publishes without approval", "build")):
            tool, p = _tool(text)
            assert tool == want, (text, p)
            assert tool != "ex_permission"
        tool, p = _tool("Plan this week's posts for my physio clinic. Nothing publishes without approval.")
        assert p["calls"][0]["skill"] == "content"
        # the same jobs without the phrase go to the same place
        assert _tool("Follow up everyone who enquired last week")[0] == "followups_now"
        assert _tool("Write me a weekly report of enquiries")[0] == "report_now"

def test_r1_the_rule_alone_is_confirmed_and_the_auto_send_ask_still_gets_the_no(net):
    with tenancy.use(tenant()):
        tool, p = _tool("never send without approval")
        assert tool == "ex_permission" and p["calls"][0].get("keeps_approval") and not p["calls"][0].get("auto_send")
        tt = T("never send without approval"); AX.t_ex_permission(tt, 1, p["calls"][0], OWNER)
        assert tt.said[-1].startswith("Yes, and that is already how it works") and "No." not in tt.said[-1][:4]
        tool, p = _tool("send my follow-ups automatically without asking me")
        assert tool == "ex_permission" and p["calls"][0].get("auto_send")
        tt = T("send my follow-ups automatically without asking me"); AX.t_ex_permission(tt, 1, p["calls"][0], OWNER)
        assert tt.said[-1].startswith("No.")

def test_r1_follow_up_now_drafts_only_and_says_so(net):
    with tenancy.use(tenant()):
        tt = T("Follow up everyone who enquired last week"); r = AX.t_followups_now(tt, 1, {}, OWNER)
        assert r["tool"] == "followups_now" and r["final"] and r["drafted"] == 0
        assert "Nothing was sent" in tt.said[-1]
    assert net.calls == []

def test_r1_a_piece_to_write_or_a_repeat_is_not_the_one_off_sweep():
    assert AX.R_FOLLOWUP_NOW.search("follow up with my leads") and AX.R_FOLLOWUP_NOW.search("nudge the people who enquired")
    assert AX.R_FOLLOWUP_WRITE.search("write a follow up sequence for my leads")
    assert not AX.R_FOLLOWUP_NOW.search("write a follow up email")


# ------------------------------------------------------------------------------------------------------------------- R2 goal classifier
@pytest.mark.parametrize("text", ["Follow up people who enquired", "Chase up the enquiries that went quiet", "Get back to everyone who enquired but didn't book",
                                  "Re-engage old enquiries and book them in for assessments", "Nudge people who enquired about the back pain assessment",
                                  "Bring back enquiries that went cold", "follow up my inbound leads",
                                  "Follow up every enquiry from the last 30 days that never booked an assessment"])
def test_r2_follow_up_goals_are_follow_ups(text):
    assert GE._classify(text) == ("followup_lifecycle", None)

@pytest.mark.parametrize("text", ["weekly report of enquiries", "Send me a report of enquiries and bookings every week", "A weekly summary of enquiries, bookings and revenue",
                                  "Report on my enquiries each Friday", "Weekly report: enquiries, booked assessments, show rate",
                                  "report showing how many enquiries we qualified this week"])
def test_r2_weekly_report_goals_are_reporting(text):
    assert GE._classify(text) == ("reporting", None)

def test_r2_the_qualification_job_is_still_its_own():
    assert GE._classify("Qualify inbound enquiries and book assessments") == ("inbound_qualification", None)
    assert GE._classify("Get me 10 qualified booked calls a month from inbound enquiries")[0] == "inbound_qualification"


# ------------------------------------------------------------------------------------------------------------------- R3 citations on a pack built elsewhere
ELSEWHERE = "/srv/build-box/knowledge_store/views/c0031739"

class FakeIx:
    sig = "39705b8a4cfe"; N = 3
    def __init__(self, paths, boom=None):
        self.boom = boom
        self.hits = [{"chunk": NS(id=f"d{i}#0", doc_id=f"d{i}", path=p, title=f"Lesson {i}", text="follow up with leads who have not replied and give value", quality="ok",
                                  line_start=1, line_end=9), "score": 9.0 - i} for i, p in enumerate(paths)]
    def search(self, q, k=5, **kw):
        if self.boom: raise self.boom
        return list(self.hits[:k])

def _store_roots(monkeypatch, tmp_path):
    here = tmp_path / "here" / "knowledge_store" / "views" / "current"
    monkeypatch.setattr(GJ, "_licensed_roots", lambda: (str(here / "course" / "transcripts").replace("\\", "/"), str(here / "sops").replace("\\", "/"),
                                                         str(here / "course").replace("\\", "/") + "/", str(here / "kb" / "ads_library").replace("\\", "/") + "/"))
    monkeypatch.setattr(GJ, "has_chunk", lambda ix, cid: True)
    GJ._CITES.clear()

def test_r3_store_relative_path_is_what_is_matched():
    assert LL.store_rel(ELSEWHERE + "/kb/ads_library/x.txt") == "kb/ads_library/x.txt"
    assert LL.store_rel("C:\\data\\knowledge_store\\views\\current\\sops\\a.txt") == "sops/a.txt"
    assert LL.store_rel("/tmp/fixture/lesson.txt") is None
    roots = ("/here/ks/views/current/course/transcripts", "/here/ks/views/current/sops", "/here/ks/views/current/kb/ads_library/")
    assert LL.allowed(ELSEWHERE + "/course/transcripts/3.txt", roots) and LL.allowed(ELSEWHERE + "/sops/a.txt", roots)
    assert LL.allowed(ELSEWHERE + "/kb/ads_library/t1.txt", roots)
    assert not LL.allowed(ELSEWHERE + "/kb/ref_offers/t1.txt", roots)          # a source with no licence stays out, wherever the pack was built
    assert not LL.allowed(ELSEWHERE + "/kb/ads_library_extra/t1.txt", roots)   # a prefix of a name is not the name
    assert not LL.allowed(ELSEWHERE + "/sops/a.txt", ())                       # everything switched off

def test_r3_a_pack_built_under_another_root_still_gives_citations(monkeypatch, tmp_path):
    _store_roots(monkeypatch, tmp_path)
    ix = FakeIx([ELSEWHERE + "/course/transcripts/lesson_1.txt", ELSEWHERE + "/sops/followup.txt", ELSEWHERE + "/kb/ref_offers/outside.txt"])
    monkeypatch.setattr(GJ, "pack", lambda: (ix, {"status": "ok", "pack": "kbpack_39705b8a4cfe", "sig": "39705b8a4cfe", "scope": "full", "chunks": 3}))
    cites = GJ.cites_for(ix, "follow up leads who have not replied")
    assert [c["chunk_id"] for c in cites] == ["d0#0", "d1#0"]                 # the unlicensed third hit is not cited
    assert cites[1]["kind"] == "SOP"
    steps = [{"id": "s1", "kind": "fu_sweep", "label": "Draft follow-ups"}, {"id": "s2", "kind": "evaluate", "label": "Evaluate"}]
    info = GJ.attach_citations(steps)
    assert info["status"] == "ok" and info["steps_cited"] == 2 and info["cites"] == 4 and "errors" not in info
    assert GJ.verify_citations({"steps": steps}, lambda i: True) == []

def test_r3_a_failed_search_is_reported_on_the_plan_not_hidden(monkeypatch, tmp_path):
    _store_roots(monkeypatch, tmp_path)
    ix = FakeIx([], boom=RuntimeError("index file truncated"))
    monkeypatch.setattr(GJ, "pack", lambda: (ix, {"status": "ok", "pack": "kbpack_x", "sig": "x", "scope": "full", "chunks": 0}))
    steps = [{"id": "s1", "kind": "fu_sweep", "label": "Draft follow-ups"}]
    info = GJ.attach_citations(steps)
    assert steps[0]["cites"] == [] and info["status"] == "partial"
    assert info["errors"] and "RuntimeError" in info["errors"][0] and "index file truncated" in info["errors"][0]
    assert "citation search failed" in info["note"]
    assert not GJ._CITES                                                       # a failure is never cached as "no passages for this topic"

def test_r3_no_licensed_passage_says_why(monkeypatch, tmp_path):
    _store_roots(monkeypatch, tmp_path)
    ix = FakeIx(["/somewhere/unrelated/notes.txt"])
    monkeypatch.setattr(GJ, "pack", lambda: (ix, {"status": "ok", "pack": "kbpack_x", "sig": "x", "scope": "full", "chunks": 1}))
    info = GJ.attach_citations([{"id": "s1", "kind": "fu_sweep", "label": "Draft follow-ups"}])
    assert info["cites"] == 0 and "none is under a licensed source path" in info["why_uncited"] and "not grounded" in info["note"]


# ------------------------------------------------------------------------------------------------------------------- R4 saved documents and sources
def _ev():
    return [{"ref": "S1", "title": "Fulfilment structure", "kind": "transcript", "quality": "ok", "file": "course/transcripts/1.txt", "lines": "1-9",
             "quote": "Send the welcome message within an hour of payment and book the kickoff call before the sales call ends so the client knows the next step."}]

def test_r4_a_draft_without_markers_gets_the_passage_that_states_its_words(monkeypatch):
    monkeypatch.setattr(mbang.tools.index, "get_index", lambda: NS(idf=lambda t: 1.0))
    sk = mbang.BY["fulfilment"]
    d = {"title": "Client fulfilment", "sections": [{"heading": "First week", "body": "Send the welcome message within an hour of payment and book the kickoff call before the sales call ends."},
                                                  {"heading": "Later", "body": "Review the numbers together on the last Friday of every month at a set time."}]}
    md, used = mbang.render(sk, d, _ev(), True)
    assert [e["ref"] for e in used] == ["S1"] and "[S1]" in md and "## Sources" in md and mbang.UNCITED not in md
    assert "last Friday of every month at a set time. [S1]" not in md          # a line no passage supports stays uncited

def test_r4_a_document_with_no_source_says_so_plainly():
    sk = mbang.BY["webinar"]
    md, used = mbang.render(sk, {"title": "Webinar", "sections": [{"heading": "Open", "body": "Welcome everyone and say what the session covers."}]}, [], True)
    assert used == [] and "## Sources" in md and mbang.UNCITED in md

def test_r4_the_saved_record_carries_the_count_and_the_uncited_mark(monkeypatch):
    seen = {}
    monkeypatch.setattr(mbang.db, "x", lambda sql, args=(): seen.update(sql=sql, args=args) or 77)
    monkeypatch.setattr(mbang, "init", lambda: None)
    import operator_ai.sample_scope as SS
    monkeypatch.setattr(SS, "own", lambda *a, **k: None)
    mbang.save("owner", "method_lab", "Notes", "notes", "# Notes\n\nA plain document.", [], {}, None, False)
    meta = json.loads(seen["args"][6]); md = seen["args"][4]
    assert meta["uncited"] is True and meta["sources_count"] == 0 and mbang.UNCITED in md and json.loads(seen["args"][5]) == []
    mbang.save("owner", "fulfilment", "Plan", "plan", "# Plan\n\nBook the kickoff. [S1]\n\n## Sources\n\n- [S1] Fulfilment structure (lesson)\n", _ev(), {}, None, False)
    meta = json.loads(seen["args"][6])
    assert meta["sources_count"] == 1 and "uncited" not in meta and mbang.UNCITED not in seen["args"][4]


# ------------------------------------------------------------------------------------------------------------------- R5 honest labels
def test_r5_labels_follow_provenance():
    assert provenance.NEUTRAL != "Method taught in the course" and "unconfirmed" in provenance.NEUTRAL
    lesson = NS(title="Offer creation", text="Price on value.", path="/ks/views/current/course/transcripts/abc.txt", corpus="course", kind="transcript", provenance="")
    prov, label, _ = provenance.for_chunk(lesson)
    assert prov == provenance.UNCONFIRMED and label == provenance.NEUTRAL
    for outside in (NS(title="Book summary: Influence", text="Reciprocity.", path="/ks/views/current/kb/kajabi/summary_influence.txt", corpus="kajabi", kind="article", provenance=provenance.UNCONFIRMED),
                    NS(title="Why funnels leak", text="x", path="/ks/views/current/kb/kajabi/a.txt", corpus="kajabi", kind="article", url="https://example.com/blog/funnels", provenance=provenance.UNCONFIRMED),
                    NS(title="recommended_material.md", text="x", path="/ks/views/current/kb/owner_notes/recommended_material.txt", corpus="owner_notes", kind="article", provenance=provenance.UNCONFIRMED),
                    NS(title="How I think about pricing", text="x", path="/ks/views/current/kb/owner_public/v.txt", corpus="owner_public", kind="transcript", provenance=provenance.UNCONFIRMED)):
        prov, label, _ = provenance.for_chunk(outside)
        assert prov == provenance.UNCONFIRMED and label == (provenance.LIBRARY if outside.corpus == "owner_public" else provenance.THIRD_PARTY), outside.title
        assert "taught in the course" not in label.lower()
    signed = NS(title="Mastering VSLs", text="x", path="/ks/views/current/sops/mastering_vsls.txt", corpus="sops", kind="sop", provenance=provenance.CONFIRMED)
    assert provenance.for_chunk(signed)[1] == provenance.OWN
    named = NS(title="Ads", text="Use the hammer them method.", path="/ks/views/current/course/transcripts/a.txt", corpus="course", kind="transcript", provenance="")
    assert provenance.for_chunk(named)[1] == "Hammer Them ad method"

def test_r5_the_webinar_chain_uses_the_same_label():
    from operator_ai import webinar_chain
    assert webinar_chain.METHOD["label"] == provenance.NEUTRAL and webinar_chain.METHOD["provenance"] == provenance.UNCONFIRMED


# ------------------------------------------------------------------------------------------------------------------- R6 inline markers
def test_r6_inline_markers_are_on_by_default_and_can_be_switched_off(monkeypatch):
    monkeypatch.delenv("OPERATOR_MEMBER_CITES", raising=False)
    monkeypatch.setattr(tenancy, "is_client", lambda: False)
    assert coach.inline_refs("How should I price my offer?") is True
    monkeypatch.setenv("OPERATOR_MEMBER_CITES", "0"); assert coach.inline_refs("How should I price my offer?") is False
    monkeypatch.setenv("OPERATOR_MEMBER_CITES", "1"); assert coach.inline_refs("x") is True

def test_r6_no_member_workspace_gets_inline_lesson_markers(monkeypatch):
    # t966u: renamed and updated. R6 once gave programme members inline [S#] markers; live-fixes-4 and Junior's 3 Dec 2026 ruling reversed that:
    # a member (programme or buyer) never sees lesson markers, whatever they ask and whatever the env says. Only the owner workspace keeps them.
    monkeypatch.delenv("OPERATOR_MEMBER_CITES", raising=False)
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    for programme in (True, False):
        monkeypatch.setattr(tenancy, "is_programme", lambda programme=programme: programme)
        assert coach.inline_refs("How should I price my offer?") is False
        assert coach.inline_refs("Which part of the training does that come from?") is False
    monkeypatch.setenv("OPERATOR_MEMBER_CITES", "1"); assert coach.inline_refs("x") is False

def test_r6_each_marker_maps_to_a_citation_the_answer_carries():
    text = "Price on the value of the result [S1]. Offer a payment plan [S2, S7]. Keep one call to action [S9]."
    out = coach.keep_refs(text, ["S1", "S2"])
    assert out == "Price on the value of the result [S1]. Offer a payment plan [S2]. Keep one call to action."
    assert set(re.findall(r"S\d+", out)) <= {"S1", "S2"}


# ------------------------------------------------------------------------------------------------------------------- R7 onboarding fits the business
def test_r7_business_type_from_the_members_own_words():
    assert BF.kind(PHYSIO) == "consumer" and BF.customer(PHYSIO) == "patient"
    assert BF.kind("marketing agency for physio clinics") == "agency"
    assert BF.kind("offer: 12-week coaching programme") == "unknown"
    assert BF.customer("personal training studio in Leeds") == "member"
    # channels and notes do not decide the type: only what the business is and who it serves
    ctx = PHYSIO + "; channels: SEO and Google Ads; bottleneck: lead generation"
    assert BF.kind(BF.identity(ctx, "Build my onboarding plan")) == "consumer"

def test_r7_the_onboarding_sections_and_brief_are_for_a_patient():
    sk = BF.fit_skill(mbang.BY["onboarding"], BF.identity(PHYSIO, "onboarding plan for a new patient"))
    assert "What the client must hand over" not in sk["sections"] and sk["sections"][-1] == "What the patient needs to bring or tell you"
    assert mbang.BY["onboarding"]["sections"][-1] == "What the client must hand over"          # the catalogue entry itself is not changed
    line = BF.fit_line("onboarding", BF.identity(PHYSIO, ""))
    assert "a patient who bought or booked" in line and "NEVER ask the patient for logins" in line and "contract" in line
    agency = "business name: Lift Media; offer: done-for-you webinar funnels for coaches"
    assert BF.fit_skill(mbang.BY["onboarding"], agency) is mbang.BY["onboarding"]
    assert "business client" in BF.fit_line("onboarding", agency)
    assert "do not assume an agency client" in BF.fit_line("onboarding", "offer: 12-week programme")

def test_r7_the_writer_is_given_the_fitted_brief(monkeypatch):
    seen = {}
    monkeypatch.setattr(llm, "available", lambda: True)
    def chat(system, user, **kw):
        seen["system"], seen["user"] = system, user
        return {"title": "Patient onboarding", "summary": "s", "sections": [], "best_practice": "", "next_steps": []}, 0.1
    monkeypatch.setattr(llm, "chat", chat)
    out, ai = mbang.write(mbang.BY["onboarding"], "Build my onboarding plan for a new patient", [], PHYSIO)
    assert ai and "BUSINESS FIT" in seen["system"] and "What the patient needs to bring or tell you" in seen["system"]
    assert "What the client must hand over" not in seen["system"]

def test_r7_agency_hand_over_lines_never_reach_a_patient_document():
    md = ("# Patient onboarding\n\n## What we need from you\n\n- Your logins for the ad account\n- A completed health form\n- Your list size and conversion rates\n"
          "- Photo ID\n\nContract attached. Bring comfortable clothes you can move in.\n")
    out, n = BF.agency_handover(md, BF.identity(PHYSIO, ""))
    assert n == 3 and "health form" in out and "Photo ID" in out and "comfortable clothes" in out
    for bad in ("logins", "list size", "conversion rates", "Contract attached"): assert bad not in out, bad
    agency = "business name: Lift Media; offer: done-for-you ads management for dentists"
    assert BF.agency_handover(md, agency) == (md, 0)                                           # an agency really does collect those


# ------------------------------------------------------------------------------------------------------------------- R8 audience and first person
def test_r8_a_consumer_offer_is_never_written_to_business_owners():
    prof = {"business_name": "Northside Physio", "offer": "Back pain assessment"}
    who = BF.audience(prof, default="business owners")
    assert who == "people looking for Back pain assessment" and "business owner" not in who
    assert BF.audience({"avatar": "desk workers with lower back pain"}, default="business owners") == "desk workers with lower back pain"
    assert BF.audience({"niche": "runners"}, default="business owners") == "runners"
    assert BF.audience({"offer": "done-for-you ads management"}, default="business owners") == "business owners"   # their own audience, by their own words
    line = BF.fit_line("vsl", BF.identity(PHYSIO, ""))
    assert "Do NOT write to 'business owners'" in line and "FIRST PERSON" in line

def test_r8_first_person_claims_only_from_what_the_member_supplied():
    s = ("Most business owners I speak to have tried stretching. In my experience, most people wait too long. "
         "I've helped hundreds of people fix it. As most patients I've treated know, rest alone fails.")
    out, n = BF.first_person(s)
    assert n == 4 and "I speak to" not in out and "In my experience" not in out and "hundreds" not in out and "I've treated" not in out
    assert out.startswith("Most business owners have tried stretching. Most people wait too long.") and BF.SLOT_STORY in out
    kept, n2 = BF.first_person(s, "About me: I've helped hundreds of people with back pain since 2015.")
    assert "I've helped hundreds of people fix it." in kept and n2 == 3                         # the member said it: it stays, word for word
    plain = "Most people wait until the pain stops them working. Book the assessment and we will find the cause."
    assert BF.first_person(plain) == (plain, 0)

def test_r8_the_vsl_brief_carries_both_rules(monkeypatch):
    seen = {}
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda system, user, **kw: (seen.update(system=system) or {"title": "VSL", "sections": []}, 0.1))
    mbang.write(mbang.BY["vsl"], "Write my VSL", [], PHYSIO)
    assert "Do NOT write to 'business owners'" in seen["system"] and "FIRST PERSON" in seen["system"]


# ------------------------------------------------------------------------------------------------------------------- R9 saved rules
@pytest.mark.parametrize("rule", ["Never send without approval", "Nothing publishes without my approval", "Do not send anything unless I've approved it",
                                  "Drafts only", "Always ask me first before posting"])
def test_r9_an_approval_rule_never_leaves_a_step_out(rule):
    assert MG.is_approval_rule(rule)
    text = "I'll send the follow-up draft to your approval queue.\n- Send the reminder email once you approve it.\n- Publish the page after you sign it off."
    out, hits = MG.honour(text, [rule])
    assert out == text and hits == [] and MG.HONOUR_LEAD not in out

def test_r9_a_real_opt_out_is_still_honoured_at_the_step_it_removed():
    out, hits = MG.honour("Send an SMS to your leads the day before.\nBook the follow-up call.", ["Never send SMS to my leads", "Never send without approval"])
    assert len(hits) == 1 and 'your saved rule "Never send SMS to my leads"' in out and "Book the follow-up call." in out
    assert "without approval" not in out

def test_r9_an_unrelated_answer_does_not_list_the_members_rules(monkeypatch):
    mem = {"facts": [], "rules": ["Never send SMS to my leads", "Max ad budget £50/day"]}
    assert coach._memory_addendum(mem, "How should I structure my webinar?") == ""
    assert "saved rule" not in coach._memory_addendum({"facts": [], "rules": ["Never send SMS to my leads"]}, "Should I send SMS reminders?")


# ------------------------------------------------------------------------------------------------------------------- R10 account currency
def test_r10_ad_budgets_take_the_account_currency():
    t = ("Start at $20/day per ad set. Keep CPL under $30. The assessment is $45. Set a daily budget of $50, then scale to $100.\n"
         "Revenue last year was $1m.")
    out = MC.ad_budget_currency(t, "GBP")
    assert "£20/day" in out and "CPL under £30" in out and "daily budget of £50" in out and "scale to £100" in out
    assert "The assessment is $45." in out and "was $1m" in out                                 # a relabel of budgets only, never of other amounts
    assert MC.ad_budget_currency(t, "USD") == t and MC.ad_budget_currency(t, "") == t
    assert MC.ad_budget_currency("Spend €40 a day on the test.", "GBP") == "Spend £40 a day on the test."

def test_r10_the_account_currency_comes_from_the_profile_then_the_ad_account(monkeypatch):
    monkeypatch.setattr(MC, "profile", lambda user, settings_fallback=True: {"currency": "GBP", "price": "45"})
    monkeypatch.setattr(MC, "current_message", lambda: "")
    assert MC.account_currency("owner", "") == "GBP"
    assert MC.account_currency("owner", "run them at $30/day") == "USD"                          # what they typed in this message wins
    monkeypatch.setattr(MC, "profile", lambda user, settings_fallback=True: {})
    import operator_ai.settings as ST
    monkeypatch.setattr(ST, "get", lambda k, d=None: d)
    assert MC.account_currency("owner", "") == ""                                               # never guessed
    import operator_ai.meta_ads as MA
    monkeypatch.setattr(MA, "mode", lambda: "practice")
    assert MC.account_currency("owner", "", ads=True) == "GBP"                                  # ad work: the ad account's own currency

def test_r10_a_saved_ads_document_is_in_the_account_currency(monkeypatch):
    seen = {}
    monkeypatch.setattr(mbang.db, "x", lambda sql, args=(): seen.update(args=args) or 5)
    monkeypatch.setattr(mbang, "init", lambda: None)
    import operator_ai.sample_scope as SS
    monkeypatch.setattr(SS, "own", lambda *a, **k: None)
    monkeypatch.setattr(tenancy, "is_client", lambda: False)
    monkeypatch.setattr(MC, "account_currency", lambda user=None, text=None, ads=False: "GBP")
    mbang.save("owner", "media_buying", "Test plan", "ad test plan", "# Plan\n\nRun 3 ad sets at $20/day each. Kill an ad after $60 with no lead.\n", [], {}, None, False)
    assert "£20/day" in seen["args"][4] and "£60" in seen["args"][4] and "$" not in seen["args"][4]
    assert json.loads(seen["args"][6])["currency"] == "GBP"


# ------------------------------------------------------------------------------------------------------------------- R11 ads next step
def test_r11_no_creative_offers_to_make_the_ads_and_arms_the_yes(net, monkeypatch):
    with tenancy.use(tenant()):
        tt = T("Launch ads for my back pain assessment at £20/day")
        r = AM._propose_launch(tt, 1, OWNER, tt.user_text, [])
        assert r["status"] == "needs_fix"
        said = tt.said[-1]
        assert "no finished ad creative yet" in said and "Shall I make them?" in said and "nothing was spent" in said
        offer = next(e for e in tt.events if e.get("t") == "offer_build")
        assert offer["calls"] == [{"tool": "meta_make_run", "prompt": tt.user_text}]           # "yes" makes the ads from the ORIGINAL ask
        assert "Make me ads and run them" in next(e for e in tt.events if e.get("t") == "suggest")["items"]
    assert agent.GO_BUILD.match("yes") and agent.GO_BUILD.match("yes please, go ahead")

def test_r11_the_goal_engine_stop_names_the_next_step(monkeypatch):
    monkeypatch.setattr(AM, "creative_inputs", lambda *a, **k: [])
    notes = []
    ctx = NS(intake={"resources": {}}, g={"member": "owner", "role": "owner"}, gid="ge_x", emit=lambda kind, text, key, **kw: notes.append(text))
    with pytest.raises(goals.Blocked) as e: GJ.h_ads_creatives(ctx)
    assert e.value.output["next_step"] == {"offer": "make_ads", "say": "Make me ads", "where": "chat", "then": "ask for a fresh plan"}
    assert "I can make the ads for you" in e.value.reason and "I can make the ads for you" in notes[0]
    plan = {"success_criteria": GJ.criteria("ads_launch")}
    _res, _counts, todo = GJ.evaluate("ads_launch", plan, {}, {})
    assert todo and "have me make the ads" in todo[0]


# ------------------------------------------------------------------------------------------------------------------- R12 which KB is read
def _isolated(tmp, monkeypatch, explicit_store=True, explicit_kb=False, promoted=True):
    data = tmp / "fresh_data"; store = tmp / "elsewhere" / "knowledge_store"; view = store / "views" / "current"
    (view / "kb").mkdir(parents=True); data.mkdir()
    if promoted: (view / "kb" / "ACTIVE.json").write_text(json.dumps({"ads_library": {"visual-1": None, "t1": None}}))
    monkeypatch.setattr(config, "DATA_DIR", data); monkeypatch.setattr(config, "KB_DIR", data / "kb")
    monkeypatch.setattr(config, "KNOWLEDGE_STORE", store); monkeypatch.setattr(config, "STORE_VIEW", view)
    monkeypatch.setattr(config, "KB_STORE_SOURCE", tmp / "repo" / "data" / "kb")
    monkeypatch.setattr(config, "KS_EXPLICIT", explicit_store); monkeypatch.setattr(config, "KB_DIR_EXPLICIT", explicit_kb)
    return view

def test_r12_a_named_store_is_read_on_a_fresh_data_dir(tmp_path, monkeypatch):
    view = _isolated(tmp_path, monkeypatch)
    assert kb_sources.store_managed() is True and kb_sources.read_root() == view / "kb"
    assert len(kb_sources.active_ids()["ads_library"]) == 2
    monkeypatch.setattr(LL, "licensed", lambda s: True)
    h = LL.library_health()
    assert h["store_managed"] is True and h["ads_library_active"] == 2 and h["ok"] and "promoted view" in h["why"]

def test_r12_an_explicit_kb_dir_still_wins_and_the_reason_is_said(tmp_path, monkeypatch):
    _isolated(tmp_path, monkeypatch, explicit_kb=True)
    assert kb_sources.store_managed() is False and kb_sources.read_root() == config.KB_DIR
    why = kb_sources.read_reason()
    assert "OPERATOR_KB_DIR is set" in why and "NOT read" in why

def test_r12_a_store_nobody_named_is_not_adopted_and_an_unpromoted_one_is_said(tmp_path, monkeypatch):
    _isolated(tmp_path, monkeypatch, explicit_store=False)
    assert kb_sources.store_managed() is False and "NOT read" in kb_sources.read_reason()
    _isolated(tmp_path / "b", monkeypatch, promoted=False)
    assert kb_sources.store_managed() is False and "no promoted KB view" in kb_sources.read_reason()

def test_r12_the_suite_names_its_own_kb_dir():
    import os
    assert os.environ.get("OPERATOR_KB_DIR") and config.KB_DIR_EXPLICIT is True                 # tests/conftest.py: a gate run never pulls the live library in


# ------------------------------------------------------------------------------------------------------------------- R13 LFS said plainly
OIDS = ["a" * 64, "b" * 64, "c" * 64]

def _lfs_store(tmp, monkeypatch, pointers=(), missing=()):
    tmp.mkdir(parents=True, exist_ok=True)
    store = tmp / "ks"; ga = tmp / ".gitattributes"
    lines = [f"data/knowledge_store/blobs/{o[:2]}/{o} filter=lfs diff=lfs merge=lfs -text" for o in OIDS]
    lines += [lfs_check.OPTIONAL_MARKER, f"data/knowledge_store/blobs/dd/{'d' * 64} filter=lfs diff=lfs merge=lfs -text"]
    ga.write_text("\n".join(lines) + "\n")
    for o in OIDS:
        if o in missing: continue
        p = store / "blobs" / o[:2] / o; p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"version https://git-lfs.github.com/spec/v1\noid sha256:" + o.encode() + b"\nsize 123\n" if o in pointers else b"\x00real payload bytes" * 50)
    monkeypatch.setenv("OPERATOR_KS_LFS_LIST", str(ga))
    return store

def test_r13_pointer_files_are_named_with_the_fix(tmp_path, monkeypatch):
    store = _lfs_store(tmp_path, monkeypatch, pointers=OIDS[:2])
    monkeypatch.setattr(lfs_check, "filters_installed", lambda repo=None: False)
    s = lfs_check.state(store, fresh=True)
    assert s["required"] == 3 and s["pointers"] == 2 and s["missing"] == 0 and s["ok"] is False and s["filters_installed"] is False
    assert s["message"].startswith("Git LFS filters are not installed in this checkout: 2 of 3 knowledge files are still LFS pointer files")
    assert s["message"].endswith("Run: git lfs install && git lfs pull")
    monkeypatch.setattr(lfs_check, "filters_installed", lambda repo=None: True)
    assert "never pulled" in lfs_check.state(store, fresh=True)["message"]

def test_r13_a_hydrated_store_is_ok_and_optional_payloads_do_not_count(tmp_path, monkeypatch):
    store = _lfs_store(tmp_path, monkeypatch)
    s = lfs_check.state(store, fresh=True)
    assert s == {"required": 3, "pointers": 0, "missing": 0, "filters_installed": s["filters_installed"], "ok": True}
    store2 = _lfs_store(tmp_path / "m", monkeypatch, missing=OIDS[:1])
    s2 = lfs_check.state(store2, fresh=True)
    assert s2["missing"] == 1 and not s2["ok"] and "git lfs install && git lfs pull" in s2["message"]

def test_r13_ready_says_it_and_is_not_ready(monkeypatch):
    from operator_ai import app as A
    monkeypatch.setattr(A.index, "get_index", lambda: NS(N=5))
    monkeypatch.setattr(A, "_job_workers", lambda: (1, "test"))
    msg = "Git LFS filters are not installed in this checkout: 8 of 8 knowledge files are still LFS pointer files (about 130 bytes each), not the real data, so the knowledge library is incomplete. Run: git lfs install && git lfs pull"
    monkeypatch.setattr(lfs_check, "state", lambda *a, **k: {"required": 8, "pointers": 8, "missing": 0, "filters_installed": False, "ok": False, "message": msg})
    saved = dict(A._READY)
    try:
        code, body = A._ready_compute()
        assert code == 503 and body["ready"] is False and body["reason"] == msg and body["lfs"]["pointers"] == 8 and body["lfs"]["filters_installed"] is False
        monkeypatch.setattr(lfs_check, "state", lambda *a, **k: {"required": 8, "pointers": 0, "missing": 0, "filters_installed": None, "ok": True})
        code, body = A._ready_compute()
        assert code == 200 and body["ready"] is True and body["lfs"]["ok"] is True and "reason" not in body
    finally:
        A._READY.clear(); A._READY.update(saved)

def test_r13_setup_docs_give_both_commands():
    root = Path(__file__).resolve().parents[1]
    assert "git lfs install && git lfs pull" in (root / "README.md").read_text(encoding="utf-8")
    for doc in ("deploy/README.md", "docs/DEPLOYMENT_LINUX.md"):
        t = (root / doc).read_text(encoding="utf-8")
        assert "git lfs install" in t, doc
        assert not re.search(r"(?<!install && )(?<!install --local && sudo -u operator )git lfs pull", t), doc   # never the pull on its own
