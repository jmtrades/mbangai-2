"""CLAUDE_MASTER_FINAL D2 (and A24's command-centre line): the owner command centre stops contradicting Members / Client credits.

- Credits: every owner number (top tile, Credits section, finance tile) is the sum of the same per-member wallets credits.balance()
  gives Members and Client credits, over real member workspaces only (demo and test workspaces left out). A member whose wallet
  isn't opened yet shows the allowance it opens with, not 0. "Used" is this cycle, holds net of what was given back.
- Approvals: the cross-workspace tiles are labelled as members' own queues, carry counts only (no member content) and never link
  to the owner's #/queue; members get 403 on the owner routes.
- "Agent runs & evals" shows a plain empty state instead of bare headers; failed reads are plain words, never raw error text.
All fixtures are local; nothing is sent anywhere."""
import json, re, time
from pathlib import Path
from operator_ai import tenancy, db, credits, owner_command as oc
from tests.exec_fakes import net, OWNER  # noqa: F401
from tests.test_api_exec import app, P, PW  # noqa: F401
from tests.test_owner_command import owner, boss  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
OWNER_ROUTES = ["/api/owner/command", "/api/owner/command/system", "/api/owner/command/log", "/api/owner/command/export.csv",
                "/api/owner/credits", "/api/buyers/overview"]


def fresh(boss):
    oc.refresh(budget=None, force=True); oc._MEMO["ver"] = -1; oc._BG["last"] = 0
    r = boss.get("/api/owner/command"); assert r.status_code == 200, r.text
    return r.json()


def real_member_wallets():
    """What Members / Client credits show: credits.balance() per active client workspace, demo/sample and test ones left out."""
    out = {}
    for t in tenancy.all_tenants():
        if t.get("kind") != "client" or t.get("status") != "active" or oc.is_demo(t) or tenancy.is_test(t): continue
        if not tenancy.db_path(t).exists(): continue
        with tenancy.use(t): out[t["id"]] = credits.balance()
    return out


def test_unopened_wallet_shows_the_allowance_members_view_shows(app, boss):
    c, tid = owner(app)
    t = tenancy.get(tid)
    s = oc.summarise(t)                                  # read-only, before anything opened the wallet
    with tenancy.use(t): b = credits.balance()           # what Members / Client credits show (it opens the wallet)
    assert s["credits"]["balance"] == round(b["balance"], 1) and s["credits"]["used"] == 0
    assert s["finance"]["known"] is True and s["finance"]["balance"] == s["credits"]["balance"]
    s2 = oc.summarise(t)                                 # after the wallet is opened the number does not move
    assert s2["credits"]["opened"] is True and s2["credits"]["balance"] == s["credits"]["balance"]


def test_command_centre_totals_equal_the_sum_of_member_wallets(app, boss):
    _, spender = owner(app)
    _, holder = owner(app)
    _, tester = owner(app)
    tenancy.set_test(tester, True)                       # a test workspace: listed, never counted
    with tenancy.use(spender):
        credits.balance(); credits.debit("tokens", 4000, "d2 parity")
    with tenancy.use(holder):
        credits.balance(); hid = credits.reserve("tokens", 2000, "d2 hold"); credits.release(hid, "d2 test")
    with tenancy.use(tester):
        credits.balance(); credits.debit("tokens", 4000, "d2 test workspace")
    wallets = real_member_wallets()
    d = fresh(boss)
    counted = {m["id"]: m for m in d["members"] if not m.get("demo") and not m.get("test") and not m.get("inactive") and not m.get("error")}
    assert set(wallets) == set(counted), "the command centre counts a different set of workspaces from Members"
    for tid, b in wallets.items():
        assert counted[tid]["credits"]["balance"] == round(b["balance"], 1), tid
    T, F = d["totals"], d["finance"]
    assert T["credits_balance"] == round(sum(round(b["balance"], 1) for b in wallets.values()), 1)
    assert T["credits_used"] == round(sum(counted[t]["credits"]["used"] for t in counted), 1)
    assert F["balance"] == T["credits_balance"] and F["used"] == T["credits_used"]    # one source for every owner credit number
    assert tester not in counted and next(m for m in d["members"] if m["id"] == tester)["test"] is True
    sp, ho = counted[spender]["credits"], counted[holder]["credits"]
    assert sp["used"] > 0 and sp["balance"] < sp["allowance"]
    assert ho["used"] == 0 and ho["balance"] == round(wallets[holder]["balance"], 1)   # a released hold is not "used"
    tenancy.set_test(tester, None)


def test_members_queue_tiles_are_counts_only_and_labelled(app, boss):
    c, tid = owner(app)
    secret = "D2-PRIVATE draft body for a member's lead"
    with tenancy.use(tid):
        db.enqueue(None, "sales", "follow-up", "email", "lead-d2@example.com", "D2-PRIVATE subject", secret)
    d = fresh(boss)
    m = next(x for x in d["members"] if x["id"] == tid)
    assert m["approvals"]["queue_pending"] >= 1 and d["approvals"]["queue_pending"] >= 1
    blob = json.dumps(d)
    assert secret not in blob and "D2-PRIVATE subject" not in blob and "lead-d2@example.com" not in blob
    for k in ("approvals", "blockers"):
        assert not {"body", "subject", "recipient", "text"} & set(d[k])
    assert d["own_queue"]["href"] == "#/queue"                       # only the owner's own queue links to #/queue
    tsx = (ROOT / "web/src/views/OwnerCommand.tsx").read_text(encoding="utf-8")
    block = tsx[tsx.index('data-testid="cc-members-queues"'):]
    block = block[:block.index("{R && !R.reconciled")]
    assert "Members' drafts waiting for their approval" in block and "Members' drafts overdue" in block
    assert "#/queue" not in block and 'href="#/members"' in block
    assert '"Waiting for approval"' not in tsx and '"Overdue approvals (members)"' not in tsx


def test_members_get_403_on_owner_routes(app):
    c, _ = owner(app)
    for r in OWNER_ROUTES:
        assert c.get(r).status_code in (401, 403), r


def test_credit_labels_say_what_each_number_is():
    tsx = (ROOT / "web/src/views/OwnerCommand.tsx").read_text(encoding="utf-8")
    assert 'label="Credits left across members"' in tsx and "Credits used by members this cycle" in tsx
    assert '"Credit balance"' not in tsx and 'label="Credits used"' not in tsx


ERRORISH = re.compile(r"\bundefined\b|\bNaN\b|Traceback|Error:|\b[A-Z][A-Za-z]+(?:Error|Exception)\b")

def _strings(o):
    if isinstance(o, str): yield o
    elif isinstance(o, dict):
        for v in o.values(): yield from _strings(v)
    elif isinstance(o, list):
        for v in o: yield from _strings(v)


def test_no_error_like_strings_in_the_command_centre(app, boss):
    d = fresh(boss)
    for k in ("totals", "approvals", "blockers", "finance", "capacity", "providers", "freshness", "own_queue"):
        for s in _strings(d.get(k)):
            assert not ERRORISH.search(s), (k, s)
    for name in ("OwnerCommand.tsx", "CommandCentre.tsx"):
        src = (ROOT / "web/src/views" / name).read_text(encoding="utf-8")
        assert "<ErrorBox" not in src, f"{name} still prints raw error text"
        assert "Finance unknown:" not in src and "Capacity unknown:" not in src
    src = (ROOT / "operator_ai/owner_command.py").read_text(encoding="utf-8")
    assert 'f"status unavailable: {type(e).__name__}"' not in src


def test_agent_runs_tab_has_a_plain_empty_state():
    src = (ROOT / "web/src/views/CommandCentre.tsx").read_text(encoding="utf-8")
    assert "No agent runs or eval runs recorded yet" in src
    assert ': <AgentRunsEvals />' in src                       # the owner's tab is the runs/evals view, not the workspace page
    assert "function AgentsTable" in src and "if (!rows.length) return <Empty" in src
