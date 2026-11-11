"""P7: Higgsfield generation layer. Mocked HTTP only; no real Higgsfield calls."""
import base64, hashlib, hmac, json, time
import pytest
from operator_ai import higgsfield as H, higgsfield_models as HM, media_providers as MP


class R:
    def __init__(self, code, body=None, headers=None, content=b""):
        self.status_code, self._b, self.headers, self.content = code, body or {}, headers or {}, content
    def json(self): return self._b


@pytest.fixture
def keys(monkeypatch, tmp_path):
    import os
    monkeypatch.setattr(MP, "_secret", lambda n: os.environ.get(n, "").strip())
    for n in ("HIGGSFIELD_API_KEY", "HF_API_KEY_ID", "HF_API_KEY_SECRET", "OPERATOR_HIGGSFIELD_ENABLED"): monkeypatch.delenv(n, raising=False)
    monkeypatch.setenv("OPERATOR_HIGGSFIELD_API_KEY", "kid"); monkeypatch.setenv("OPERATOR_HIGGSFIELD_API_SECRET", "ksec")
    monkeypatch.setattr(H, "_dir", lambda: tmp_path)
    monkeypatch.setenv("OPERATOR_HIGGSFIELD_MEMBER_CAP_USD", "10"); monkeypatch.setenv("OPERATOR_HIGGSFIELD_PLATFORM_CAP_USD", "40")
    HM.reset_availability()
    return tmp_path


@pytest.fixture
def nokeys(monkeypatch, tmp_path):
    for n in ("OPERATOR_HIGGSFIELD_API_KEY", "OPERATOR_HIGGSFIELD_API_SECRET", "HIGGSFIELD_API_KEY", "HF_API_KEY_ID", "HF_API_KEY_SECRET"): monkeypatch.delenv(n, raising=False)
    monkeypatch.setattr(MP, "_secret", lambda n: "")
    monkeypatch.setattr(H, "_dir", lambda: tmp_path)


def test_auth_header_and_aliases(monkeypatch):
    for n in ("OPERATOR_HIGGSFIELD_API_KEY", "OPERATOR_HIGGSFIELD_API_SECRET", "HIGGSFIELD_API_KEY", "HF_API_KEY_ID", "HF_API_KEY_SECRET"): monkeypatch.delenv(n, raising=False)
    import os
    monkeypatch.setattr(MP, "_secret", lambda n: os.environ.get(n, "").strip())     # never touch a local secrets file
    monkeypatch.setenv("HIGGSFIELD_API_KEY", "a:b"); assert MP._hdr()["Authorization"] == "Key a:b"
    monkeypatch.delenv("HIGGSFIELD_API_KEY"); monkeypatch.setenv("HF_API_KEY_ID", "c"); monkeypatch.setenv("HF_API_KEY_SECRET", "d")
    assert MP._hdr()["Authorization"] == "Key c:d"
    monkeypatch.setenv("OPERATOR_HIGGSFIELD_API_KEY", "e"); monkeypatch.setenv("OPERATOR_HIGGSFIELD_API_SECRET", "f")
    assert MP._hdr()["Authorization"] == "Key e:f"


def test_estimate_and_error_classes(keys, monkeypatch):
    seen = []
    monkeypatch.setattr(H, "_http", lambda m, u, **k: seen.append((m, u, k["headers"])) or R(200, {"usd": "0.42"}))
    assert H.estimate("image_flare", {"prompt": "x"}) == 0.42
    assert seen[0][1] == "https://api.higgsfield.ai/estimate/marketing-studio/image/flare" and seen[0][2]["Authorization"] == "Key kid:ksec"
    for code, st in ((401, "invalid_credentials"), (403, "empty_balance"), (404, "unavailable"), (423, "unavailable")):
        monkeypatch.setattr(H, "_http", lambda m, u, c=code, **k: R(c))
        with pytest.raises(H.HFError) as e: H._call("POST", "/x", {}, sleep=lambda s: None)
        assert e.value.state == st
    assert H.state() == "unavailable"                                    # last persisted state shows in the owner panel


def test_429_honours_retry_after_and_503_retries(keys, monkeypatch):
    seq = [R(429, headers={"Retry-After": "7"}), R(503), R(200, {"ok": 1})]
    slept = []
    monkeypatch.setattr(H, "_http", lambda *a, **k: seq.pop(0))
    assert H._call("GET", "/x", sleep=slept.append)["ok"] == 1
    assert slept[0] == 7.0 and len(slept) == 2


def test_idempotency_key_reused_on_5xx_and_timeout(keys, monkeypatch):
    keys_seen = []
    seq = [Exception("timeout"), R(502), R(200, {"request_id": "r1", "status": "queued"})]
    def http(m, u, **k):
        keys_seen.append(k["headers"].get("Idempotency-Key")); x = seq.pop(0)
        if isinstance(x, Exception): raise x
        return x
    monkeypatch.setattr(H, "_http", http)
    d = H._call("POST", "/m", {"p": 1}, idem="idem-1", sleep=lambda s: None)
    assert d["request_id"] == "r1" and keys_seen == ["idem-1"] * 3


def test_backoff_schedule():
    s = H.backoff_schedule(8, rnd=lambda: 0.5)
    assert s[0] == 2.0 and s[1] == 3.0 and s[2] == 4.5 and max(s) == 10.0


def _card(keys, monkeypatch, usd="1.50", n=1, member="m1"):
    monkeypatch.setattr(H, "_http", lambda m, u, **k: R(200, {"usd": usd}))
    return H.propose(member, "ad_creative", "image_flare", [f"abstract gradient background {i}" for i in range(n)])


def test_estimate_card_approve_reserve_settle(keys, monkeypatch):
    card = _card(keys, monkeypatch, "1.50", n=2)
    assert card["state"] == "awaiting_approval" and card["estimate_usd"] == 3.0 and card["remaining"]["member"] == 10.0
    posted = []
    def http(m, u, **k):
        if m == "POST": posted.append(k["headers"]["Idempotency-Key"]); return R(200, {"request_id": f"r{len(posted)}", "status": "queued"})
        return R(200, {})
    monkeypatch.setattr(H, "_http", http)
    jobs = H.approve(card["id"], "m1")
    assert len(jobs) == 2 and len(set(posted)) == 2
    assert H.remaining("m1")["member"] == 7.0                               # reserved
    png = b"\x89PNG" + b"0" * 100
    H.complete(jobs[0]["id"], {"status": "completed", "images": [{"url": "https://cdn/x.png"}]}, fetch=lambda u: png, gate=lambda f, k: True)
    H.complete(jobs[1]["id"], {"status": "nsfw"})
    c = H._caps()
    assert c["members"]["m1"] == 1.5 and not c["reserved"]                  # one success settled, the nsfw half released
    assert H.job(jobs[1]["id"])["status"] == "nsfw"
    ev = [json.loads(l)["event"] for l in (keys / "events.jsonl").read_text().splitlines()]
    for e in ("estimate", "reserve", "submit", "complete", "settle", "nsfw_discarded"): assert e in ev


def test_failure_releases_reservation(keys, monkeypatch):
    card = _card(keys, monkeypatch, "2")
    monkeypatch.setattr(H, "_http", lambda m, u, **k: R(403))
    with pytest.raises(H.HFError) as e: H.approve(card["id"], "m1")
    assert e.value.state == "empty_balance" and H.remaining("m1")["member"] == 10.0 and H.state() == "empty_balance"


def test_caps_block_and_owner_raise(keys, monkeypatch):
    card = _card(keys, monkeypatch, "11")
    with pytest.raises(H.OverCap): H.approve(card["id"], "m1")
    H.raise_member_cap("m1", 20, "owner")
    monkeypatch.setattr(H, "_http", lambda m, u, **k: R(200, {"request_id": "r", "status": "queued"}))
    assert H.approve(card["id"], "m1")
    monkeypatch.setenv("OPERATOR_HIGGSFIELD_PLATFORM_CAP_USD", "12")
    c2 = _card(keys, monkeypatch, "5", member="m2")
    with pytest.raises(H.OverCap, match="platform"): H.approve(c2["id"], "m2")


def test_poll_terminal_and_timeout(keys, monkeypatch):
    H._save_job({"id": "j1", "card": "c", "member": "m", "model": "image_flare", "request_id": "r1", "status": "queued", "idem": "i"})
    seq = [R(200, {"status": "queued"}), R(200, {"status": "in_progress"}), R(200, {"status": "failed"})]
    monkeypatch.setattr(H, "_http", lambda *a, **k: seq.pop(0))
    slept = []
    assert H.poll("j1", sleep=slept.append, rnd=lambda: 0.5)["status"] == "failed" and slept == [2.0, 3.0]
    H._save_job({"id": "j2", "card": "c", "member": "m", "model": "image_flare", "request_id": "r2", "status": "queued", "idem": "i"})
    t = [0]
    monkeypatch.setattr(H, "_http", lambda *a, **k: R(200, {"status": "in_progress"}))
    def clock(): t[0] += 100; return t[0]
    j = H.poll("j2", sleep=lambda s: None, clock=clock)
    assert j["status"] == "failed" and "timed out" in j["error"]


def _sign(secret_raw, wid, ts, body):
    sig = base64.b64encode(hmac.new(secret_raw, f"{wid}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    return {"webhook-id": wid, "webhook-timestamp": str(ts), "webhook-signature": f"v1,{sig}"}


def test_webhook_verify_and_dedupe(keys, monkeypatch):
    raw = b"supersecretkey!!"
    secret = "whsec_" + base64.b64encode(raw).decode()
    monkeypatch.setenv("OPERATOR_HIGGSFIELD_WEBHOOK_SECRET", secret)
    body = json.dumps({"request_id": "rw", "status": "failed"}).encode()
    now = int(time.time())
    h = _sign(raw, "msg_1", now, body)
    assert H.verify_webhook(h, body, secret)
    assert not H.verify_webhook({**h, "webhook-signature": "v1,AAAA"}, body, secret)
    assert not H.verify_webhook(_sign(raw, "msg_1", now - 3600, body), body, secret)
    H._save_job({"id": "jw", "card": "c", "member": "m", "model": "image_flare", "request_id": "rw", "status": "queued", "idem": "i"})
    assert H.webhook(h, body) == (200, "ok") and H.job("jw")["status"] == "failed"
    assert H.webhook(h, body) == (200, "duplicate")
    assert H.webhook({**h, "webhook-signature": "v1,bad"}, body)[0] == 401


def test_assets_tenant_scoped_and_labelled(keys, tmp_path):
    a = H.store_asset("m1", b"\x89PNGdata", tenant_dir=tmp_path / "tenantA", gate=lambda f, k: True, model="image_flare", request_id="r")
    assert a["label"] == "AI-generated" and a["proof_eligible"] is False and str(tmp_path / "tenantA") in a["file"]
    assert H.store_asset("m1", b"bad", tenant_dir=tmp_path / "tenantA", gate=lambda f, k: False) is None
    with pytest.raises(ValueError, match="proof"): H.attach_to_proof(a)


# ---- safety ----

@pytest.mark.parametrize("prompt", ["Jeremy Haynes on stage", "a portrait of Joël Mbang", "photo of Elon Musk holding a phone", "in the style of Taylor Swift",
                                    "a testimonial screenshot from a happy client", "revenue dashboard showing $50k", "before and after body transformation",
                                    "our competitor's logo on a billboard", "Sarah Jones smiling at a laptop"])
def test_prompts_refused(keys, prompt):
    assert H.check_prompt(prompt, "m1")[0] is False


def test_likeness_needs_consent(keys):
    assert H.check_prompt("a portrait of me at my desk", "m1")[0] is False
    assert H.check_prompt("abstract background", "m1", reference_faces=[True])[0] is False
    with pytest.raises(ValueError): H.consent_record("m1", "anything", ["/me.jpg"])
    H.consent_record("m1", "my own face and voice for my marketing", ["/me.jpg"])
    assert H.check_prompt("a portrait of me at my desk", "m1") == (True, "")
    assert H.check_prompt("a portrait of me", "m1", reference_faces=[True]) == (True, "")
    assert H.check_prompt("a portrait of me", "m1", reference_faces=[True, None])[0] is False     # unsure face -> refuse
    assert H.check_prompt("Sam Carter speaking on a stage", "m1", member_name="Sam Carter") == (True, "")
    assert H.check_prompt("abstract dark gradient with soft light", "m2") == (True, "")


def test_refused_prompt_never_estimates(keys, monkeypatch):
    monkeypatch.setattr(H, "_http", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network")))
    c = H.propose("m1", "ad", "image_flare", ["revenue dashboard"])
    assert c["state"] == "refused"


# ---- degradation ----

def test_no_key_no_network_and_friendly(nokeys, monkeypatch):
    monkeypatch.setattr(H, "_http", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network")))
    assert H.state() == "needs_key"
    assert H.propose("m1", "hero", "image_flare", ["abstract"]) == {"state": "needs_key", "message": H.MEMBER_FALLBACK}
    f = H.media_or_fallback("m1", "hero", tokens={"mode": "dark"})
    assert f["source"] == "designed" and f["notice"] == H.MEMBER_FALLBACK and "offer" not in f
    assert H.media_or_fallback("m1", "hero", photos=["/me.jpg"])["source"] == "member_photo"


def test_empty_balance_build_still_passes_p6_gate(keys, monkeypatch):
    monkeypatch.setattr(H, "_http", lambda *a, **k: R(403))
    c = H.propose("m1", "hero", "image_flare", ["abstract dark gradient"])
    assert c["state"] == "empty_balance" and c["message"] == H.MEMBER_FALLBACK
    assert H.media_or_fallback("m1", "hero")["owner_state"] == "Higgsfield balance is empty."
    from operator_ai.funnel_engine import engine as EN
    r = EN.build({"niche": "fitness coaching", "brand": "Fitco", "host_name": "Ana Lopez", "outcome": "get stronger",
                  "event": {"start": "2026-12-03T19:00", "tz": "Europe/London", "minutes": 45}}, "t1", disc={"funnels": []}, use_llm=False)
    assert r["gate"]["ok"] and "Higgsfield" not in r["pages"]["register"]
    from operator_ai import ad_design
    assert hasattr(ad_design, "site_colours")                              # in-house studio creatives remain the ad fallback


def test_owner_panel_names_only(keys):
    p = H.owner_panel()
    assert "OPERATOR_HIGGSFIELD_API_KEY" in p["keys_present"] and "ksec" not in json.dumps(p)


def test_http_routes(keys, monkeypatch):
    from tests.test_parity_v3 import client
    pub = client(None)
    r = pub.post("/api/higgsfield/webhook", content=b"{}", headers={"webhook-id": "x", "webhook-timestamp": "1", "webhook-signature": "v1,bad"})
    assert r.status_code == 401
    assert client("student").get("/api/mbang/higgsfield/panel").status_code in (401, 403)
    p = client("owner").get("/api/mbang/higgsfield/panel")
    assert p.status_code == 200 and "keys_present" in p.json() and "ksec" not in p.text


def test_card_isolation(keys, monkeypatch):
    card = _card(keys, monkeypatch, "1", member="m1")
    with pytest.raises(H.HFError) as e: H.approve(card["id"], "m2")                      # another member
    assert e.value.state == "not_found"
    monkeypatch.setattr(H, "_tenant", lambda: "client-b")
    with pytest.raises(H.HFError) as e: H.approve(card["id"], "m1")                      # another workspace
    assert e.value.state == "not_found"
    monkeypatch.setattr(H, "_tenant", lambda: "owner")
    monkeypatch.setattr(H, "_http", lambda m, u, **k: R(200, {"request_id": "r", "status": "queued"}))
    j = H.approve(card["id"], "m1")[0]
    assert H.job_for(j["id"], "m1") and H.job_for(j["id"], "m2") is None
    monkeypatch.setattr(H, "_tenant", lambda: "client-b")
    assert H.job_for(j["id"], "m1") is None
