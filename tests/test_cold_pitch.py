"""Package 10: personalised cold video / Loom pitch artifact (S09, sops/cold_video_pitch.txt 118-205). Offline, zero AI, nothing sent."""
import json
import pytest
from operator_ai import cold_pitch as CP, critique, coaching, delivery_steps, guardrails

# DEMO fixtures (labelled): nothing here is a real prospect, member, or result.
P1 = {"name": "Green Fern Studio", "url": "https://greenfernstudio.com/", "platform": "website",
      "facts": [{"text": "your booking page asks for a phone number before the email", "url": "https://greenfernstudio.com/book", "fetched_at": 1762400000, "kind": "page", "inspected": True},
                {"text": "the home page runs a 'first class free' offer with no follow-up email mentioned", "url": "https://greenfernstudio.com/", "fetched_at": 1762400001, "kind": "page", "inspected": True}],
      "media": [{"kind": "video_frame", "url": "https://instagram.com/reel/abc", "inspected": False, "note": "login wall"},
                {"kind": "transcript", "url": "https://youtube.com/watch?v=x", "inspected": False}]}
P2 = {"name": "Northside Barbers", "url": "https://instagram.com/northsidebarbers/", "platform": "instagram",
      "facts": [{"text": "your bio links to a walk-in only notice and there is no online booking", "url": "https://instagram.com/northsidebarbers/", "fetched_at": 1762400100, "kind": "profile", "inspected": True},
                {"text": "your pinned post asks people to DM for an appointment", "url": "https://instagram.com/northsidebarbers/", "fetched_at": 1762400101, "kind": "post", "inspected": True}]}
M1 = {"business": "Harbour Growth", "offer": "set the follow-up sequence up with your front desk in two weeks and hand it over",
      "proof": [{"claim": "Lantern Pilates has used this sequence since 2024 and agreed to be a reference", "verified": True, "permission": True},
                {"claim": "a studio in Leeds went from 30 to 90 trials a month", "verified": False},                      # unverified: withheld
                {"claim": "our mentor's client added 400 members", "verified": True, "borrowed": True}]}                   # borrowed: withheld
M2 = {"business": "Clipper Ops", "offer": "put a simple online booking page live and train the chair team on it", "proof": []}
S1 = {"name": "the Free-Class Follow-Up strategy", "summary": "Turn every free first class into a booked second visit with a short written follow-up."}
S2 = "the Walk-In to Booked strategy"
PR1 = ["swap the form order so email comes first", "send a three-message follow-up after the free class", "book the trial conversion call from the second message"]
PR2 = ["add a one-tap booking link to the bio", "answer every DM with the booking link within the hour", "text a reminder the day before"]
CTA = {"ask": "Would you be open to a short call this week to walk through it?"}

def _build(p=P1, m=M1, s=S1, pr=PR1, cta=CTA, **kw): return CP.build(p, m, s, pr, cta, **kw)

def test_artifact_structure_sequence_and_rubric_pass():
    a = _build()
    assert a["kind"] == "cold_video_pitch" and a["status"] == "ready" and a["label"].startswith("DRAFT")
    assert list(a["sections"]) == ["observation", "strategy", "process", "how_we_help", "proof", "objections", "cta"]
    s = a["script"]
    for part in (a["sections"]["observation"][0], a["sections"]["strategy"][0], a["sections"]["process"][0], a["sections"]["cta"][0]):
        assert part in s
    assert s.index("Green Fern Studio") < s.index("One strategy") < s.index("step by step") < s.index("short call")   # observation -> strategy -> process -> CTA
    c = a["check"]
    assert c["passed"] and c["critique"]["passed"] and c["critique"]["score"] == 100 and not c["critique"]["blocking"]
    assert not ({"cvp_many", "cvp_cpr", "cvp_cta"} & set(c["line_rules_hit"]))
    assert {r["key"] for r in c["critique"]["rules"]} >= {"opens_on_them", "one_strategy", "cpr", "cta_call", "single_strategy", "permissioned_cta"}
    assert all(r["source"]["line"] for r in c["critique"]["rules"] if r["source"].get("file"))          # every SOP cite resolves to a real line
    assert a["sop"]["file"] == "sops/cold_video_pitch.txt" and "118-205" in a["sop"]["lines"]
    assert not guardrails.check(s, prospect=True)["blocked"] and "http" not in s and "$" not in s

def test_grounding_ledger_lists_inspected_and_blocks_uninspected_media():
    a = _build()
    g = a["grounding"]
    assert [f["ref"] for f in g["inspected"]] == ["page#1", "page#2"] and all(f["url"] and f["fetched_at"] for f in g["inspected"])
    assert {b["kind"] for b in g["not_reviewed"]} == {"video_frame", "transcript"} and all(b["status"].startswith("BLOCKED") for b in a["blocked"])
    assert any(b["reason"] == "login wall" for b in a["blocked"])
    s = a["script"].lower()
    assert "haven't been able to review your" in s and "won't pretend" in s
    assert "watched" not in s and "in your video" not in s and "your reel" not in s          # never pretends to have watched
    # uninspected flag missing = not inspected
    assert CP._facts({"facts": [{"text": "x"}]})[0]["inspected"] is False

def test_nothing_inspected_is_blocked_not_invented():
    p = {**P1, "facts": [{**f, "inspected": False} for f in P1["facts"]]}
    a = _build(p=p)
    assert a["status"] == "blocked" and a["script"] is None and len(a["blocked"]) == 4
    row = {"name": "Walled Co", "url": "https://instagram.com/walledco/", "bio": "coach", "verified": False, "enrich_note": "login_wall (not bypassed)"}   # Package 08 row shape
    b = _build(p=row)
    assert b["status"] == "blocked" and b["blocked"][0]["reason"].startswith("login_wall")
    ok = _build(p={**row, "verified": True, "bio": "Pilates studio with a free first class and walk-in bookings"})
    assert ok["status"] == "ready" and "free first class" in ok["script"]

def test_only_verified_member_proof_no_borrowed_results_or_numbers():
    a = _build()
    g = a["grounding"]; s = a["script"]
    assert [p["claim"] for p in g["proof_used"]] == [M1["proof"][0]["claim"]]
    assert {p["reason"] for p in g["proof_withheld"]} == {"not verified by the member", "borrowed result (not the member's own)"}
    assert "Leeds" not in s and "90" not in s and "400" not in s and "mentor" not in s and "Lantern Pilates" in s
    assert a["check"]["numbers"]["passed"] and a["check"]["numbers"]["unsourced_numbers"] == []
    bad = CP.numbers_check(s + " We added 250 members for a client like you.", g["inspected"], g["proof_used"], S1, PR1, CTA)
    assert bad["unsourced_numbers"] == ["250"] and not bad["passed"]
    none = _build(m=M2, p=P2, s=S2, pr=PR2)
    assert "borrowed results" in none["script"] and none["grounding"]["proof_used"] == [] and none["status"] == "ready"

def test_one_strategy_only_and_cta_required():
    with pytest.raises(CP.PitchError): _build(s=["Fly Trap", "Email list reactivation"])
    with pytest.raises(CP.PitchError): _build(s="the Fly Trap strategy and another strategy for email")
    with pytest.raises(CP.PitchError): _build(cta={"ask": ""})
    with pytest.raises(CP.PitchError): _build(cta={"ask": "Book here: https://cal.com/x"})
    with pytest.raises(CP.PitchError): _build(cta={"ask": "Call me", "permissioned": False})
    with pytest.raises(CP.PitchError): _build(pr=[])
    # rubric: a script with several strategies, or without the CTA, fails the existing cold-video rules
    s = _build()["script"]
    many = CP.check(s + "\nThere's also a second strategy for your email list.", P1)
    assert not many["passed"] and "cvp_many" in many["line_rules_hit"] and "single_strategy" in {f["key"] for f in many["critique"]["failing"]}
    no_cta = CP.check("\n".join(l for l in s.splitlines() if "call" not in l.lower()), P1)
    assert not no_cta["passed"] and "cvp_cta" in no_cta["line_rules_hit"] and "cta_call" in {f["key"] for f in no_cta["critique"]["failing"]}
    no_cpr = CP.check("\n".join(l for l in s.splitlines() if not any(w in l.lower() for w in ("leads", "revenue", "sales"))), P1)
    assert "cvp_cpr" in no_cpr["line_rules_hit"]

def test_personalised_check_two_prospects_differ_generic_fails():
    a, b = _build(), _build(p=P2, m=M2, s=S2, pr=PR2)
    assert a["sections"]["observation"] != b["sections"]["observation"] and a["sections"]["strategy"] != b["sections"]["strategy"]
    assert a["status"] == b["status"] == "ready" and "Northside Barbers" in b["script"] and "walk-in only" in b["script"]
    assert a["check"]["personalised"]["facts_referenced"] == ["page#1", "page#2"] and b["check"]["personalised"]["facts_referenced"] == ["profile#1", "post#2"]
    generic = CP.personalised(coaching.DEMOS["cold_video_pitch"], P1)
    assert not generic["passed"] and generic["reason"] == "the prospect is not named"
    swapped = CP.personalised(a["script"], P2)             # P1's script sent to P2: named wrong, facts wrong
    assert not swapped["passed"]
    named_only = CP.personalised("Hey Green Fern Studio, in this video one strategy for your page: more leads. Fancy a call?", P1)
    assert not named_only["passed"] and named_only["reason"] == "no inspected prospect fact is referenced"
    assert not CP.check(coaching.DEMOS["cold_video_pitch"], P1)["passed"]

def test_video_only_member_provided_with_consent_never_synthetic():
    assert _build()["video"] == {"status": "not available", "reason": "no personal video supplied by the member", "synthetic": False}
    for v, why in (({"provided_by_member": True, "consent": False, "path": "a.mp4"}, "consent"),
                   ({"provided_by_member": False, "consent": True, "path": "a.mp4"}, "not provided by the member"),
                   ({"provided_by_member": True, "consent": True, "path": "a.mp4", "synthetic": True}, "synthetic"),
                   ({"provided_by_member": True, "consent": True, "avatar": "ai-presenter"}, "synthetic"),
                   ({"provided_by_member": True, "consent": True}, "no file")):
        out = _build(video=v)["video"]
        assert out["status"] == "not available" and why in out["reason"] and out["synthetic"] is False, v
    ok = _build(video={"provided_by_member": True, "consent": True, "path": "DEMO/member_loom.mp4", "duration_s": 420})["video"]
    assert ok["status"] == "available" and ok["provided_by_member"] and ok["consent"] and ok["synthetic"] is False and ok["ref"].endswith("member_loom.mp4")

def test_length_target_5_to_15_minutes():
    a = _build()
    rt = a["runtime"]
    assert rt["target_minutes"] == "5-15" and 5 <= rt["estimated_minutes"] <= 15 and rt["within_target"]
    long = _build(pr=[f"step number {w}" for w in ("one", "two", "three", "four", "five", "six", "seven", "eight")] , p={**P1, "facts": P1["facts"] * 6})
    assert long["runtime"]["estimated_minutes"] > a["runtime"]["estimated_minutes"]
    assert CP.TARGET_MIN == 5 and CP.TARGET_MAX == 15
    thin = _build(p={**P2, "facts": P2["facts"][:1]}, m=M2, s=S2, pr=PR2[:2])        # one fact, two steps, no proof: too short to be a real pitch
    assert thin["status"] == "needs_human" and "5-15" in thin["reason"] and not thin["runtime"]["within_target"] and thin["check"]["passed"]

def test_saved_under_member_dir_only_tenant_isolation(tmp_path, monkeypatch):
    monkeypatch.setattr(CP.config, "DATA_DIR", tmp_path)
    a = _build(member_id="member-a", save=True)
    b = _build(p=P2, m=M2, s=S2, pr=PR2, member_id="member-b", save=True)
    assert a["saved"].startswith(str(tmp_path / "cold_pitches" / "member-a")) and b["saved"].startswith(str(tmp_path / "cold_pitches" / "member-b"))
    assert CP.list_saved("member-a") == [a["id"]] and CP.list_saved("member-b") == [b["id"]]
    assert CP.load("member-a", a["id"])["prospect"]["name"] == "Green Fern Studio"
    with pytest.raises(FileNotFoundError): CP.load("member-b", a["id"])          # B cannot read A's pitch
    with pytest.raises(PermissionError): CP.load("member-a", "../member-b/" + b["id"])
    with pytest.raises(PermissionError): CP._dir("../member-b")
    with pytest.raises(PermissionError): _build(save=True)                        # no member: nothing is written
    assert json.loads((tmp_path / "cold_pitches" / "member-a" / f"{a['id']}.json").read_text(encoding="utf-8"))["member_id"] == "member-a"
    # a bound tenant can only write into its own folder
    from operator_ai import tenancy
    tok = tenancy._CUR.set({"id": "tenant-x", "kind": "client"})
    try:
        with pytest.raises(PermissionError): _build(member_id="member-a", save=True)
        t = _build(save=True)
        assert "tenant-x" in t["saved"] and "cold_pitches" in t["saved"]
    finally: tenancy._CUR.reset(tok)

def test_delivery_openers_hand_off_to_cold_pitch_and_still_pass():
    d = {"brand": "DEMO Brand", "host": "Sam", "avatar": "desk-job parents", "mechanism": "Plate Method", "steps": ["a", "b", "c"], "pain": "skipping lunch", "emotional": "feel in control", "date": "Tue", "time": "7pm"}
    body, cites, _ = delivery_steps.outbound_openers(d)
    assert "cold_pitch.build" in body and "not reviewed" in body and "no synthetic presenter" in body and "5-15 minutes" in body
    assert any(c["file"] == "sops/cold_video_pitch.txt" and critique.resolve(c) for c in cites)
    r = critique.score(body, "outbound_openers")
    assert r["passed"] and not r["blocking"], [f["label"] for f in r["failing"]]
