"""t930u: monthly credits are the only member limit. The 2M/day token meter must not drop a paid member to the built-in fallback.
t928u: 'Lead: Alex Rivera' is the lead's name, and 'draft a follow-up ... do not connect a calendar' is not the email-connect card."""
from operator_ai import usage, agent_lead, agent_exec, member_lead


def test_default_client_token_cap_is_50m():
    assert usage.DEFAULT_CLIENT_LIMITS["tokens"] == 50_000_000


def test_stored_old_2m_token_cap_is_lifted_for_client(monkeypatch):
    from operator_ai import settings, tenancy
    monkeypatch.setattr(settings, "get", lambda k, d=None: {"tokens": 2_000_000, "tool_call": 2000} if k == "usage_limits" else d)
    monkeypatch.setattr(usage, "_tenant", lambda: ("t1", True))
    assert usage.limits()["tokens"] == 50_000_000
    assert usage.limits()["tool_call"] == 2000


def test_explicit_zero_token_cap_stays_zero_for_client(monkeypatch):
    from operator_ai import settings
    monkeypatch.setattr(settings, "get", lambda k, d=None: {"tokens": 0} if k == "usage_limits" else d)
    monkeypatch.setattr(usage, "_tenant", lambda: ("t1", True))
    assert usage.limits()["tokens"] == 0


def test_owner_workspace_token_limit_not_lifted(monkeypatch):
    from operator_ai import settings
    monkeypatch.setattr(settings, "get", lambda k, d=None: {"tokens": 2_000_000} if k == "usage_limits" else d)
    monkeypatch.setattr(usage, "_tenant", lambda: ("owner", False))
    assert usage.limits()["tokens"] == 2_000_000


def test_named_lead_after_instruction_is_not_qualify():
    q = ("Qualify this enquiry as a practice lead only. Do not email, message, or book anything. "
         "Lead: Alex Rivera. They asked: 'I run a 12-week coaching program.'")
    assert agent_lead.parse_lead(q)["name"] == "Alex Rivera"
    assert agent_lead.parse_lead("qualify this lead: Jane Smith, owner of X")["name"] == "Jane Smith"
    assert agent_lead.parse_lead("A new lead messaged me: DEMO Sam: 'Hi, saw your ad.' Qualify them")["name"] == "DEMO Sam"


def test_draft_followup_for_a_lead_is_a_lead_route():
    f = ("Draft a follow-up message for this practice lead, and if you can, propose two call times. "
         "Do not send the message, do not connect a calendar, and do not book anything. Lead: Sam Patel.")
    assert agent_lead.LEAD_Q.search(f)
    assert agent_lead.parse_lead(f)["name"] == "Sam Patel"


def test_negated_connect_is_not_a_connect_request():
    user = {"role": "coach", "username": "x"}
    f = ("Draft a follow-up message for this practice lead, and if you can, propose two call times. "
         "Do not send the message, do not connect a calendar, and do not book anything. Leave any send in the approval queue. "
         "Lead: Sam Patel, email is not to be used.")
    assert agent_exec._connect_negated(f)
    got = agent_exec.fast(f, None, user)
    assert got is None or got[0]["calls"][0]["tool"] != "ex_connect"
    pos = agent_exec.fast("connect email", None, user)
    assert pos and pos[0]["calls"][0]["tool"] == "ex_connect" and pos[0]["calls"][0]["area"] == "email_send"


def test_said_times_are_the_ones_already_named():
    f = "They asked if I have time tomorrow or Thursday afternoon UK time."
    assert member_lead._said_times(f) == ["tomorrow", "Thursday afternoon"]
