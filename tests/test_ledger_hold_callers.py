"""A ledger hold reaches every chargeable caller, not just ai_ledger.reserve: text, stream, vision, image, video, Higgsfield, speech in both
directions and voice cloning. Also retries, a hold landing mid-flight, unknown charges and racing threads. Temp ledger, fake keys, fake transports;
any provider request fails the test."""
import threading, types
import pytest
from operator_ai import ai_ledger as L, llm, config
from tests import _spend_fixture as F


@pytest.fixture
def net(tmp_path, monkeypatch):
    """Verified prices, active ledger, verified supplier. Every way out of the box is replaced by a recorder that refuses."""
    F.setup(tmp_path, monkeypatch); F.llm_reachable(monkeypatch); F.verified_supplier(monkeypatch)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    calls = []
    def out(*a, **k): calls.append(a[0] if a else k.get("url")); raise AssertionError("a provider was called during a hold")
    import urllib.request
    from operator_ai.live import net as live_net
    monkeypatch.setattr(llm.httpx, "post", out); monkeypatch.setattr(llm.httpx, "stream", out)
    monkeypatch.setattr(llm.httpx.Client, "post", lambda self, *a, **k: out(*a, **k))
    monkeypatch.setattr(urllib.request, "urlopen", out); monkeypatch.setattr(live_net, "request", out)
    return calls


def _chat(tmp, mp): llm.chat("sys", "hi", max_tokens=50)
def _stream(tmp, mp): list(llm.stream("sys", "hi", max_tokens=50))
def _vision(tmp, mp): llm.vision("sys", "what is this", [(b"AAAA", "image/png")], max_tokens=50)

def _image(tmp, mp):
    from operator_ai import media_providers as M
    mp.setenv("OPERATOR_IMAGE_PROVIDER", "xai"); mp.setattr(M, "_secret", lambda n: F.FAKE_KEY if n == "XAI_API_KEY" else "")
    M.xai_image("a cafe", tmp / "a.png", member="t-a")

def _higgsfield(tmp, mp):
    from operator_ai import media_providers as M
    mp.setattr(M, "credentials", lambda: "DEMO-id:DEMO-secret")
    M.submit("image", {"aspect_ratio": "1:1", "resolution": "2k", "quality": "high", "variant": "flare"}, "a cafe", "idem-1")

def _video(tmp, mp):
    from operator_ai import media_providers as M, media_video as V
    mp.setattr(M, "xai_video_on", lambda: True); mp.setattr(V, "_call", lambda *a, **k: pytest.fail("the video start was called during a hold"))
    V.generate("a cafe", tmp / "a.mp4", seconds=2, member="t-a")

def _stt(tmp, mp):
    from operator_ai import voice
    mp.setattr(voice, "_to_mp3", lambda d, e: d)
    voice.stt(b"\0" * 4000, "audio/mpeg")

def _tts(tmp, mp):
    from operator_ai import voice
    voice.tts("Hello there, this is a test.")

def _video_stt(tmp, mp):
    from operator_ai import video_ads
    f = tmp / "a.mp3"; f.write_bytes(b"\0" * 4000)
    video_ads.xai_words(f)

def _clone(tmp, mp):
    from operator_ai import voice_clone as V
    f = tmp / "sample.wav"; f.write_bytes(b"\0" * 4000)
    mp.setattr(V, "init", lambda: None); mp.setattr(V, "gates", lambda: {"ok": True, "reasons": []}); mp.setattr(V, "_stored_sample", lambda: f)
    mp.setattr(V, "verify_binding", lambda c, d: True)
    mp.setattr(V, "db", types.SimpleNamespace(q=lambda *a, **k: {"username": "own", "sha256": "x"}, audit=lambda *a, **k: None, x=lambda *a, **k: None))
    V.create_on_provider({"username": "own", "role": "owner"}, 1)


CALLERS = [_chat, _stream, _vision, _image, _higgsfield, _video, _stt, _tts, _video_stt, _clone]


@pytest.mark.parametrize("call", CALLERS, ids=[c.__name__.strip("_") for c in CALLERS])
def test_hold_stops_this_caller_before_any_request(net, tmp_path, monkeypatch, call):
    L.hold("DEMO incident")
    before = L.summary()
    with pytest.raises(Exception) as e: call(tmp_path, monkeypatch)
    why = str(getattr(e.value, "detail", "") or e.value)   # members get plain words; the ledger reason rides on .detail
    assert "on hold" in why and "DEMO incident" in why, repr(e.value)                # refused by the hold, not by something else
    assert net == []
    after = L.summary()
    for k in ("reserved_usd", "committed_usd", "unknown_usd"): assert after[k] == before[k], k
    assert not [x for x in L._read_entries() if x["op"] == "reserve"]


def test_demo_tenant_path_cannot_get_round_a_hold(net, tmp_path, monkeypatch):
    L.hold("DEMO incident")
    with llm.demo_proxy():
        with pytest.raises(Exception): _chat(tmp_path, monkeypatch)
    assert net == []


def test_a_hold_placed_during_a_call_stops_its_retry(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch); F.llm_reachable(monkeypatch); F.verified_supplier(monkeypatch)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    calls = []
    def post(*a, **k):
        calls.append(1); L.hold("DEMO placed while the first attempt was out")
        return types.SimpleNamespace(status_code=429, text="slow down", json=lambda: {})
    monkeypatch.setattr(llm.httpx, "post", post)
    with pytest.raises(llm.SpendBlocked) as e: llm.chat("sys", "hi", max_tokens=50)
    assert e.value.code == "on_hold" and calls == [1], "the 429 retry went out under a hold"
    s = L.summary(); assert s["open"] == [] and s["unknown"] == []


def test_an_unknown_charge_stays_held_and_can_be_reconciled_during_a_hold(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch); F.llm_reachable(monkeypatch); F.verified_supplier(monkeypatch)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    def drop(*a, **k): raise llm.httpx.RemoteProtocolError("dropped after sending")
    monkeypatch.setattr(llm.httpx, "post", drop)
    with pytest.raises(llm.LLMError): llm.chat("sys", "hi", max_tokens=50)
    rid = L.summary()["unknown"][0]; L.hold("DEMO audit")
    assert L.summary()["unknown"] == [rid]                                          # a hold neither clears nor forgives it
    with pytest.raises(L.LedgerError): L.release(rid, "make it free")
    L.reconcile(rid, 0.001, "provider usage export row 1 (TEST evidence)")          # the books can still be put right
    s = L.summary(); assert s["unknown"] == [] and s["committed_usd"] == 0.001 and L.hold_state()["active"] and L.verify()["ok"]


def test_no_reservation_lands_after_the_hold_when_threads_race_it(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch); F.verified_supplier(monkeypatch)
    go = threading.Event(); stop = threading.Event(); denied = []
    def worker():
        go.wait()
        while not stop.is_set():
            try: L.reserve("chat", 0.0001, tenant="t", member="m", model=config.LLM_MODEL)
            except L.LedgerHeld as e: denied.append(e.code)
    ts = [threading.Thread(target=worker) for _ in range(4)]
    for t in ts: t.start()
    go.set(); L.hold("DEMO race")
    for _ in range(200):
        if len(denied) >= 8: break
        threading.Event().wait(0.01)
    stop.set()
    for t in ts: t.join(10)
    ops = [e["op"] for e in L._read_entries()]; at = ops.index("hold")
    assert "reserve" not in ops[at + 1:], "a reservation was written after the hold"
    assert denied and set(denied) == {"on_hold"} and L.verify()["ok"]
