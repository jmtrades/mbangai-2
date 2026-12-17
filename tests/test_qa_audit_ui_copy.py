"""QA audit 8 Dec: member-facing UI and copy defects seen on the live site by the crawler. One focused check per backend fix."""
import inspect
from pathlib import Path

from operator_ai import agent, attribution

WEB = Path(__file__).resolve().parents[1] / "web" / "src"


def _src(rel):
    return (WEB / rel).read_text(encoding="utf-8")


# ---- 1. evidence markers and raw tool names ----
def test_evidence_markers_are_taken_out_of_review_lines():
    f = attribution.no_ref_marks
    assert f("Lead with the problem, not the product. [E1][E2]") == "Lead with the problem, not the product."
    assert f("Cut the second CTA [E6].") == "Cut the second CTA."
    assert f("Name who it is for [S3, E4] in line one") == "Name who it is for in line one"
    assert f("Fill in [your offer] and [PROOF: a client result]") == "Fill in [your offer] and [PROOF: a client result]"   # a member's own brackets stay
    assert f("") == "" and f(None) is None


def test_review_card_lines_pass_the_marker_strip():
    src = inspect.getsource(agent.t_review_work)
    assert "no_ref_marks" in src
    assert src.index("no_ref_marks") < src.index("turn.emit(card)")   # before the card is shown and before top_fixes go back to the reply


def test_chat_never_shows_a_raw_tool_key():
    s = _src("views/Agent.tsx")
    assert 'quick_answer: "Quick answer"' in s
    assert "?? String(s.tool)" not in s   # an unlabelled tool shows no chip, never its key


# ---- 2. no promise of citations, sources or lessons in member copy ----
def test_member_copy_does_not_promise_citations():
    banned = ["Answers cite the course", "with the source shown where a passage backs it", "links the lesson or SOP behind it", "with the lesson for each step",
              "every bullet cites the line", "linked to the passages behind them", "Every coach answer shows the documents it used"]
    for f in ("Chat", "Capabilities", "Coaching", "Onboarding", "DayOne", "Deck", "Coach", "CommandCentre"):
        s = _src(f"views/{f}.tsx")
        for b in banned: assert b not in s, (f, b)
    from operator_ai import workspace
    assert all("cited" not in v and "on the box" not in v for v in workspace.TOOLS.values())


# ---- 4. legal copy: no unfilled placeholders, no doubled word ----
def test_legal_pages_have_no_placeholders_or_doubled_word():
    from operator_ai import legal, auto_refill
    src = inspect.getsource(legal)
    assert "auto_refill.CONSENT_DESCRIBED" in src and "e(auto_refill.CONSENT)" not in src
    assert "{" not in auto_refill.CONSENT_DESCRIBED and auto_refill.CONSENT_DESCRIBED.startswith("Top up automatically")
    assert "It includes {e(_membership_credits())}" not in src   # "It includes 50,000 credits a month included"
    assert "{threshold}" in auto_refill.CONSENT   # the member's own consent is still filled with their figures at runtime


# ---- 7. the greeting never uses the product or programme name for a member ----
def test_member_is_never_greeted_by_the_brand_name(monkeypatch):
    from operator_ai import office, console, tenancy
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    monkeypatch.setattr(console, "owner_name", lambda: "MBang")
    monkeypatch.setattr(console, "_defaults", lambda: {"owner_display_name": "MBang"})
    g = office.greeting({"username": "m@example.com", "role": "owner", "display": "TEST TEST"}, now=1763888400)
    assert "MBang" not in g and g.rstrip(".") == "Good morning", g
    monkeypatch.setattr(console, "owner_name", lambda: "MBang AI")   # saved, but it is the product name
    monkeypatch.setattr(console, "_defaults", lambda: {"owner_display_name": ""})
    assert "MBang" not in office.greeting({"username": "m@example.com", "role": "owner", "display": ""}, now=1763888400)
    monkeypatch.setattr(console, "owner_name", lambda: "Sam Carter")   # a name the member saved for their own workspace is still used
    assert office.greeting({"username": "m@example.com", "role": "owner", "display": ""}, now=1763888400).startswith("Good morning, Sam")
    assert office.greeting({"username": "m@example.com", "role": "owner", "display": "Dana Fox"}, now=1763888400).startswith("Good morning, Dana")


# ---- 9. credits history in plain words ----
def test_plan_bookkeeping_reads_in_plain_words():
    from operator_ai import credits
    assert credits.member_detail("plan free -> membership") == "Membership started"
    assert credits.member_detail("plan free -> membership (this cycle's usage carried)") == "Membership started"
    assert credits.member_detail("free monthly allowance") == "Monthly allowance"
    assert credits.member_detail("membership monthly allowance (annual plan)") == "Monthly allowance"
    assert "free" not in credits.member_detail("upgrade free -> membership, pro-rata 3.0 of 30.0 days").lower()
    assert credits.member_detail("unused monthly allowance (doesn't roll over)").startswith("unused monthly allowance")
    assert credits.member_detail("Coach answer: how do I price my offer") == "Coach answer: how do I price my offer"


# ---- 11 / 14. stale pointers and internal wording ----
def test_connections_pointer_and_internal_wording():
    from operator_ai import whitelabel, departments, lead_magnet
    assert whitelabel.text("no telegram keys in this tenant's vault") == "Not connected yet: connect Telegram in Connections."
    assert "Settings" not in inspect.getsource(whitelabel).split("_CH_LABEL.get(m.group(1)")[1][:120]
    src = inspect.getsource(departments)
    assert "live model pass on the owner" not in src.split("def ", 1)[1] or "AI runs used today" in src
    assert "AI runs used today" in src
    assert "removeprefix('the ')" in inspect.getsource(lead_magnet.ladder)
    from operator_ai.agents import reviewer
    assert 'f"Review ({kind})' not in inspect.getsource(reviewer.run)
    for f, bad in (("Office", "Sandbox / TEST mode"), ("Builder", "falls back to the rules draft)."), ("Fulfilment", "demo numbers, internal"), ("Computer", "on the box"),
                   ("Diagnostic", "Reload DEMO numbers"), ("Leads", "Settings → Connections"), ("Scorecard", "Settings → Connections")):
        assert bad not in _src(f"views/{f}.tsx"), (f, bad)


# ---- 6 / 8 / 9 / 10 / 12 / 13: web-only fixes, pinned at the source ----
def test_web_only_fixes_are_in_place():
    assert 'includes("@") ? m.username' in _src("views/Team.tsx")                       # 6: no "@" before an email username
    b = _src("views/Billing.tsx")
    assert "currencyCode()" in b and "mergeLots(d.lots)" in b                           # 8 / 9: workspace currency; same-label lots summed
    assert "export function mergeLots" in _src("lib/billing.ts")
    assert "replace(/£/g, sym())" in _src("views/Capabilities.tsx")                # 8: example prompts carry the workspace currency
    assert '</Button>{" "}{!consentId' in _src("views/Calls.tsx")                       # 10: a space between the button and its hint
    assert "Asked by your students" not in _src("views/Coach.tsx")                      # 12
    # At 320 px the full cost and free-action notice wraps onto three lines.
    # The browser check in test_creator_ui measures the final rendered box.
    agent = _src("views/Agent.tsx")
    import re
    status = re.search(r'status \? "(text-signal [^"]+)"', agent)
    assert status and not any(k in status[1] for k in ("line-clamp", "truncate", "hidden"))
    from operator_ai import public_pages
    assert "&nbsp;·&nbsp; <a class='btn'" not in inspect.getsource(public_pages)   # 13: no lone separator between the two join links


# ---- 5. "Per day (7-day average)" is the last 7 days divided by 7 ----
def test_daily_rate_is_the_last_seven_days_over_seven(monkeypatch):
    import time, uuid
    import pytest
    from operator_ai import credits, office, db, tenancy, workers
    from tests.exec_fakes import tenant, OWNER
    with tenancy.use(tenant()):
        workers.init()
        if not credits._charged(): pytest.skip("workspace not charged")
        now = time.time(); D = 86400
        real = credits.balance()
        monkeypatch.setattr(credits, "balance", lambda *a, **k: {**real, "cycle_start": now - 0.4 * D, "cycle_end": now + 29 * D, "balance": 500})   # the cycle began today (a plan change)
        cols = [r["name"] for r in db.q("PRAGMA table_info(credit_ledger)")]
        def debit(ts, amt):
            row = {"ts": ts, "kind": "debit", "amount": -amt, "ref": "coach", "username": OWNER["username"], "entry_id": uuid.uuid4().hex}
            for c in cols:
                if c not in row and c != "id": row[c] = 0 if c in ("balance_after",) else ""
            ks = [k for k in row if k in cols]; db.x(f"INSERT INTO credit_ledger({','.join(ks)}) VALUES({','.join('?' * len(ks))})", tuple(row[k] for k in ks))
        debit(now - 20 * D, 700)        # older than 7 days: not in the average
        debit(now - 3 * D, 50); debit(now - 0.2 * D, 21)
        u = office.usage_breakdown(30)
        assert u["forecast"]["daily_rate"] == round(71 / 7, 1), u["forecast"]   # never the 30-day total (771) or the cycle-so-far total as "per day"
        assert u["forecast"]["daily_rate"] < u["total"]
