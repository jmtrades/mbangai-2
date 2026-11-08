"""Package 40: voice conversations and native voice tools: binding and honesty.

EVIDENCE LEVEL OF THIS FILE: TYPED-TURN ONLY. Every call here is a typed caller turn (`transport="typed"`). No audio is recorded,
transcribed or synthesised; no voice provider is reached (httpx.MockTransport fakes stand in and record the calls); no real person's
voice is used anywhere: every "sample" is synthetic bytes labelled DEMO. Audio-in / audio-out and real-time calls stay
'unverified' / 'unsupported' until a provider is wired and the Builder verifies them: tests named *_typed_turn_* exercise the typed
path; tests named *_audio_* only assert that the audio path is REFUSED / flagged honestly, never that it works.

Covered: AI disclosure + genuine uncertainty + source-free spoken text (meaning_guard.protected clauses survive); call sessions bound
to member, tenant, consent record, atomic durable minutes quota and account state; capability flags with no 'live call' text; voice
cloning bound to the exact sample hash and the named consenting person (third parties / public figures refused); revocation that
claims provider deletion only after a readback confirms it."""
import json, threading, uuid
from types import SimpleNamespace as NS
import httpx, pytest
from operator_ai import db, auth, settings, tenancy, voice as V, voice_clone as VC, voice_agent, meaning_guard as mg, tools, index, llm, live_ops, connections
from operator_ai.live import net
from tests.test_meaning_guard import RED, RED_CLAUSE, EV

SYNTHETIC_A = b"DEMO SYNTHETIC AUDIO BYTES: NOT A PERSON, NOT A RECORDING. sample A " * 64   # fixtures are synthetic bytes, never a voice
SYNTHETIC_B = b"DEMO SYNTHETIC AUDIO BYTES: NOT A PERSON, NOT A RECORDING. sample B " * 64

@pytest.fixture(autouse=True, scope="module")
def _app_seeded():
    """Start the app once first (as every HTTP test file does) so the DEMO users/data are seeded before this file adds its own test
    users: the seeder only runs on an empty users table, and a later test file in the same process relies on it."""
    from tests.test_parity_v3 import client
    c = client(None)
    yield
    try: c.__exit__(None, None, None)
    except Exception: pass

@pytest.fixture(autouse=True)
def _base(_app_seeded):
    with db.use(db.DB):
        db.init(); auth.init(); V.init_calls(); VC.init(); settings._init()
        yield

def _user(name, role="student"):
    auth.create_user(name, role, name.title())
    return {"username": name, "role": role, "display": name.title()}

def _consent(u): return V.record_call_consent(u, V.CALL_CONSENT)["id"]

# ---------------------------------------------------------------- spoken output: disclosure, uncertainty, source-free, meaning kept
def test_typed_turn_spoken_text_has_no_pointers_and_keeps_optouts_numbers():
    """TYPED-TURN evidence. The historical RED sentence plus a retention rule: the spoken form loses every [S#] and pointer phrase
    and keeps every protected clause (negation, opt-out, number, duration, consent condition)."""
    src = RED.replace("opted out.", "opted out [S2].") + " Keep the recording for 30 days, then delete it unless they gave written consent [S1]."
    out = V.spoken(src, "How do I run follow-up?")
    assert not V.has_pointers(out) and "[S" not in out and "as explained in your SOP" not in out
    assert RED_CLAUSE in out and "30 days" in out and "unless they gave written consent" in out
    kept = " ".join(mg.protected(out)).lower()
    for clause in mg.protected(src):
        assert mg.strip_pointers(clause).lower().rstrip(". ") in kept or clause.lower() in out.lower(), clause
    # a cut that dropped the clause is repaired before anything is spoken
    assert RED_CLAUSE in V.spoken(RED, None)

def test_typed_turn_red_sentence_through_bound_call_is_source_free_with_provenance_kept(monkeypatch):
    """TYPED-TURN evidence through the real coach brain with DEMO evidence: `speak` carries no ref / pointer, keeps the opt-out, and
    the verified citations stay in the payload for the owner/provenance view (no hidden source pointing in the spoken text)."""
    class C:
        id, doc_id, kind, title, path, text, quality, line_start, line_end = "c1", "demo:1", "sop", "Follow-up SOP (DEMO)", "sops/demo.txt", EV[0]["quote"], "ok", 1, 2
    monkeypatch.setattr(tools, "search", lambda qs, k=6, **kw: [{"chunk": C(), "score": 10.0}])
    monkeypatch.setattr(tools, "evidence_from", lambda res, **kw: [dict(EV[0])])
    monkeypatch.setattr(index, "get_index", lambda: NS(search=lambda q, k=3, **kw: [{"score": 10.0, "coverage": 1.0}]))
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"covered": "yes", "answer": RED.replace("your SOP", "your SOP [S1]")}, 0.1))
    u = _user("pat"); s = V.start_call(u, _consent(u))
    t = V.typed_turn(s["call_id"], u, "How do I run follow-up?")
    assert RED_CLAUSE in t["speak"] and not V.has_pointers(t["speak"]) and "[S" not in t["speak"] and "SOP" not in t["speak"]
    assert [c["ref"] for c in t["citations"]] == ["S1"]
    tr = V.call_transcript(s["call_id"], u)
    assert tr[-1]["speak"] == t["speak"] and tr[-1]["citations"]

def test_typed_turn_ai_disclosure_in_greeting_and_identity_answer():
    """TYPED-TURN evidence. The greeting discloses the AI before anything else; 'are you a real person?' gets the fixed disclosure."""
    u = _user("dee"); s = V.start_call(u, _consent(u))
    assert V.disclosed(s["greeting"]) and V.disclosed(s["speak"]) and "an AI" in s["speak"]
    t = V.typed_turn(s["call_id"], u, "Are you a real person?")
    assert t["label"] == "AI assistant disclosure" and t["citations"] == [] and not V.has_pointers(t["speak"])
    assert V.disclosed(t["speak"]) and "not a person" in t["speak"]      # the spoken answer says it is an AI, in plain words
    assert V.disclosed(voice_agent.greeting("setter"))

def test_typed_turn_genuine_uncertainty_holds_instead_of_inventing():
    """TYPED-TURN evidence. Off-course question: the answer is a flagged hold, no citations, no invented content."""
    u = _user("uma"); s = V.start_call(u, _consent(u))
    t = V.typed_turn(s["call_id"], u, "What's the capital of Peru?")
    assert t["covered"] == "no" and t["citations"] == [] and t["label"] == "flagged for the team"
    assert "Lima" not in t["speak"] and not V.has_pointers(t["speak"])

# ---------------------------------------------------------------- capability flags
def test_capability_flags_typed_only_and_audio_refused_honestly(monkeypatch):
    """Typed turns are the only 'available' capability. Audio is 'unsupported' until a provider is wired, 'unverified' once wired
    but not Builder-verified, and a real-time call is never offered. No capability text claims a live call."""
    c = V.capabilities()
    assert c["typed_turn"] == V.CAP_AVAILABLE and c["audio_in"] == c["audio_out"] == V.CAP_UNSUPPORTED and c["realtime_call"] == V.CAP_UNSUPPORTED
    for txt in c["text"].values(): assert not V._FORBIDDEN_CAP_TEXT.search(txt)
    u = _user("al"); cid = _consent(u)
    with pytest.raises(V.CapabilityError): V.start_call(u, cid, transport="audio")      # audio path refused, not faked
    # a provider wired + switch ON, but no Builder verification -> 'unverified', still refused
    real_get = settings.get
    monkeypatch.setattr(settings, "get", lambda k, d=None: True if k == "live_voice_enabled" else real_get(k, d))
    monkeypatch.setattr(connections, "has", lambda cid: cid == "voice")
    c2 = V.capabilities()
    assert c2["audio_in"] == c2["audio_out"] == V.CAP_UNVERIFIED and c2["realtime_call"] == V.CAP_UNSUPPORTED and "not been verified" in c2["text"]["audio_in"]
    assert not V.transport_allowed("audio")
    with pytest.raises(V.CapabilityError): V.start_call(u, cid, transport="audio")
    # only the Builder's verification flag turns audio 'available'
    monkeypatch.setattr(settings, "get", lambda k, d=None: True if k in ("live_voice_enabled", "voice_audio_builder_verified") else real_get(k, d))
    assert V.capabilities()["audio_in"] == V.CAP_AVAILABLE and V.capabilities()["realtime_call"] == V.CAP_UNSUPPORTED
    # a typed-turn call never accepts an audio turn and the result carries the flags
    s = V.start_call(u, cid)
    assert s["capabilities"]["realtime_call"] == V.CAP_UNSUPPORTED and s["transport"] == "typed"

# ---------------------------------------------------------------- binding: member, consent, account state
def test_call_bound_to_member_consent_record_and_account_state():
    u = _user("mia"); other = _user("noah")
    with pytest.raises(V.ConsentError): V.record_call_consent(u, "yes sure")                    # statement must be exact
    cid = _consent(u)
    with pytest.raises(V.ConsentError): V.start_call(other, cid)                                 # someone else's consent record
    s = V.start_call(u, cid)
    with pytest.raises(KeyError): V.typed_turn(s["call_id"], other, "hello")                     # someone else's call
    with pytest.raises(KeyError): V.call_transcript(s["call_id"], other)
    # consent revoked mid-call: the live call ends and the next turn is refused
    V.revoke_call_consent(u, cid)
    with pytest.raises((V.ConsentError, ValueError)): V.typed_turn(s["call_id"], u, "hello")
    assert db.q("SELECT status, ended_reason FROM voice_calls WHERE id=?", (s["call_id"],), one=True)["status"] == "ended"
    with pytest.raises(V.ConsentError): V.start_call(u, cid)                                     # revoked consent cannot start a call
    # account state: a removed member cannot start a call even with a valid consent
    cid2 = _consent(u); db.x("DELETE FROM users WHERE username=?", (u["username"],))
    assert V.account_state(u)["exists"] is False
    with pytest.raises(PermissionError): V.start_call(u, cid2)
    # a role outside the voice-agent roles is refused too
    bad = _user("guest", role="student"); db.x("UPDATE users SET role='viewer' WHERE username='guest'")
    with pytest.raises(PermissionError): V.start_call(bad, _consent(bad))

def test_two_tenants_are_isolated_calls_consents_and_quota():
    a = f"va{uuid.uuid4().hex[:8]}"; b = f"vb{uuid.uuid4().hex[:8]}"
    tenancy.provision(a, "A Co (DEMO)", "client", owner_username="boss", owner_password="correct-horse-battery-1")
    tenancy.provision(b, "B Co (DEMO)", "client", owner_username="boss", owner_password="correct-horse-battery-1")
    boss = {"username": "boss", "role": "owner"}
    with tenancy.use(a):
        V.init_calls(); ca = _consent(boss); sa = V.start_call(boss, ca)
        V.typed_turn(sa["call_id"], boss, "How do I improve my show rate?")
        qa = V.quota(boss); assert qa["used_s"] >= V.RESERVE_S
        assert db.q("SELECT tenant FROM voice_calls WHERE id=?", (sa["call_id"],), one=True)["tenant"] == a
    with tenancy.use(b):
        V.init_calls()
        with pytest.raises(KeyError): V.call_transcript(sa["call_id"], boss)                     # A's call id means nothing in B
        with pytest.raises(V.ConsentError): V.start_call(boss, ca)                               # A's consent id is not B's
        assert V.quota(boss)["used_s"] == 0                                                      # B's ledger untouched
        assert db.q("SELECT COUNT(*) n FROM voice_calls", one=True)["n"] == 0
    tenancy.suspend(b)
    with pytest.raises(tenancy.TenantError): tenancy.use(b).__enter__()                          # a suspended tenant binds nothing
    with tenancy.use(a):
        assert V.end_call(sa["call_id"], boss)["status"] == "ended"

# ---------------------------------------------------------------- quota: atomic, durable
def test_quota_reservation_is_atomic_under_concurrent_double_start():
    """Quota 10 minutes, each start reserves 5: eight simultaneous starts, exactly two succeed and the durable ledger never exceeds
    the quota. The decision is one conditional UPDATE (used_s + x <= quota_s), not a read-then-write."""
    settings.put("voice_minutes_quota", 10)
    try:
        u = _user("race"); cid = _consent(u)
        ok, errs, gate = [], [], threading.Barrier(8)
        def go():
            with db.use(db.DB):
                gate.wait()
                try: ok.append(V.start_call(u, cid, reserve_s=300)["call_id"])
                except V.QuotaError as e: errs.append(str(e))
        ths = [threading.Thread(target=go) for _ in range(8)]
        for t in ths: t.start()
        for t in ths: t.join(30)
        assert len(ok) == 2 and len(errs) == 6, (ok, errs)
        led = db.q("SELECT used_s, quota_s FROM voice_minutes WHERE username=?", (u["username"],), one=True)
        assert led["used_s"] == 600.0 <= led["quota_s"]
        assert db.q("SELECT COUNT(*) n FROM voice_calls WHERE username=? AND status='live'", (u["username"],), one=True)["n"] == 2
        # ending gives the unused slice back; the ledger is the durable source of truth
        V.end_call(ok[0], u)
        assert db.q("SELECT used_s FROM voice_minutes WHERE username=?", (u["username"],), one=True)["used_s"] == 300.0
    finally:
        settings.put("voice_minutes_quota", 60)

def test_typed_turn_quota_exhaustion_ends_the_call_honestly():
    settings.put("voice_minutes_quota", 1)
    try:
        u = _user("thrifty"); s = V.start_call(u, _consent(u), reserve_s=10)
        with pytest.raises(V.QuotaError):
            for _ in range(40): V.typed_turn(s["call_id"], u, "How do I improve my show rate on booked calls this week with my setters?")
        r = db.q("SELECT status, ended_reason, used_s, reserved_s FROM voice_calls WHERE id=?", (s["call_id"],), one=True)
        assert r["status"] == "ended" and r["ended_reason"] == "quota exhausted" and r["used_s"] <= r["reserved_s"] <= 60
        assert V.quota(u)["used_s"] <= 60
        with pytest.raises(ValueError): V.typed_turn(s["call_id"], u, "hello")
    finally:
        settings.put("voice_minutes_quota", 60)

# ---------------------------------------------------------------- voice clone: exact sample hash + named consenting person
@pytest.fixture()
def clone_live(monkeypatch, tmp_path):
    """Owner workspace with the clone switch 'ON' and a DEMO key, provider replaced by a recording MockTransport. No network."""
    monkeypatch.setattr(VC, "_duration", lambda data, suffix: 45.0)             # synthetic bytes have no real duration
    monkeypatch.setattr(VC, "_dir", lambda: tmp_path)
    monkeypatch.setattr(live_ops, "real", lambda: True)
    monkeypatch.setattr(VC, "gates", lambda: {"ok": True, "reasons": []})
    monkeypatch.setattr(connections, "get", lambda cid, field=None: "DEMO-not-a-real-key" if field == "api_key" else "elevenlabs")
    calls, state = [], {"get_status": 200, "delete_status": 200, "raise": None}
    def handler(req):
        calls.append((req.method, str(req.url)))
        if state["raise"]: raise state["raise"]
        if req.method == "POST": return httpx.Response(200, json={"voice_id": "DEMO-voice-1"})
        if req.method == "DELETE": return httpx.Response(state["delete_status"])
        return httpx.Response(state["get_status"], json={"voice_id": "DEMO-voice-1"})
    monkeypatch.setattr(net, "_TRANSPORT", httpx.MockTransport(handler))
    # Package 42: creating a provider voice is a paid provider action behind the mandatory spend gate. Controlled spend fixture:
    # temp ledger + verified-in-test pricing COPY + an approval for this purpose (tests/_spend_fixture.py). Never the real ledger.
    from tests import _spend_fixture as F
    F.setup(tmp_path / "spend", monkeypatch, approvals=F.default_approvals() + [
        {"id": "apr-voice", "tenant": "*", "member": "owner", "purpose": "voice_clone", "provider": "elevenlabs",
         "model": VC.VOICE_ADD_MODEL, "max_cost_usd": 1.0, "max_total_usd": 5.0}])
    return NS(calls=calls, state=state, dir=tmp_path, owner={"username": "owner", "role": "owner", "display": "Workspace Owner"})

def test_clone_refused_before_any_byte_leaves_when_spend_gate_closed(clone_live, monkeypatch):
    """Package 42: no activation (or unverified pricing) -> the provider is never contacted and the refusal says why."""
    o = clone_live.owner
    r = VC.submit(o, SYNTHETIC_A, "me.wav", True, VC.STATEMENT)
    monkeypatch.delenv("OPERATOR_AI_LEDGER_ACTIVATION")
    with pytest.raises(ValueError, match="AI spend blocked"): VC.create_on_provider(o, r["id"], sample_sha256=r["sha256"])
    monkeypatch.delenv("OPERATOR_AI_PRICING_FILE")    # the shipped table: elevenlabs pricing is an unverified placeholder
    with pytest.raises(ValueError, match="AI spend blocked"): VC.create_on_provider(o, r["id"], sample_sha256=r["sha256"])
    assert clone_live.calls == []

def test_clone_consent_bound_to_exact_sample_hash_mismatch_refused(clone_live):
    o = clone_live.owner
    r = VC.submit(o, SYNTHETIC_A, "me.wav", True, VC.STATEMENT)
    assert r["stored"] and r["sha256"] == VC.sample_hash(SYNTHETIC_A) and r["person"] == "Workspace Owner"
    # the stored sample is swapped after consent: the hash no longer matches and nothing leaves the box
    (clone_live.dir / "owner_sample.wav").write_bytes(SYNTHETIC_B)
    with pytest.raises(ValueError, match="hash mismatch"): VC.create_on_provider(o, r["id"])
    assert clone_live.calls == []
    assert not VC.verify_binding(r["id"], SYNTHETIC_B) and VC.verify_binding(r["id"], SYNTHETIC_A)
    # the caller names a different sample than the consent was given for: refused before the file is even read
    (clone_live.dir / "owner_sample.wav").write_bytes(SYNTHETIC_A)
    with pytest.raises(ValueError, match="hash mismatch"): VC.create_on_provider(o, r["id"], sample_sha256=VC.sample_hash(SYNTHETIC_B))
    assert clone_live.calls == []
    # the exact consented sample: allowed, and the provider call carries the consent id
    out = VC.create_on_provider(o, r["id"], sample_sha256=r["sha256"])
    assert out["ok"] and out["sha256"] == r["sha256"] and clone_live.calls == [("POST", "https://api.elevenlabs.io/v1/voices/add")]
    assert db.audit and db.q("SELECT COUNT(*) n FROM audit WHERE action='voice_clone_refused'", one=True)["n"] == 1

def test_clone_refuses_named_third_party_and_public_figure(clone_live):
    o = clone_live.owner
    before = db.q("SELECT COUNT(*) n FROM voice_consents", one=True)["n"]
    for person in ("Barack Obama", "Elon Musk", "Bob Jones", "Jeremy Haynes", "MBang"):
        with pytest.raises(ValueError): VC.submit(o, SYNTHETIC_A, "me.wav", True, VC.STATEMENT, person=person)
    with pytest.raises(ValueError): VC.submit(o, SYNTHETIC_A, "obama_speech.wav", True, VC.STATEMENT)
    with pytest.raises(PermissionError): VC.submit({"username": "coach1", "role": "coach"}, SYNTHETIC_A, "me.wav", True, VC.STATEMENT)
    assert db.q("SELECT COUNT(*) n FROM voice_consents", one=True)["n"] == before and clone_live.calls == []   # nothing recorded for a refusal
    # the member's own username or display name is the only accepted consenting person
    assert VC.submit(o, SYNTHETIC_A, "me.wav", True, VC.STATEMENT, person="owner")["person"] == "owner"
    assert VC.submit(o, SYNTHETIC_A, "me.wav", True, VC.STATEMENT, person="workspace owner")["person"] == "workspace owner"

def test_revocation_claims_provider_deletion_only_after_readback(clone_live, monkeypatch):
    o = clone_live.owner
    def _voice():
        r = VC.submit(o, SYNTHETIC_A, "me.wav", True, VC.STATEMENT); VC.create_on_provider(o, r["id"]); clone_live.calls.clear(); return r["id"]
    # 1) readback still returns the voice: NOT claimed as deleted
    cid = _voice(); clone_live.state["get_status"] = 200
    out = VC.revoke(o, cid)
    assert out["provider_deletion"] == VC.UNCONFIRMED and out["request_id"] and "deletion_unconfirmed" in out["status"] and out["request_id"] in out["status"]
    assert "provider voice deleted" not in out["status"] and out["sample_deleted"] is True
    assert [m for m, _ in clone_live.calls] == ["DELETE", "GET"]
    row = db.q("SELECT * FROM voice_consents WHERE id=?", (cid,), one=True)
    assert row["revoked"] and row["revoke_request_id"] == out["request_id"] and row["provider_deletion"] == VC.UNCONFIRMED and row["stored"] == 0
    # 2) readback fails (network error): still unconfirmed, nothing raised
    cid = _voice(); clone_live.state["raise"] = httpx.ConnectError("boom")
    out = VC.revoke(o, cid); clone_live.state["raise"] = None
    assert out["provider_deletion"] == VC.UNCONFIRMED and "readback failed" in out["note"]
    # 3) readback 404: deletion confirmed, and only now is it claimed
    cid = _voice(); clone_live.state["get_status"] = 404
    out = VC.revoke(o, cid)
    assert out["provider_deletion"] == VC.DELETED and "readback confirmed" in out["status"] and "deletion_unconfirmed" not in out["status"]
    # 4) provider voice exists but the workspace cannot reach the provider: unconfirmed, never 'deleted'
    cid = _voice(); monkeypatch.setattr(VC, "gates", lambda: {"ok": False, "reasons": ["owner switch live_voice_clone_enabled is OFF"]})
    out = VC.revoke(o, cid)
    assert out["provider_deletion"] == VC.UNCONFIRMED and clone_live.calls == [] and "nothing was deleted there" in out["note"]
    # 5) no provider voice was ever created: the plain local revocation
    r = VC.submit(o, SYNTHETIC_A, "me.wav", True, VC.STATEMENT)
    assert VC.revoke(o, r["id"])["status"] == "revoked: sample deleted"
    assert not list(clone_live.dir.glob("owner_sample.*"))
