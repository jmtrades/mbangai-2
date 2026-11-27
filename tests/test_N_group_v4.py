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
    # NEW-57 (corrections 67849aa4; test corrected under R14): the step is named by a neutral label, never by its own words. The
    # earlier assertion ("promo" in the note) pinned the re-quote that put the forbidden step back into the reply.
    note = out.split(' goes against your saved rule "')[0]
    assert note == meaning_guard.HONOUR_LEAD + " one step", out
    assert "promo" not in out.lower() and "competitive" not in out.lower(), out


def test_NEW57_the_note_never_requotes_the_forbidden_step():
    """The verifier's two live cases: the note repeated the budget figure and the SMS step it had just removed."""
    out, hits = meaning_guard.honour("Set the budget to £80/day. Keep it at £40/day after that.", ["Max ad budget £50/day"])
    assert len(hits) == 1 and "£80" not in out and "Set the budget" not in out, out
    assert out.startswith('Left out on purpose: a budget above your cap goes against your saved rule "Max ad budget £50/day".'), out
    assert "Keep it at £40/day after that." in out
    out, hits = meaning_guard.honour("Book the follow-up call. Send an SMS to your leads the day before. Then recap the goal.", ["Never send SMS to my leads"])
    assert len(hits) == 1 and "Send an SMS" not in out and "the day before" not in out, out
    assert 'Left out on purpose: an SMS step goes against your saved rule "Never send SMS to my leads".' in out, out
    assert out.startswith("Book the follow-up call.") and out.endswith("Then recap the goal.")
    # outside the step's own text, the only words in the note are the label and the member's own rule
    for step, rule in (("Email every lead a 20% discount code on Sunday.", "Never use discounts"), ("Cold call 50 roofers a day.", "I don't do cold calls"),
                       ("Run a promo aimed at competitive athletes this month.", ICP)):
        out, hits = meaning_guard.honour(step, [rule])
        assert hits, (step, out)
        label = out[len(meaning_guard.HONOUR_LEAD):].split(" goes against your saved rule ")[0].strip()
        assert label in meaning_guard.STEP_LABELS.values() or label in ("one step", "a budget above your cap"), out
        assert out == f'{meaning_guard.HONOUR_LEAD} {label} goes against your saved rule "{rule}".', out


def test_NEW57_a_guarded_stream_never_carries_the_step_in_the_note():
    g = meaning_guard.StreamGuard(lambda s: meaning_guard.honour(s, ["Never send SMS to my leads"])[0])
    shown = "".join(g.feed(c) for c in ("Book the follow-up call. Send an SMS to your leads ", "the day before. Then recap the goal.")) + g.flush()
    assert "Send an SMS" not in shown and "an SMS step goes against your saved rule" in shown, shown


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


def test_N9_a_token_the_member_typed_is_never_taken_for_the_practice_one():
    """Corrections 67849aa4 (N-9 edge case): the migration moved ANY verify_token in a not-yet-connected workspace, so a member who
    typed their own token before finishing the Meta connect lost the "Saved" state. Only the token provisioning made is moved:
    the one whose hash provisioning recorded, or (workspaces older than that marker) one with provisioning's exact shape."""
    import hashlib
    from operator_ai import connections
    old_random = "Ab3_-" * 6 + "Zz"                                   # provisioning's shape: secrets.token_urlsafe(24) = 32 url-safe characters
    typed = {"meta_ads": {"practice_app_secret": "x" * 64, "verify_token": "my-own-verify-token"}}
    assert connections._practice_migrate(typed)["meta_ads"] == {"practice_app_secret": "x" * 64, "verify_token": "my-own-verify-token"}
    old = connections._practice_migrate({"meta_ads": {"practice_app_secret": "x" * 64, "verify_token": old_random}})["meta_ads"]
    assert "verify_token" not in old and old["practice_verify_token"] == old_random
    mark = hashlib.sha256(old_random.encode()).hexdigest()
    same = connections._practice_migrate({"meta_ads": {"practice_app_secret": "x" * 64, "practice_token_sha": mark, "verify_token": old_random}})["meta_ads"]
    assert "verify_token" not in same and same["practice_verify_token"] == old_random
    other = "Qq9_-" * 6 + "Yy"                                        # same shape, but not the one provisioning recorded: it is the member's
    kept = connections._practice_migrate({"meta_ads": {"practice_app_secret": "x" * 64, "practice_token_sha": mark, "verify_token": other}})["meta_ads"]
    assert kept["verify_token"] == other and "practice_verify_token" not in kept


def test_N9_provisioning_records_the_marker_and_a_typed_token_reads_saved():
    import hashlib
    from operator_ai import chain, connections, db, tenancy
    with db.use(db.DB): db.init()
    tid = f"n9m{uuid.uuid4().hex[:8]}"
    tenancy.provision(tid, "N9 Marker Co (TEST DELETE ME)", "client", owner_username="boss", owner_password="correct-horse-battery-1")
    with tenancy.use(tid):
        m = connections._load()["meta_ads"]
        assert m["practice_token_sha"] == hashlib.sha256(m["practice_verify_token"].encode()).hexdigest()
        v = connections._load(); v["meta_ads"]["verify_token"] = "typed-before-connecting"; connections._save(v)   # the member types their own, Meta not connected yet
        assert connections.get("meta_ads", "verify_token") == "typed-before-connecting"
        row = next(x for x in connections.inventory() if x["id"] == "meta_ads")
        assert "verify_token" in row["fields_set"], row              # still reads Saved on the next load
        assert "practice_token_sha" not in row["fields_set"] and "practice_verify_token" not in row["fields_set"], row
        assert chain.webhook_secrets()[1] == "typed-before-connecting"
