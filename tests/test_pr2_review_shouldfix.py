"""PR #2 review, should-fix items (7 Dec 2026):
- gen_guard false positives: legitimate copy survives ('We've launched three ads for you.' and friends)
- item 4: repeated phrases are removed from the later emails; the price cap holds even when an email is only the price
- item 6: lowercase / quoted client names, 'Word of Mouth Agency'; 'for Monday' is not a client
- item 9: kept weekly lines drop a tool whose connection changed, and say how old they are
- Junior's standing rule: no model / provider names and no lesson citations in member copy (chat scrub and gen_guard)
No model call and no network."""
import json, tempfile, time
from pathlib import Path

import pytest

from operator_ai import agent, agent_integrations as AI, db, exec_hub as hub, gen_guard as G, invoice_doc as INV, provider_scrub as PS

KN = G.known_text("write ad copy for my gym offer", {"offer": "12-week gym owner growth programme", "niche": "gym owners"})


# ------------------------------------------------------------------------------------------------ gen_guard false positives
@pytest.mark.parametrize("line", ["We've launched three ads for you.", "I launched my own gym in 2019.", "I'll show you how we helped gyms like yours."])
def test_item1_legitimate_lines_are_not_an_invented_backstory(line):
    assert not G.backstory(line, KN)
    assert G.clean(line, KN) == line


@pytest.mark.parametrize("line", ["I've moved your budget ideas into a simple plan.", "We scaled back our ad spend last year."])
def test_item5_legitimate_lines_are_not_spend_claims(line):
    assert not G.spend_claims(line)
    assert G.clean(line, KN) == line and G.clean_notes(line) == line


def test_real_invented_history_and_spend_claims_are_still_caught():
    assert G.backstory("For years I charged dentists and ecommerce skincare brands for my help.", KN)
    assert G.backstory("We launched our agency in 2018.", KN) and G.backstory("I've helped over 200 owners do this.", KN)
    assert G.clean_notes("That's where I put the bulk of the spend.") == "" and G.clean_notes("I spent $500 on ads last week.") == ""


# ------------------------------------------------------------------------------------------------ item 4: repeats and price cap
def _seq(*bodies):
    return "\n\n".join(f"## Email {i} (day {i})\n**Subject:** Note {i}\n\nHi,\n\n{b}\n\n**CTA:** Book a call" for i, b in enumerate(bodies, 1))


def test_repeated_phrase_is_removed_from_the_later_emails():
    seq = _seq("Walk-ins are falling. You want a predictable result.", "Follow-up is where enquiries die. You want a predictable result.",
               "One routine each morning changes it. You want a predictable result.", "Most owners ask about time. You want a predictable result.",
               "The door closes on Friday. You want a predictable result.")
    assert G.email_repeats(seq) == ["predictable result"]
    out = G.clean(seq, KN, kind="email")
    assert G.email_repeats(out) == []
    parts = G.email_split(out)[1]
    assert "predictable result" in parts[0][1]                                   # the first email keeps it
    assert all("predictable result" not in b for _h, b in parts[1:])
    assert "Follow-up is where enquiries die." in out and "The door closes on Friday." in out


def test_price_cap_holds_when_an_email_is_only_the_price():
    seq = _seq("Only $3000 for the whole thing.", "It is $3000.", "The price is $3000 today.", "$3000.", "Last chance: $3000.")
    out = G.clean(seq, KN, kind="email", price="$3000")
    assert G.email_price_count(out, "$3000") <= 2
    assert "Only this price for the whole thing." in out and "The price is the same today." in out
    assert "Hi,\n\n." not in out                                                  # no email left as a greeting only


# ------------------------------------------------------------------------------------------------ item 6: invoice client names
@pytest.mark.parametrize("ask,who", [
    ("Make an invoice for my client Acme Gym Ltd for $1,500", "Acme Gym Ltd"),
    ("Create an invoice for my client acme gym ltd", "acme gym ltd"),
    ('Invoice for my client "Bright Smiles Dental"', "Bright Smiles Dental"),
    ("invoice my client ‘Bright Smiles Dental’", "Bright Smiles Dental"),
    ("invoice for my client Word of Mouth Agency", "Word of Mouth Agency"),
    ("make an invoice for Monday", None), ("Invoice for December", None), ("invoice for next week", None),
    ("invoice for my client who paid 3000 for my group coaching", None), ("make me an invoice", None),
])
def test_invoice_client_names(ask, who):
    assert INV._client(ask) == who


# ------------------------------------------------------------------------------------------------ item 9: weekly kept lines
def test_weekly_kept_lines_drop_a_changed_connection_and_show_age():
    d = Path(tempfile.mkdtemp())
    with db.use(d / "a.db"):
        db.init()
        AI._weekly_store([{"area": "whop", "line": "Whop: 7 active memberships."}])
        assert [x["line"] for x in AI.weekly_lines(fresh=False)] == ["Whop: 7 active memberships."]
        c = AI.weekly_cached(); c["at"] = time.time() - 3 * 86400
        db.x("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)", (AI.WEEKLY_KEY, json.dumps(c)))
        assert AI.weekly_lines(fresh=False)[0]["line"] == "Whop: 7 active memberships (read 3 days ago)."
        c = AI.weekly_cached(); c["gens"]["whop"] = "a-connection-that-was-cleared"
        db.x("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)", (AI.WEEKLY_KEY, json.dumps(c)))
        assert AI.weekly_lines(fresh=False) == []
    with db.use(d / "b.db"):
        db.init()
        assert AI.weekly_lines(fresh=False) == []                                # another workspace never sees A's lines


# ------------------------------------------------------------------------------------------------ provider names / lesson citations
@pytest.mark.parametrize("text,want", [
    ("This script was written by GPT and Claude for your gym.", "This script was written by the AI for your gym."),
    ("Your ad was generated with OpenAI's GPT-4 and Gemini.", "Your ad was generated with the AI."),
    ("[Source: webinar transcript 12] Gym owners lose members in January.", "Gym owners lose members in January."),
    ("As MBang teaches in lesson 4, lead with the pain. Gym owners want more members.", "Lead with the pain. Gym owners want more members."),
    ("See the course module 3 (step 27) for the hook formula.", ""),
    ("Runway is the walkway at a fashion show. A llama farm in Devon.", "Runway is the walkway at a fashion show. A llama farm in Devon."),
    ("Lesson 4 of your 12-week programme is about nutrition.", "Lesson 4 of your 12-week programme is about nutrition."),
])
def test_provider_names_and_lesson_citations_go(text, want):
    assert PS.scrub(text) == want
    assert agent.safe(text) == want
    assert G.clean(text, KN) == want


def test_a_tool_the_member_named_themselves_stays():
    assert PS.scrub("Use ChatGPT to draft your captions.", spans=["ChatGPT"]) == "Use ChatGPT to draft your captions."
    assert PS.scrub("```\nprint('GPT')\n```") == "```\nprint('GPT')\n```"


# ------------------------------------------------------------------------------------------------ item 10: 'publish <named page>'
PMD = "# Back pain class\n\nA landing page for a physio clinic's back pain class.\n\n## Who it is for\nPeople with lower back pain."


def test_publish_named_page_wins_over_the_open_card(monkeypatch):
    from operator_ai import sites
    from tests.audit596_kit import cards, client, me, model_off, pending, turn
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://app.example.test")
    monkeypatch.setattr(hub, "SYNC", True)
    model_off(monkeypatch)
    o = client("owner"); uo = me(o)
    for q in pending("ex-hosted_site"):
        with db.use(db.DB): db.x("UPDATE queue SET status='rejected' WHERE id=?", (q["id"],))
    tid, _ = turn(o, "hello")
    with db.use(db.DB):
        other = sites.build("landing", uo, PMD, "Five day challenge page")
        here = sites.build("landing", uo, PMD, "Back pain landing page", thread_id=tid)
        card = sites.request_change(here["slug"], uo, "publish", {"base": "https://app.example.test"}, thread_id=tid)   # card open for THIS chat's page
    assert card["status"] == "awaiting"
    _, m = turn(o, "publish the Five day challenge page", tid)
    slugs = [c["action"]["payload"]["slug"] for c in cards(m, "ex_action")]
    assert other["slug"] in slugs and here["slug"] not in slugs, (slugs, m["text"])
    # nothing went live from the chat line: both pages are still drafts until the owner taps Approve
    with db.use(db.DB):
        assert not (sites._meta(other["slug"]).get("published") or {}).get("url") and not (sites._meta(here["slug"]).get("published") or {}).get("url")
