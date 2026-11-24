"""CORRECTIONS C-16 (NEW-52): Step 3 said "Your email is verified" for any token, even a made-up one; the member only learnt it had
expired after typing a password. A short bogus token silently showed the landing page. Now the door checks the token first
(POST /api/auth/link/check: never consumes it) and shows "This link has expired" with a way to ask for a new one; a malformed
token opens the "link isn't complete" screen. Web parts checked on the door source (no JS runner here). CONTROLLED: no network."""
from pathlib import Path

from tests.test_F2_F5_signup_copy import mail, _client, _addr, DOOR_SRC  # noqa: F401

DOOR = Path(__file__).resolve().parents[1] / "web" / "src" / "door" / "Door.tsx"


def test_C16_check_does_not_consume_and_rejects_fakes(mail):  # noqa: F811
    from operator_ai import buyer
    with _client() as c:
        buyer._RL.clear(); a = _addr("c16")
        assert c.post("/api/signup/start", json={"display": "QA Test", "email": a, "business": "QA TEST", "accept_terms": True}).status_code == 200
        tok = mail[-1][2].split("token=")[1].split("#")[0].split("&")[0]
        for _ in range(2):   # checking twice never uses the link up
            r = c.post("/api/auth/link/check", json={"token": tok}); assert r.status_code == 200 and r.json()["ok"] is True, r.text
        assert r.json()["kind"] == "signup"
        r = c.post("/api/auth/link/check", json={"token": "SU-" + "a" * 40})
        assert r.status_code == 403 and "expired" in r.json()["detail"]
        r = c.post("/api/auth/link/check", json={"token": "SU-aaaa"})
        assert r.status_code == 400 and "isn't complete" in r.json()["detail"]
        buyer._RL.clear()
        assert c.post("/api/signup/verify", json={"token": tok, "password": "a long QA test phrase 7"}).status_code == 200
        r = c.post("/api/auth/link/check", json={"token": tok})
        assert r.status_code == 403 and "expired" in r.json()["detail"]


def test_C16_door_checks_before_step3_and_bogus_token_is_not_the_landing():
    src = DOOR.read_text(encoding="utf-8")
    assert "/api/auth/link/check" in src
    i = src.index("function Verify("); body = src[i:i + 6000]
    assert body.index("/api/auth/link/check") < body.index("Your email is verified")
    assert "This link has expired" in body
    assert "rawToken(" in src and "view = \"verify\"" in src.replace("view = 'verify'", "view = \"verify\"")
