"""v4 NEW ISSUES from the 26afd53e live retest (CONTROLLED: no network, no AI).

N-5: "Send an email to test-lead@example.com saying thanks..." quoted 170 (2 browser minutes) because the address's domain looked like
     a site to open. An email address is never a browse ask: the quote is the plain chat price.
N-7: a rebuilt 3-email welcome sequence was billed "Build: Client onboarding plan" (the skill's title, not what was built). The ledger
     row names the built deliverable.
N-8: "Left out on purpose: that step goes against your saved rule 'Who you help: ...'" appeared in a welcome-sequence reply. A rule
     like "Who you help: busy dads over 40, not athletes" rules out only athletes; a sentence about busy dads is not a conflict. When
     a step really is left out, the note names it.
N-9 (LT-176 / P0-09): provisioning stored the per-tenant practice webhook token under meta_ads.verify_token, so every member's form
     said a token "you choose" was already "Saved". It lives under practice_verify_token; the member field reads "Not set"; the
     webhook still checks against it until the member sets their own. Older workspaces are read the same way."""
import uuid

from operator_ai import agent, chat_quote, meaning_guard


# ---- N-5
def test_N5_email_address_is_not_a_browse_ask():
    t = "Send an email to test-lead@example.com saying thanks for joining the webinar."
    assert not chat_quote.asks_browse(t)
    assert "browse" not in chat_quote.quote(t)
    for t in ("Look at example.com and tell me what to fix", "Review https://example.com", "check @someshop on instagram"):
        assert chat_quote.asks_browse(t), t


# ---- N-7
def test_N7_ledger_row_names_the_built_deliverable():
    dls = [{"id": 9, "title": "3-email welcome sequence for new leads"}]
    assert agent._build_row_label("onboarding", "Client onboarding plan", dls) == "Build: 3-email welcome sequence for new leads"
    assert agent._build_row_label("copy", "Sales copy", []) == agent.BUILD_ROW["copy"]
    assert agent._build_row_label("email", "Email sequence", []) == "Build: Email sequence"


# ---- N-8
ICP = "Who you help: busy dads over 40, not athletes"


def test_N8_icp_rule_does_not_strike_sentences_about_the_icp():
    text = "Email 1: Welcome, busy dads over 40. Here's the plan for your first week.\nEmail 2: Three short workouts for busy dads."
    out, hits = meaning_guard.honour(text, [ICP])
    assert out == text and not hits, out


def test_N8_a_real_conflict_is_named():
    out, hits = meaning_guard.honour("Run a promo aimed at competitive athletes this month.", [ICP])
    assert hits and meaning_guard.HONOUR_LEAD in out
    assert "promo" in out.lower(), out   # names the step it left out


def test_N8_plain_opt_outs_still_work():
    for s, c in (("Send the follow-up email on Sunday morning.", "Never send emails on Sundays"), ("Use lots of emojis in the posts.", "Never use emojis")):
        out, hits = meaning_guard.honour(s, [c])
        assert hits, (s, out)


# ---- N-9
def test_N9_practice_token_is_not_the_member_field():
    from operator_ai import chain, connections, db, tenancy
    with db.use(db.DB): db.init()
    tid = f"n9{uuid.uuid4().hex[:8]}"
    tenancy.provision(tid, "N9 Co (TEST DELETE ME)", "client", owner_username="boss", owner_password="correct-horse-battery-1")
    with tenancy.use(tid):
        assert not connections.get("meta_ads", "verify_token")
        row = next(x for x in connections.inventory() if x["id"] == "meta_ads")
        assert "verify_token" not in row["fields_set"], row
        secret, vt = chain.webhook_secrets()
        assert secret and vt, "the webhook still has practice signing material"


def test_N9_an_older_workspace_reads_the_same_way():
    from operator_ai import connections
    v = {"meta_ads": {"practice_app_secret": "x" * 64, "verify_token": "y" * 32}}
    m = connections._practice_migrate(v)["meta_ads"]
    assert not m.get("verify_token") and m["practice_verify_token"] == "y" * 32
    mine = {"meta_ads": {"practice_app_secret": "x" * 64, "verify_token": "my-own", "access_token": "EAA1"}}
    assert connections._practice_migrate(mine)["meta_ads"]["verify_token"] == "my-own"   # a connected member's own token stays
