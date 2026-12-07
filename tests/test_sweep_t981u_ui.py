"""Sweep t981u, app UI. Source guards (the behaviour itself is checked by `npm run verify` and in the browser).
Each assertion fails on the code before the sweep."""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "web" / "src"


def _r(p): return (SRC / p).read_text(encoding="utf-8")


def test_money_buttons_cannot_be_double_submitted():
    b = _r("views/Billing.tsx")
    assert not re.search(r"disabled=\{busy === ", b)                      # every action waits for the one in flight
    assert "leaving.current" in b and "leave(r.checkout_url)" in b       # buttons stay off while the browser leaves for checkout
    assert b.index("const leaving = React.useRef(false)") < b.index("if (s.error) return")   # a hook, so above the early returns
    c = _r("views/Credits.tsx")
    assert "if (busy) return;" in c and "leaving = true; location.href = r.checkout_url" in c
    o = _r("views/OwnerCredits.tsx")
    assert "disabled={!!busy || !grant[w.tenant]?.amount" in o and 'finally { setBusy(""); }' in o
    m = _r("views/Members.tsx")
    assert "window.confirm(\"Suspend this workspace?" in m and "disabled={!!busy} onClick={() => suspend(r.id, false)}" in m


def test_a_pack_with_no_price_has_no_buy_button():
    b, c = _r("views/Billing.tsx"), _r("views/Credits.tsx")
    assert "noPrice(id) ? <span" in b and 'data-testid="pack-not-on-sale"' in b
    assert 'closed || noPrice("pack_1k")' in b                            # "Top up & resume" too
    assert "p.price_minor == null ? <p" in c and 'data-testid="pack-not-on-sale"' in c
    assert "Price coming soon" in b and "Price coming soon" in c          # the wording itself is unchanged


def test_credits_page_has_no_undefined_empty_date_or_raw_status():
    c = _r("views/Credits.tsx")
    assert "Top-ups don't expire" not in c                                # the refunds page says top-ups do expire
    assert "Subscription {sub.status}" not in c and "SUB_STATUS[sub.status]" in c and "past_due: \"Payment overdue\"" in c
    assert "`Your ${d.plan_label} plan" not in c and "No subscription linked" not in c
    assert "renews on ${day(sub.renews)}. ${d.rollover_text" not in c
    b = _r("views/Billing.tsx")
    assert "Number.isFinite(n)" in b and "Enter the cap as a number" in b


def test_network_failure_and_ended_session_are_said_in_words():
    a = _r("lib/api.ts")
    send = a[a.index("export async function send"):a.index("/** File -> base64")]
    assert "catch {" in send and "We couldn't reach the server" in send and "You're offline" in send
    app = _r("App.tsx")
    assert 'data-testid="session-ended"' in app and 'sessionStorage.setItem("session-ended", "1")' in app
    door = _r("door/Door.tsx")
    assert 'sessionStorage.getItem("session-ended")' in door and "Your session ended" in door


def test_phone_and_tablet_rules():
    css = _r("index.css")
    assert 'input:not([type="checkbox"]):not([type="radio"]):not([type="range"]), select, textarea { font-size: 16px; }' in css
    assert "@media (pointer: coarse) and (min-width: 641px)" in css
    block = css[css.index("@media (pointer: coarse) and (min-width: 641px)"):]
    assert "min-height: 44px" in block[:400]


def test_load_failures_are_shown_and_saved_messages_are_announced():
    assert "runs.error !== undefined" in _r("views/Home.tsx") and "didn't load" in _r("views/Home.tsx")
    o = _r("views/Office.tsx")
    assert "catch (e) { setPlanErr(e); }" in o and "<ErrorBox error={planErr}" in o
    assert o.index("const [planErr, setPlanErr]") < o.index("if (t.error !== undefined) return")
    for f, needle in (("components/support.tsx", '{sent && <p role="status"'), ("views/Profile.tsx", '{saved && <p role="status"'),
                      ("views/Security.tsx", '{msg && <p role="status"'), ("views/MyClients.tsx", '{note && <p role="status"')):
        assert needle in _r(f), f


def test_start_page_has_no_made_up_numbers_and_one_timing_claim():
    s = _r("views/Start.tsx")
    assert "show rate is 20%" not in s and "close rate 10%" not in s and "Ask me for my real numbers first" in s
    assert "about 10 seconds" not in s
