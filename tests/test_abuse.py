"""Billing v2 B10: welcome credits and anti-abuse. Repeat card / device / phone get no welcome, disposable email is denied, an IP burst
is denied, each rate limit fires, the welcome lot expires after 30 days, open sign-ups get 200 a month and no welcome, and an unverified
phone with no live SMS path is held for owner review. DEMO client workspaces; identifiers are fictional; no network."""
import random, re, time, uuid
import pytest
from operator_ai import tenancy, db, credits, credit_lots as L, abuse, billing_ops as B

PW = "correct-horse-battery-1"


def _net(): return f"10.{random.randint(1, 250)}.{random.randint(1, 250)}"


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    monkeypatch.delenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", raising=False)
    monkeypatch.setattr(abuse, "sms_live", lambda: True)
    with db.use(db.DB): db.init()


def member(ip, email=None, device="", phone=None, card=None, via="invite", verify=True):
    tid = f"ab{uuid.uuid4().hex[:8]}"; user = email or f"m{uuid.uuid4().hex[:6]}@example.test"
    t = tenancy.provision(tid, "Abuse Co (TEST)", "client", owner_username=user, owner_password=PW)
    tenancy.reg_exec("INSERT OR REPLACE INTO signups VALUES(?,?,?,?,?)", (user, tid, via, "", time.time()), write=True)
    abuse.note_signup(tid, user, ip, user, device)
    if verify: abuse.mark_email_verified(tid, user, user)
    if phone:
        with tenancy.use(t):
            abuse.phone_start(tid, user, phone)
            body = db.q("SELECT body FROM queue WHERE channel='sms' ORDER BY id DESC LIMIT 1", one=True)["body"]
            assert db.q("SELECT status FROM queue WHERE channel='sms' ORDER BY id DESC LIMIT 1", one=True)["status"] in ("pending", "blocked_guardrail")
            abuse.phone_check(tid, user, re.search(r"\b(\d{6})\b", body).group(1))
    if card: abuse.note_card(tid, user, card)
    return tid, user


def _welcome(tid):
    with tenancy.use(tenancy.get(tid)):
        credits._wallet()
        return db.q("SELECT COALESCE(SUM(remaining),0) s FROM credit_lots WHERE source='welcome'", one=True)["s"]


def test_first_member_gets_welcome_and_repeats_by_card_device_or_phone_do_not():
    dev, phone, card = "dev-" + uuid.uuid4().hex, "+1555010" + str(random.randint(1000, 9999)), "fp_test_" + uuid.uuid4().hex[:8]
    tid, u = member(_net() + ".1", device=dev, phone=phone, card=card)
    r = abuse.claim_welcome(tid, u, u, dev); assert r["decision"] == "grant", r
    assert _welcome(tid) == 2000
    assert abuse.claim_welcome(tid, u, u, dev)["decision"] == "deny"                      # once per workspace
    for kw in ({"card": card}, {"device": dev}, {"phone": phone}):
        t2, u2 = member(_net() + ".1", **{"phone": "+1555011" + str(random.randint(1000, 9999)), **kw})
        r2 = abuse.claim_welcome(t2, u2, u2, kw.get("device", "dev-" + uuid.uuid4().hex))
        assert r2["decision"] == "deny" and any(k in " ".join(r2["reasons"]) for k in ("card", "device", "phone")), (kw, r2)
        assert _welcome(t2) == 0


def test_disposable_email_is_denied():
    tid, u = member(_net() + ".1", email=f"x{uuid.uuid4().hex[:5]}@mailinator.com", phone="+15550199" + str(random.randint(10, 99)))
    r = abuse.claim_welcome(tid, u, u, "dev-" + uuid.uuid4().hex)
    assert r["decision"] == "deny" and "disposable" in " ".join(r["reasons"])


def test_ip_burst_is_denied():
    ip = _net() + ".7"
    ms = [member(ip, phone="+1555012" + str(random.randint(1000, 9999))) for _ in range(4)]
    r = abuse.claim_welcome(ms[3][0], ms[3][1], ms[3][1], "dev-" + uuid.uuid4().hex)
    assert r["decision"] == "deny" and "sign-ups from this connection" in " ".join(r["reasons"])


def test_welcome_grants_per_24_per_day():
    net = _net(); out = []
    for i in range(3):
        tid, u = member(f"{net}.{10 + i}", phone="+1555013" + str(random.randint(1000, 9999)))
        out.append(abuse.claim_welcome(tid, u, u, "dev-" + uuid.uuid4().hex)["decision"])
    assert out == ["grant", "grant", "deny"]


def test_young_account_topups_and_failed_payments_and_redemptions_limits():
    tid, u = member(_net() + ".1")
    t = tenancy.get(tid)
    with tenancy.use(t):
        for _ in range(3): credits.checkout("pack_1k", u, "https://x.test")
        with pytest.raises(abuse.Limited, match="3 credit packs a day"): credits.checkout("pack_1k", u, "https://x.test")
    t2, u2 = member(_net() + ".1")
    for _ in range(3): abuse.payment_failed(t2)
    with tenancy.use(tenancy.get(t2)):
        with pytest.raises(abuse.Limited, match="failed"): credits.checkout("pack_1k", u2, "https://x.test")
    t3, u3 = member(_net() + ".1")
    codes = []
    for i in range(6):
        c = "AB-" + uuid.uuid4().hex[:8].upper(); B.create_code(c, 10, "owner"); codes.append(c)
    with tenancy.use(tenancy.get(t3)):
        for c in codes[:5]: B.redeem(c, u3)
        with pytest.raises(abuse.Limited, match="5 codes a day"): B.redeem(codes[5], u3)


def test_welcome_expires_after_30_days():
    tid, u = member(_net() + ".1", phone="+1555014" + str(random.randint(1000, 9999)))
    assert abuse.claim_welcome(tid, u, u, "dev-" + uuid.uuid4().hex)["decision"] == "grant"
    with tenancy.use(tenancy.get(tid)):
        credits._v2_wallet(now=time.time() + 29 * 86400); assert _welcome(tid) == 2000
        credits._v2_wallet(now=time.time() + 31 * 86400)
    assert _welcome(tid) == 0
    with tenancy.use(tenancy.get(tid)): assert L.verify_ledger()["ok"]


def test_open_signup_gets_30000_a_month_and_no_welcome():
    tid, u = member(_net() + ".1", via="email", phone="+1555015" + str(random.randint(1000, 9999)))
    credits._OPEN.pop(tid, None)
    with tenancy.use(tenancy.get(tid)):
        assert credits._plan_allow("free") == 30_000 and credits._wallet()["allowance_left"] == 30_000
    r = abuse.claim_welcome(tid, u, u, "dev-" + uuid.uuid4().hex)
    assert r["decision"] == "deny" and "programme invite" in " ".join(r["reasons"])


def test_unverified_phone_without_live_sms_is_held_for_owner_review(monkeypatch):
    monkeypatch.setattr(abuse, "sms_live", lambda: False)
    tid, u = member(_net() + ".1")
    with tenancy.use(tenancy.get(tid)):
        assert abuse.phone_start(tid, u, "+15550160123")["held"]
        assert not db.q("SELECT 1 FROM queue WHERE channel='sms'", one=True)        # nothing was queued to send
    r = abuse.claim_welcome(tid, u, u, "dev-" + uuid.uuid4().hex)
    assert r["decision"] == "review" and _welcome(tid) == 0
    with db.use(db.DB): assert db.q("SELECT 1 FROM queue WHERE kind='welcome review' AND run_id=?", (f"welcome-{tid}",), one=True)


def test_identifiers_are_stored_only_as_hmacs():
    dev, phone = "dev-raw-" + uuid.uuid4().hex, "+15550170" + str(random.randint(100, 999))
    tid, u = member("10.9.8.7", device=dev, phone=phone)
    with db.use(db.DB):
        rows = db.q("SELECT h FROM abuse_ids WHERE tenant=?", (tid,)) + db.q("SELECT k AS h FROM abuse_events WHERE k LIKE ?", (f"{tid}|%",))
    blob = " ".join(r["h"] for r in rows)
    assert rows and dev not in blob and phone not in blob and u not in blob.replace(tid + "|" + u, "") and "10.9.8" not in blob
