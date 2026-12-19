"""Run python -m operator_ai.commas_probe [--test-webhook] with a bound production API key.

The default is a registration read. The flag asks Commas to sign and deliver its
flat synthetic test, which has no customer, order or payment effect in MBang.
"""

import argparse
import json

from . import commas_billing as billing


def check(test=False):
    if not billing._env("COMMAS_API_KEY"):
        return {"registration": "missing_key"}
    if billing.mode() not in ("", "production"):
        return {"registration": "wrong_environment"}
    if billing.origin() not in ("", "https://mbangai.com"):
        return {"registration": "wrong_origin"}

    def request(method, path, **kwargs):
        return billing._merchant_request("production", method, path, **kwargs)

    results = {}
    stage = "registration"
    try:
        hooks = request("GET", "webhook-subscriptions")
        # A local verifier does not need access to the server's signing secret.
        # The expected response must come through the live signature check.
        status, hook = billing.registration_for(hooks, "https://mbangai.com")
        results[stage] = status["state"]
        if status.get("missing_events"):
            results["missing_events"] = status["missing_events"]
        if test and status["ok"]:
            stage = "delivery"
            results[stage] = billing.delivery_test(hook, request)
    except billing._MerchantError as exc:
        results[stage] = exc.reason
    except Exception:
        # Never print provider text, URLs, headers, secrets, or stack traces.
        results[stage] = "check_unavailable"
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--test-webhook", action="store_true")
    args = parser.parse_args()
    result = check(test=args.test_webhook)
    print(json.dumps(result, sort_keys=True))
    ok = result.get("registration") == "registered"
    if args.test_webhook:
        ok = ok and result.get("delivery") == "signed_test_verified"
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
