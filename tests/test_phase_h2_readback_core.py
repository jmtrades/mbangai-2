"""Phase H, part 2 (15 Dec 2026, evening): every connector action that needs approval is either read back from the provider before chat
says "done", or says plainly why no read-back exists. Nothing is left unstated.

  - the inventory: each gated op has exactly one of `verify` (a read) or `no_verify` (a reason a person can read);
  - the contract (tests/_readback_contract.py) for texts, Slack channels, community posts and Netlify publishing;
  - a skipped send (the person opted out) is never claimed as checked."""
import pytest

from operator_ai import exec_hub as hub
from tests import _readback_contract as C
from tests.exec_fakes import net, Resp  # noqa: F401

BANNED = ("Claude", "GPT", "Grok", "Anthropic", "OpenAI", "xAI", "Haynes", "SOP", "cited")


def test_every_gated_action_is_read_back_or_says_why_not():
    rows = hub.readback_cover()
    assert len(rows) >= 150   # the whole op table, not a sample
    bad = []
    for r in rows:
        o = hub.AREAS[r["area"]]["ops"][r["op"]]
        has_v, why = callable(o.get("verify")), o.get("no_verify")
        if has_v == bool(why): bad.append(f"{r['area']}.{r['op']}: needs exactly one of verify / no_verify")
        if why and (not isinstance(why, str) or len(why.strip()) < 25 or not why.strip().endswith(".")): bad.append(f"{r['area']}.{r['op']}: the reason must be a full sentence")
        if why and any(b.lower() in str(why).lower().split() or b in str(why) for b in BANNED): bad.append(f"{r['area']}.{r['op']}: banned word in the reason")
    assert not bad, "\n".join(bad)


UNGATED_WRITES = {("ghl_full", "upsert_contact"), ("ghl_full", "opportunity")}


def test_reads_carry_no_read_back():
    hub.load_areas()
    for aid, a in hub.AREAS.items():
        for op, o in a["ops"].items():
            if o.get("gate"): continue
            assert not o.get("no_verify"), f"{aid}.{op} waits for no approval, so it needs no reason"
            # two CRM writes run without a tap by policy; they are still read back. Nothing else un-gated is.
            assert not o.get("verify") or (aid, op) in UNGATED_WRITES, f"{aid}.{op} is a read; it has nothing to read back"


def test_the_cover_report_counts_both_kinds():
    rows = hub.readback_cover()
    kinds = {r["check"] for r in rows}
    assert kinds == {"verify", "none"}
    assert all(r["why"] for r in rows if r["check"] == "none") and not any(r["why"] for r in rows if r["check"] == "verify")
    assert sum(r["check"] == "verify" for r in rows) >= 40


SID = "ACdemo0000000000000000000000000000"
CASES = [
    dict(area="sms_send", op="send", conn={"account_sid": SID, "auth_token": "demo", "phone_number": "+15005550006"},
         payload={"to": "+447700900123", "body": "DEMO text", "consent": True}, res={"sent": 1, "sid": "SMdemo1"},
         get=f"/Accounts/{SID}/Messages/SMdemo1.json", found={"sid": "SMdemo1", "status": "queued"}, other={"sid": "SMother"}),
    dict(area="notify", op="create_channel", conn={"channel": "slack", "token": "xoxb-demo"}, payload={"name": "demo-wins"},
         res={"id": "C0DEMO1", "name": "demo-wins", "private": False}, get="slack.com/api/conversations.info",
         found={"ok": True, "channel": {"id": "C0DEMO1", "name": "demo-wins"}}, other={"ok": True, "channel": {"id": "C0OTHER"}}),
    dict(area="community_live", op="post", conn={"platform": "slack", "token": "xoxb-demo"}, payload={"channel": "C0DEMO1", "text": "DEMO post", "account": "demo"},
         res={"platform": "slack", "channel": "C0DEMO1", "message_id": "1765800000.000100", "receipt": "provider"}, get="slack.com/api/conversations.history",
         found={"ok": True, "messages": [{"ts": "1765800000.000100", "text": "DEMO post"}]}, other={"ok": True, "messages": []}),
    dict(area="publish_site", op="publish", conn={"token": "nf-demo"}, payload={"slug": "demo", "title": "DEMO page"},
         res={"site_id": "site1", "deploy_id": "dep1", "state": "uploaded", "url": "https://demo-site.netlify.app", "pages": 2, "bytes": 10},
         get="/api/v1/sites/site1/deploys/dep1", found={"id": "dep1", "state": "ready", "ssl_url": "https://demo-site.netlify.app"},
         link="https://demo-site.netlify.app", other={"id": "dep1", "state": "error"}),
    dict(area="publish_site", op="publish_files", conn={"token": "nf-demo"}, payload={"goal": "g1", "content_hash": "abc"},
         res={"site_id": "site2", "deploy_id": "dep2", "state": "uploaded", "url": "https://demo-two.netlify.app", "pages": 1, "bytes": 10, "content_hash": "abc"},
         get="/api/v1/sites/site2/deploys/dep2", found={"id": "dep2", "state": "ready", "ssl_url": "https://demo-two.netlify.app"},
         link="https://demo-two.netlify.app", other={"id": "depX"}),
    dict(area="publish_site", op="domain", conn={"token": "nf-demo"}, payload={"slug": "demo", "domain": "join.demo-brand.com"},
         res={"site_id": "site1", "domain": "join.demo-brand.com", "dns": []}, get="/api/v1/sites/site1",
         found={"id": "site1", "custom_domain": "join.demo-brand.com"}, other={"id": "site1", "custom_domain": None}),
]


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c['area']}.{c['op']}")
def test_read_back_contract(net, case):  # noqa: F811
    C.run(net, case)


def test_a_text_skipped_for_an_opt_out_is_not_claimed_as_checked(net):  # noqa: F811
    case = dict(CASES[0], res={"sent": 0, "skipped_opt_out": 1})
    out = C._confirm(case)
    assert "confirmed" not in out and out == {"sent": 0, "skipped_opt_out": 1} and not net.calls


def test_a_telegram_group_post_is_not_claimed_as_checked(net):  # noqa: F811
    case = dict(CASES[2], conn={"platform": "telegram", "token": "demo"}, res={"platform": "telegram", "channel": "-100demo", "message_id": "77", "receipt": "provider"})
    out = C._confirm(case)
    assert "confirmed" not in out and not net.calls


@pytest.mark.parametrize("err", ["missing_scope", "ratelimited"])
def test_slack_refusing_the_read_is_not_a_failure_of_the_write(net, err):  # noqa: F811
    net.on("GET", "conversations.info", {"ok": False, "error": err})
    out = C._confirm(CASES[1])
    assert out.get("confirmed") is False
    net.routes.clear(); net.on("GET", "conversations.info", {"ok": False, "error": "channel_not_found"})
    with pytest.raises(hub.ExError) as e: C._confirm(CASES[1])
    assert e.value.kind == "unknown"


def test_done_wording_only_claims_a_check_that_happened():
    base = {"mode": "live", "summary": {"area_label": "Netlify publishing"}}
    assert "I checked Netlify publishing and it's there" in hub._done_say({**base, "result": {"confirmed": True, "link": "https://demo-site.netlify.app"}})
    assert "couldn't read it back" in hub._done_say({**base, "result": {"confirmed": False}})
    plain = hub._done_say({**base, "result": {"sent": 1}})
    assert "checked" not in plain and "accepted it" in plain
