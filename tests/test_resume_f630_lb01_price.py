"""RESUME_f630ce8f 1g / LB-01 (F-06) + NEW-01 + 1h:
- a chat ad review through agent.run_turn ("Review my Facebook ad: ...") never charges more than the "up to" figure Billing shows;
- /pricing uses the price book's one sentence ("its price, or the most it can cost"), never "a fixed credit price";
- billing.test.mjs checks the shared priceText formatter against the live API payload (credits.action_costs);
- Credits and the ledger use one label for browser_minute ("Web research")."""
import json, os, shutil, subprocess, uuid
from pathlib import Path
import pytest
from operator_ai import tenancy, db, credits, price_book, usage, agent, threads, public_pages

ROOT = Path(__file__).resolve().parent.parent
PW = "correct-horse-battery-1"
AD = ("Review my Facebook ad: Tired of spending every evening on admin instead of coaching? Our 12-week system helps busy fitness "
      "coaches fill their calendar with ideal clients without cold DMs or paid gurus. Book a free strategy call today and get "
      "your first three booked calls within 30 days or we keep working for free.")


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"lb01{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "LB01 Price Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        credits.set_plan("growth"); credits._wallet(); threads.init()
        yield t


def test_chat_ad_review_through_run_turn_never_exceeds_the_displayed_cap(ws, monkeypatch):
    from operator_ai.agents import reviewer
    cap = credits.action_costs()["ad_review"]["credits"]
    assert credits.action_costs()["ad_review"]["mode"] == "up_to"
    real = reviewer.run
    called = []
    def heavy(*a, **k):
        called.append(1)
        usage.record_llm({"total_tokens": 10_000_000})   # a raw meter far above any cap
        return real(*a, **k)
    monkeypatch.setattr(reviewer, "run", heavy)
    opened, real_cap = [], usage.cap_open
    monkeypatch.setattr(usage, "cap_open", lambda n, *a, **k: (opened.append(n), real_cap(n, *a, **k))[1])
    user = {"username": "boss", "role": "owner"}
    th = threads.create(user, "Ad review")
    tid = th["id"] if isinstance(th, dict) else th
    mid = threads.add_message(tid, "user", AD)
    mid = mid["id"] if isinstance(mid, dict) else mid
    before = credits.balance()["balance"]
    n0 = len([r for r in credits.history(500, member=False) if float(r["amount"]) < 0])
    agent._run_gated(tid, mid, user, AD)
    rows = [r for r in credits.history(500, member=False) if float(r["amount"]) < 0]
    new = rows[: len(rows) - n0]
    taken = round(before - credits.balance()["balance"], 4)
    assert called, "the ad review never ran (wrong tool)"
    assert opened and opened[0] == usage.review_cap(), opened      # the turn is capped at the published review cap
    assert len(new) <= 1, new                                      # one row at most (AI off: rules-only review is not billed)
    assert 0 <= taken <= cap + 1e-6, (taken, cap, new)
    if new: assert "review" in (new[0].get("label") or new[0]["detail"]).lower(), new[0]


def test_pricing_page_uses_the_price_book_sentence():
    page = public_pages.pricing()
    body = page.body.decode() if hasattr(page, "body") else str(page)
    assert "fixed credit price" not in body
    assert price_book.PRICE_SENTENCE.replace("'", "&#x27;") in body or price_book.PRICE_SENTENCE in body


def test_billing_test_mjs_matches_the_api_payload(ws, tmp_path):
    node = shutil.which("node")
    if not node: pytest.skip("node isn't installed")
    p = tmp_path / "actions.json"; p.write_text(json.dumps(credits.action_costs()), encoding="utf-8")
    r = subprocess.run([node, "--test", str(ROOT / "web/scripts/billing.test.mjs")], capture_output=True, text=True, timeout=120,
                       env={**os.environ, "BILLING_API_JSON": str(p)})
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    assert "API payload" in r.stdout


def test_one_label_for_web_research():
    src = (ROOT / "web/src/views/Credits.tsx").read_text(encoding="utf-8")
    assert 'browser_minute: "Web research"' in src and "Web browsing" not in src
    assert credits.ROW_LABEL.get("browser_minute") == "Web research"
