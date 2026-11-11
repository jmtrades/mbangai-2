"""Route C: an optional licensed ad-intelligence provider (Foreplay or similar). Off unless the owner sets
OPERATOR_FOREPLAY_API_KEY *and* OPERATOR_FUNNEL_PAID_RESEARCH=1 with a monthly budget (OPERATOR_FUNNEL_RESEARCH_BUDGET_USD).
It is never called without that, and no endpoint is wired until the owner confirms the plan and its API terms."""
from . import ProviderError


def _env(n):
    from ... import oauth_connect
    return oauth_connect.env(n)


def available():
    if not _env("OPERATOR_FOREPLAY_API_KEY"): return (False, "No licensed ad-intelligence provider is set up.")
    if _env("OPERATOR_FUNNEL_PAID_RESEARCH") != "1": return (False, "Paid research is switched off (OPERATOR_FUNNEL_PAID_RESEARCH).")
    try: budget = float(_env("OPERATOR_FUNNEL_RESEARCH_BUDGET_USD") or 0)
    except ValueError: budget = 0
    if budget <= 0: return (False, "Paid research has no monthly budget set.")
    return (False, "The licensed provider is configured but not wired yet; the owner must confirm its API terms first.")


def search(keywords, countries=("GB",), since_days=365):
    raise ProviderError(available()[1], "setup")
