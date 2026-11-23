"""MASTER_FINAL push group 1a, F-2 to F-5: sign-up copy, the business name round trip, step labels and the sender/subject hint.
The web parts are checked on the door source (this repo has no JS test runner; see test_web_a11y_static.py for the same approach)."""
import re, uuid
from pathlib import Path

import pytest

DOOR = Path(__file__).resolve().parents[1] / "web" / "src" / "door" / "Door.tsx"
DOOR_SRC = DOOR.read_text(encoding="utf-8")


@pytest.fixture
def mail(monkeypatch):
    from operator_ai import signup_mail as SM, buyer
    sent = []
    monkeypatch.setenv("OPERATOR_SIGNUP_MAIL", "provider"); monkeypatch.setenv("OPERATOR_SIGNUP_MAIL_FROM", "accounts@example.invalid")
    monkeypatch.delenv("OPERATOR_ENV", raising=False); monkeypatch.setenv("OPERATOR_COOKIE_SECURE", "0")
    SM.set_provider(lambda kind, to, link, hint="": sent.append((kind, to, link)) or {"provider": "fake", "accepted": True, "delivered": False, "message_id": "m-f"})
    buyer._RL.clear()
    yield sent
    SM.set_provider(None)


def _client():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    return TestClient(app)


def _addr(tag): return f"qa.test.{tag}.{uuid.uuid4().hex[:8]}@example.com"


# ---------------------------------------------------------------- F-2
def test_F2_neutral_copy_exact(mail):
    from operator_ai import buyer
    assert buyer.NEUTRAL_START == "If that address can be used, we've sent a link. Check your inbox (and spam) and open it within the hour."
    assert buyer.NEUTRAL_RESEND == "If that address is waiting to finish signing up, we've sent a fresh link. Any earlier link stops working."
    assert buyer.NEUTRAL_RESET == "If that address has an account, we've sent a reset link. Check your inbox (and spam) and open it within the hour."
    with _client() as c:
        a = _addr("f2")
        r = c.post("/api/signup/start", json={"display": "QA Test", "email": a, "business": "QA Test Coaching", "accept_terms": True})
        assert r.status_code == 200 and r.json()["message"] == buyer.NEUTRAL_START
        buyer._RL.clear()
        r = c.post("/api/signup/resend", json={"email": a})
        assert r.status_code == 200 and r.json()["message"] == buyer.NEUTRAL_RESEND
        buyer._RL.clear()
        r = c.post("/api/auth/reset/start", json={"email": _addr("f2r")})
        assert r.status_code == 200 and r.json()["message"] == buyer.NEUTRAL_RESET


TYPOS = re.compile(r"\b(can be bad used|bad used|teh|recieve|adress|occured|seperate|untill|accomodate|definately|existant|succesful|thier)\b", re.I)
DOUBLED = re.compile(r"\b([A-Za-z]{2,})\s+\1\b(?!-)")   # (?!-): Tailwind "grid grid-cols-3" is not a doubled word
DOUBLED_OK = {"that that", "had had"}


def _strings(src):
    return [m.group(1) for m in re.finditer(r'"([^"\n]{12,})"', src)] + [m.group(1) for m in re.finditer(r">([^<>{}\n]{12,})<", src)]


def test_F2_door_copy_spellcheck():
    """Known-typo and doubled-word scan over door copy and the sign-up / reset strings (no dictionary spell checker is installed here)."""
    from operator_ai import buyer, signup_mail
    texts = _strings(DOOR_SRC) + [buyer.NEUTRAL_START, buyer.NEUTRAL_RESEND, buyer.NEUTRAL_RESET, buyer.CAP_MSG, buyer.BLOCKED_MSG, signup_mail.MAIL_OFF]
    for k in ("signup", "reset", "exists"):
        m = signup_mail.compose(k, "https://mbangai.com/?token=t"); texts += [m["subject"], m["text"]]
    bad = [t for t in texts if TYPOS.search(t) or any(d.group(0).lower() not in DOUBLED_OK for d in DOUBLED.finditer(t))]
    assert not bad, bad[:5]


# ---------------------------------------------------------------- F-3
def test_F3_business_name_round_trip(mail):
    from operator_ai import buyer, tenancy, settings
    names = ["QA Test Coaching Z", "Café Ünïcode Coaching Z", ("Q" * 79) + "Z"]
    with _client() as c:
        for biz in names:
            buyer._RL.clear(); a = _addr("f3")
            r = c.post("/api/signup/start", json={"display": "QA Test", "email": a, "business": biz, "accept_terms": True})
            assert r.status_code == 200, r.text
            row = tenancy.reg_exec("SELECT business FROM pending_signups WHERE email_lower=? AND kind='signup'", (a,), one=True)
            assert row["business"] == biz
            tok = mail[-1][2].split("token=")[1].split("#")[0].split("&")[0]
            buyer._RL.clear()
            v = c.post("/api/signup/verify", json={"token": tok, "password": "a long QA test phrase 7"})
            assert v.status_code == 200, v.text
            assert v.json()["tenant"]["name"] == biz
            t = tenancy.get(v.json()["tenant"]["id"])
            assert t["name"] == biz
            with tenancy.use(t): assert (settings.get("business", {}) or {}).get("name") == biz
        buyer._RL.clear()
        r = c.post("/api/signup/start", json={"display": "QA Test", "email": _addr("f3x"), "business": "Q" * 81, "accept_terms": True})
        assert r.status_code == 400 and "80" in r.json()["detail"]
        r = c.post("/api/signup/start", json={"display": "N" * 81, "email": _addr("f3n"), "business": "QA", "accept_terms": True})
        assert r.status_code == 400 and "80" in r.json()["detail"]


def test_F3_door_reads_the_form_at_submit():
    """The submit posts what is in the form at that moment (FormData from the form element), never a stale state closure."""
    block = DOOR_SRC[DOOR_SRC.index('data-testid="signup-email"'):]
    block = block[:block.index("</form>")]
    assert "new FormData(e.currentTarget)" in block
    for n in ("display", "email", "business"): assert f'name="{n}"' in block, n
    assert 'business: business.trim()' not in block
    assert re.search(r'id="su-biz"[^\n]{0,300}?maxLength=\{80\}', block) and "/80" in block   # a visible counter, not silent truncation


# ---------------------------------------------------------------- F-4
def test_F4_step_labels():
    assert 'const SIGNUP_STEPS = ["Your details", "Confirm your email", "Choose a password"];' in DOOR_SRC
    sb = DOOR_SRC[DOOR_SRC.index("function StepBar"):]; sb = sb[:sb.index("\nfunction ", 10)]
    assert 'data-testid="signup-step-names"' in sb and "font-semibold" in sb and "sr-only" not in sb.split('data-testid="signup-step-names"')[1][:400]
    assert "Next: we'll email you a link, then you'll choose a password." in DOOR_SRC
    assert "Your email\"" not in DOOR_SRC.split("SIGNUP_STEPS")[1][:120]


# ---------------------------------------------------------------- F-5
def test_F5_mail_hint_matches_compose(mail):
    from operator_ai import signup_mail
    m = signup_mail.compose("signup", "https://mbangai.com/?token=x")
    with _client() as c:
        r = c.post("/api/signup/start", json={"display": "QA Test", "email": _addr("f5"), "business": "QA", "accept_terms": True})
    h = r.json()["mail_hint"]
    assert h == {"from_name": m["from_name"], "from_address": "accounts@example.invalid", "subject": m["subject"]}
    assert h["from_name"] == "MBang AI" and h["subject"] == "Finish creating your MBang AI account"
    chk = DOOR_SRC[DOOR_SRC.index("function CheckMail"):]; chk = chk[:chk.index("\nfunction ", 10)]
    assert "mail_hint" in chk and "Look for an email from" in chk and "It can take up to 2 minutes. Check spam too." in chk


def test_F5_same_response_any_address(mail, monkeypatch):
    """New and existing addresses get byte-identical answers (the hint never says which accounts exist); a configured sender address
    missing -> no from_address key at all."""
    from operator_ai import buyer
    with _client() as c:
        a = _addr("f5new"); r1 = c.post("/api/signup/start", json={"display": "QA Test", "email": a, "business": "QA", "accept_terms": True})
        tok = mail[-1][2].split("token=")[1].split("#")[0]
        buyer._RL.clear(); c.post("/api/signup/verify", json={"token": tok, "password": "a long QA test phrase 7"})
        buyer._RL.clear(); r2 = c.post("/api/signup/start", json={"display": "QA Test", "email": a, "business": "QA", "accept_terms": True})
        buyer._RL.clear(); r3 = c.post("/api/signup/start", json={"display": "QA Test", "email": _addr("f5b"), "business": "QA", "accept_terms": True})
        assert r1.content == r2.content == r3.content, (r1.text, r2.text)
        monkeypatch.delenv("OPERATOR_SIGNUP_MAIL_FROM")
        assert "from_address" not in buyer.mail_hint()
