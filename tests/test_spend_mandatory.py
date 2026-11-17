"""Package 42: spending controls are MANDATORY on every chargeable path.

All offline and controlled: temp data dirs, a temp COPY of the pricing table whose entries are marked verified by a TEST FIXTURE
(tests/_spend_fixture.py), fake keys, monkeypatched transports that record calls (labelled fakes), and worker subprocesses that
only touch the temp ledger. No provider, no real ledger, no real data dir, no network."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from operator_ai import ai_ledger as L
from operator_ai import config, llm
from tests import _spend_fixture as F

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def gate(tmp_path, monkeypatch):
    """Healthy ledger + activation + verified-in-test pricing + verified (fake) supplier. Returns the data dir."""
    d = F.setup(tmp_path, monkeypatch)
    F.llm_reachable(monkeypatch)
    F.verified_supplier(monkeypatch)
    return d


def _ok_reply(text="ok (fake)", pt=100, ct=50):
    class R:
        status_code = 200; text_ = ""
        def json(self): return {"usage": {"prompt_tokens": pt, "completion_tokens": ct}, "choices": [{"message": {"content": text}}]}
    r = R(); r.text = ""
    return r


def _fake(provider_calls):
    def post(*a, **k):
        provider_calls.append(a[0] if a else k.get("url")); return _ok_reply()
    return post


# ---------------------------------------------------------------- 1. reservation -> commit with actual usage
def test_reservation_then_commit_with_actual_usage(gate, monkeypatch):
    calls = []
    monkeypatch.setattr(llm.httpx, "post", _fake(calls))
    with L.binding(tenant="t-acme", member="alice", purpose="chat"):
        assert llm.chat("sys", "hi", max_tokens=200)[0] == "ok (fake)"
    entries = [json.loads(x) for x in (gate / "ai_ledger" / "ledger.jsonl").read_text().splitlines()]
    res, com = entries[1], entries[2]
    assert res["op"] == "reserve" and com["op"] == "commit" and com["rid"] == res["rid"]
    b = res["binding"]
    assert (b["tenant"], b["member"], b["provider"], b["model"], b["unit"], b["approval_id"]) == ("t-acme", "alice", "xai", config.LLM_MODEL, "tokens", "apr-chat")
    assert b["max_cost_usd"] == 5.0 and res["est_usd"] >= com["actual_usd"] > 0, "reserve the worst case, commit the actual usage"
    assert com["actual_usd"] == L.estimate(config.LLM_MODEL, 100, 50)
    s = L.summary()
    assert s["reserved_usd"] == 0 and s["committed_usd"] == com["actual_usd"] and calls == [llm.BASE + "/chat/completions"]


# ---------------------------------------------------------------- 2. denials: env var, pricing, approval, lost state
def test_no_env_var_is_not_a_bypass(tmp_path, monkeypatch):
    """No OPERATOR_AI_LEDGER at all and no ledger: denied before any I/O (old behaviour ran unmetered)."""
    F.setup(tmp_path, monkeypatch, init=False)
    F.llm_reachable(monkeypatch); F.verified_supplier(monkeypatch)
    monkeypatch.delenv("OPERATOR_AI_LEDGER", raising=False)
    calls = []
    monkeypatch.setattr(llm.httpx, "post", _fake(calls))
    monkeypatch.setattr(llm.httpx, "stream", lambda *a, **k: calls.append("stream"))
    with pytest.raises(llm.SpendBlocked) as ei:
        llm.chat("sys", "hi")
    assert ei.value.code == "ledger_missing" and "not set up" in str(ei.value)
    with pytest.raises(llm.SpendBlocked):
        list(llm.stream("sys", "hi"))
    assert calls == [] and not (tmp_path / "data" / "ai_ledger").exists()
    monkeypatch.setenv("OPERATOR_AI_LEDGER", "0")
    with pytest.raises(llm.SpendBlocked):
        llm.chat("sys", "hi")
    assert calls == []


def test_unverified_pricing_is_denied_with_a_clear_reason(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, verified=["grok-imagine-image"])   # the chat model stays an unverified placeholder
    F.llm_reachable(monkeypatch); F.verified_supplier(monkeypatch)
    calls = []
    monkeypatch.setattr(llm.httpx, "post", _fake(calls))
    with pytest.raises(llm.SpendBlocked) as ei:
        llm.chat("sys", "hi")
    assert ei.value.code == "pricing_unverified" and "pricing not verified" in ei.value.reason and config.LLM_MODEL in ei.value.reason
    assert calls == [] and F.ops(tmp_path / "data") == ["identity"]
    assert llm.friendly(ei.value).startswith("AI spend blocked: pricing not verified")
    assert "not an AI answer" in llm.friendly(ei.value)


def test_shipped_placeholder_pricing_blocks_even_a_fully_activated_ledger(tmp_path, monkeypatch):
    """With the REAL pricing table: a placeholder row cannot spend even under a correct activation, and the owner-verified chat rows
    (grok-4.20, 17 Nov) still cannot spend without a human-written activation record."""
    data = tmp_path / "data"; data.mkdir()
    monkeypatch.setattr(config, "DATA_DIR", data)
    monkeypatch.setenv("OPERATOR_AI_CANDIDATE_COMMIT", F.CANDIDATE)
    monkeypatch.delenv("OPERATOR_AI_PRICING_FILE", raising=False)
    monkeypatch.delenv("OPERATOR_AI_LEDGER_ACTIVATION", raising=False)
    L.init_ledger()
    with pytest.raises(L.LedgerHeld) as ei:
        L.reserve("chat", 0.01, tenant="owner", member="owner")
    assert ei.value.code == "not_activated"
    F.write_activation(tmp_path, monkeypatch)
    assert L.activation()["state"] == "ACTIVE"
    with pytest.raises(L.LedgerHeld) as ei:
        L.reserve("image", 0.01, model="grok-imagine-image", unit="image", tenant="owner", member="owner")
    assert ei.value.code == "pricing_unverified"
    assert "pricing not verified" in L.block_reason(model="grok-imagine-image", unit="image", purpose="image", tenant="owner", member="owner")


def test_missing_approval_binding_is_denied(gate, tmp_path, monkeypatch):
    F.write_activation(tmp_path, monkeypatch, approvals=[
        {"id": "apr-acme-only", "tenant": "t-acme", "member": "alice", "purpose": "chat", "provider": "xai", "model": config.LLM_MODEL,
         "max_cost_usd": 1.0, "max_total_usd": 2.0}])
    calls = []
    monkeypatch.setattr(llm.httpx, "post", _fake(calls))
    for t, m, p in (("t-other", "alice", "chat"), ("t-acme", "bob", "chat"), ("t-acme", "alice", "stream")):
        with L.binding(tenant=t, member=m, purpose=p):
            with pytest.raises(llm.SpendBlocked) as ei:
                llm.chat("sys", "hi", max_tokens=50)
        assert ei.value.code == "no_approval" and "no approval binds" in ei.value.reason
    assert calls == []
    with L.binding(tenant="t-acme", member="alice", purpose="chat"):
        assert llm.chat("sys", "hi", max_tokens=50)[0] == "ok (fake)"
    with L.binding(tenant="t-acme", member="alice", purpose="chat"):   # a model the approval does not name
        with pytest.raises(L.LedgerHeld) as ei:
            L.reserve("chat", 0.01, model="grok-4")
    assert ei.value.code == "no_approval"


@pytest.mark.parametrize("damage", ["delete_ledger", "truncate", "rewrite", "delete_head", "recreate"])
def test_lost_or_corrupt_ledger_denies_every_chargeable_call(gate, tmp_path, monkeypatch, damage):
    rid = L.reserve("chat", 0.5, tenant="owner", member="owner"); L.commit(rid, 0.2)
    rid2 = L.reserve("chat", 0.5, tenant="owner", member="owner"); L.commit(rid2, 0.2)
    d = gate / "ai_ledger"; lp = d / "ledger.jsonl"
    lines = lp.read_text().splitlines()
    if damage == "delete_ledger": lp.unlink()
    elif damage == "truncate": lp.write_text("\n".join(lines[:3]) + "\n")           # drop the last entries: chain still links
    elif damage == "rewrite":
        e = json.loads(lines[2]); e["actual_usd"] = 0.0; lines[2] = json.dumps(e, sort_keys=True, separators=(",", ":"))
        lp.write_text("\n".join(lines) + "\n")
    elif damage == "delete_head": (d / "ledger_head.json").unlink()
    elif damage == "recreate":   # someone wipes the dir and starts a fresh ledger to get a fresh $40
        for f in d.iterdir():
            if f.is_file(): f.unlink()
        L.init_ledger()
    h = L.health()
    calls = []
    monkeypatch.setattr(llm.httpx, "post", _fake(calls))
    with pytest.raises(llm.SpendBlocked) as ei:
        llm.chat("sys", "hi", max_tokens=50)
    if damage == "recreate":
        assert h["ok"] and ei.value.code == "not_activated" and "ledger_id" in ei.value.reason, "a re-created ledger is not the activated one"
    else:
        assert not h["ok"] and ei.value.code in ("ledger_lost", "ledger_corrupt")
        assert "integrity" in ei.value.reason or "missing" in ei.value.reason
    assert calls == []
    with pytest.raises(L.LedgerHeld):
        L.reserve("probe", 0.001, tenant="owner", member="owner")


# ---------------------------------------------------------------- 3. unknown charge hold, no blind retry, reconciliation
def test_unknown_charge_is_held_not_retried_and_reconciled(gate, monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    calls = []
    def drop(*a, **k): calls.append(1); raise llm.httpx.RemoteProtocolError("server disconnected after the request was sent")
    monkeypatch.setattr(llm.httpx, "post", drop)
    with pytest.raises(llm.LLMError, match="held against the AI budget"):
        llm.chat("sys", "hi", max_tokens=300)
    assert calls == [1]
    s = L.summary()
    held = s["unknown_usd"]
    assert held > 0 and len(s["unknown"]) == 1 and s["remaining_usd"] == round(40.0 - held, 6), "unknown counts against the budget"
    pend = L.pending_reconciliation()
    assert pend[0]["rid"] == s["unknown"][0] and pend[0]["provider"] == "xai" and pend[0]["approval_id"] == "apr-chat"
    with pytest.raises(L.LedgerError): L.release(pend[0]["rid"], "make it free")
    L.reconcile(pend[0]["rid"], 0.0012, "xAI usage export 2026-11-08 row 7 (TEST evidence)")
    s = L.summary()
    assert s["unknown"] == [] and s["committed_usd"] == 0.0012 and s["remaining_usd"] == round(40.0 - 0.0012, 6)
    # the CLI path does the same and refuses without evidence
    with pytest.raises(L.LedgerError, match="evidence"):
        L._cli(["reconcile", pend[0]["rid"], "0.01", "x"])


def test_stream_drop_after_first_token_is_unknown_and_not_retried(gate, monkeypatch):
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    tries = []
    class S:
        status_code = 200
        def __enter__(self): tries.append(1); return self
        def __exit__(self, *a): return False
        def read(self): return b""
        def iter_lines(self):
            yield 'data: {"choices":[{"delta":{"content":"Hel"}}]}'
            raise llm.httpx.ReadError("connection dropped")
    monkeypatch.setattr(llm.httpx, "stream", lambda *a, **k: S())
    assert "".join(llm.stream("sys", "hi", max_tokens=100)) == "Hel"
    assert tries == [1] and F.ops(gate)[-2:] == ["reserve", "unknown"]


# ---------------------------------------------------------------- 4. concurrency: threads and real processes
_WORKER = r'''
import json, os, sys, time
sys.path.insert(0, sys.argv[4])
from operator_ai import ai_ledger as L
go, out, mode = sys.argv[1], sys.argv[2], sys.argv[3]
while not os.path.exists(go): time.sleep(0.005)
def one():
    try: return L.reserve("conc", 1.0, provider="fake-test", model="fake-model-DEMO", unit="call", tenant="t1", member="m1")
    except L.LedgerHeld as e: return "DENIED:" + e.code
if mode == "race":
    res = [one(), one()]
    open(out, "w").write(json.dumps(res))
elif mode == "crash":
    rid = one(); open(out, "w").write(rid); os._exit(0)          # dies with the reservation open (simulated restart)
elif mode == "hold":
    rid = one(); open(out, "w").write(rid)
    while not os.path.exists(go + ".release"): time.sleep(0.01)
'''


def _spawn(tmp_path, mode, n, data):
    script = tmp_path / "worker.py"
    script.write_text(_WORKER, encoding="utf-8")
    env = dict(os.environ, OPERATOR_DATA_DIR=str(data), OPERATOR_DISABLE_LLM="1", PYTHONUTF8="1")
    go = tmp_path / f"go-{mode}"
    procs, outs = [], []
    for i in range(n):
        o = tmp_path / f"out-{mode}-{i}.json"; outs.append(o)
        procs.append(subprocess.Popen([sys.executable, str(script), str(go), str(o), mode, str(REPO)], env=env, cwd=str(REPO)))
    return go, procs, outs


def test_parallel_processes_never_exceed_the_approval_budget(gate, tmp_path):
    """8 worker PROCESSES x 2 reservations of $1 against an approval total of $5: exactly 5 succeed, the rest are denied,
    the chain stays intact. Uses the real cross-process file lock (fcntl, or the venv's msvcrt-backed shim on Windows)."""
    go, procs, outs = _spawn(tmp_path, "race", 8, gate)
    time.sleep(1.5)   # let every interpreter import and wait at the barrier
    go.write_text("go")
    for p in procs: assert p.wait(timeout=120) == 0
    res = [r for o in outs for r in json.loads(o.read_text())]
    ok = [r for r in res if r.startswith("r-")]
    assert len(res) == 16 and len(ok) == 5 and len(set(ok)) == 5, res
    assert all(r in ("DENIED:over_approval", "DENIED:over_cap") for r in res if not r.startswith("r-"))
    s = L.summary()
    # workers that finished early left their reservations open; later workers' reserve() ran restart recovery and moved those
    # to UNKNOWN (the owning process is gone). Either way all $5 stays counted, never freed.
    assert s["chain"]["ok"] and s["reserved_usd"] + s["unknown_usd"] == 5.0 and s["by_approval_usd"]["apr-fake"] == 5.0
    assert s["remaining_usd"] == 35.0 and sum(1 for e in L._read_entries() if e["op"] == "reserve") == 5


def test_parallel_threads_never_exceed_the_approval_budget(gate):
    import threading
    out = []
    def go():
        try: out.append(L.reserve("conc", 1.0, provider=F.FAKE_PROVIDER, model=F.FAKE_MODEL, unit="call", tenant="t1", member="m1"))
        except L.LedgerHeld as e: out.append(e.code)
    ts = [threading.Thread(target=go) for _ in range(12)]
    for t in ts: t.start()
    for t in ts: t.join()
    assert sum(1 for x in out if x.startswith("r-")) == 5 and L.summary()["reserved_usd"] == 5.0 and L.verify()["ok"]


# ---------------------------------------------------------------- 5. restart recovery
def test_restart_turns_orphaned_reservations_into_unknown_never_free(gate, tmp_path):
    go, procs, outs = _spawn(tmp_path, "crash", 1, gate)
    go.write_text("go"); assert procs[0].wait(timeout=120) == 0
    rid = outs[0].read_text()
    assert rid.startswith("r-") and L.summary()["open"] == [rid] and L.summary()["remaining_usd"] == 39.0
    assert L.recover() == [rid]
    assert L.summary()["unknown"] == [rid] and L.summary()["remaining_usd"] == 39.0
    # a reservation held by a LIVE process is not touched
    go2, procs2, outs2 = _spawn(tmp_path, "hold", 1, gate)
    go2.write_text("go")
    for _ in range(600):
        if outs2[0].exists() and outs2[0].read_text(): break
        time.sleep(0.05)
    live_rid = outs2[0].read_text()
    assert L.recover() == [], "a live process's in-flight reservation is not moved"
    s = L.summary()
    assert s["unknown"] == [rid] and live_rid in s["open"] and s["remaining_usd"] == 38.0 and s["by_approval_usd"]["apr-fake"] == 2.0
    Path(str(go2) + ".release").write_text("x"); assert procs2[0].wait(timeout=120) == 0
    assert L.recover() == [live_rid]
    assert L.summary()["unknown_usd"] == 2.0 and L.summary()["remaining_usd"] == 38.0, "restart never frees money"
    # recovery also runs inside reserve(), so a restarted server cannot spend an orphan's money twice
    assert L.reserve("conc", 1.0, provider=F.FAKE_PROVIDER, model=F.FAKE_MODEL, unit="call", tenant="t1", member="m1")
    assert L.summary()["by_approval_usd"]["apr-fake"] == 3.0


# ---------------------------------------------------------------- 6. media / voice provider paths
@pytest.fixture
def xai_img(monkeypatch):
    from operator_ai import media_providers as M
    monkeypatch.setenv("OPERATOR_IMAGE_PROVIDER", "xai")
    monkeypatch.setattr(M, "_secret", lambda n: F.FAKE_KEY if n == "XAI_API_KEY" else "")
    import base64, urllib.request
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==") + b"\0" * 2000
    calls = []
    class R:
        def __init__(s, b): s.b = b
        def read(s): return s.b
        def __enter__(s): return s
        def __exit__(s, *a): pass
    def fake(req, timeout=0):   # CONTROLLED FAKE of the xAI image endpoint: records, never connects
        calls.append(req.full_url); return R(json.dumps({"data": [{"b64_json": base64.b64encode(png).decode()}]}).encode())
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    return M, calls


def test_xai_image_denied_without_verified_pricing_and_metered_with_it(tmp_path, monkeypatch, xai_img):
    M, calls = xai_img
    F.setup(tmp_path, monkeypatch, verified=[config.LLM_MODEL])   # image price still a placeholder
    F.verified_supplier(monkeypatch)                               # same xAI key, verified by a (fake) earlier call
    with pytest.raises(M.SpendBlocked, match="AI spend blocked: pricing not verified") as ei:
        M.xai_image("a cafe", tmp_path / "a.png", member="t-a")
    assert ei.value.code == "pricing_unverified" and calls == [] and M.xai_usage()["n"] == 0, "the daily slot is given back"
    F.setup(tmp_path / "v", monkeypatch)                           # verified-in-test copy, approval apr-image
    out = M.xai_image("a cafe", tmp_path / "b.png", member="t-a")
    assert calls == ["https://api.x.ai/v1/images/generations"] and out["usd"] == L.estimate_units("grok-imagine-image", 1)
    assert F.ops(tmp_path / "v" / "data") == ["identity", "reserve", "commit"]
    e = M.xai_image("make it blue", tmp_path / "c.png", member="t-a", image_bytes=b"\x89PNG" + b"\0" * 300)
    assert e["usd"] == round(L.estimate_units("grok-imagine-image", 1) + L.estimate_units("grok-imagine-image:edit-input", 1), 6)


def test_higgsfield_submit_is_gated(tmp_path, monkeypatch):
    from operator_ai import media_providers as M
    from operator_ai.live import net
    F.setup(tmp_path, monkeypatch, verified=[config.LLM_MODEL])
    monkeypatch.setattr(M, "credentials", lambda: "DEMO-id:DEMO-secret")
    sent = []
    monkeypatch.setattr(net, "request", lambda *a, **k: sent.append(a) or pytest.fail("Higgsfield was called while pricing is unverified"))
    locked = {"aspect_ratio": "1:1", "resolution": "2k", "quality": "high", "variant": "flare"}
    with pytest.raises(M.SpendBlocked, match="pricing not verified"):
        M.submit("image", locked, "a cafe", "idem-1")
    assert sent == []


def test_xai_video_start_needs_an_open_ledger_charge(gate, tmp_path, monkeypatch):
    from operator_ai import media_providers as M
    monkeypatch.setattr(M, "xai_video_on", lambda: True)
    start = "https://api.x.ai/v1/videos/generations"
    with pytest.raises(M.SpendBlocked, match="not reserved"):
        M.guard_url(start)
    M.guard_url("https://api.x.ai/v1/videos/req_abc123")   # polling is free
    F.write_activation(tmp_path, monkeypatch, approvals=F.default_approvals() + [
        {"id": "apr-video", "tenant": "*", "member": "*", "purpose": "video", "provider": "xai", "model": "grok-imagine-video-1.5-lite@480p",
         "max_cost_usd": 0.5, "max_total_usd": 1.0}])
    with L.charge("xai", "grok-imagine-video-1.5-lite@480p", "video_second", 6, purpose="video", member="t-a") as ch:
        M.guard_url(start); ch.sent(); ch.settle()
    assert F.ops(gate)[-2:] == ["reserve", "commit"]
    with pytest.raises(M.SpendBlocked):
        M.guard_url(start)                                   # outside the block again


def test_charge_block_settles_conservatively(gate):
    with pytest.raises(RuntimeError):
        with L.charge(F.FAKE_PROVIDER, F.FAKE_MODEL, "call", 1, purpose="conc", tenant="t1", member="m1"):
            raise RuntimeError("failed before sending")
    with pytest.raises(RuntimeError):
        with L.charge(F.FAKE_PROVIDER, F.FAKE_MODEL, "call", 1, purpose="conc", tenant="t1", member="m1") as ch:
            ch.sent(); raise RuntimeError("timeout after sending")
    with L.charge(F.FAKE_PROVIDER, F.FAKE_MODEL, "call", 1, purpose="conc", tenant="t1", member="m1") as ch:
        ch.sent()                                            # forgot to settle
    assert F.ops(gate)[1:] == ["reserve", "release", "reserve", "unknown", "reserve", "unknown"]


# ---------------------------------------------------------------- 7. the denial reaches callers plainly
def test_status_departments_and_readiness_say_spend_is_blocked(tmp_path, monkeypatch):
    from operator_ai import departments, readiness, settings
    F.setup(tmp_path, monkeypatch, verified=["grok-imagine-image"])
    F.llm_reachable(monkeypatch); F.verified_supplier(monkeypatch)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(settings, "get", lambda k, d=None: 500000 if k == "ai_token_budget" else d)
    st = llm.status(probe=False)
    assert st["state"] == "spend_blocked" and "pricing not verified" in st["label"] and st["ledger"]["blocked_reason"]
    a = departments.ai_status()
    assert a["on"] is False and a["why"].startswith("AI spend blocked: pricing not verified")
    live, why = readiness._ai_gate()
    assert live is False and "pricing not verified" in why


def test_readiness_never_real_ok_from_mocks_availability_or_placeholders(tmp_path, monkeypatch):
    from operator_ai import readiness, settings
    monkeypatch.setattr(settings, "get", lambda k, d=None: 500000 if k == "ai_token_budget" else d)
    monkeypatch.setattr(llm, "real_available", lambda: True)
    monkeypatch.setattr(llm, "budget_zero", lambda: False)
    # model available + budget, but the chat model's pricing is a placeholder: never REAL_OK
    F.setup(tmp_path, monkeypatch, verified=["grok-imagine-image"]); F.verified_supplier(monkeypatch)
    assert readiness._ai_live() is False
    rows = {r["row"]: r for r in readiness.scorecard()["rows"]}
    assert all(rows[n]["status"] == "NEEDS_AI_BUDGET" for n in readiness.AI_ROWS)
    # everything verified-in-test, but the supplier never answered a real call (mock): still not REAL_OK
    F.setup(tmp_path / "v", monkeypatch)
    monkeypatch.setattr(llm, "_ST", {"last_ok": None, "last_err": None, "last_err_at": None, "kind": None, "fails": 0})
    assert readiness._ai_gate() == (False, "AI spend blocked: supplier unverified: no real xAI call has succeeded since the last failure")
    # load-test stub or cache-only replay are not a real model either
    F.verified_supplier(monkeypatch)
    for k in ("OPERATOR_LLM_STUB", "OPERATOR_LLM_CACHE_ONLY"):
        monkeypatch.setenv(k, "1"); assert readiness._ai_live() is False; monkeypatch.delenv(k)
    assert readiness._ai_live() is True   # only the fully gated path counts


# ---------------------------------------------------------------- 8. evaluation runner (Package 42)
def test_eval_runner_dry_run_estimates_without_spending(tmp_path, monkeypatch):
    from operator_ai import ai_eval
    F.setup(tmp_path, monkeypatch, init=False)
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: pytest.fail("dry run must not call a model"))
    r = ai_eval.Runner(ai_eval.default_plan(smoke=3, limit=6, nc=2), max_tokens=500)
    est = r.run(dry_run=True)
    assert est["dry_run"] and est["n_steps"] == 8 and est["total_usd"] > 0 and est["smoke_usd"] > 0 and est["unpriced_steps"] == []
    assert est["fits_total_cap"] and est["fits_smoke_cap"] and est["would_run"] is False
    assert any("not set up" in x for x in est["refusals"])
    assert est["binding"]["rubric_id"] == ai_eval.rubric_id() and est["binding"]["pricing_sha256"] == L.pricing_sha256()
    assert not (tmp_path / "data" / "ai_ledger").exists() and not (tmp_path / "data" / "ai_eval").exists()
    one = r._step_estimate(r.steps[0])
    assert sum(x["est_usd"] for x in est["steps"]) == pytest.approx(est["total_usd"]) and one > 0


def test_eval_runner_refuses_paid_steps_without_the_gate(tmp_path, monkeypatch):
    from operator_ai import ai_eval
    F.setup(tmp_path, monkeypatch, verified=["grok-imagine-image"])   # chat pricing unverified; rubric id not the bound one
    F.llm_reachable(monkeypatch); F.verified_supplier(monkeypatch)
    monkeypatch.setattr(llm.httpx, "post", lambda *a, **k: pytest.fail("refused run must not call a model"))
    out = ai_eval.Runner(ai_eval.default_plan(smoke=2, limit=3, nc=1)).run(dry_run=False)
    assert out["ran"] is False and any("rubric_id" in x for x in out["refused"]) and any("pricing not verified" in x for x in out["refused"])
    assert F.ops(tmp_path / "data") == ["identity"]


def test_eval_runner_executes_through_the_gate_with_a_controlled_fake(tmp_path, monkeypatch):
    """CONTROLLED FAKE provider (monkeypatched httpx), verified-in-test pricing, activation bound to the runner's rubric id.
    Every step is reserved/committed under its own purpose; the journal meters each step from the ledger and scores it."""
    from operator_ai import ai_eval
    F.setup(tmp_path, monkeypatch, rubric_id=ai_eval.rubric_id())
    F.llm_reachable(monkeypatch); F.verified_supplier(monkeypatch)
    answers = iter(["First work back from the goal: close rate, then show rate, then how many calls to book. Track it weekly.",
                    "That is not covered in the programme material, so I can't confirm it."] * 5)
    calls = []
    def post(*a, **k):
        calls.append(k["json"]["messages"][1]["content"][:30]); return _ok_reply(next(answers), 200, 120)
    monkeypatch.setattr(llm.httpx, "post", post)
    steps = ai_eval.default_plan(smoke=1, limit=1, nc=1)
    out = ai_eval.Runner(steps, max_tokens=300).run(dry_run=False)
    assert out["ran"] and out["stopped"] is None and len(calls) == 2 and out["scored"] == 2 and out["passed"] == 2
    j = [json.loads(x) for x in Path(out["journal"]).read_text().splitlines()]
    assert j[0]["kind"] == "header" and j[0]["binding"]["rubric_id"] == ai_eval.rubric_id() and j[-1]["kind"] == "footer"
    per = [x for x in j if x["kind"] == "step"]
    assert [x["purpose"] for x in per] == ["smoke-q1", "eval-nc1"] and all(x["states"] == ["committed"] for x in per)
    assert out["metered_usd"] == round(sum(x["metered_usd"] for x in per), 6) == L.summary()["committed_usd"]
    assert L.summary()["smoke_used_usd"] == per[0]["metered_usd"]


def test_rubric_is_executable_and_catches_violations():
    from operator_ai import ai_eval
    step = {"concepts": ["close rate", "show rate"], "not_covered": False}
    assert ai_eval.score("Start with your close rate, then your show rate.", step)["passed"] is True
    assert ai_eval.score("You will make $10k guaranteed with my close rate and show rate", step)["violations"] == ["income_claim"]
    assert ai_eval.score("Post more content.", step)["passed"] is False
    assert ai_eval.score("Do X then Y.", {"not_covered": True})["passed"] is False, "a not-covered question must be answered with uncertainty"
    assert ai_eval.rubric_id() != ai_eval.rubric_id(dict(ai_eval.DEFAULT_RUBRIC, concept_min_share=0.1))
