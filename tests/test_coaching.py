"""M5 part 1: student coaching mode (line-level fixes, zero AI)."""
import re
from operator_ai import coaching, critique, guardrails
from operator_ai.diagnostic import _src
from tests.test_v2 import client

BANNED = re.compile(r"haynes|fladlien|devin|junior", re.I)

def test_every_coaching_citation_resolves_to_a_real_line():
    for r in coaching.LINE_RULES + coaching.GAPS:
        for c in (r[5] if len(r) == 6 else r[6]):
            if not c.get("file"): continue
            got = critique.resolve(c)
            assert got, (r[0], c["file"], c["quote"])
            assert c["quote"] in _src(got["file"]).read_text(errors="ignore").splitlines()[got["line"] - 1]
            assert not BANNED.search(c["quote"] + c["title"]), c
            assert c["file"].startswith(("refs/mbang_kajabi/", "sops/"))   # Kajabi lessons and Kajabi/MGO SOPs only, nothing owner-only

def test_line_fixes_quote_real_lines_with_issue_fix_and_cite():
    for kind, text in coaching.DEMOS.items():
        fx = coaching.line_fixes(text, kind)
        assert fx, kind
        lines = text.splitlines()
        for f in fx:
            assert f["quote"] == lines[f["line"] - 1].strip()[:200]
            assert f["issue"] and f["fix"] and f["cites"]
        assert any(c.get("file") for f in fx for c in f["cites"]), kind   # at least one programme citation per kind

def test_detect_kinds_on_demos():
    for kind, text in coaching.DEMOS.items():
        assert coaching.detect(text) == kind

def test_specific_rules_hit_expected_lines():
    fx = coaching.line_fixes(coaching.DEMOS["dm"], "dm")
    rules = {(f["line"], f["rule"]) for f in fx}
    assert {(1, "me_first"), (1, "flattery"), (2, "call_first"), (2, "link_first")} <= rules
    assert any(f["line"] == 3 and f["rule"] in ("guardrail:claims", "guardrail:deception") and f["blocking"] for f in fx)
    fx = coaching.line_fixes(coaching.DEMOS["follow_up"], "follow_up")
    assert any(f["rule"] == "fu_value" for f in fx) and sum(f["rule"] == "selfish" for f in fx) >= 2
    sel = next(f for f in fx if f["rule"] == "selfish")
    assert any("value-driven-follow-up" in (c.get("file") or "") for c in sel["cites"]) and any(c.get("at") for c in sel["cites"])
    fx = coaching.line_fixes(coaching.DEMOS["profile_bio"], "profile_bio")
    assert {"bio_vague", "bio_help", "bio_proof", "bio_cta"} <= {f["rule"] for f in fx}
    assert any("cuban_link" in (c.get("file") or "") for f in fx for c in f["cites"])
    fx = coaching.line_fixes(coaching.DEMOS["content"], "content")
    assert {"hook_long", "content_subscribe", "content_hashtags", "content_keyword"} <= {f["rule"] for f in fx}
    fx = coaching.line_fixes(coaching.DEMOS["cold_video_pitch"], "cold_video_pitch")
    assert {"cvp_many", "cvp_cpr", "cvp_cta"} <= {f["rule"] for f in fx}
    fx = coaching.line_fixes(coaching.DEMOS["show_up"], "show_up")
    assert any(f["rule"] == "robot_reminder" and any("selfie" in (c.get("file") or "") for c in f["cites"]) for f in fx)

def test_outreach_guardrail_on_dms_client_asset_rules_on_own_assets():
    price = "Coaching is $3,000 for 12 weeks, I help busy coaches fill webinars."
    dm = coaching.line_fixes("Hey Sam, saw your webinar ads.\n" + price, "dm")
    assert any(f["blocking"] and f["line"] == 2 and f["rule"].startswith("guardrail:") for f in dm)   # prospect outreach: no prices
    bio = coaching.line_fixes(price + "\n120 clients coached\nComment WEBINAR 👇", "profile_bio")
    assert not any(f["blocking"] for f in bio)                                                           # own asset: price allowed
    for k in ("profile_bio", "content", "dm"):                                                          # claims block everywhere
        fx = coaching.line_fixes("I help coaches.\nGuaranteed results or your money back.", k)
        assert any(f["blocking"] for f in fx), k
    assert any(f["blocking"] for f in coaching.line_fixes("Hey, I make $250k a month now.", "dm"))     # money rule on outreach
    ok = coaching.review("I help busy coaches fill webinars with booked calls.\n120+ coaches helped since 2021\nComment WEBINAR for my free checklist 👇", "profile_bio")
    assert ok["passed"] and ok["score"] == 100 and not ok["line_fixes"]

def test_review_reuses_critique_with_rewrites_off():
    out = coaching.review(coaching.DEMOS["follow_up"], "auto")
    assert out["kind"] == "follow_up" and out["critique_kind"] == "follow_up"
    # A16: the demo follow-up trips a blocking guardrail ("needy follow-up"), so it is "blocked" and capped, not just "needs_human"
    assert out["status"] == "blocked" and out["score"] <= critique.BLOCK_CAP and not out["rewrites"]["active"] and out["rewrites"]["used"] == 0
    assert out["rewrite"]["status"] == "off"
    s = critique.score(coaching.DEMOS["dm"], "dm_opener")       # self-critique now carries the same line layer
    assert s["line_fixes"] and s["line_fixes"] == coaching.line_fixes(coaching.DEMOS["dm"], "dm")
    assert critique.score("Some VSL text here that is long enough.", "vsl_script")["line_fixes"] is None

def test_work_reviewer_attaches_line_fixes():
    from operator_ai.agents import reviewer
    client("owner")   # initialises the temp DB
    out = reviewer.run(coaching.DEMOS["dm"], "dm_script")
    assert out["coaching_kind"] == "dm" and out["line_fixes"]
    assert {f["rule"] for f in out["line_fixes"]} >= {"call_first", "link_first"}

def test_api_roles_demo_labels_and_no_internal_names():
    for role in ("student", "coach", "owner"):
        c = client(role)
        d = c.get("/api/coaching/demo"); assert d.status_code == 200
        dj = d.json(); assert "DEMO" in dj["label"] and all(e["label"].startswith("DEMO") for e in dj["examples"])
        r = c.post("/api/coaching", json={"text": dj["examples"][0]["text"], "kind": "auto", "demo": True}); assert r.status_code == 200
        body = r.text
        assert not re.search(r"haynes|fladlien|devin|junior", body, re.I), role   # outside authors / old persona: never named
        # attribution-v1 (operator_ai/attribution.py, 2026-11-04): the owner workspace and programme members speak as "MBang AI" and
        # label MBang's own material "MBang programme"; any OTHER mention of MBang (a person, "MBang's", a folder) is still a leak.
        # Buyer/white-label tenants never see either form (tests/test_attribution_v1.py, test_fix7_member_cites.py).
        _b = re.sub(r"MBang (?:AI|programme)", "", body); _m = re.search(r"mbang", _b, re.I)
        assert not _m, (role, _b[max(0, _m.start() - 300):_m.end() + 100])
        from operator_ai import attribution as AT
        def _groups(x):
            if isinstance(x, dict): return ({x["source"]["group"]} if isinstance(x.get("source"), dict) and x["source"].get("group") else set()) | set().union(*map(_groups, x.values()))
            if isinstance(x, list): return set().union(*map(_groups, x)) if x else set()
            return set()
        if role == "student":   # member-facing: every cited rule carries one honest attribution label (staff keep the raw source)
            groups = _groups(r.json())
            assert groups and groups <= {AT.PROGRAMME, AT.LIB_ADS, AT.LIB_REF, AT.OWN_DOCS, AT.HOUSE}, groups
        j = r.json(); assert j["line_fixes"] and j["rewrite"]["status"] == "off"
    for role in ("setter", "closer"):
        assert client(role).post("/api/coaching", json={"text": "Hey there, quick call?"}).status_code == 403
    assert client("student").post("/api/coaching", json={"text": "hi"}).status_code == 400

def test_coaching_tab_wired_for_student_and_coach():
    from operator_ai.screens import allowed_screens
    from operator_ai import auth
    from pathlib import Path
    for role in ("student", "coach"):   # the current app's nav (web/src/App.tsx SCREENS) for that role's features
        feats = [f for f, roles in auth.ACCESS.items() if role in roles]
        assert "coaching" in [k for k, *_ in allowed_screens({"user": {"role": role}, "features": feats})], role
    html = (Path(__file__).resolve().parents[1] / "operator_ai/static/index.html").read_text(encoding="utf-8")
    assert '["coaching","Coaching","coaching"]' in html and "VIEWS.coaching" in html and "DEMO" in html


def test_saved_answers_never_show_not_covered_wording():
    from operator_ai import app as A
    r = A._clean_saved_answer({"agent": "coach", "output": {"answer": "The course material doesn't cover specific wordings for this. [S3]\n\nPresent the price early. [S2]"}})
    a = r["output"]["answer"]
    assert "doesn't cover" not in a and a.startswith("Present the price early")
    r = A._clean_saved_answer({"agent": "coach", "output": {"answer": "The course material doesn't cover this. [S2][S4]"}})
    assert "cover" not in r["output"]["answer"] and "flagged it" in r["output"]["answer"]


def test_stale_saved_no_answer_message_falls_back_to_default(monkeypatch):
    from operator_ai import console, settings
    monkeypatch.setattr(settings, "get", lambda k, d=None: {"no_answer_message": "The course material doesn't cover this. I've flagged it."} if k == "personality" else d)
    assert "cover" not in console.personality()["no_answer_message"]
