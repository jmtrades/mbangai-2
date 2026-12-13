"""Junior, 11 Dec 2026: complimentary full access for growthconsultantmbang@gmail.com, and "Continue with Google" for the owner's own
address (operator_ai/vip_access.py). Unit-level: the registry and wallet are stood in, so nothing here touches a real workspace."""
from operator_ai import credits, google_signin, paywall, tenancy, vip_access

VIP_T = {"id": "c-vip-1211", "kind": "client", "status": "active"}
OTHER_T = {"id": "c-other-1211", "kind": "client", "status": "active"}
OWNER_T = {"id": "owner", "kind": "owner", "status": "active"}


def _registry(monkeypatch, rows=None):
    rows = {"growthconsultantmbang@gmail.com": VIP_T["id"]} if rows is None else rows
    def reg_exec(sql, args=(), one=False, write=False):
        assert "FROM logins" in sql
        tid = rows.get(args[0]); r = {"tid": tid} if tid else None
        return r if one else ([r] if r else [])
    monkeypatch.setattr(tenancy, "reg_exec", reg_exec); vip_access.invalidate(); paywall.invalidate()


REALTEST = "growthops+realtest20261212@mail.grokbot.com"


def test_addresses_exact_and_case_insensitive():
    assert vip_access.is_vip_email(" GrowthConsultantMbang@gmail.com ")
    assert vip_access.is_vip_email(" GrowthOps+RealTest20261212@mail.grokbot.com ")
    assert not vip_access.is_vip_email("growthconsultantmbang+x@gmail.com")
    assert not vip_access.is_vip_email("someone-unpaid@example.com")
    assert vip_access.is_owner_google_email("JMTRADES1990@gmail.com")
    assert not vip_access.is_owner_google_email("jmtrades1990+x@gmail.com") and not vip_access.is_owner_google_email("")
    assert not vip_access.is_owner_google_email("juniorcontentai@gmail.com")


def test_realtest_account_passes_the_paywall_and_not_the_owner_console(monkeypatch):
    """growthops+realtest20261212@mail.grokbot.com is a member test login. It is paid access only.
    Revert the address in VIP_UNLIMITED_EMAILS when that live testing is done."""
    from operator_ai import auth
    tid = {"id": "c-realtest-20261212", "kind": "client", "status": "active"}
    _registry(monkeypatch, {REALTEST: tid["id"]})
    monkeypatch.setenv("OPERATOR_PAYWALL", "1")
    monkeypatch.setattr(paywall, "_plan_now", lambda ten: "free")
    assert vip_access.is_vip_email(REALTEST.upper())
    assert paywall.tenant_paid(tid) is True and paywall.status(tid)["active"] is True
    assert not vip_access.is_owner_google_email(REALTEST)
    assert vip_access.is_vip_tenant({"id": tid["id"], "kind": "owner", "status": "active"}) is False
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    assert auth.allowed({"username": REALTEST, "role": "owner", "demo": 0}, "console") is False
    unpaid = {"id": "c-random-unpaid", "kind": "client", "status": "active"}
    assert not vip_access.is_vip_email("random-unpaid@example.com")
    assert paywall.tenant_paid(unpaid) is False


def test_vip_workspace_passes_paywall_without_paying(monkeypatch):
    _registry(monkeypatch); monkeypatch.setenv("OPERATOR_PAYWALL", "1")
    monkeypatch.setattr(paywall, "_plan_now", lambda ten: "free")
    assert paywall.tenant_paid(VIP_T) is True and paywall.status(VIP_T)["active"] is True
    assert paywall.tenant_paid(OTHER_T) is False   # everyone else still pays


def test_vip_is_a_member_workspace_never_the_owner(monkeypatch):
    _registry(monkeypatch, {"growthconsultantmbang@gmail.com": "owner"})   # even if a login pointed at the owner workspace
    assert vip_access.is_vip_tenant(OWNER_T) is False
    _registry(monkeypatch)
    assert vip_access.is_vip_tenant(VIP_T) and not vip_access.is_vip_tenant(OTHER_T)


def test_lookup_error_never_unlocks(monkeypatch):
    def boom(*a, **k): raise RuntimeError("registry down")
    monkeypatch.setattr(tenancy, "reg_exec", boom); vip_access.invalidate()
    assert vip_access.is_vip_tenant(VIP_T) is False


def _wallet(monkeypatch, cur, **w0):
    w = {"plan": "free", "allowance_left": 0.0, "topup_left": 0.0, **w0}; calls = []
    monkeypatch.setattr(tenancy, "current", lambda: cur)
    monkeypatch.setattr(credits, "_wallet", lambda now=None: dict(w))
    monkeypatch.setattr(credits, "config", lambda: {"plans": {"free": {}, "membership": {"monthly_credits": 50000}}})
    def set_plan(p, by="owner"): calls.append(("plan", p)); w.update(plan=p, allowance_left=w["allowance_left"] + 50000)
    def grant(a, by="owner", why=""): calls.append(("grant", a)); w.update(topup_left=w["topup_left"] + a)
    monkeypatch.setattr(credits, "set_plan", set_plan); monkeypatch.setattr(credits, "grant", grant)
    monkeypatch.setattr(credits.db, "path", lambda: "/vip-test/" + str((cur or {}).get("id")))
    credits._VIP_NEXT.clear()
    return w, calls


def test_vip_wallet_kept_full_and_on_membership(monkeypatch):
    _registry(monkeypatch); w, calls = _wallet(monkeypatch, VIP_T)
    assert credits._charged() is True
    assert ("plan", "membership") in calls and ("grant", credits.VIP_GRANT) in calls
    assert w["allowance_left"] + w["topup_left"] >= credits.VIP_FLOOR and credits.is_vip()
    n = len(calls); credits._charged(); assert len(calls) == n   # no repeat grants inside the window


def test_non_vip_and_owner_wallets_untouched(monkeypatch):
    _registry(monkeypatch)
    _, calls = _wallet(monkeypatch, OTHER_T); assert credits._charged() is True and calls == [] and not credits.is_vip()
    _, calls = _wallet(monkeypatch, OWNER_T); assert credits._charged() is False and calls == []


def test_owner_google_path_is_exact_and_others_stay_reserved(monkeypatch):
    monkeypatch.setattr("operator_ai.action_safety.never_contact", lambda e: True)
    assert google_signin._owner_address("juniorcontentai@gmail.com") is True
    assert google_signin._owner_address("admin@example.com") is True
