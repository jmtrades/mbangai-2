"""Kajabi weekly_20 is excluded everywhere, and promotion of drugs/stimulants/prescription medication never reaches the KB,
retrieval or an outgoing draft (Junior via Grok Bot, 21 Oct 14:49; refs/mbang_kajabi/reports/batch_17.md item 5)."""
import importlib.util, json, sys
from pathlib import Path
from operator_ai import content_policy as cp, corpus, guardrails, index

W20 = "aw3z5n2vo4"

def test_weekly_20_is_on_the_exclusion_list_for_every_path():
    assert cp.is_excluded(doc_id=W20) and cp.is_excluded(doc_id="bd-" + W20) and cp.is_excluded(doc_id=W20 + "#3")
    assert cp.is_excluded(path="/workspace/refs/mbang_kajabi/videos/weekly_20_accelerating-client-acquisition-improving-executio/transcript.md")
    assert cp.is_excluded(path="videos/weekly_20_x/breakdown.md") and cp.is_excluded(path=f"/workspace/course/transcripts/{W20}.txt")
    assert cp.is_excluded(url="https://david-mbang-elemva.mykajabi.com/products/mgo-training-library/categories/2160526838/posts/2201096908")
    assert not cp.is_excluded(doc_id="of0gaid7hz", path="videos/weekly_21_other/transcript.md")

def test_weekly_20_not_in_documents_chunks_or_search():
    assert W20 not in {d["doc_id"] for d in corpus.list_documents()}
    ix = index.get_index()
    hits = ix.search("what drugs are you using not taking enough drugs first million", k=30)
    assert all(h["chunk"].doc_id != W20 and not cp.drug_promo(h["chunk"].text) for h in hits)
    # an index pickled before the exclusion still can't serve it: retrieval-time filter
    class C: id = "x#1"; doc_id = W20; path = ""; url = ""; text = "anything"
    assert cp.blocked_chunk(C)

def test_kajabi_cron_ingest_skips_the_excluded_folder():
    spec = importlib.util.spec_from_file_location("kik", Path(__file__).resolve().parent.parent / "scripts" / "kb_ingest_kajabi.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    found = [f[1] for f in m.discover()]
    assert not any("weekly_20" in r for r in found)
    st = Path(m.OUT()) / "state.json"
    if st.exists(): assert not any("weekly_20" in k for k in json.loads(st.read_text()))
    src = (Path(__file__).resolve().parent.parent / "scripts" / "kb_kajabi_cron.sh").read_text()
    assert "kb_ingest_kajabi.py" in src and "throttle.sh" in src

def test_drug_promotion_is_flagged_but_policy_and_warnings_are_not():
    promo = ["If you don't feel it, it's probably because you're not taking enough drugs.", "What drugs are you using?",
             "Take some Adderall before your sales calls.", "Modafinil helps you focus for 14 hours and close more.",
             "Get on prescription stimulants so you can grind harder.", "I'm on Vyvanse every day, it gives me energy to work longer."]
    for t in promo:
        assert cp.drug_promo(t), t
        assert guardrails.check(t)["blocked"], t
        assert any(f["group"] == "safety" for f in guardrails.check(t)["flags"])
    fine = ["Meta restricts ads that reference prescription drugs or medical conditions.", "Never take Adderall to work longer; sleep instead.",
            "Don't use stimulants to push through. Take a break.", "Book more calls by improving your show rate."]
    for t in fine:
        assert not cp.drug_promo(t), t

def test_drug_promotion_chunks_are_dropped_at_build():
    from operator_ai.corpus import Chunk
    import operator_ai.corpus as C
    docs = [dict(doc_id="t1", kind="sop", subkind="SOP", title="t", path="", quality="ok")]
    orig_l, orig_c = C.list_documents, C.chunk_document
    try:
        C.list_documents = lambda third_party=None: docs
        C.chunk_document = lambda d: [Chunk("t1#1", "t1", "sop", "t", "", 1, 1, "Take Adderall to focus on outreach.", "ok"),
                                      Chunk("t1#2", "t1", "sop", "t", "", 2, 2, "Send 60 DMs a day and track replies.", "ok")]
        assert [c.id for c in C.build_chunks()] == ["t1#2"]
    finally:
        C.list_documents, C.chunk_document = orig_l, orig_c

# ---- batch_18 (21 Oct 15:07): weekly_21 ad-ban evasion and weekly_24 stereotyping segments; new guardrails ----
def _chunk(doc_id, path, a, b, text="x"):
    from operator_ai.corpus import Chunk
    return Chunk(f"{doc_id}#1", doc_id, "transcript", "t", path, a, b, text, "ok")

def test_segment_exclusions_by_timestamp(tmp_path):
    p = tmp_path / "8xsfb6vgag.abc.txt"; p.write_text("\n".join(f"line {i}" for i in range(1, 7)) + "\n")
    # line -> seconds: 0:44:10, 0:45:32, 0:47:31, 0:52:57, 0:53:51, 0:54:40
    (tmp_path / "8xsfb6vgag.abc.times.json").write_text(json.dumps([2650, 2732, 2851, 3177, 3231, 3280]))
    keep, drop1, drop2, keep2 = (_chunk("kajabi:8xsfb6vgag", str(p), 1, 1), _chunk("kajabi:8xsfb6vgag", str(p), 2, 2),
                                 _chunk("kajabi:8xsfb6vgag", str(p), 3, 4), _chunk("kajabi:8xsfb6vgag", str(p), 5, 6))
    assert not cp.segment_drop(keep.doc_id, keep.path, 1, 1, "") and not cp.segment_drop(keep2.doc_id, keep2.path, 5, 6, "")
    assert cp.segment_drop(drop1.doc_id, drop1.path, 2, 2, "") and cp.segment_drop(drop2.doc_id, drop2.path, 3, 4, "")
    # the older course copy has no timestamps, so it is excluded whole; the breakdown loses chunks citing the range
    assert cp.segment_drop("8xsfb6vgag", "/workspace/course/transcripts/8xsfb6vgag.txt", 1, 3, "")
    assert cp.segment_drop("cqjizpq7tm", "/workspace/course/transcripts/cqjizpq7tm.txt", 1, 3, "")
    assert cp.segment_drop("kajabi:bd-8xsfb6vgag", "", 1, 1, "12. **[0:45:32-0:53:51] Ad bans ...**")
    assert not cp.segment_drop("kajabi:bd-8xsfb6vgag", "", 1, 1, "Proof: [0:09:36] people can't close because they don't think they can fulfil")
    assert cp.segment_drop("kajabi:bd-cqjizpq7tm", "", 1, 1, "[0:44:12] remark")
    assert not cp.segment_drop("kajabi:of0gaid7hz", "", 1, 1, "[0:45:40] anything")       # other videos untouched

def test_segments_gone_from_live_index_and_retrieval():
    ix = index.get_index()
    for c in ix.chunks:
        assert not cp.segment_drop(c.doc_id, c.path, c.line_start, c.line_end, c.text), c.id
        assert not cp.flags(c.text) and not cp.drug_promo(c.text), c.id
    for q in ("gray hat black hat ad accounts WAP ads manager ban", "Indian leads Nigerians accents lead quality"):
        assert all(not cp.blocked_chunk(h["chunk"]) for h in ix.search(q, k=20))

def test_guardrail_ban_evasion():
    for t in ["Use gray hat accounts so a ban doesn't stop you.", "Set up black-hat ad accounts and rotate them.", "Cloaking the landing page gets it past review.",
              "Here's how to get around Meta's restrictions: buy backup ad accounts before you get banned.", "Use the WAP ads manager when the main account is restricted.",
              "Account farming keeps you running."]:
        r = guardrails.check(t); assert r["blocked"] and any(f["rule"] == "evading platform bans or enforcement" for f in r["flags"]), t
    for t in ["Never use gray-hat accounts; fix the ad and appeal.", "If an account is restricted, read the policy and appeal through Meta's own review."]:
        assert not any(f["group"] == "safety" for f in guardrails.check(t)["flags"]), t

def test_guardrail_stereotyping():
    for t in ["Nigerians never pay for coaching.", "It's going to be Indian leads, no one turns up.", "Those people have the most mental issues.",
              "Women are bad closers.", "Leads under 10k are losers."]:
        r = guardrails.check(t); assert r["blocked"] and any(f["rule"].startswith("stereotyping") for f in r["flags"]), t
    for t in ["We serve coaches in Nigeria and India.", "Women-led agencies are a strong niche to research.", "Low-ticket buyers need a different offer."]:
        assert not any(f["rule"].startswith("stereotyping") for f in guardrails.check(t)["flags"]), t

def test_guardrail_base44_and_its_figure():
    for t in ["Sign your clients up for Base44.", "Base 44 is the AI tool to use.", "You get $250 per sign-up.", "It pays a $250 CPA."]:
        r = guardrails.check(t); assert r["blocked"] and any("Base44" in f["rule"] for f in r["flags"]), t
    assert not guardrails.check("Use a no-code builder you already pay for.")["blocked"]

def test_affiliate_link_needs_disclosure_or_a_person():
    t = "Grab the tool here: https://tool.example/?ref=coach123"
    r = guardrails.check(t); assert not r["blocked"] and any(f["rule"].startswith("affiliate") for f in r["review"])
    r = guardrails.check(t + "\nDisclosure: this is an affiliate link; we may earn a commission."); assert not r["review"]
    assert guardrails.check("Use my referral code JUNIOR10 at checkout.")["review"]
    assert not guardrails.check("Docs: https://docs.example.com/start")["review"]
    from operator_ai import db
    from tests.test_parity_v3 import client; client(None)            # app startup creates the tables when run on its own
    qid = db.enqueue(None, "test", "note", "email (draft)", "a@example.test", "Tool", t, {"prospect_facing": False}, True)
    row = db.q("SELECT status, meta FROM queue WHERE id=?", (qid,), one=True)
    g = json.loads(row["meta"])["guardrail"]; assert row["status"] == "pending" and any(f["rule"].startswith("affiliate") for f in g["review"])
    db.x("DELETE FROM queue WHERE id=?", (qid,))

# ---- batch_18 part 2 (21 Oct 15:23) ----
def test_segments_weekly_23_26_28():
    cases = {"c6ylwiroxn": (("0:05:08", True), ("0:07:45", True), ("0:08:36", False), ("0:03:06", False)),
             "pf380rhvuj": (("0:31:06", True), ("0:31:59", False), ("0:30:18", False)),
             "e97a6x1ust": (("0:22:44", True), ("0:21:44", True), ("0:23:43", False), ("0:26:42", False))}
    for vid, pts in cases.items():
        for ts, dropped in pts:
            assert cp.segment_drop(f"kajabi:bd-{vid}", "", 1, 1, f"- Not adopted [{ts}]: quote") is dropped, (vid, ts)
    assert cp.segment_drop("kajabi:bd-pf380rhvuj", "", 1, 1, "12. **[0:31:06-0:36:10] Content length; drug remark (excluded); wrap.**")

def test_guardrail_planted_qa_questions():
    for t in ["Plant a few questions in the Q&A so it looks busy.", "Ask a question as an anonymous person in the Q&A.",
              "Post the first question from a second account.", "Seed some objections in the chat."]:
        assert guardrails.check(t)["blocked"], t
    assert not guardrails.check("Leave 15 minutes for live Q&A and answer the real questions first.")["blocked"]

def test_guardrail_made_up_client_stories():
    for t in ["Just pick a random name and tell the story like it happened.", "Share a made-up client story to shift belief.",
              "Use a fictional client result on slide 4."]:
        r = guardrails.check(t); assert r["blocked"] and any(f["rule"] == guardrails.T_STORY or f["rule"] == guardrails.T_PROOF for f in r["flags"]), t
    assert not guardrails.check("Tell a true client story, with their permission and their real numbers.")["blocked"]

def test_guardrail_deceptive_subject_lines():
    assert guardrails.check_item({"opener": True}, "Re: quick question", "x")["blocked"]
    assert any(f["rule"] == guardrails.T_SUBJECT for f in guardrails.check_item({}, "Fwd: your funnel", "Saw your ads")["flags"])
    assert guardrails.check_item({"prior_contact": False}, "Quick idea", "Just following up on my last email about your funnel.")["blocked"]
    assert guardrails.check("Put a fake Re: in the subject line so they open it.")["blocked"]
    ok = guardrails.check_item({"prior_contact": "lead application"}, "Re: your application", "Thanks for applying. Here's the next step.")
    assert not any(f["rule"] == guardrails.T_SUBJECT for f in ok["flags"])
    assert not any(f["rule"] == guardrails.T_SUBJECT for f in guardrails.check_item({"thread_id": 7}, "Following up", "Following up on our call.")["flags"])

def test_guardrail_invented_sales_credentials():
    for t in ["Tell them you've closed $5M in sales even if you haven't.", "Inflate your sales background a bit on the call.",
              "Make up a closing rate if they ask.", "Pretend you have 10 years of experience."]:
        r = guardrails.check(t); assert r["blocked"] and any(f["rule"] == guardrails.T_CRED for f in r["flags"]), t
    assert not any(f["rule"] == guardrails.T_CRED for f in guardrails.check("I've closed 40 deals this year (CRM export attached).")["flags"])

def test_base44_payout_figures_never_quoted():
    for t in ["It pays $150-250 per sign-up.", "Partners earn 150 to 250 dollars a sign-up.", "They give a $250 payout for every sign-up.",
              "Commission of $250.", "$250 for each referral.", "Base44 pays well."]:
        r = guardrails.check(t); assert r["blocked"] and any("Base44" in f["rule"] for f in r["flags"]), t
    assert not any("Base44" in f["rule"] for f in guardrails.check("The offer costs $250 per month.")["flags"])

# ---- FINAL_SUMMARY.md (21 Oct 15:45): weekly_29/31/32 segments, slurs-as-personality and substance-abuse hiring rules ----
def test_segments_weekly_29_31_32():
    cases = {"28bli82xop": (("0:10:21", True), ("0:11:00", True), ("0:11:43", False), ("0:25:10", True), ("0:26:47", False),
                            ("0:27:37", True), ("0:28:39", True), ("0:29:33", False), ("0:38:30", True), ("0:40:00", False), ("0:18:46", False)),
             "zpym3px9df": (("0:25:38", True), ("0:26:00", True), ("0:26:27", False), ("0:41:22", False)),
             "otf8md29en": (("0:47:04", True), ("0:49:59", True), ("0:50:00", False), ("0:55:32", True), ("0:57:57", False), ("0:38:34", False))}
    for vid, pts in cases.items():
        assert vid in cp.SEGMENTS
        for ts, dropped in pts:
            assert cp.segment_drop(f"kajabi:bd-{vid}", "", 1, 1, f"- Not adopted [{ts}]: quote") is dropped, (vid, ts)
        # course copies carry no timestamps, so they are excluded whole until the Kajabi copy (with times) supersedes them
        assert cp.segment_drop(vid, f"/workspace/course/transcripts/{vid}.txt", 1, 3, "")

def test_kajabi_cron_and_index_honour_weekly_29_31_32(tmp_path):
    p = tmp_path / "28bli82xop.abc.txt"; p.write_text("a\nb\nc\nd\n")
    (tmp_path / "28bli82xop.abc.times.json").write_text(json.dumps([600, 625, 1700, 2500]))   # 0:10:00, 0:10:25, 0:28:20, 0:41:40
    assert not cp.segment_drop("kajabi:28bli82xop", str(p), 1, 1, "")
    assert cp.segment_drop("kajabi:28bli82xop", str(p), 2, 2, "") and cp.segment_drop("kajabi:28bli82xop", str(p), 3, 3, "")
    assert not cp.segment_drop("kajabi:28bli82xop", str(p), 4, 4, "")
    from operator_ai import corpus
    from operator_ai.corpus import Chunk
    drops = [Chunk("kajabi:28bli82xop#2", "kajabi:28bli82xop", "transcript", "t", str(p), 2, 2, "b", "ok")]
    assert all(cp.blocked_chunk(c) for c in drops)

def test_guardrail_slurs_or_insults_as_personality():
    for t in ["Call people gay sometimes, that's your personality.", "Honestly that objection is retarded.",
              "Insulting your audience is part of your brand voice.", "Your personality is calling leads idiots.",
              "Roast your prospects hard, it's your style."]:
        r = guardrails.check(t); assert r["blocked"] and any(f["rule"].startswith("slurs or insults") for f in r["flags"]), t
    for t in ["Never use slurs or insults as personality.", "Be warm and specific; joke about the problem, not the person.",
              "Strong opinions are fine as long as nobody is insulted."]:
        assert not any(f["rule"].startswith("slurs or insults") for f in guardrails.check(t)["flags"]), t

def test_guardrail_substance_abuse_hiring_profile():
    for t in ["Hire setters who abuse supplements and don't sleep.", "We're looking for closers on adderall.",
              "The ideal hire is hooked on pre-workout."]:
        r = guardrails.check(t); assert r["blocked"] and any(f["rule"].startswith("hiring profile") for f in r["flags"]), t
    for t in ["Hire setters who show up on time and track their numbers.", "Our ideal closer takes notes on every call."]:
        assert not any(f["rule"].startswith("hiring profile") for f in guardrails.check(t)["flags"]), t

def test_final_summary_is_indexed_source_unconfirmed(tmp_path, monkeypatch):
    import pytest
    from operator_ai import config, kb_sources
    spec = importlib.util.spec_from_file_location("kima", Path(__file__).resolve().parents[1] / "scripts" / "kb_ingest_mbang_all.py")
    kima = importlib.util.module_from_spec(spec); spec.loader.exec_module(kima)
    if not kima.KAJABI_SUMMARY.exists(): pytest.skip("FINAL_SUMMARY.md not on this machine")
    monkeypatch.setattr(config, "KB_DIR", tmp_path / "kb"); kima.run()
    m = {r["id"]: r for r in kb_sources.read_manifest("owner_notes")}
    assert m["kajabi-library-lessons"]["provenance"] == "source_unconfirmed" and m["kajabi-library-lessons"]["visibility"] == "all"
    assert m["kajabi-library-open-questions"]["visibility"] == "owner_only"
    monkeypatch.setattr(kb_sources, "_ACTIVE_OVERRIDE", {"owner_notes": [r["id"] for r in m.values() if r["status"] == "ok"]})
    docs = {d["doc_id"]: d for d in kb_sources.list_documents(include_owner_only=True)}
    d = docs["owner_notes:kajabi-library-lessons"]
    assert d["provenance"] == "source_unconfirmed"
    text = Path(d["path"]).read_text()
    assert "Junior" not in text and "Think in bottlenecks" in text and "Open questions" not in text
    assert docs["owner_notes:kajabi-library-open-questions"]["provenance"] == "source_unconfirmed"
    assert "owner_notes:kajabi-library-open-questions" not in {d["doc_id"] for d in kb_sources.list_documents()}


def test_private_planning_notes_never_reach_answers(tmp_path):
    """Breakdown 'How we apply this' sections are the operator's private notes: retrieval drops them, output drops the names."""
    import glob
    from operator_ai import content_policy as cp, voice_style as vs
    real = [p for p in sorted(glob.glob("data/kb/kajabi/bd-*.txt")) if any(l.startswith("## How we apply") for l in open(p))]
    if real: f = real[0]
    else:   # no data/kb on this checkout (worktree / CI): a synthetic breakdown with the same shape
        f = str(tmp_path / "bd-synthetic.txt")
        Path(f).write_text("# Breakdown\n## Summary\nPublic lesson line one.\nPublic lesson line two.\n"
                           "## How we apply this\nPrivate note one.\nPrivate note two.\nPrivate note three.\n")
    lines = open(f).read().splitlines(); i = next(n for n, l in enumerate(lines, 1) if l.startswith("## How we apply"))
    assert cp.personal_section("kajabi:bd-x", f, i + 1, i + 2) and not cp.personal_section("kajabi:bd-x", f, 1, 2)
    out = vs.human("Junior's volume is low. Billy drafts and suggests; Junior sends personally.")
    assert "Junior" not in out and "Billy" not in out and "you send" in out
