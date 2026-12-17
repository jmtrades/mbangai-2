"""Provider readiness report. Run inside the intended deployment with python -m scripts.provider_preflight.

--verify performs normal read-only provider checks. It can refresh saved OAuth
tokens and records test health in the selected workspace. No credentials, response
bodies, customer identifiers or usage amounts appear in the JSON report.
"""
import argparse
from contextlib import nullcontext
import json
import sys


def inspect_saved(verify=False):
    from operator_ai import connections, exec_hub
    exec_hub.load_areas()
    rows = []
    for cid in sorted(connections.CONN):
        try:
            state = "saved_unverified" if connections.has(cid) else "not_connected"
            if state == "saved_unverified" and verify:
                r = connections.test(cid, "provider preflight")
                state = "read_verified" if r.get("ran") and r.get("ok") else "check_failed"
        except Exception:
            state = "check_failed"
        rows.append({"id": cid, "state": state})
    return rows


def platform(verify=False):
    from operator_ai import commas_billing as C, higgsfield as H, whop_billing as W, db
    out = {"checkout_provider": W.provider(), "commas_mode": C.mode() if C.mode() in C.BASES else "unset",
           "commas_configured": C.configured(), "commas_selected_and_enabled": C.ready(),
           "commas_credit_options": len(C.packs()), "commas_video_offer": C.video()["open"],
           "generation_enabled": H.enabled(), "render_callback_configured": bool(H.MP._secret("OPERATOR_HIGGSFIELD_WEBHOOK_SECRET"))}
    if verify:
        out["commas_registration"] = C.connection_check()
        out["higgsfield_usage"] = H.usage_check()
    with db.use(db.DB):
        if db.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name='commas_orders'", one=True):
            out["unapplied_payments"] = db.q("SELECT count(*) n FROM commas_orders WHERE paid IS NOT NULL AND applied=0", one=True)["n"]
            out["events_flagged_for_review"] = db.q("SELECT count(*) n FROM commas_events WHERE result='review'", one=True)["n"]
    return out


def main():
    from operator_ai import tenancy
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--verify", action="store_true", help="Run the app's live read checks for connected accounts")
    ap.add_argument("--workspace", help="An authorized QA tenant ID. Omit to inspect the platform workspace.")
    args = ap.parse_args()
    info = platform(args.verify)
    with (tenancy.use(args.workspace) if args.workspace else nullcontext()):
        cards = inspect_saved(args.verify)
    print(json.dumps({"platform": info, "connections": cards}, indent=2))
    if args.verify and (not info["commas_selected_and_enabled"] or not info["commas_registration"]["ok"]
                        or not info["higgsfield_usage"]["ok"] or info.get("unapplied_payments")
                        or any(r["state"] != "read_verified" for r in cards)):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
