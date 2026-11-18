"""FINAL B5: which payment mode THIS server is in, read from config only (no Stripe call, no checkout, writes nothing, prints no key).
  setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python /app/scripts/billing_mode.py
Modes: setup (no key: nothing can be charged) | test (sk_test_/rk_test_: Stripe TEST only) | blocked (a live key is present but
OPERATOR_CREDITS_STRIPE_LIVE is not 1: live sales refused) | live (live key AND OPERATOR_CREDITS_STRIPE_LIVE=1: real money; only after
Junior's written go). Plans (subscriptions) also need OPERATOR_PAID_PLANS_OPEN=1 to be offered at all."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

def report():
    from operator_ai import credits, oauth_connect
    k = oauth_connect.env("OPERATOR_STRIPE_PLATFORM_SECRET_KEY") or ""
    kind = "none" if not k else "test" if k.startswith(("sk_test_", "rk_test_")) else "live" if k.startswith(("sk_live_", "rk_live_")) else "unknown"
    m = credits.stripe_mode()
    return {"payments_mode": m, "secret_key_kind": kind, "live_switch_OPERATOR_CREDITS_STRIPE_LIVE": oauth_connect.env("OPERATOR_CREDITS_STRIPE_LIVE") == "1",
            "paid_plans_open": credits.paid_open(),
            "webhook_secret_set": bool(oauth_connect.env("OPERATOR_STRIPE_PLATFORM_WEBHOOK_SECRET")),
            "can_take_real_money": m == "live"}

if __name__ == "__main__":
    print(json.dumps(report(), indent=1)); sys.exit(0)
