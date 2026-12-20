"""Session and wallet isolation. Uses only local workspaces, with no provider traffic."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time

import pytest
from operator_ai import credits, credit_grants, db, jobs, tenancy


def test_credit_display_and_workspace_boundary_in_node():
    script = Path(__file__).resolve().parents[1] / "web/scripts/credit-sessions.test.mjs"
    run = subprocess.run([shutil.which("node") or "node", "--test", str(script)],
                         capture_output=True, text=True, timeout=90)
    assert run.returncode == 0, run.stdout[-1800:] + run.stderr[-300:]
    assert re.search(r"pass 10\b", run.stdout) and re.search(r"fail 0\b", run.stdout)


def test_empty_polls_use_the_thread_handle_and_never_claim_another_workspace(tmp_path, monkeypatch):
    paths = [tmp_path / f"demo-{i}.db" for i in range(2)]
    for path in paths:
        with db.use(path):
            jobs.init()
    db.drop_cached(tmp_path)
    original = db.conn
    opens = []

    def count():
        opens.append(db.path())
        return original()

    monkeypatch.setattr(db, "conn", count)
    try:
        with db.use(paths[0]):
            for _ in range(70):
                assert jobs._claim("idle") is None
            assert opens == [paths[0]]
            own = jobs.enqueue("demo", {}, "same-key")
            db.x("UPDATE jobs SET not_before=? WHERE id=?", (time.time() + 300, own))
            assert jobs._claim("early") is None
            with db.use(paths[1]):
                other = jobs.enqueue("demo", {}, "same-key")
                assert jobs._claim("second")["id"] == other
            assert jobs._claim("first") is None
            assert db.q("SELECT status FROM jobs", one=True)["status"] == "queued"
            db.x("UPDATE jobs SET not_before=0 WHERE id=?", (own,))
            assert jobs._claim("first")["id"] == own
            assert len(opens) == 2
    finally:
        db.drop_cached(tmp_path)


def test_simultaneous_workers_claim_once_and_all_other_threads_observe_it(tmp_path):
    path = tmp_path / "demo-queue.db"
    with db.use(path):
        jobs.init()
        job = jobs.enqueue("demo", {}, "single")
        gate = threading.Barrier(12)

        def worker(i):
            with db.use(path):
                try:
                    gate.wait(timeout=15)
                    return jobs._claim(f"demo-{i}")
                finally:
                    db.drop_cached(tmp_path)

        with ThreadPoolExecutor(12) as pool:
            claims = [res for res in pool.map(worker, range(12)) if res]
        assert len(claims) == 1
        current = db.q("SELECT * FROM jobs WHERE id=?", (job,), one=True)
        assert current["claim"] == claims[0]["claim"] and current["attempts"] == 1
        assert current["worker"] == claims[0]["worker"] and current["status"] == "running"
    db.drop_cached(tmp_path)


def test_job_claim_rolls_back_an_interrupted_statement(tmp_path):
    with db.use(tmp_path / "demo-rollback.db"):
        jobs.init()
        job = jobs.enqueue("demo", {}, "rollback")
        with pytest.raises(RuntimeError):
            with db.locked_statements() as c:
                c.execute("UPDATE jobs SET status='running' WHERE id=?", (job,))
                raise RuntimeError("DEMO interruption")
        assert jobs._claim("after")["attempts"] == 1
    db.drop_cached(tmp_path)


@pytest.mark.parametrize("remaining,topup,unlimited,expected", [
    (100, 0, False, ""), (10, 0, False, ""), (9.99, 0, False, "low"),
    (0, 0, False, "out"), (0, 20, False, ""), (0, 0, True, ""),
    (0.004, 0, False, "out"), (0.0051, 0, False, "low"),
])
def test_banner_uses_spendable_balance_without_statement_or_history(
        monkeypatch, remaining, topup, unlimited, expected):
    wallet = dict(allowance=100, allowance_left=remaining, topup_left=topup)
    monkeypatch.setattr(credits, "_STATE_CACHE", {})
    monkeypatch.setattr(credits, "_charged", lambda: True)
    monkeypatch.setattr(credits, "is_vip", lambda: unlimited)
    monkeypatch.setattr(credits, "_wallet", lambda: wallet)
    monkeypatch.setattr(credits, "config", lambda: {"low_pct": 0.10})
    monkeypatch.setattr(credits, "balance", lambda: pytest.fail("banner read entire statement"))
    assert credits.state() == expected


def test_display_plan_is_used_only_for_copy(monkeypatch):
    from operator_ai import api_credits, whop_billing
    monkeypatch.setattr(whop_billing, "provider", lambda: "commas")
    monkeypatch.setattr(whop_billing, "pack_view", lambda: [])
    monkeypatch.setattr(credits, "paid_open", lambda: False)
    monkeypatch.setattr(credits, "_wallet", lambda: pytest.fail("statement must not reopen a wallet for a label"))
    member = api_credits._build_needs({"plan": "membership", "available": 0})
    assert set(member) == {"funnel_build", "webinar_build"}
    assert all("refreshes" in line and "open soon" not in line for line in member.values())
    assert credits.out_button(plan="membership")["label"] == "See your credits"
    assert credits.out_button(plan="free")["label"] == "Join the paid-plan list"


def test_grant_readiness_detects_incomplete_and_replaced_registries(tmp_path, monkeypatch):
    monkeypatch.setattr(tenancy.config, "DATA_DIR", tmp_path)
    tenancy.reg_exec("CREATE TABLE credit_grants (id INTEGER PRIMARY KEY)", write=True)
    credit_grants.init()
    assert tenancy.reg_exec("SELECT 1 FROM pragma_table_info('credit_grants') WHERE name='recurrence'")
    tenancy.reg_exec("DROP TABLE credit_grant_cycles", write=True)
    credit_grants.init()
    assert tenancy.reg_exec("SELECT 1 FROM sqlite_master WHERE type='table' AND name='credit_grant_cycles'")
    original = credit_grants._reg
    calls = []

    def record(sql, *args, **kwargs):
        calls.append(sql.split()[0])
        return original(sql, *args, **kwargs)

    monkeypatch.setattr(credit_grants, "_reg", record)
    credit_grants.init()
    assert calls == ["SELECT"]
    monkeypatch.setattr(tenancy.config, "DATA_DIR", tmp_path / "other")
    credit_grants.init()
    assert "CREATE" in calls
    assert tenancy.reg_exec("SELECT 1 FROM pragma_table_info('credit_grants') WHERE name='recurrence'")


def test_sanitizer_reuses_only_same_response_and_respects_member_fields(monkeypatch):
    from operator_ai import member_surface as surface, voice_net, whitelabel
    original = surface.text
    calls = []

    def count(raw, protect):
        calls.append(raw)
        return original(raw, protect)

    monkeypatch.setattr(surface, "text", count)
    raw = "MOCK"
    payload = [{"name": raw, "notice": raw} for _ in range(150)]
    first = surface.clean(payload, protect=[raw])
    assert all(item == {"name": raw, "notice": raw} for item in first)
    assert len(calls) == 1
    second = surface.clean(payload)
    assert all(item == {"name": raw, "notice": original(raw)} for item in second)
    assert raw != original(raw)
    assert len(calls) == 2
    text = "I'm powered by Claude."
    messages = [{"role": role, "text": text, "url": text}
                for role in ["user", "assistant", "user", "assistant"]]
    for transform in (whitelabel.obj, voice_net.clean_obj):
        cleaned = transform(messages)
        assert cleaned[0]["text"] == cleaned[2]["text"] == text
        assert cleaned[1]["text"] == cleaned[3]["text"] != text
        assert all(item["url"] == text for item in cleaned)
        credit = "I'm powered by Anthropic’s Claude Sonnet."
        assert transform({"text": credit})["text"] == "I'm powered by AI."
        discussion = "Use Claude to write your ads."
        assert transform({"text": discussion})["text"] == discussion


def test_two_simultaneous_member_responses_keep_their_bound_workspace(monkeypatch):
    import asyncio
    import json
    from operator_ai import app, member_surface

    gate = threading.Barrier(2)
    protected = "Grok DEMO Ceramics"

    def own_values():
        return {protected} if tenancy.current()["id"] == "demo-one" else set()

    monkeypatch.setattr(member_surface, "own_values", own_values)
    monkeypatch.setattr(tenancy, "is_programme", lambda: False)
    payload = json.dumps({"notice": protected, "message": "I'm powered by Claude."}).encode()

    def process():
        gate.wait(timeout=15)
        body = member_surface._body(payload, payload.decode(), "application/json", True)
        return app._member_body(body)

    async def read(tid):
        with tenancy.use({"id": tid, "kind": "client", "status": "active"}):
            return json.loads(await asyncio.to_thread(process))

    async def run():
        return await asyncio.gather(read("demo-one"), read("demo-two"))

    a, b = asyncio.run(run())
    assert a["notice"] == protected
    assert b["notice"] != protected
    assert "Claude" not in a["message"] and a["message"] == b["message"]
