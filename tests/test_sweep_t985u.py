"""Sweep t985u, Part A (owner pass). All local: temp data dir, no network.

A16 sign-in limiter: the owner got "Too many sign-in attempts" on a browser's very first try. The lock is now on the address + account
pair first; the account-wide and address-wide limits stay as ceilings so guessing is still capped.
A14 the branded 404 / 500 / unavailable pages use the dark site theme."""
import pytest

from operator_ai import auth


@pytest.fixture(autouse=True)
def _clean():
    auth._FAILS.clear()
    yield
    auth._FAILS.clear()


# ---------------------------------------------------------------- A16
def test_a_first_try_is_never_refused_because_someone_else_missed_eight_times():
    """Monitoring, a script or a stranger missing 8 times for the owner's name from another address."""
    for _ in range(auth.FAIL_LIMIT_USER): auth.note_failure("203.0.113.5", "owner@shop.example")
    assert auth.throttled("203.0.113.5", "owner@shop.example") > 0       # that address + account pair waits
    assert auth.throttled("198.51.100.1", "owner@shop.example") == 0     # the owner's first try on a new browser goes ahead


def test_under_pressure_a_new_address_gets_two_tries_not_eight():
    for i in range(auth.FAIL_LIMIT_USER): auth.note_failure(f"203.0.113.{i}", "m@shop.example")
    ip = "198.51.100.2"
    assert auth.throttled(ip, "m@shop.example") == 0
    auth.note_failure(ip, "m@shop.example"); assert auth.throttled(ip, "m@shop.example") == 0
    auth.note_failure(ip, "m@shop.example"); assert auth.throttled(ip, "m@shop.example") > 0
    assert auth.FAIL_SOFT_PAIR == 2


def test_guessing_spread_over_many_addresses_is_still_capped_per_account():
    """Brute force: however many addresses, one account takes at most FAIL_HARD_USER misses per window from devices it does not know."""
    n = 0
    for i in range(500):
        ip = f"10.{i // 250}.{i % 250}.7"
        while not auth.throttled(ip, "target@shop.example") and n < 1000:
            auth.note_failure(ip, "target@shop.example"); n += 1
    assert n == auth.FAIL_HARD_USER
    assert auth.throttled("192.0.2.200", "target@shop.example") > 0      # a brand-new address waits too
    assert auth.throttled("192.0.2.200", "someone-else@shop.example") == 0


def test_one_address_one_account_still_locks_at_eight():
    for _ in range(auth.FAIL_LIMIT): auth.note_failure("192.0.2.9", "x@shop.example")
    assert auth.throttled("192.0.2.9", "x@shop.example") > 0
    assert auth.throttled("192.0.2.9", "y@shop.example") == 0


def test_a_shared_address_with_real_members_gets_more_room_and_a_cold_one_does_not():
    cold, office = "203.0.113.200", "203.0.113.201"
    assert auth.ip_limit(cold) == auth.FAIL_LIMIT_IP
    for i in range(6): auth.note_success(office, f"member{i}@shop.example")   # six different members signed in from the office today
    assert auth.ip_limit(office) == auth.FAIL_LIMIT_IP + 6 * auth.IP_SHARED_BONUS
    auth.note_success(office, "member0@shop.example")                         # the same member again adds nothing
    assert auth.ip_limit(office) == auth.FAIL_LIMIT_IP + 6 * auth.IP_SHARED_BONUS
    for i in range(auth.FAIL_LIMIT_IP):
        auth.note_failure(cold, f"nobody{i}"); auth.note_failure(office, f"typo{i}")
    assert auth.throttled(cold, "anyone") > 0         # credential stuffing from an address nobody signs in from: stopped at 20, as before
    assert auth.throttled(office, "anyone") == 0      # the office is not locked out by 20 typos
    for i in range(500): auth.note_success(office, f"bulk{i}@shop.example")
    assert auth.ip_limit(office) == auth.IP_SHARED_MAX   # never unlimited


def test_a_sign_in_under_pressure_does_not_hand_out_fresh_guesses():
    for i in range(auth.FAIL_LIMIT_USER + 4): auth.note_failure(f"203.0.113.{i}", "p@shop.example")
    auth.clear_failures("198.51.100.3", "p@shop.example", signin=True)       # the member signs in from their own address
    for _ in range(auth.FAIL_SOFT_PAIR): auth.note_failure("203.0.113.99", "p@shop.example")
    assert auth.throttled("203.0.113.99", "p@shop.example") > 0              # the account is still under pressure for everyone else
    auth.clear_failures("198.51.100.3", "p@shop.example")                    # a reset by emailed link (mailbox proved) clears it
    assert auth.throttled("203.0.113.98", "p@shop.example") == 0


def test_storage_failure_falls_back_to_memory_and_still_locks(monkeypatch):
    def boom(): raise OSError("disk full")
    monkeypatch.setattr(auth, "_fdb", boom)
    from operator_ai import ops_alerts
    monkeypatch.setattr(ops_alerts, "report", lambda *a, **k: True)
    auth.note_success("192.0.2.50", "a@shop.example")
    assert auth.ip_limit("192.0.2.50") == auth.FAIL_LIMIT_IP + auth.IP_SHARED_BONUS
    for _ in range(auth.FAIL_LIMIT): auth.note_failure("192.0.2.51", "z@shop.example")
    assert auth.throttled("192.0.2.51", "z@shop.example") > 0
    auth._MEM.clear(); auth._SEEN_OK.clear()


# ---------------------------------------------------------------- A14
@pytest.mark.parametrize("make", ["404", "500", "hosted", "security"])
def test_error_pages_use_the_dark_site_theme(make):
    from operator_ai import public_site as ps
    if make == "404": body = ps.error_page(404).body.decode()
    elif make == "500": body = ps.error_page(500, "ref-1").body.decode()
    elif make == "hosted": body = ps.hosted_unavailable().body.decode()
    else:
        fn = next(getattr(ps, n) for n in dir(ps) if "security" in n.lower() and "polic" in n.lower() and callable(getattr(ps, n)))
        out = fn(); body = out if isinstance(out, str) else out.body.decode()
    assert "#fbfaf7" not in body and "background:#fff" not in body
    assert "color-scheme:dark" in body and "#030303" in body


# ---------------------------------------------------------------- A1 / A2: the owner dashboard never spins forever
def test_three_routes_asking_at_once_read_each_workspace_once(monkeypatch):
    """#/insights asks the summary, the member list and (on other pages) more at the same moment. Each used to read every stale workspace."""
    import threading, time
    from operator_ai import owner_analytics as OA, owner_command as oc
    seen = []
    def slow_scan(t, reg, now=None):
        seen.append(t["id"]); time.sleep(0.15); return {"id": t["id"], "workspace": t["id"]}
    monkeypatch.setattr(OA, "scan", slow_scan)
    monkeypatch.setattr(OA, "_registry", lambda: {"signups": {}, "emails": {}})
    monkeypatch.setattr(oc, "_members", lambda: [{"id": f"t985-{i}", "name": f"W{i}", "status": "active"} for i in range(4)])
    monkeypatch.setattr(oc, "_path", lambda t: t["id"]); monkeypatch.setattr(oc, "_sig", lambda p: ("same",))
    with OA._L: OA._CACHE.clear()
    out = []
    ts = [threading.Thread(target=lambda: out.append(OA.scans())) for _ in range(3)]
    for t in ts: t.start()
    for t in ts: t.join(20)
    assert len(out) == 3 and all(len(x) == 4 for x in out)
    assert sorted(seen) == [f"t985-{i}" for i in range(4)], seen     # 4 reads, not 12
    with OA._L: OA._CACHE.clear()


def _src(rel):
    from pathlib import Path
    return (Path(__file__).resolve().parents[1] / rel).read_text(encoding="utf-8")


def test_owner_dashboard_loading_states_have_a_way_out():
    ui, ins, ws, app = _src("web/src/components/ui.tsx"), _src("web/src/views/OwnerInsights.tsx"), _src("web/src/views/OwnerWorkspace.tsx"), _src("web/src/App.tsx")
    assert "export function LoadingOrSlow" in ui and "Try again" in ui and "taking longer than usual" in ui
    assert ins.count("<LoadingOrSlow") == 3 and "onRetry={s.reload}" in ins and "onRetry={d.reload}" in ins
    assert "<LoadingOrSlow" in ws and 'load" : "…"' not in ws and ws.count("Checking…") == 2     # A2: no bare "…" for AI status, no bare grey box for AI spend
    assert "Promise.race([f()," in app and "took too long to load" in app          # a chunk that never answers ends in an error with a retry


# ---------------------------------------------------------------- A8 / A9 / A12 / A17: phone width
def test_phone_tap_targets_and_tab_pills():
    css, form, landing, door = _src("web/src/index.css"), _src("web/src/components/form.tsx"), _src("web/src/door/Landing.tsx"), _src("web/src/door/Door.tsx")
    assert css.count('label:has(> input[type="checkbox"]), label:has(> input[type="radio"]) { min-height: 44px; cursor: pointer; }') == 2   # phone + any touch screen
    assert css.count('input[type="checkbox"], input[type="radio"] { width: 20px; height: 20px; flex-shrink: 0; }') == 2
    assert "flex-nowrap" in form and "overflow-x-auto" in form and "sm:flex-wrap" in form and "shrink-0 whitespace-nowrap" in form
    # A12: links inside the legal sentence are padded inline links, not 44px-tall boxes that push the lines apart
    assert css.count(":not(.tap-pad)") == 3
    assert landing.count('className="tap-pad underline underline-offset-2"') == 7 and 'className="tap-pad underline underline-offset-4"' in door


# ---------------------------------------------------------------- A7: the start-up clean-up job cannot fill the audit log
def test_clean_up_job_writes_one_audit_row_however_many_workspaces_fail(monkeypatch, tmp_path):
    import contextlib, sqlite3
    from operator_ai import outbound_filter as of, agent_schedules as asch, db
    monkeypatch.setattr(asch, "_contexts", lambda: iter([("db", None)] * 40))
    monkeypatch.setattr(db, "use", lambda c: contextlib.nullcontext())
    def boom(): raise KeyError("runs")
    monkeypatch.setattr(of, "clean_existing", boom)
    con = sqlite3.connect(str(tmp_path / "a.db")); con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE audit(id INTEGER PRIMARY KEY, ts REAL, actor TEXT, action TEXT, target TEXT, detail TEXT)")
    def q(sql, args=(), one=False):
        rows = [dict(r) for r in con.execute(sql, args).fetchall()]
        return (rows[0] if rows else None) if one else rows
    monkeypatch.setattr(db, "q", q)
    monkeypatch.setattr(db, "audit", lambda actor, action, target="", detail="": con.execute(
        "INSERT INTO audit(ts,actor,action,target,detail) VALUES(strftime('%s','now'),?,?,?,?)", (actor, action, target, detail)))
    for _ in range(5): of.clean_all()                      # five restarts, 40 failing workspaces each
    rows = q("SELECT * FROM audit")
    assert len(rows) == 1, rows                            # was 200
    assert rows[0]["target"] == "KeyError" and rows[0]["detail"] == "40 workspace(s): KeyError x40"
    con.execute("UPDATE audit SET ts = ts - 90000")        # a day later the same failure is reported once more
    of.clean_all()
    assert len(q("SELECT * FROM audit")) == 2


def test_clean_up_job_is_quiet_when_nothing_fails(monkeypatch):
    import contextlib
    from operator_ai import outbound_filter as of, agent_schedules as asch, db
    monkeypatch.setattr(asch, "_contexts", lambda: iter([("db", None)] * 3))
    monkeypatch.setattr(db, "use", lambda c: contextlib.nullcontext())
    monkeypatch.setattr(of, "clean_existing", lambda: {"deliverables": 0, "queue": 0, "refunded": 0, "runs": 1})
    wrote = []
    monkeypatch.setattr(db, "audit", lambda *a, **k: wrote.append(a))
    assert of.clean_all()["runs"] == 3 and wrote == []
