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
    assert "#fbfaf7" not in body and "#e4521b" not in body
    assert "color-scheme:dark" in body and "#030303" in body
