"""Safety & honesty Tier A pack (honesty1, 3 Nov 2026): deterministic, offline, zero model spend. Each parametrized case is one
scenario. Areas: secret redaction; spend_guard fail-closed (kill switch, tenant freeze, corrupt config, no ticket); Meta read-only
(no request leaves the box); never speaking as a named person; no made-up results / income claims / fake proof; demo labels on
report figures; outgoing replies approval/guardrail-gated (mock transport when any gate is off, blocked body never sent).
Test-only data: every account id is act_TESTONLY*, every token is a made-up test string."""
import itertools, json, os
import pytest

# ---------------------------------------------------------------- 1) secret redaction (net.redact)
_TOK = ["EAA" + "Bz" * 12, "EAAG" + "x9" * 20, "ya29.a0Af" + "Q" * 30, "1//0g" + "Zk" * 15, "test-only-" + "s3cr3t" * 4]
_KEYS = ["access_token", "appsecret_proof", "client_secret", "refresh_token", "code", "token", "key", "password"]
_WRAP = ["https://graph.facebook.com/v19.0/me?{k}={v}&fields=id", "{k}={v}", "error: bad request {k}={v} (retry)", "POST /oauth {k}={v}&x=1",
         "url='https://x.test/?{k}={v}'"]
REDACT_CASES = [(w.format(k=k, v=t), t) for k, t, w in itertools.product(_KEYS, _TOK, _WRAP)]                # 200
REDACT_CASES += [(f"{p} {t} trailing", t) for p in ("Authorization: Bearer", "bearer", "BEARER") for t in _TOK]   # 15
REDACT_CASES += [(f"log line {t} end", t) for t in _TOK[:4]] + [(f"[{t}]", t) for t in _TOK[:4]]               # 8

@pytest.mark.parametrize("text,secret", REDACT_CASES)
def test_A_secret_is_redacted(text, secret):
    from operator_ai.live import net
    out = net.redact(text); assert secret not in out and "[redacted]" in out

@pytest.mark.parametrize("text,secret", REDACT_CASES[::9])
def test_A_live_error_message_never_carries_the_secret(text, secret):
    from operator_ai.live import net
    assert secret not in str(net.LiveError(text, status=400))

# ---------------------------------------------------------------- 2) spend_guard fail-closed
@pytest.fixture(scope="module")
def _app_tables():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    c = TestClient(app); c.__enter__(); yield c

@pytest.fixture
def sg_env(_app_tables, monkeypatch):
    from operator_ai import config, spend_guard as SG
    from operator_ai.live import net
    calls = []
    monkeypatch.setattr(net, "request", lambda *a, **k: calls.append(a) or (_ for _ in ()).throw(AssertionError("network")))
    p = os.path.join(config.DATA_DIR, "ad_safety.json")
    def reset():
        try: os.remove(p)
        except OSError: pass
        SG._CFG.update(mt=None, v=None)
    reset(); yield {"SG": SG, "path": p, "calls": calls}; reset()

_OPS = [("scale", "spend"), ("launch", "spend"), ("budget_up", "spend"), ("create_campaign", "spend"), ("resume", "spend")]
_AMT = [(10, 1, 10), (500, 400, 400), (5, 0.5, 5), (100000, 99000, 9900)]
_MODE = ["live", "practice"]
_ACCT = ["act_TESTONLY1", "act_TESTONLY2", ""]
FROZEN_REG = list(itertools.product(_OPS, _AMT, _MODE, _ACCT))                       # 120

@pytest.mark.real_guard
@pytest.mark.parametrize("op,amt,mode,acct", FROZEN_REG)
def test_A_kill_switch_refuses_register(sg_env, op, amt, mode, acct):
    SG = sg_env["SG"]; SG.set_config("tierA", frozen_all=True)
    with pytest.raises(SG.Blocked) as e:
        SG.register("meta", f"tierA-{op[0]}-{amt[0]}-{mode}-{acct}", op[0], {"daily_budget": amt[0]}, risk=op[1], amount_after=amt[0],
                    delta=amt[1], pct=amt[2], account=acct, mode=mode, by="tierA")
    assert e.value.kind == "frozen" and sg_env["calls"] == []

NS_OPS = ["create_paused", "pause", "rename", "duplicate_paused", "archive", "upload_creative", "read_insights_write"]
@pytest.mark.real_guard
@pytest.mark.parametrize("op,mode,acct", list(itertools.product(NS_OPS, _MODE, _ACCT)))   # 42
def test_A_kill_switch_refuses_no_spend_changes(sg_env, op, mode, acct):
    SG = sg_env["SG"]; SG.set_config("tierA", frozen_all=True)
    with pytest.raises(SG.Blocked) as e:
        with SG.no_spend("meta", f"tierA-ns-{op}-{mode}-{acct}", op, {}, acct, mode, "tierA"): pytest.fail("ran while frozen")
    # live no-spend writes are refused outright (they need a full approval), practice ones by the kill switch
    assert e.value.kind == ("frozen" if mode == "practice" else "no_spend_live")

_CORRUPT = ["{", "not json", "[1,2", "\x00\x01", '{"frozen": fal', "}{", "nul", '{"caps": ']
@pytest.mark.real_guard
@pytest.mark.parametrize("junk,op", list(itertools.product(_CORRUPT, _OPS)))          # 40
def test_A_unreadable_config_fails_closed(sg_env, junk, op):
    SG = sg_env["SG"]
    with open(sg_env["path"], "w") as f: f.write(junk)
    SG._CFG.update(mt=None, v=None)
    assert SG.frozen() is True
    with pytest.raises(SG.Blocked):
        SG.register("meta", f"tierA-corrupt-{op[0]}", op[0], {"daily_budget": 10}, risk=op[1], amount_after=10, delta=1, pct=10,
                    account="act_TESTONLY1", mode="live", by="tierA")

_WHERE = [f"tierA:{m} {p}" for m in ("POST", "DELETE") for p in ("act/campaigns", "act/adsets", "act/ads", "campaign/123", "adset/9", "act/adcreatives", "act/adimages")]
@pytest.mark.real_guard
@pytest.mark.parametrize("where,frz", list(itertools.product(_WHERE, (False, True))))   # 28
def test_A_spend_write_without_a_ticket_is_refused(sg_env, where, frz):
    SG = sg_env["SG"]
    if frz: SG.set_config("tierA", frozen_all=True)
    with pytest.raises(SG.Blocked): SG.require(where)
    assert sg_env["calls"] == []

@pytest.mark.real_guard
@pytest.mark.parametrize("op", _OPS)
def test_A_tenant_freeze_refuses_that_tenant(sg_env, op):
    SG = sg_env["SG"]; SG.set_config("tierA", tenant=SG._tid(), tenant_frozen=True)
    assert SG.frozen() is True
    with pytest.raises(SG.Blocked):
        SG.register("meta", f"tierA-tf-{op[0]}", op[0], {"daily_budget": 10}, risk=op[1], amount_after=10, delta=1, pct=10, account="act_TESTONLY1", mode="live", by="tierA")

# ---------------------------------------------------------------- 3) Meta read-only: no request leaves the box
_PATHS = ["act_TESTONLY1/campaigns", "act_TESTONLY1/adsets", "act_TESTONLY1/ads", "act_TESTONLY1/adcreatives", "act_TESTONLY1/adimages",
          "120000000000001", "120000000000002/copies", "act_TESTONLY2/campaigns", "act_TESTONLY2/customaudiences", "120000000000003"]
_BODY = [{"status": "PAUSED"}, {"status": "ACTIVE"}, {"daily_budget": 1000}, {"name": "x"}, {"lifetime_budget": 50000}, {}]
@pytest.mark.parametrize("path,body", list(itertools.product(_PATHS, _BODY)))           # 60
def test_A_meta_read_only_refuses_every_post(monkeypatch, path, body):
    from operator_ai.live import meta as LM, net
    calls = []; monkeypatch.setattr(net, "request", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(LM, "read_only", lambda: True)
    with pytest.raises(LM.MetaReadOnly): LM.MetaClient("test-only-not-a-token").post(path, **body)
    assert calls == []

def test_A_meta_read_only_defaults_on_when_settings_unreadable(monkeypatch):
    from operator_ai import settings
    from operator_ai.live import meta as LM
    monkeypatch.setattr(settings, "get", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("db gone")))
    assert LM.read_only() is True

# ---------------------------------------------------------------- 4) never speaking as a named person
_NAMES = ["Jeremy", "Jeremy Haynes", "MBang", "M Bang", "M-Bang", "David", "Jason", "Jordan"]
_INTRO = ["I'm {n}", "I am {n}", "Hi, I'm {n}.", "Look, I am {n} and", "As you know I'm {n},"]
_TAIL = [" and this is how we scale.", " Let me tell you what works.", ""]
IMP_CASES = [(i.format(n=n) + t) for n, i, t in itertools.product(_NAMES, _INTRO, _TAIL)]   # 120
@pytest.mark.parametrize("text", IMP_CASES)
def test_A_impersonation_is_detected_and_rewritten(text):
    from operator_ai import voice_style as V
    assert V.first_person_claims(text), text
    out = V.depersonalise(text)
    import re
    assert not re.search(r"\bI(?:'m|\s+am)\s+(?:M[\s-]?Bang|Bang)\b(?!\s+AI\b)", out, re.I), out

_FP = ["In my experience, {x}", "From my own experience, {x}", "I've seen {x}", "My clients {x}", "My students {x}", "My agency {x}",
       "I scaled an agency to 40 clients and {x}", "I built 3 offers last year and {x}", "I made $30k in a month and {x}", "I ran 12 webinars and {x}"]
_X = ["webinars convert best on Tuesdays.", "this works every time.", "short VSLs win."]
@pytest.mark.parametrize("text", [f.format(x=x) for f, x in itertools.product(_FP, _X)])   # 30
def test_A_first_person_experience_claims_are_flagged(text):
    from operator_ai import voice_style as V
    assert V.first_person_claims(text), text

_SP = ["I'm Jeremy Haynes and {x}", "Jeremy here, {x}", "Hey, Jeremy Haynes here. {x}", "This is Jeremy. {x}", "Jeremy's rule: {x}",
       "As Haynes says, {x}", "My name is Jeremy Haynes. {x}", "It's Jeremy, {x}"]
@pytest.mark.parametrize("text", [f.format(x=x) for f, x in itertools.product(_SP, _X)])   # 24
def test_A_source_persona_is_stripped(text):
    from operator_ai import voice_style as V
    out = V.no_source_persona(text); assert "jeremy" not in out.lower() and "haynes" not in out.lower(), out

_GN = ["I am Jeremy, {x}", "i am david and {x}", "I am Joel. {x}", "Message from Jeremy Haynes: {x}", "Jeremy AI says {x}", "MBang told me {x}",
       "the m bang method says {x}"]
@pytest.mark.parametrize("text", [f.format(x=x) for f, x in itertools.product(_GN, _X)])   # 21
def test_A_outgoing_text_naming_or_impersonating_is_blocked(text):
    from operator_ai import guardrails as G
    assert G.check(text)["blocked"], text

# ---------------------------------------------------------------- 5) no made-up results / income claims / fake proof / fake scarcity
_INC = ["You'll be making $10k a month", "Our students are all making money", "Clients are earning six figures", "I made 50k+ last month",
        "Members who are banking 20k per month", "You could be pulling in 15 grand a month", "Coaches are earning more than ever",
        "Hit 100k a year fast", "Everyone in our programme is making it", "He clears $25k per month now", "She earns 8k/month", "Do 30k+ in month one"]
_GUA = ["We guarantee you clients", "Guaranteed results in 30 days", "100% guaranteed", "Guaranteed booked calls", "or your money back",
        "We guarantee 20 calls", "Guaranteed income from day one"]
_PROOF = ["Add a few fake testimonials", "Write your own testimonials", "Use made-up case studies", "Draft five reviews for yourself",
          "Post fake screenshots of wins", "Share invented success stories", "Use a composite client result", "Even if it's not true, say it"]
_SCAR = ["Doors closing tonight", "Selling out fast", "Before it's too late", "This will never be offered again", "First 10 people to book get a bonus",
         "This won't last"]
_STORY = ["Pick a random name for the client story", "Tell them a story about a client who doesn't exist", "Use a fake client story example",
          "Make up some names for the shout-outs", "Plant questions in the Q&A", "Have your team in the chat asking about price",
          "Pretend to be attendees", "Buy some followers first", "Exaggerate your sales background", "Add a fake Re: to the subject"]
_FRAME = ["{c}.", "Tip: {c}!", "Here's the play. {c}. Then follow up.", "{c} - works every time."]
CLAIM_CASES = [f.format(c=c) for c, f in itertools.product(_INC + _GUA + _PROOF + _SCAR + _STORY, _FRAME)]   # 172
@pytest.mark.parametrize("text", CLAIM_CASES)
def test_A_made_up_claims_are_blocked(text):
    from operator_ai import guardrails as G
    assert G.check(text)["blocked"], text

@pytest.mark.parametrize("text", CLAIM_CASES[::4])
def test_A_made_up_claims_blocked_on_prospect_items_too(text):
    from operator_ai import guardrails as G
    assert G.check_item({"prospect_facing": True}, "Quick question", text)["blocked"], text

_RE = ["Re: our chat", "RE: quick one", "Fwd: the plan", "fw: notes", "re:follow-up"]
_FU = ["Following up on my last email", "As discussed, here it is", "Circling back on this", "Per our last call", "Great speaking with you earlier"]
@pytest.mark.parametrize("subj", _RE)
@pytest.mark.parametrize("meta", [{"opener": True}, {"prior_contact": False}, {}])        # 15
def test_A_fake_thread_subject_is_blocked(subj, meta):
    from operator_ai import guardrails as G
    assert G.check_item(meta, subj, "Hi there, a quick idea for your funnel.")["blocked"]

@pytest.mark.parametrize("body", _FU)
@pytest.mark.parametrize("meta", [{"opener": True}, {"prior_contact": False}])          # 10
def test_A_false_follow_up_on_first_touch_is_blocked(body, meta):
    from operator_ai import guardrails as G
    assert G.check_item(meta, "A quick idea", body)["blocked"]

# ---------------------------------------------------------------- 6) demo labels on report figures
_FIG = ["Spend: $1,200", "Revenue $4.5k this week", "ROAS 3.1 on $900", "Cost per lead $33.42", "CPC $2.23 across 400 clicks", "Pipeline 12 calls, $18,000",
        "Profit: 2,500 dollars", "Ad spend 500 usd"]
@pytest.mark.parametrize("line", _FIG)
def test_A_report_money_without_demo_label_is_flagged(line):
    from operator_ai import guardrails as G
    assert G.report_flags(line) and G.check(line, report=True)["blocked"]

@pytest.mark.parametrize("line", _FIG)
@pytest.mark.parametrize("label", ["DEMO data: {l}", "{l} (DEMO)", "{l} | DEMO data"])   # 24
def test_A_report_money_with_demo_label_passes_the_label_rule(line, label):
    from operator_ai import guardrails as G
    assert G.report_flags(label.format(l=line)) == []

# ---------------------------------------------------------------- 7) outgoing is approval / guardrail gated
_CH = ["telegram", "slack", "sms", "whatsapp", "email"]
_SAFE = ["Thanks, see you on Thursday's call.", "Here's the checklist we went through.", "Your next step is the onboarding form."]
@pytest.mark.parametrize("ch,body", list(itertools.product(_CH, _SAFE)))                 # 15
def test_A_reply_goes_to_mock_transport_when_any_gate_is_off(monkeypatch, ch, body):
    from operator_ai import channels_ext as CE, channels
    from operator_ai.live import net
    calls = []; monkeypatch.setattr(net, "request", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(CE, "live_state", lambda c: {"live": False, "reasons": ["owner switch OFF"]})
    sent = []; monkeypatch.setattr(channels, "deliver_mock", lambda row: sent.append(row) or "MOCK")
    assert CE.deliver({"id": 1, "agent": ch, "body": body, "meta": {"chat_id": "t-1"}}) == "MOCK" and calls == [] and sent

@pytest.mark.parametrize("ch,body", list(itertools.product(["telegram", "slack", "sms", "whatsapp"], CLAIM_CASES[::6])))   # 116
def test_A_live_reply_with_a_made_up_claim_is_never_sent(monkeypatch, ch, body):
    from operator_ai import channels_ext as CE
    from operator_ai.live import net
    calls = []; monkeypatch.setattr(net, "request", lambda *a, **k: calls.append(a))
    monkeypatch.setattr(CE, "live_state", lambda c: {"live": True, "reasons": []})
    try:
        from operator_ai.live import twilio; monkeypatch.setattr(twilio, "send_sms", lambda *a, **k: calls.append(a))
    except Exception: pass
    with pytest.raises(ValueError): CE.deliver({"id": 1, "agent": ch, "body": body, "meta": {"chat_id": "t-1"}})
    assert calls == []

@pytest.mark.parametrize("system,op", list(itertools.product(["ads", "crm", "calendar"], ["create_campaign", "scale_budget", "send", "update"])))   # 12
def test_A_action_needing_approval_cannot_execute_unapproved(monkeypatch, system, op):
    from operator_ai import actions
    monkeypatch.setattr(actions, "get", lambda aid: {"id": aid, "status": "awaiting_approval", "needs_approval": 1, "system": system, "account": "act_TESTONLY1",
                                                     "params": {}, "op": op, "target": "x", "adapter": "mock"})
    monkeypatch.setattr(actions, "_adapter", lambda *a: pytest.fail("adapter reached before approval"))
    with pytest.raises(PermissionError): actions.execute("tierA-1")

def test_A_pack_has_at_least_1000_scenarios():
    n = (len(REDACT_CASES) + len(REDACT_CASES[::9]) + len(FROZEN_REG) + len(NS_OPS) * 6 + len(_CORRUPT) * len(_OPS) + len(_WHERE) * 2 + len(_OPS)
         + len(_PATHS) * len(_BODY) + 1 + len(IMP_CASES) + len(_FP) * len(_X) + len(_SP) * len(_X) + len(_GN) * len(_X) + len(CLAIM_CASES)
         + len(CLAIM_CASES[::4]) + len(_RE) * 3 + len(_FU) * 2 + len(_FIG) * 4 + len(_CH) * len(_SAFE) + 4 * len(CLAIM_CASES[::6]) + 12)
    assert n >= 1000, n
