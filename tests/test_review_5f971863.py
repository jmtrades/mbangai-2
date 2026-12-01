"""Junior's independent review of windows-local-setup 5f971863 (clean Linux run, xAI real-model run): items 1-16, one test group per item.

Every test here fails on 5f971863 and passes after the fix. Offline and deterministic: no model call, no network. Where a fault only
showed with the model on (items 6, 7, 8), the test drives the deterministic net with the exact wording the reviewer quoted.
Modules that did not exist at 5f971863 are imported inside the tests, so on that commit each test fails on its own item."""
import json, os, re, subprocess, sys
from pathlib import Path
from types import SimpleNamespace as NS
import pytest
from operator_ai import agent, agent_exec as AX, agent_meta as AM, config, goal_engine as GE, goal_jobs as GJ, index, kbstore, llm, mbang, meaning_guard as MG, provenance, showwork, tenancy, tools
from operator_ai.agents import coach
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
PHYSIO = "business name: Northside Physio; offer: Back pain assessment; price: £45"
RULE = "Never send without approval"


class T:
    def __init__(self, text, tid=1): self.user_text, self.tid, self.events, self.said, self.text = text, tid, [], [], ""
    def step(self, sid, **kw): self.events.append({"t": "step", "id": sid, **kw})
    def emit(self, ev, save=True): self.events.append(ev); return ev
    def say(self, text, pace=True): self.said.append(text)


@pytest.fixture(autouse=True)
def nollm(monkeypatch): monkeypatch.setattr(llm, "available", lambda: False)


def _call(text, user=OWNER):
    r = agent.plan(text, None, user)
    p = r[0] if isinstance(r, tuple) else r
    return (p.get("calls") or [{}])[0]


# ------------------------------------------------------------------------------------------------------------------- 1 approval clause is a constraint
FOLLOW = ["Follow up people who enquired last week… never send without approval",
          "Follow up people who enquired last week... never send without approval",
          "Follow up people who enquired last week, never send without approval",
          "Follow up people who enquired last week. Never send without approval.",
          "Follow up people who enquired last week but did not book, draft the messages for me, and never send without approval"]
POSTS = ["Plan a month of organic posts… nothing publishes without approval",
         "Plan a month of organic posts... nothing publishes without approval",
         "Plan a month of organic posts, nothing publishes without approval",
         "Plan a month of organic posts for my physio clinic. Nothing publishes without approval."]

@pytest.mark.parametrize("text", FOLLOW)
def test_item01_follow_up_goal_with_an_approval_clause_drafts_follow_ups(net, text):
    with tenancy.use(tenant()):
        c = _call(text)
        assert c.get("tool") == "followups_now", (text, c)                       # the job verb routes; the clause is only a constraint
        tt = T(text); r = AX.t_followups_now(tt, 1, c, OWNER)
        assert r["tool"] == "followups_now" and "Nothing was sent" in tt.said[-1]
        assert not tt.said[-1].startswith("No.") and "waits for your tap" not in tt.said[-1]   # never the approval FAQ
    assert net.calls == []

@pytest.mark.parametrize("text", POSTS)
def test_item01_content_goal_with_an_approval_clause_builds_the_content_plan(net, text):
    with tenancy.use(tenant()):
        c = _call(text)
        assert c.get("tool") == "build" and c.get("skill") == "content", (text, c)
        assert "approval" not in c.get("request", "").lower()                    # the plan request is the job, without the rule

def test_item01_the_ellipsis_joins_a_job_and_a_rule():
    assert AX.task_without_approval_rule(FOLLOW[0]) == "Follow up people who enquired last week"
    assert AX.task_without_approval_rule(POSTS[1]) == "Plan a month of organic posts"
    assert AX.task_without_approval_rule("never send without approval") == ""    # the rule alone is still the rule alone


# ------------------------------------------------------------------------------------------------------------------- 2 "report" outranks a "follow-ups" noun
REPORT = "Prepare a weekly report of enquiries, bookings and follow-ups for the owner"

def test_item02_a_weekly_report_that_lists_follow_ups_is_reporting():
    assert GJ.match(REPORT) == ["reporting"]
    assert GE._classify(REPORT) == ("reporting", None)
    for t in ("Weekly report of enquiries, bookings and follow-ups", "Send me a monthly summary covering leads, follow ups sent and bookings",
              "A weekly report on follow-ups and booked calls", REPORT + ". Never send without approval."):
        assert GE._classify(t) == ("reporting", None), t
    assert GE._classify("Send me a weekly report of enquiries and bookings") == ("reporting", None)   # the wording that already worked

def test_item02_two_real_jobs_are_still_two_jobs():
    assert GJ.match("Follow up my leads and send me a weekly report") == ["followup_lifecycle", "reporting"]
    assert GJ.match("Send me a weekly report. Then follow up everyone who has not replied.") == ["followup_lifecycle", "reporting"]
    assert GE._classify("Follow up people who enquired last month but never booked") == ("followup_lifecycle", None)


# ------------------------------------------------------------------------------------------------------------------- 3 plan citations on the real pack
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

def _here(monkeypatch, tmp_path):
    here = str(tmp_path / "here" / "knowledge_store" / "views" / "current").replace("\\", "/")
    monkeypatch.setattr(GJ, "_licensed_roots", lambda: (here + "/course/transcripts", here + "/sops", here + "/course/", here + "/kb/ads_library/"))
    monkeypatch.setattr(GJ, "has_chunk", lambda ix, cid: True)
    GJ._CITES.clear()

def test_item03_a_pack_built_under_another_root_cites_by_store_relative_path(monkeypatch, tmp_path):
    _here(monkeypatch, tmp_path)
    ix = FakeIx([ELSEWHERE + "/course/transcripts/lesson_1.txt", ELSEWHERE + "/sops/followup.txt", ELSEWHERE + "/kb/ref_offers/outside.txt"])
    monkeypatch.setattr(GJ, "pack", lambda: (ix, {"status": "ok", "pack": "kbpack_39705b8a4cfe", "sig": "39705b8a4cfe", "scope": "full", "chunks": 3}))
    assert [c["chunk_id"] for c in GJ.cites_for(ix, "follow up leads who have not replied")] == ["d0#0", "d1#0"]
    steps = [{"id": f"s{i}", "kind": "fu_sweep", "label": "Draft follow-ups"} for i in range(8)]
    info = GJ.attach_citations(steps)
    assert info["status"] == "ok" and info["steps_cited"] == 8 and all(s["cites"] for s in steps)   # was: "partial", ids [] on 8 of 8

def test_item03_a_failed_search_is_logged_and_the_plan_says_uncited(monkeypatch, tmp_path, caplog):
    _here(monkeypatch, tmp_path)
    ix = FakeIx([], boom=RuntimeError("index file truncated"))
    monkeypatch.setattr(GJ, "pack", lambda: (ix, {"status": "ok", "pack": "kbpack_x", "sig": "x", "scope": "full", "chunks": 0}))
    steps = [{"id": "s1", "kind": "fu_sweep", "label": "Draft follow-ups"}]
    with caplog.at_level("WARNING", logger="operator_ai.goal_jobs"):
        info = GJ.attach_citations(steps)
    assert any("citation search failed" in r.getMessage() and "index file truncated" in r.getMessage() for r in caplog.records)   # logged, not swallowed
    assert steps[0]["cites"] == [] and info["status"] == "partial" and "RuntimeError" in info["errors"][0]
    assert "uncited" in info["note"] and "not grounded" in info["note"]

def test_item03_the_real_pack_test_takes_a_pack_path_from_the_environment(monkeypatch, tmp_path):
    from tests import test_goal_jobs as TG
    d = tmp_path / "another_root" / "data" / "kbpack_39705b8a4cfe"; d.mkdir(parents=True)
    (d / "meta.json").write_text(json.dumps({"sig": "39705b8a4cfe", "N": 152515, "written": 1}))
    monkeypatch.setenv("OPERATOR_REAL_PACK_PATH", str(d))
    got, meta = TG._real_pack_dir()
    assert got == d and meta["sig"] == "39705b8a4cfe"                             # a pack built under a different root is the one that is opened
    monkeypatch.setenv("OPERATOR_REAL_PACK_PATH", str(tmp_path / "nothing_here"))
    with pytest.raises(pytest.fail.Exception): TG._real_pack_dir()                # a named pack that is missing fails; it never skips


# ------------------------------------------------------------------------------------------------------------------- 4 saved deliverables: a source or "uncited"
def _saver(monkeypatch):
    seen = {}
    monkeypatch.setattr(mbang.db, "x", lambda sql, args=(): seen.update(sql=sql, args=args) or 77)
    monkeypatch.setattr(mbang, "init", lambda: None)
    import operator_ai.sample_scope as SS
    monkeypatch.setattr(SS, "own", lambda *a, **k: None)
    return seen

@pytest.mark.parametrize("skill,title,size", [("fulfilment", "6-Week Wheel-Throwing Course Delivery Plan", 4000), ("webinar", "Wheel-Throwing Webinar", 24900)])
def test_item04_a_deliverable_saved_with_no_source_carries_a_visible_uncited_label(monkeypatch, skill, title, size):
    seen = _saver(monkeypatch)
    body = "Week 1: centring the clay and pulling a first cylinder.\n\n" * (size // 56)
    mbang.save("owner", skill, title, title, f"# {title}\n\n{body}", [], {}, None, False)
    md, sources, meta = seen["args"][4], json.loads(seen["args"][5]), json.loads(seen["args"][6])
    assert sources == [] and meta["sources_count"] == 0 and meta["uncited"] is True
    assert mbang.UNCITED in md and md.count(mbang.UNCITED) == 1                    # said once, in the document the member reads

def test_item04_a_deliverable_with_a_passage_behind_it_saves_a_source_that_resolves(monkeypatch):
    seen = _saver(monkeypatch)
    monkeypatch.setattr(mbang.tools.index, "get_index", lambda: NS(idf=lambda t: 1.0))
    ev = [{"ref": "S1", "title": "Fulfilment structure", "kind": "transcript", "quality": "ok", "file": "course/transcripts/1.txt", "lines": "1-9",
           "quote": "Send the welcome message within an hour of payment and book the kickoff call before the sales call ends so the client knows the next step."}]
    d = {"title": "6-Week Wheel-Throwing Course Delivery Plan",
         "sections": [{"heading": "Week 1", "body": "Send the welcome message within an hour of payment and book the kickoff call before the sales call ends."}]}
    md, used = mbang.render(mbang.BY["fulfilment"], d, ev, True)
    assert [e["ref"] for e in used] == ["S1"] and "[S1]" in md and mbang.UNCITED not in md
    mbang.save("owner", "fulfilment", d["title"], "plan", md, used, {}, None, False)
    meta = json.loads(seen["args"][6]); saved = json.loads(seen["args"][5])
    assert meta["sources_count"] == 1 and "uncited" not in meta
    assert all(f"[{s['ref']}]" in seen["args"][4] for s in saved)                  # every saved source is one the text points at


# ------------------------------------------------------------------------------------------------------------------- 5 course / library / third-party
def _c(title, path, corpus="course", kind="transcript", **kw):
    return NS(title=title, text=kw.pop("text", "Price on value."), path=path, corpus=corpus, kind=kind, provenance=kw.pop("provenance", ""), **kw)

def test_item05_every_citation_is_course_library_or_third_party():
    V = "/ks/views/current"
    cases = [(_c("Wealth Math", V + "/course/transcripts/abc.txt"), "course"),
             (_c("How to conduct a closing call", V + "/kb/kajabi/closing.txt", "kajabi"), "course"),
             (_c("Mastering Vsls", V + "/sops/mastering_vsls.txt", "sops", "sop", provenance=provenance.CONFIRMED), "course"),
             (_c("Signed SOPs: key points", V + "/kb/owner_notes/signed.txt", "owner_notes", "article"), "library"),
             (_c("How I think about pricing", V + "/kb/owner_public/v.txt", "owner_public", url="https://www.youtube.com/watch?v=x"), "library"),
             (_c("Ad teardown", V + "/kb/ads_library/t1.txt", "ads_library", "article", licence_status="haynes"), "library"),
             (_c("Cashvertising", V + "/sops/cashvertising.txt", "sops", "sop"), "third_party"),             # a digest of a published book
             (_c("Breakthrough Advertising", "C:\\d\\views\\current\\sops\\breakthrough_advertising.txt", "sops", "sop"), "third_party"),
             (_c("Forester", V + "/sops/forester.txt", "sops", "sop"), "third_party"),                       # title page names another author
             (_c("Book summary: Influence", V + "/kb/kajabi/summary_influence.txt", "kajabi", "article"), "third_party"),
             (_c("Why funnels leak", V + "/kb/kajabi/a.txt", "kajabi", "article", url="https://example.com/blog/funnels"), "third_party"),   # a web article
             (_c("Offer teardown", V + "/kb/ref_offers/a.txt", "ref_offers", "article", licence_status="licence_pending"), "third_party")]
    for chunk, want in cases:
        assert provenance.source_type(chunk) == want, chunk.title
        m = tools._method(chunk)
        assert m["source_type"] == want and m["source_label"] == provenance.SOURCE_LABELS[want], chunk.title
        assert m["method"] != "Method taught in the course"
        if want != "course" and m["provenance"] == provenance.UNCONFIRMED:
            assert "taught in the course" not in m["method"].lower(), chunk.title      # outside material is never shown as a course lesson
    assert set(provenance.SOURCE_LABELS) == {"course", "library", "third_party"}

def test_item05_unconfirmed_material_says_so_in_its_label():
    lesson = _c("Wealth Math", "/ks/views/current/course/transcripts/abc.txt")
    prov, label, _ = provenance.for_chunk(lesson)
    assert prov == provenance.UNCONFIRMED and "unconfirmed" in label and label != "Method taught in the course"
    assert provenance.for_chunk(_c("Cashvertising", "/ks/views/current/sops/cashvertising.txt", "sops", "sop"))[1].startswith("Third-party material")
    assert provenance.for_chunk(_c("Signed SOPs: key points", "/ks/views/current/kb/owner_notes/s.txt", "owner_notes", "article"))[1].startswith("Library material")


def test_item05_the_label_travels_to_the_saved_document_and_the_source_list(monkeypatch):
    seen = _saver(monkeypatch)
    ev = [{"ref": "S1", "title": "Cashvertising", "kind": "sop", "quote": "q", **tools._method(_c("Cashvertising", "/ks/views/current/sops/cashvertising.txt", "sops", "sop"))}]
    mbang.save("owner", "copy", "Headlines", "headlines", "# Headlines\n\nLead with the benefit. [S1]\n", ev, {}, None, False)
    saved = json.loads(seen["args"][5])
    assert saved[0]["source_type"] == "third_party" and saved[0]["source_label"] == "Third-party material"
    ui = (ROOT / "web" / "src" / "components" / "askbar.tsx").read_text(encoding="utf-8")
    assert "s.source_label" in ui                                                    # the Sources list shows it under each title
    assert 'source_type?: "course" | "library" | "third_party"' in (ROOT / "web" / "src" / "lib" / "ask.ts").read_text(encoding="utf-8")


# ------------------------------------------------------------------------------------------------------------------- 6 inline [S#] in coach answers
CITES = [{"ref": "S1", "title": "Pricing", "quote": "Price the offer on the value of the result the client gets, never on the hours you spend delivering it."},
         {"ref": "S2", "title": "Payment plans", "quote": "Offer a payment plan that splits the fee over three months so the first payment is easier to say yes to."}]

def test_item06_each_claim_a_cited_passage_states_gets_its_marker(monkeypatch):
    monkeypatch.setattr(tools.index, "get_index", lambda: NS(idf=lambda t: 1.0))
    ans = ("Price the offer on the value of the result the client gets, never on the hours you spend. "
           "Offer a payment plan that splits the fee over three months so the first payment is easier.\n\n"
           "Your move today: write down three results your last client got and rank them by what they are worth.")
    out = coach.mark_claims(ans, CITES)
    assert "never on the hours you spend. [S1]" in out and "the first payment is easier. [S2]" in out
    assert "what they are worth." in out and "worth. [S" not in out                # a line no passage supports stays unmarked: nothing is invented
    assert set(re.findall(r"\[(S\d+)\]", out)) == {"S1", "S2"}
    assert coach.keep_refs(out, ["S1", "S2"]) == out                               # every marker maps to a citation the answer carries

def test_item06_an_answer_that_already_has_markers_or_has_no_citation_is_left_alone(monkeypatch):
    monkeypatch.setattr(tools.index, "get_index", lambda: NS(idf=lambda t: 1.0))
    marked = "Price the offer on the value of the result the client gets [S1]. Offer a payment plan that splits the fee over three months."
    assert coach.mark_claims(marked, CITES) == marked
    plain = "Price the offer on the value of the result the client gets, never on the hours you spend."
    assert coach.mark_claims(plain, []) == plain and coach.mark_claims(plain, [{"ref": "S1", "title": "no quote"}]) == plain

def test_item06_markers_are_on_by_default_in_the_owner_workspace(monkeypatch):
    monkeypatch.delenv("OPERATOR_MEMBER_CITES", raising=False)
    monkeypatch.setattr(tenancy, "is_client", lambda: False)
    assert coach.inline_refs("How should I price my offer?") is True
    src = (ROOT / "operator_ai" / "agents" / "coach.py").read_text(encoding="utf-8")
    assert "answer = mark_claims(answer, cites)" in src                            # the answer path runs the pass, after the citations are settled


# ------------------------------------------------------------------------------------------------------------------- 7 onboarding fits a patient
AGENCY_PLAN = ("# New patient onboarding\n\n## Week 1\n\n- Collect all logins (ad accounts, website, email system, analytics), assets and testimonials\n"
               "- Send the contract and the welcome pack\n- Book the first assessment and send the health questionnaire\n\n"
               "We'll launch your funnel in the first 14 days. Bring comfortable clothes you can move in.\n")

def test_item07_a_physio_patient_plan_keeps_nothing_of_the_agency_client_template():
    from operator_ai import business_fit as BF
    who = BF.identity(PHYSIO, "Build my onboarding plan for a new patient")
    assert BF.kind(who) == "consumer" and BF.customer(who) == "patient"
    out, n = BF.agency_handover(AGENCY_PLAN, who)
    assert n == 3
    for bad in ("logins", "ad accounts", "analytics", "testimonials", "contract", "launch your funnel"): assert bad not in out, bad
    assert "Book the first assessment and send the health questionnaire" in out and "Bring comfortable clothes you can move in." in out
    agency = "business name: Lift Media; offer: done-for-you webinar funnels for coaches"
    assert BF.agency_handover(AGENCY_PLAN, agency) == (AGENCY_PLAN, 0)             # an agency really does those things

def test_item07_the_writer_is_briefed_for_the_adapters_business_and_offer(monkeypatch):
    seen = {}
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda system, user, **kw: (seen.update(system=system) or {"title": "Patient onboarding", "summary": "s", "sections": [], "best_practice": "", "next_steps": []}, 0.1))
    mbang.write(mbang.BY["onboarding"], "Build my onboarding plan for a new patient", [], PHYSIO)
    s = seen["system"]
    assert "BUSINESS FIT" in s and "patient" in s and "NEVER ask the patient for logins" in s and "What the client must hand over" not in s


# ------------------------------------------------------------------------------------------------------------------- 8 VSL audience and first person
def test_item08_a_consumer_vsl_is_not_written_to_business_owners_and_invents_no_anecdote():
    from operator_ai import business_fit as BF
    who = BF.identity(PHYSIO, "Write my VSL")
    vsl = "Most business owners I speak to tell me they have tried stretching, rest and painkillers. A business owner in pain cannot plan a week."
    out, n = BF.first_person(vsl)
    assert n == 1 and "I speak to" not in out and "tell me" not in out
    out, k = BF.audience_words(out, who)
    assert k == 2 and "business owner" not in out.lower()
    assert out == "Most people have tried stretching, rest and painkillers. Someone in pain cannot plan a week."

def test_item08_the_members_own_facts_and_audience_are_kept():
    from operator_ai import business_fit as BF
    said = "About me: most patients I speak to tell me they sit for nine hours a day."
    line = "Most patients I speak to tell me they sit for nine hours a day."
    assert BF.first_person(line, said) == (line, 0)                                 # a first-person claim built from what the member said stays
    b2b = "business name: Lift Media; offer: done-for-you ads management for dentists"
    copy = "Most business owners wait too long."
    assert BF.audience_words(copy, b2b) == (copy, 0)                                # their audience really is business owners
    assert BF.audience_words(copy, BF.identity(PHYSIO, ""), "I treat business owners with desk jobs") == (copy, 0)   # the member said so
    assert BF.audience({"business_name": "Northside Physio", "offer": "Back pain assessment"}, default="business owners") == "people looking for Back pain assessment"

def test_item08_the_vsl_writer_runs_both_nets():
    src = (ROOT / "operator_ai" / "mbang.py").read_text(encoding="utf-8")
    assert "_bf.first_person(md" in src and "_bf.audience_words(md" in src


# ------------------------------------------------------------------------------------------------------------------- 9 a rule is named only where it removed a step
Q15 = ("Onboarding a new client:\n- Send the welcome email the same day they pay.\n- Send the contract and the intake form.\n- Book the kickoff call.\n"
       "I'll send each message to your approval queue first.")
ORGANIC = "Here is the month of posts.\n- Post three times a week.\n- Send a DM to everyone who comments.\n- Publish the carousel on Monday once you approve it."

@pytest.mark.parametrize("text", [Q15, ORGANIC])
def test_item09_an_approval_rule_is_never_reported_as_a_reason_a_step_was_left_out(text):
    out, hits = MG.honour(text, [RULE])
    assert out == text and hits == []
    assert MG.HONOUR_LEAD not in out and "saved rule" not in out

def test_item09_a_rule_is_named_exactly_where_it_dropped_a_step():
    out, hits = MG.honour(ORGANIC, [RULE, "Never send DMs"])
    assert len(hits) == 1 and "Send a DM to everyone who comments." not in out
    assert out.count(MG.HONOUR_LEAD) == 1 and 'your saved rule "Never send DMs"' in out and RULE not in out
    assert "Post three times a week." in out and "Publish the carousel on Monday once you approve it." in out
    assert coach._memory_addendum({"facts": [], "rules": [RULE]}, "How do I onboard a new client?") == ""   # no rule listed beside an unrelated answer


# ------------------------------------------------------------------------------------------------------------------- 10 ads launch: offer the creative
def test_item10_a_launch_with_no_creative_offers_to_make_it_in_one_tap(net, monkeypatch):
    with tenancy.use(tenant()):
        tt = T("Launch ads for my back pain assessment at £20/day")
        r = AM._propose_launch(tt, 1, OWNER, tt.user_text, [])
        assert r["status"] == "needs_fix"
        said = tt.said[-1]
        assert "Shall I make them?" in said and "Say 'make me an ad' first" not in said
        offer = next(e for e in tt.events if e.get("t") == "offer_build")           # one tap ("yes") starts the creative from the ORIGINAL ask
        assert offer["calls"] == [{"tool": "meta_make_run", "prompt": tt.user_text}]
        assert any("Make me ads" in i for e in tt.events if e.get("t") == "suggest" for i in e["items"])
    assert agent.GO_BUILD.match("yes")
    assert net.calls == []                                                           # an offer and a draft: nothing is spent or sent

def test_item10_the_goal_engine_stop_names_the_same_next_step(monkeypatch):
    from operator_ai import goals
    monkeypatch.setattr(AM, "creative_inputs", lambda *a, **k: [])
    ctx = NS(intake={"resources": {}}, g={"member": "owner", "role": "owner"}, gid="ge_x", emit=lambda kind, text, key, **kw: None)
    with pytest.raises(goals.Blocked) as e: GJ.h_ads_creatives(ctx)
    assert e.value.output["next_step"]["offer"] == "make_ads" and "I can make the ads for you" in e.value.reason


# ------------------------------------------------------------------------------------------------------------------- 11 the read view follows the configured store
def _clean_env(**extra):
    env = {k: v for k, v in os.environ.items() if not k.startswith("OPERATOR_")}
    env.update(PYTHONPATH=str(ROOT), PYTHONUTF8="1", **extra)
    return env

def test_item11_read_root_follows_operator_knowledge_store_on_a_fresh_data_dir(tmp_path):
    store = tmp_path / "hydrated" / "knowledge_store"; kb = store / "views" / "current" / "kb"; kb.mkdir(parents=True)
    (kb / "ACTIVE.json").write_text(json.dumps({"ads_library": {"visual-1": None, "t1": None, "t2": None}}))
    data = tmp_path / "fresh_data"; data.mkdir()
    code = ("import json; from operator_ai import kb_sources as K, library_licences as LL; h = LL.library_health(); "
            "print('OUT=' + json.dumps({'root': str(K.read_root()), 'managed': K.store_managed(), 'health_root': h['read_root'], 'health_managed': h['store_managed'], "
            "'ads': h['ads_library_active'], 'problems': h['problems']}))")
    p = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), capture_output=True, text=True, timeout=180,
                       env=_clean_env(OPERATOR_DATA_DIR=str(data), OPERATOR_KNOWLEDGE_STORE=str(store), OPERATOR_KS_NO_FLAGS="1"))   # no OPERATOR_KB_DIR, nothing else carried in
    line = next((x for x in p.stdout.splitlines() if x.startswith("OUT=")), None)
    assert line, p.stderr[-800:]
    out = json.loads(line[4:])
    assert Path(out["root"]) == kb and out["managed"] is True                       # was: <data>/kb, store_managed False
    assert Path(out["health_root"]) == kb and out["health_managed"] is True and out["ads"] == 3
    assert not any("ads_library has 0 active docs" in x for x in out["problems"])


# ------------------------------------------------------------------------------------------------------------------- 12 non-http(s) schemes never reach a socket
@pytest.mark.parametrize("url", ["file:///etc/passwd", "FILE:///etc/passwd", "file://localhost/etc/passwd", "ftp://example.com/x", "gopher://example.com/", "data:text/html,<p>x</p>",
                                 "javascript:alert(1)", "mailto:someone@example.com", "ldap://example.com/", "   "])
def test_item12_a_non_http_scheme_is_refused_before_any_lookup_or_connect(monkeypatch, url):
    import httpx, socket
    touched = []
    monkeypatch.setattr(showwork, "_public", lambda host: touched.append(("lookup", host)) or True)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: touched.append(("getaddrinfo", a[0])) or [])
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: touched.append(("connect", a[0])) or (_ for _ in ()).throw(OSError("no network in tests")))
    monkeypatch.setattr(httpx, "get", lambda u, **k: touched.append(("get", u)) or (_ for _ in ()).throw(OSError("no network in tests")))
    assert showwork.fetch_page(url) is None
    assert touched == [], touched                                                    # was: file:///etc/passwd -> https://file:///etc/passwd -> connect to file:443

def test_item12_http_pages_and_bare_hosts_still_go_through_the_public_address_check(monkeypatch):
    import httpx
    seen = []
    monkeypatch.setattr(showwork, "_public", lambda host: seen.append(host) or True)
    page = NS(status_code=200, headers={"content-type": "text/html"}, text="<title>T</title><p>" + "word " * 40 + "</p>", url="https://example.com/")
    got = []
    monkeypatch.setattr(httpx, "get", lambda u, **k: got.append(u) or page)
    assert showwork.fetch_page("example.com")["title"] == "T" and got[-1] == "https://example.com"
    assert showwork.fetch_page("example.com:8443/pricing") and got[-1] == "https://example.com:8443/pricing"   # host:port is still a host
    assert showwork.fetch_page("HTTP://example.com/a") and got[-1] == "HTTP://example.com/a"
    assert seen == ["example.com", "example.com", "example.com"]
    monkeypatch.setattr(showwork, "_public", lambda host: False)
    assert showwork.fetch_page("http://127.0.0.1:8850/") is None and showwork.fetch_page("http://169.254.169.254/latest/meta-data/") is None

def test_item12_the_brand_colour_fetch_refuses_them_too(monkeypatch, tmp_path):
    from operator_ai import ad_design
    monkeypatch.setattr(ad_design, "_kit_dir", lambda: tmp_path)
    called = []
    assert ad_design.site_colours("file:///etc/passwd", fetch=lambda u: called.append(u) or "") is None and called == []


# ------------------------------------------------------------------------------------------------------------------- 13 owner answers carry no host path
MARK = re.compile(r"\(DEMO\)|\.demo@example\.invalid|act_DEMO|_DEMO_|DEMO \||\"demo\":\s*(?:true|1)\b|fixture", re.I)   # the same pattern as tests/test_demo_split.py

def _marked_box(monkeypatch, tmp_path):
    """A box whose own folders happen to carry the words the demo check looks for (a temp root, a data dir, a mount)."""
    import tempfile
    box = tmp_path / "review_fixture_DEMO_run"; data = box / "data"; live = box / "live_DEMO_files"; pcs = box / "member_fixture_pcs"
    for d in (data, live, pcs): d.mkdir(parents=True)
    monkeypatch.setattr(config, "DATA_DIR", data)
    monkeypatch.setattr(tempfile, "tempdir", str(box))
    monkeypatch.setenv("OPERATOR_AGENTPC_BASE", str(pcs))
    for k, n in (("TRACKER", "tracker.csv"), ("SEND_LOG", "send_log.csv"), ("DOSSIERS", "dossiers"), ("SKOOL", "skool.csv")): monkeypatch.setenv("OPERATOR_LIVE_" + k, str(live / n))
    return box, data, live, pcs

def test_item13_the_five_owner_answers_name_files_by_root_never_by_the_hosts_path(monkeypatch, tmp_path):
    from operator_ai import ai_ledger, api_agentpc, api_ops, api_v3, api_v4, connections, drive_sync, live_data
    box, data, live, pcs = _marked_box(monkeypatch, tmp_path)
    owner = {"username": "owner-real", "role": "owner", "demo": 0}
    monkeypatch.setattr(connections, "has", lambda k: False)
    monkeypatch.setattr(drive_sync, "staged", lambda: [])
    monkeypatch.setattr(live_data, "audit", lambda *a, **k: None)
    monkeypatch.setattr(ai_ledger, "owner_panel", lambda: {"state": "HELD", "reason": f"the spend ledger at {data / 'ai_ledger'} is not set up",
                                                           "member": {"standing_file": str(data / "ai_activation" / "standing.json"), "pricing_file": str(ROOT / "operator_ai" / "ai_pricing.json"),
                                                                      "reasons": [f"no standing approval in {data}"]}})
    monkeypatch.setattr(api_agentpc.sb, "capabilities", lambda p=None: {"platform": "linux", "process_isolation": {"state": "access_blocked", "why": f"not usable by this user: members dir under {pcs} (deploy/agentpc_install.sh)"},
                                                                        "browser_readonly": {"state": "unsupported", "why": f"no Chrome at {data / 'chrome' / 'chrome'} on this host"}})
    answers = {"/api/owner/drive": api_v4.drive_status(u=owner), "/api/ops/ai-budget": api_ops.ai_budget(u=owner), "/api/live/summary": api_v3.live_summary(u=owner),
               "/api/agentpc/capabilities": {"capabilities": api_agentpc._caps(owner)}, "/api/agentpc/status": {"capabilities": api_agentpc._caps(owner)}}
    for path, body in answers.items():
        text = json.dumps(body)
        assert not MARK.search(text), (path, MARK.findall(text))                     # was: the host's folder names leaked into all five
        for root in (box, data, live, pcs): assert str(root) not in text and str(root).replace("\\", "/") not in text and str(root).replace("\\", "\\\\") not in text, path
    assert answers["/api/owner/drive"]["local_inbox"] == "<data>/drive_inbox" and "<data>/drive_inbox" in answers["/api/owner/drive"]["note"]
    m = answers["/api/ops/ai-budget"]["member"]
    assert m["standing_file"] == "<data>/ai_activation/standing.json" and m["pricing_file"] == "<app>/operator_ai/ai_pricing.json" and m["reasons"] == ["no standing approval in <data>"]
    src = {s["key"]: s["path"] for s in answers["/api/live/summary"]["sources"]}
    assert src == {"lead_tracker": "<tmp>/.../tracker.csv", "send_log": "<tmp>/.../send_log.csv", "dossiers": "<tmp>/.../dossiers", "skool_log": "<tmp>/.../skool.csv"}
    caps = answers["/api/agentpc/capabilities"]["capabilities"]
    assert "members dir under <member-computers> (deploy/agentpc_install.sh)" in caps["process_isolation"]["why"] and "<data>/chrome/chrome" in caps["browser_readonly"]["why"]

def test_item13_how_a_path_is_shown(monkeypatch, tmp_path):
    from operator_ai import server_paths as SP
    box, data, live, pcs = _marked_box(monkeypatch, tmp_path)
    assert SP.show(data) == "<data>" and SP.show(data / "drive_inbox") == "<data>/drive_inbox"
    assert SP.show(str(data / "a" / "b.json").replace("/", "\\")) == "<data>/a/b.json"            # either slash
    assert SP.show(ROOT / "operator_ai" / "ai_pricing.json") == "<app>/operator_ai/ai_pricing.json"
    assert SP.show(pcs / "members" / "abc") == "<member-computers>/members/abc"
    assert SP.show("/workspace/growthops/data/lead_tracker.csv") == ".../lead_tracker.csv"       # under no known root: the file name only
    assert SP.show(box / "pytest-of-someone" / "pytest-0" / "live0" / "tracker.csv") == "<tmp>/.../tracker.csv" and SP.show(box / "x.csv") == "<tmp>/x.csv"
    assert SP.scrub_text(f"reading {box}/some_fixture_dir/kb; then stop") == "reading <tmp>/.../kb; then stop"
    assert SP.show("drive_inbox/x.txt") == "drive_inbox/x.txt" and SP.show(None) is None and SP.show("<data>/x") == "<data>/x"
    line = f"missing: members dir under {pcs}; data at {str(data).replace('/', chr(92))}"
    assert SP.scrub_text(line) == "missing: members dir under <member-computers>; data at <data>"
    assert SP.scrub({"a": [f"{data}/x", 3, None], "b": {"c": "no path here"}}) == {"a": ["<data>/x", 3, None], "b": {"c": "no path here"}}

def test_item13_the_demo_marker_check_now_says_what_leaked():
    src = (ROOT / "tests" / "test_demo_split.py").read_text(encoding="utf-8")
    assert "r.text[max(0, m.start() - 60):m.end() + 30]" in src                       # a failure names the leaked text, not just a count


# ------------------------------------------------------------------------------------------------------------------- 14 a named pack is opened as-is
def _tiny_pack(tmp_path, sig="39705b8a4cfe"):
    from operator_ai.corpus import Chunk
    rows = [Chunk(id=f"d{i}#0", doc_id=f"d{i}", kind="transcript", title=f"Lesson {i}", path=f"/elsewhere/ks/views/c1/course/transcripts/l{i}.txt", line_start=1, line_end=4,
                  text=t, quality="ok") for i, t in enumerate(["follow up with leads who have not replied and give value first", "weekly report of numbers and one metric to fix",
                                                              "onboarding roadmap kickoff call and first week plan"])]
    ix = index.Index(rows); ix.sig = sig
    root = tmp_path / "old_live_data"; root.mkdir()
    kbstore.write(ix, root, sig, emb_key="e")
    return kbstore.pack_dir(root, sig)

def test_item14_a_pinned_pack_is_opened_as_is_and_nothing_is_rebuilt(monkeypatch, tmp_path):
    d = _tiny_pack(tmp_path)
    before = {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in d.iterdir()}
    monkeypatch.setattr(index, "_INDEX", None)
    monkeypatch.setattr(index, "signature", lambda: "ce6a8eddfa6d")                 # the live store has moved on to another signature
    built = []
    monkeypatch.setattr(kbstore, "request_build", lambda *a, **k: built.append("request_build"))
    monkeypatch.setattr(kbstore, "write", lambda *a, **k: built.append("write"))
    monkeypatch.setattr(index, "_owner_index_heap", lambda *a, **k: built.append("heap") or None)
    monkeypatch.setenv("OPERATOR_KB_PACK_PATH", str(d))
    try:
        ix = index._owner_index()
        assert isinstance(ix, kbstore.PackedIndex) and ix.sig == "39705b8a4cfe" and ix.N == 3 and ix.pinned_from == str(d)
        assert index._owner_index() is ix and index._owner_index(rebuild=True) is ix
        got, info = GJ.pack()
        assert got is ix and info["pack"] == "kbpack_39705b8a4cfe" and info["sig"] == "39705b8a4cfe" and info["scope"] == "full" and info["pinned"] is True
        assert built == []                                                           # no rebuild, no build request, whatever the box's signature is
        assert {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in d.iterdir()} == before   # read-only
    finally:
        kbstore._OPEN.clear()

def test_item14_a_pin_with_no_pack_is_an_error_said_plainly_never_a_different_pack(monkeypatch, tmp_path):
    monkeypatch.setattr(index, "_INDEX", None)
    built = []
    monkeypatch.setattr(kbstore, "request_build", lambda *a, **k: built.append("request_build"))
    monkeypatch.setattr(index, "_owner_index_heap", lambda *a, **k: built.append("heap") or None)
    monkeypatch.setenv("OPERATOR_KB_PACK_PATH", str(tmp_path / "kbpack_missing"))
    with pytest.raises(FileNotFoundError, match="Nothing was rebuilt"): index._owner_index()
    got, info = GJ.pack()
    assert got is None and info["status"] == "unavailable" and "pinned knowledge pack could not be opened" in info["why"]
    assert built == []

def test_item14_the_e2e_script_takes_pack_path_and_checks_the_signature_before_it_starts(tmp_path):
    script = ROOT / "scripts" / "e2e_http_goals.py"
    src = script.read_text(encoding="utf-8")
    assert '"--pack-path"' in src and 'env["OPERATOR_KB_PACK_PATH"] = str(PIN)' in src
    assert src.index("Nothing was started and nothing was rebuilt") < src.index("srv = start()")   # a signature mismatch stops BEFORE the server starts
    p = subprocess.run([sys.executable, str(script), "--pack-path", str(tmp_path / "kbpack_nope")], capture_output=True, text=True, timeout=120, env=_clean_env())
    assert p.returncode != 0 and "no built pack there" in (p.stdout + p.stderr)
    d = _tiny_pack(tmp_path)
    p = subprocess.run([sys.executable, str(script), "--pack-path", str(d), "--sig", "ce6a8eddfa6d"], capture_output=True, text=True, timeout=120, env=_clean_env())
    assert p.returncode != 0 and "does not match the pack" in (p.stdout + p.stderr) and "Nothing was started" in (p.stdout + p.stderr)


# ------------------------------------------------------------------------------------------------------------------- 15 LFS: docs and /ready
def test_item15_both_deploy_docs_give_git_lfs_install():
    for doc in ("docs/DEPLOYMENT_LINUX.md", "deploy/README.md", "README.md"):
        t = (ROOT / doc).read_text(encoding="utf-8")
        assert "git lfs install" in t, doc
        assert not re.search(r"(?<!install && )(?<!install --local && sudo -u operator )git lfs pull", t), doc   # never the pull on its own
        if doc != "README.md": assert "`ks_hydration`" in t and "pointer_files" in t, doc   # and what /ready says about it

def test_item15_ready_reports_hydration_and_pointer_files_are_not_ready(monkeypatch):
    from operator_ai import app as A, lfs_check
    monkeypatch.setattr(A.index, "get_index", lambda: NS(N=5))
    monkeypatch.setattr(A, "_job_workers", lambda: (1, "test"))
    msg = "Git LFS filters are not installed in this checkout: 8 of 8 knowledge files are still LFS pointer files. Run: git lfs install && git lfs pull"
    saved = dict(A._READY)
    try:
        monkeypatch.setattr(lfs_check, "state", lambda *a, **k: {"required": 8, "pointers": 8, "missing": 0, "filters_installed": False, "ok": False, "message": msg})
        code, body = A._ready_compute()
        assert code == 503 and body["ready"] is False and body["ks_hydration"] == "pointer_files" and body["reason"] == msg and body["lfs"]["pointers"] == 8
        monkeypatch.setattr(lfs_check, "state", lambda *a, **k: {"required": 8, "pointers": 0, "missing": 0, "filters_installed": None, "ok": True})
        code, body = A._ready_compute()
        assert code == 200 and body["ready"] is True and body["ks_hydration"] == "ok" and "reason" not in body
    finally:
        A._READY.clear(); A._READY.update(saved)

def test_item15_the_cheap_check_reads_real_pointer_files(tmp_path, monkeypatch):
    from operator_ai import lfs_check
    oids = ["a" * 64, "b" * 64]
    ga = tmp_path / ".gitattributes"; ga.write_text("".join(f"data/knowledge_store/blobs/{o[:2]}/{o} filter=lfs diff=lfs merge=lfs -text\n" for o in oids))
    store = tmp_path / "ks"
    for o in oids:
        p = store / "blobs" / o[:2] / o; p.parent.mkdir(parents=True)
        p.write_bytes(b"version https://git-lfs.github.com/spec/v1\noid sha256:" + o.encode() + b"\nsize 123\n" if o == oids[0] else b"\x00real payload" * 40)
    monkeypatch.setenv("OPERATOR_KS_LFS_LIST", str(ga))
    s = lfs_check.state(store, fresh=True)
    assert s["required"] == 2 and s["pointers"] == 1 and s["ok"] is False and s["message"].endswith("Run: git lfs install && git lfs pull")


# ------------------------------------------------------------------------------------------------------------------- 16 voice start: consent
def test_item16_voice_start_needs_the_consent_field_and_says_which(monkeypatch):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    c = TestClient(app); c.__enter__()
    assert c.post("/api/auth/demo", json={"role": "student"}).status_code == 200
    for body in ({}, {"consent": False}, {"consent": "true"}, {"consent": 1}, {"consent": "yes"}):
        r = c.post("/api/voice/start", json=body)
        assert r.status_code == 400, body                                           # only the JSON value true is consent
        assert "consent" in r.json()["detail"] and '{"consent": true}' in r.json()["detail"]
    r = c.post("/api/voice/start", json={"consent": True})
    assert r.status_code == 200 and isinstance(r.json()["session_id"], int) and r.json()["provider"] == "mock"
    assert c.post(f"/api/voice/{r.json()['session_id']}/end").status_code == 200

def test_item16_the_consent_field_is_documented_and_the_interface_sends_it():
    from operator_ai.app import app
    from tests._routes import all_routes
    op = next(r for r in all_routes(app) if getattr(r, "path", "") == "/api/voice/start")
    assert "consent" in (op.summary or "").lower() and '{"consent": true}' in (op.endpoint.__doc__ or "")
    doc = (ROOT / "docs" / "API_VOICE.md").read_text(encoding="utf-8")
    assert "POST /api/voice/start" in doc and "`consent`" in doc and '{"consent": true}' in doc and "400" in doc
    ui = (ROOT / "web" / "src" / "views" / "Chat.tsx").read_text(encoding="utf-8")
    assert '"/api/voice/start", { consent }' in ui                                  # the click posts the box's value
    assert "disabled={!consent}" in ui and "I agree to this call being transcribed" in ui   # and cannot be clicked until the box is ticked
