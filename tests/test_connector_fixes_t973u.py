"""t973u: Figma token exchange (exact documented request, honest error, diagnostics that never print a secret, a credential check Figma can
answer, stale-alias detection) and the Google scope guard (no restricted scope is requested anywhere; the two owner-only tools that use
other Google scopes are never wired to the platform's Google client).
CONTROLLED: fake network only."""
import base64, hashlib, json, pathlib, re, time
import pytest
from operator_ai import tenancy, oauth_connect as oc, connector_states as CS
from tests.exec_fakes import net, Resp  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_oauth_connect import ENV, BASE, creds, _go, _cb, _platform_view  # noqa: F401

TOKEN_OK = {"access_token": "fg_a1", "refresh_token": "fg_r1", "expires_in": 7776000, "user_id_string": "123"}
GENERIC = {"error": "invalid_grant", "error_description": "An error occurred processing your request"}   # what Figma really answers (checked 6 Dec)

def _figma_start(c):
    u, q = _go(c, "figma", "figma"); return u, q

# ------------------------------------------------------------------ Figma: the documented request, exactly
def test_figma_exchange_matches_figmas_documented_request(app, net, creds):
    c, _ = owner(app)
    net.on("POST", "api.figma.com/v1/oauth/token", TOKEN_OK); net.on("GET", "api.figma.com/v1/me", {"id": "1", "handle": "jo"})
    u, q = _figma_start(c)
    assert (u.netloc, u.path) == ("www.figma.com", "/oauth")
    back = _cb(c, "figma", q); assert back.get("connected") == "figma", back
    ex = [x for x in net.calls if "/oauth/token" in x["url"]]; assert len(ex) == 1
    x = ex[0]
    assert x["url"] == "https://api.figma.com/v1/oauth/token" and "www.figma.com/api" not in x["url"]          # the NEW endpoint
    assert x["auth"] == ("fgid", "fgsec")                                                                         # HTTP Basic, id then secret
    d = x["data"]
    assert d["grant_type"] == "authorization_code" and d["code"] == "CODE1"
    assert d["redirect_uri"] == q["redirect_uri"] == f"{BASE}/oauth/figma/callback"                               # byte-for-byte the authorize one
    ch = base64.urlsafe_b64encode(hashlib.sha256(d["code_verifier"].encode()).digest()).rstrip(b"=").decode()
    assert ch == q["code_challenge"] and 43 <= len(d["code_verifier"]) <= 128                                     # PKCE S256, RFC 7636 length
    assert "client_id" not in d and "client_secret" not in d                                                      # credentials only in the Basic header
    assert x["headers"].get("Accept") == "application/json"

def test_figma_requests_exactly_the_seven_scopes_on_the_app(app, creds):
    c, _ = owner(app); u, q = _figma_start(c)
    assert q["scope"].split(" ") == ["current_user:read", "file_content:read", "file_metadata:read", "file_comments:read", "file_comments:write",
                                     "file_dev_resources:read", "file_dev_resources:write"]
    old = {"files:read", "file_read", "file_variables:read", "webhooks:read", "webhooks:write", "projects:read"}   # deprecated or not on the app
    assert not old & set(q["scope"].split(" "))

def test_figma_refresh_uses_the_documented_endpoint_with_basic_auth(app, net, creds):
    from operator_ai import exec_hub as hub
    c, tid = owner(app)
    net.on("POST", "api.figma.com/v1/oauth/token", TOKEN_OK); net.on("GET", "api.figma.com/v1/me", {"id": "1", "handle": "jo"})
    net.on("POST", "api.figma.com/v1/oauth/refresh", {"access_token": "fg_a2", "expires_in": 7776000})
    _cb(c, "figma", _figma_start(c)[1])
    with tenancy.use(tid):
        oc._meta("figma", expires_at=time.time() + 60); assert hub._live_conn("figma")["token"] == "fg_a2"
    rf = [x for x in net.calls if "/oauth/refresh" in x["url"]][-1]
    assert rf["url"] == "https://api.figma.com/v1/oauth/refresh" and rf["auth"] == ("fgid", "fgsec") and rf["data"] == {"refresh_token": "fg_r1"}

# ------------------------------------------------------------------ Figma: an honest error and a log that proves the cause
def _refused(app, net, creds, probe_resp, caplog):
    c, tid = owner(app)
    net.on("POST", "api.figma.com/v1/oauth/token", Resp(400, GENERIC))
    net.on("POST", "api.figma.com/v1/oauth/refresh", probe_resp)
    with caplog.at_level("WARNING", logger="operator.oauth"):
        back = _cb(c, "figma", _figma_start(c)[1])
    return back, " ".join(r.getMessage() for r in caplog.records)

def test_figma_refusal_names_the_error_code_not_figmas_generic_sentence(app, net, creds, caplog):
    back, log = _refused(app, net, creds, Resp(400, {"error": "invalid_grant", "error_description": "An error occurred processing your request"}), caplog)
    assert back["oauth_error"] == "auth" and "invalid_grant" in back["msg"] and "An error occurred" not in back["msg"]

def test_figma_refusal_log_has_the_evidence_and_no_secret(app, net, creds, caplog):
    back, log = _refused(app, net, creds, Resp(400, {"error": "invalid_grant", "error_description": "x"}), caplog)
    for want in ("error=invalid_grant", "client_id=fgid", "id_from=OPERATOR_FIGMA_CLIENT_ID", "secret_from=OPERATOR_FIGMA_CLIENT_SECRET", "secret_len=5",
                 f"redirect={BASE}/oauth/figma/callback", "verifier_len=86", "creds_vs_figma=accepted(invalid_grant)"):
        assert want in log, (want, log)
    assert "fgsec" not in log and "CODE1" not in log and "code_verifier" not in log

def test_figma_wrong_credentials_are_reported_as_such(app, net, creds, caplog):
    back, log = _refused(app, net, creds, Resp(401, {"error": "invalid_client", "error_description": "An error occurred processing your request"}), caplog)
    assert "creds_vs_figma=rejected(invalid_client)" in log and "fgsec" not in log
    c, _ = owner(app); net.on("POST", "api.figma.com/v1/oauth/token", Resp(400, GENERIC))
    with pytest.raises(oc.OAuthError) as ei: oc._figma("CODE1", "fgid", "fgsec", f"{BASE}/oauth/figma/callback", {"verifier": "v" * 64, "created": time.time()}, "figma", "boss")
    assert "app credentials" in ei.value.fix and ei.value.code == "invalid_grant"

def test_figma_diagnostics_failing_never_hides_the_original_error(app, net, creds, monkeypatch):
    net.on("POST", "api.figma.com/v1/oauth/token", Resp(400, GENERIC))
    monkeypatch.setattr(oc, "cred_report", lambda p: 1 / 0)
    with pytest.raises(oc.OAuthError) as ei: oc._figma("CODE1", "fgid", "fgsec", f"{BASE}/oauth/figma/callback", {"verifier": "v" * 64}, "figma", "boss")
    assert "invalid_grant" in str(ei.value)

# ------------------------------------------------------------------ Figma: the credential check and stale-alias detection
class _R:
    def __init__(self, st, body): self.status_code, self.text = st, body

@pytest.mark.parametrize("st,body,want", [
    (401, '{"error":"invalid_client","error_description":"An error occurred processing your request"}', "rejected"),
    (400, '{"error":"invalid_grant","error_description":"An error occurred processing your request"}', "ok"),
    (400, '{"error":"Client ID and client secret are required"}', "unknown"),
    (500, "oops", "unknown")])
def test_figma_creds_check_uses_the_refresh_endpoint(monkeypatch, st, body, want):
    rows = {}
    monkeypatch.setattr(CS, "_row", lambda q: rows.get(q)); monkeypatch.setattr(CS, "_put", lambda q, s, r: rows.__setitem__(q, {"state": s, "reason": r}))
    monkeypatch.setattr(oc, "missing", lambda q: []); monkeypatch.setattr(oc, "creds", lambda q: ("FIG-ID-1", "FIG-SECRET-2"))
    seen = {}
    def post(u, d, as_json, basic): seen.update(url=u, data=d, basic=basic); return _R(st, body)
    out = CS.creds_check("figma", post=post)
    assert out["creds"] == want and "FIG-SECRET-2" not in str(out)
    assert seen["url"] == "https://api.figma.com/v1/oauth/refresh" and seen["basic"] is True and seen["data"]["refresh_token"].startswith("mbang-creds-check")
    assert CS.start_blocked("figma") == (want == "rejected")        # a rejected pair hides Connect for members until a good check or a real sign-in

def test_figma_is_in_the_live_credential_check_list():
    assert "figma" in CS.CREDS_CHECK

def test_a_stale_canonical_secret_beats_a_fresh_alias_and_is_flagged(monkeypatch, creds):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})
    monkeypatch.setenv("FIGMA_CLIENT_SECRET", "a-newer-different-secret")            # the unprefixed name Render also holds
    r = oc.cred_report("figma")
    assert oc.creds("figma")[1] == "fgsec"                                           # OPERATOR_FIGMA_CLIENT_SECRET wins
    assert r["secret"]["conflict"] is True and r["secret"]["used"] == "OPERATOR_FIGMA_CLIENT_SECRET" and r["secret"]["names_set"] == ["OPERATOR_FIGMA_CLIENT_SECRET", "FIGMA_CLIENT_SECRET"]
    assert r["id"]["conflict"] is False and r["id"]["value"] == "fgid" and r["secret"]["length"] == 5
    assert "fgsec" not in json.dumps(r) and "a-newer-different-secret" not in json.dumps(r)

def test_figma_doctor_checks_every_pair_and_prints_no_secret(monkeypatch, net, creds):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})
    monkeypatch.setenv("FIGMA_CLIENT_SECRET", "newer-secret-xyz"); monkeypatch.setenv("FIGMA_CLIENT_ID", "fgid")
    def fake(method, url, headers=None, json=None, data=None, params=None, auth=None, timeout=None, allow_redirects=True):
        assert allow_redirects is False
        return Resp(400, {"error": "invalid_grant"}) if auth == ("fgid", "newer-secret-xyz") else Resp(401, {"error": "invalid_client"})
    import requests; monkeypatch.setattr(requests, "request", fake)
    out = oc.figma_doctor()
    by = {(o["id_from"], o["secret_from"]): o for o in out}
    assert by[("OPERATOR_FIGMA_CLIENT_ID", "OPERATOR_FIGMA_CLIENT_SECRET")]["figma_says"] == "rejected" and by[("OPERATOR_FIGMA_CLIENT_ID", "OPERATOR_FIGMA_CLIENT_SECRET")]["in_use"]
    assert by[("OPERATOR_FIGMA_CLIENT_ID", "FIGMA_CLIENT_SECRET")]["figma_says"] == "accepted" and not by[("OPERATOR_FIGMA_CLIENT_ID", "FIGMA_CLIENT_SECRET")]["in_use"]
    assert "fgsec" not in json.dumps(out) and "newer-secret-xyz" not in json.dumps(out)

# ------------------------------------------------------------------ Google: no restricted scope is requested anywhere
G = "https://www.googleapis.com/auth/"
# Google's classification (developers.google.com Gmail / Drive scope pages and Google Cloud console, checked 6 Dec 2026).
RESTRICTED = {"gmail.readonly", "gmail.modify", "gmail.compose", "gmail.metadata", "gmail.insert", "gmail.settings.basic", "gmail.settings.sharing", "mail.google.com",
              "drive", "drive.readonly", "drive.metadata", "drive.metadata.readonly", "drive.activity", "drive.activity.readonly", "drive.scripts", "drive.meet.readonly"}
CLASS = {"openid": "non-sensitive", "email": "non-sensitive", "profile": "non-sensitive", "drive.file": "non-sensitive", "gmail.send": "sensitive",
         "calendar.events.owned": "sensitive", "calendar.freebusy": "sensitive", "adwords": "sensitive"}

def test_every_scope_the_google_client_can_request_is_known_and_none_is_restricted(monkeypatch):
    asked = {s.removeprefix(G) for aid in oc.GOOGLE_SCOPES for s in oc.requested_scopes(aid)}
    assert '"scope": "openid email profile"' in (pathlib.Path(oc.__file__).parent / "google_signin.py").read_text()
    asked |= {"openid", "email", "profile"}                         # Sign in with Google (google_signin.py) asks exactly these three
    assert asked == set(CLASS), asked ^ set(CLASS)                  # a new scope must be classified here (and in the verification pack) first
    assert not asked & RESTRICTED
    assert "restricted" not in {CLASS[s] for s in asked}
    for aid, want in {"sheets": ["drive.file"], "email_send": ["gmail.send"], "booking": ["calendar.events.owned", "calendar.freebusy"], "google_ads": ["adwords"]}.items():
        assert oc.GOOGLE_SCOPES[aid] == [G + s for s in want]

def test_no_python_source_requests_a_restricted_google_scope_from_the_platform_client():
    root = pathlib.Path(oc.__file__).parent
    allowed_files = {"drive_sync.py": {"drive.readonly"}, "webinar_hosting.py": set()}     # owner-only tools that take a PASTED token; see the next test
    pat = re.compile(r"(?:googleapis\.com/auth/|mail\.google\.com/)([a-z._]*)")
    bad = []
    for f in sorted(root.rglob("*.py")):
        for m in pat.finditer(f.read_text(errors="replace")):
            name = "mail.google.com" if m.group(0).startswith("mail.google.com") else m.group(1)   # "...googleapis.com/auth/" alone (the G prefix) has no name
            if not name: continue
            if name in RESTRICTED and name not in allowed_files.get(f.name, set()): bad.append((f.name, name))
    assert not bad, bad

def test_owner_only_tools_with_other_google_scopes_are_not_wired_to_the_platform_google_client():
    assert not any(a in oc.AREA_PROVIDER for a in ("drive", "youtube", "youtube_live", "drive_sync"))
    assert "drive" not in oc.GOOGLE_SCOPES and not any("youtube" in s for v in oc.GOOGLE_SCOPES.values() for s in v)
    from operator_ai import connections as C
    assert "drive" in C.PLATFORM_ONLY                                 # never a client workspace's card

def test_gmail_without_a_read_scope_degrades_to_send_only_and_says_so(monkeypatch):
    from operator_ai.areas import email_send
    monkeypatch.setattr(email_send.connections, "identity", lambda aid: {"scopes_granted": [G + "gmail.send", "openid", "email"]})
    assert email_send._gmail_can_read() is False
    from operator_ai import legal
    rows = {a[0]: a for a in legal.google_areas()}
    assert "cannot read, search, label or delete your email" in rows["email_send"][3].lower()
    assert "only files it created" in rows["sheets"][3].lower() or "only open files" in rows["sheets"][3].lower()
