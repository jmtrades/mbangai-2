"""bot-fix (oauth-wiring NOTES 2): a working sign-in page that merely echoes redirect_uri is not an error; a later clean probe clears an
earlier probe's rejection; real provider errors are still caught; a token-exchange rejection is not cleared by a probe."""
import pytest
from operator_ai import connector_states as CS, oauth_connect as oc
from tests.test_launch_final_a4_connectors import _R

@pytest.fixture
def creds(monkeypatch):
    for p in ("notion", "calendly", "slack", "microsoft", "close", "pipedrive"):
        for n in oc._envn(p): monkeypatch.setenv(n, "TEST-" + n)
        assert not oc.missing(p), p   # the probe really runs for each provider below
    puts = {}
    monkeypatch.setattr(CS, "_put", lambda p, st, why: puts.__setitem__(p, (st, why)))
    monkeypatch.setattr(CS, "_row", lambda p: ({"state": puts[p][0], "reason": puts[p][1]} if p in puts else None))
    return puts

LOGIN = ('<html><form action="/oauth/authorize"><input type="hidden" name="redirect_uri" value="https://mbangai.com/oauth/notion/callback">'
         '<script>var cfg={"redirect_uri":"https://mbangai.com/api/oauth/callback/slack"}</script>Sign in</form></html>')

@pytest.mark.parametrize("p", ["notion", "calendly", "slack", "microsoft"])
def test_login_page_echoing_redirect_uri_is_not_an_error(creds, p):
    seen = []
    CS.probe(p, get=lambda u: seen.append(u) or _R(200, "<html>Sign in</html>")); assert seen   # probed, not skipped
    assert CS.probe(p, get=lambda u: _R(200, LOGIN)) is None
    assert CS.probe(p, get=lambda u: _R(302, loc="https://login.example.invalid/signin?redirect_uri=https%3A%2F%2Fmbangai.com%2Fcb&client_id=x")) is None
    assert not CS.start_blocked(p) and CS.provider_state(p)[0] != "redirect_not_registered"

def test_clean_probe_clears_an_earlier_probe_rejection(creds):
    CS._put("calendly", "redirect_not_registered", "The provider's sign-in page says the redirect address isn't registered (redirect_uri).")   # as live dc1138f6 wrote it
    assert CS.start_blocked("calendly")
    assert CS.probe("calendly", get=lambda u: _R(200, LOGIN)) is None
    assert not CS.start_blocked("calendly") and CS.provider_state("calendly")[0] == "ready_to_connect"

def test_real_provider_errors_still_caught(creds):
    assert CS.probe("close", get=lambda u: _R(400, "Redirect URI https://mbangai.com/oauth/close/callback is not supported by client"))[0] == "redirect_not_registered"
    assert CS.probe("microsoft", get=lambda u: _R(200, "AADSTS50011: The redirect URI specified in the request does not match"))[0] == "redirect_not_registered"
    assert CS.probe("notion", get=lambda u: _R(302, loc="https://mbangai.com/oauth/notion/callback?error=invalid_client"))[0] == "provider_rejected"
    assert CS.probe("pipedrive", get=lambda u: _R(401, "unauthorized access"))[0] == "provider_rejected"
    assert CS.start_blocked("pipedrive")

def test_token_exchange_rejection_survives_a_clean_probe(creds):
    CS.record_rejected("slack", "invalid_client: bad secret")
    assert CS.probe("slack", get=lambda u: _R(200, LOGIN)) is None
    assert CS.start_blocked("slack")   # only a real sign-in (record_ok) clears it
    CS.record_ok("slack"); assert not CS.start_blocked("slack")
