"""Runs an owner-approved refund case through Stripe.

  start()   checks the case and puts the refund on the owner's approval card (exec_hub). No provider write happens until that card is approved.
  settle()  reads the outcome and moves the case. It can never create a refund: exec_hub.reconcile and every read here are GET only.

A case reaches 'receipt' only from Stripe's own refund object. A practice action is a rehearsal and leaves the case where it was. An answer that never
came leaves the case ambiguous until a readback settles it, and any retry carries the case's stable idempotency key.
A test-mode key gives a test-mode receipt, labelled as one in the receipt's source. That is CONTROLLED evidence, not proof that real money moved.
"""
from . import exec_hub as hub, refund_triage as RT

AREA = "stripe_pay"
CLOSED = {"receipt", "reconciled", "denied", "withdrawn", "disputed", "already_refunded"}
LOST_ACCESS = {"binding", "auth", "setup", "gate"}                 # the connection changed or went away: nothing was attempted on this approval
NOT_ATTEMPTED = {"network", "rate_limit", "credits", "limit"}      # transient and safe to ask again with the same key


def _owner(user):
    if (user or {}).get("role") not in RT.CAN_APPROVE: raise RT.Forbidden("Only the workspace owner can run a refund")


def _view(case_id, user, scope, **extra):
    case = RT.get_case(case_id, user, scope)
    return {"state": case["state"], "case": case, **extra}


def _payload(req):
    return {k: req[k] for k in ("case_id", "charge_ref", "amount_minor", "currency", "idempotency_key")}


def _propose(payload, user):
    try: return hub.propose(AREA, "refund", payload, user), None
    except hub.ExError as e: return None, e.public()


def start(case_id, user, scope):
    case = RT.get_case(case_id, user, scope); _owner(user)
    if case["state"] in CLOSED: raise RT.TransitionError(case["state"], "authorized")
    hub.load_areas()
    m = hub.mode(AREA)
    if m == "setup":
        out = RT.handoff(case_id, user, scope, integration_status="not_connected")
        return _view(case_id, user, scope, action=None, note=out["note"])
    if m == "practice":
        if case["state"] not in ("approved", "authorized"): raise RT.TransitionError(case["state"], "authorized")
        a, err = _propose(_payload(RT.executor_request(case, scope)), user)
        if a: RT.note_executor(case_id, rehearsal_action=a["id"])
        return _view(case_id, user, scope, action=a, error=err, rehearsal=True,
                     note="Practice mode: this runs on the simulator. No money moves and the case doesn't change.")
    req = (case.get("executor") or {}).get("request") if case["state"] == "authorized" else RT.handoff(case_id, user, scope)["request"]
    a, err = _propose(_payload(req), user)
    if a: RT.note_executor(case_id, action=a["id"])
    return _view(case_id, user, scope, action=a, error=err, note="Nothing happens at Stripe until the approval card is approved." if a and a["status"] == "awaiting" else None)


def _read_charge(charge_ref, stamp=None):
    """The charge from Stripe, GET only. Refund objects are left out on purpose: only a refund matched to this case and approval may become its receipt."""
    h = hub.Http(AREA, "live", read_only=True, bound=stamp)
    return {k: v for k, v in (h.req("GET", f"https://api.stripe.com/v1/charges/{charge_ref}", headers=_auth(h)) or {}).items() if k != "refunds"}


def _auth(h):
    from .areas import stripe_pay
    return stripe_pay._hd(hub._live_conn(AREA), h)


def _read_refund(refund):
    try:
        h = hub.Http(AREA, "live", read_only=True)
        got = h.req("GET", f"https://api.stripe.com/v1/refunds/{refund['id']}", headers=_auth(h)) or {}
        return got if got.get("id") == refund["id"] else refund
    except hub.ExError: return refund


def _settle_done(case_id, user, scope, case, action):
    res = action.get("result") or {}
    refund = res.get("refund") or {}
    if res.get("receipt") != "provider" or not refund.get("id"):
        raise RT.TriageError("receipt", "The action finished without a Stripe refund object, so there is no receipt")
    if refund.get("status") != "succeeded": refund = _read_refund(refund)
    if refund.get("status") in ("failed", "canceled"):
        RT.executor_failed(case_id, user, scope, {"message": f"Stripe reports this refund as {refund.get('status')}", "kind": "refund_failed"})
        return _view(case_id, user, scope, action=action, note=f"Stripe reports this refund as {refund.get('status')}. No receipt was recorded; a person needs to look at it.")
    ap = case.get("approval") or {}
    if refund.get("amount") != ap.get("amount_minor") or (refund.get("currency") or "").lower() != (case.get("currency") or "").lower():
        RT.log(case_id, "receipt_mismatch", {"refund_id": refund.get("id"), "amount": refund.get("amount"), "currency": refund.get("currency")}, user)
        return _view(case_id, user, scope, action=action, mismatch=True, note="Stripe's refund doesn't match the approved amount and currency. No receipt was recorded; a person needs to check it in Stripe.")
    RT.record_receipt(case_id, user, scope, refund, source="executor_stripe_test_mode" if res.get("provider_mode") == "test" else "executor")
    if not (RT.get_case(case_id, user, scope).get("receipt") or {}).get("settled"):
        return _view(case_id, user, scope, action=action, note=f"Stripe has the refund but it is still {refund.get('status')}. Check again later.")
    return _view(case_id, user, scope, action=action, reconciliation=RT.reconcile(case_id, user, scope), provider_mode=res.get("provider_mode"))


def _settle_failed(case_id, user, scope, case, action):
    err = action.get("error") or {}
    if not isinstance(err, dict): err = {"message": str(err), "kind": "provider"}
    kind, code = err.get("kind"), err.get("code")
    if kind in LOST_ACCESS:
        RT.handoff(case_id, user, scope, integration_status="revoked")
        return _view(case_id, user, scope, action=action, note=str(err.get("message") or "The payment connection changed.") + " Reconnect it, then run the refund again for a fresh card.")
    if kind == "refund_disputed":
        RT.record_readback(case_id, user, scope, _read_charge(case["charge_ref"]))
        return _view(case_id, user, scope, action=action, note="Stripe shows a dispute on this charge, so no refund was attempted.")
    if kind in NOT_ATTEMPTED or (kind == "provider" and (code is None or int(code) >= 500)) or kind == "not_found_after_readback":
        return _view(case_id, user, scope, action=action, retryable=True, note="This attempt didn't finish. Run the refund again: it carries the same key and checks Stripe first, so it can't refund twice.")
    if case["state"] == "authorized": RT.executor_failed(case_id, user, scope, err)
    return _view(case_id, user, scope, action=action, note=str(err.get("message") or "Stripe refused the refund.") + " It's back with a person; a new approval is needed.")


def _settle_unknown(case_id, user, scope, case, action):
    if case["state"] == "authorized": RT.executor_timed_out(case_id, user, scope)
    rb = hub.reconcile(action["id"], user)
    if rb.get("readback") == "found":
        return _settle_done(case_id, user, scope, RT.get_case(case_id, user, scope), hub.public(action["id"]))
    if rb.get("readback") != "not_found":
        return _view(case_id, user, scope, action=rb, note="Stripe couldn't be read back, so this stays held. Nothing was re-sent.")
    try: RT.record_readback(case_id, user, scope, _read_charge(case["charge_ref"]))
    except hub.ExError as e: return _view(case_id, user, scope, action=rb, note=f"Couldn't read the charge ({e.kind}), so this stays held. Nothing was re-sent.")
    if RT.get_case(case_id, user, scope)["state"] == "authorized":
        rb = hub.close_not_found(action["id"], user)
        return _view(case_id, user, scope, action=rb, retryable=True, note="Stripe shows no refund from that attempt. Running it again uses the same key, on a fresh approval card.")
    return _view(case_id, user, scope, action=rb, note="Stripe shows something other than a clean no-refund. This stays held; check the charge in Stripe.")


def settle(case_id, user, scope):
    case = RT.get_case(case_id, user, scope); _owner(user)
    if case["state"] in CLOSED - {"receipt"} : return _view(case_id, user, scope, action=None)
    ex = case.get("executor") or {}
    xid = ex.get("action") or ex.get("rehearsal_action")
    if not xid: return _view(case_id, user, scope, action=None, note="No refund has been run for this case yet.")
    hub.load_areas()
    action = hub.public(xid)
    if not action: return _view(case_id, user, scope, action=None, note="That action no longer exists.")
    st = action["status"]
    if action["mode"] != "live":
        return _view(case_id, user, scope, action=action, rehearsal=True, note=f"Practice rehearsal ({st}): no money moved and there is no receipt.")
    if case["state"] == "receipt":
        return _view(case_id, user, scope, action=action, reconciliation=RT.reconcile(case_id, user, scope))
    if st in ("awaiting", "running"): return _view(case_id, user, scope, action=action, note="Waiting: nothing to read back yet.")
    if st in ("rejected", "expired"): return _view(case_id, user, scope, action=action, note=f"The approval card was {st}, so nothing happened at Stripe. Run it again for a new card.")
    if st == "unknown": return _settle_unknown(case_id, user, scope, case, action)
    if st == "failed": return _settle_failed(case_id, user, scope, case, action)
    return _settle_done(case_id, user, scope, case, action)
