"""launch-push: a web task in a charged member workspace holds at most WEB_TASK_MINUTES of "browser_minute", bills only the minutes its
steps used (STEPS_PER_MINUTE steps = 1 minute) and gives the rest back; a task that took no step costs nothing. DEMO workspaces, no network."""
import pytest
from operator_ai import tenancy, credits, console
from operator_ai.agentpc import web_agent as WA
from tests.test_api_exec import app, owner  # noqa: F401


@pytest.fixture(autouse=True)
def _cfg(monkeypatch):
    for k in ("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", "OPERATOR_CREDITS_STRIPE_LIVE"): monkeypatch.delenv(k, raising=False)
    from operator_ai import oauth_connect; monkeypatch.setattr(oauth_connect, "_secret_file", lambda: {})
    monkeypatch.setattr(console, "_real", lambda: False)
    yield
    try: credits._cfg_path().unlink()
    except OSError: pass
    credits._cc["m"] = None


class _S:
    def __init__(self, run): self.meter, self.state = run, "done"


def test_charged_member_pays_only_for_the_steps_taken(app):
    c, tid = owner(app)
    with tenancy.use(tid):
        assert credits._charged()
        per = float(credits.cost("browser_minute", 1)); assert per > 0
        assert WA.task_price() == pytest.approx(per * WA.billable_minutes())
        assert WA.billable_minutes() == min(WA.WEB_TASK_MINUTES, int(float((credits.balance() or {}).get('available', credits.balance().get('balance')) or 0) // per))
        before = float(credits.balance()["balance"])
        run = WA._meter("fill in the enquiry form")
        want = min(WA.WEB_TASK_MINUTES, int(before // per))                                       # never more than the balance covers
        assert run is not None and run.held_minutes == want and want >= 2
        assert run.hold                                                                           # a hold is placed up front
        for i in range(WA.STEPS_PER_MINUTE + 1):                                                  # 5 distinct steps -> 2 minutes
            run.observe("click", {"n": i})
        WA._settle(_S(run))
        after = float(credits.balance()["balance"])
        assert after == pytest.approx(before - 2 * per)                                           # the unused minutes went back


def test_charged_member_task_with_no_step_costs_nothing(app):
    c, tid = owner(app)
    with tenancy.use(tid):
        before = float(credits.balance()["balance"])
        run = WA._meter("look at my account page")
        WA._settle(_S(run))
        assert float(credits.balance()["balance"]) == pytest.approx(before)
