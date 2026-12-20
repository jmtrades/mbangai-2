"""Phase 2: a cost-confirmation step on every member action of 100 credits or more that a member starts with a tap.

The route calls require(action, qty) BEFORE doing anything. Without the member's confirmation the request is refused with
409 {"code": "confirm_cost", credits, balance, balance_after, what}: nothing has run and nothing is held. The web app (lib/api.ts)
shows the CostPreview dialog (credits, balance after, Cancel) and, only when the member taps "Go ahead", repeats the same request
with the header X-Confirm-Credits: <credits>. A confirmation for fewer credits than the action costs is refused again.

Under 100 credits, the owner's own workspace and billing v1 never ask. Background work (resumes, ticks) never calls require().
"""
import contextvars
import math

THRESHOLD = 100      # same as usage.HOLD_AT: actions this big are held up front, so the member confirms them first
HEADER = "x-confirm-credits"
_CONFIRMED = contextvars.ContextVar("confirm_credits", default=None)


class PriceUnavailable(Exception):
    """A priced action must wait until its cost can be checked."""


class ConfirmCost(Exception):
    def __init__(self, action, credits, balance, what="", upto=False, short_text=""):
        self.action, self.credits, self.balance, self.what, self.upto = action, float(credits), float(balance), what, upto
        self.short_text = short_text   # live-fixes-3: the plain "not enough credits" line the dialog shows instead of the build wording
        super().__init__(f"This uses {'up to ' if upto else 'about '}{credits:,.0f} credits. Confirm to go ahead.")

    def body(self):
        after = round(self.balance - self.credits, 2)
        try:
            from . import credits
            paid = bool(credits.paid_open())
        except Exception: paid = False
        # F-148: covered / paid_open say plainly whether the credits cover it and whether a top-up is possible yet
        return {"code": "confirm_cost", "covered": after >= 0, "paid_open": paid, "detail": str(self), "action": self.action, "credits": self.credits, "balance": self.balance,
                "balance_after": after, "short": after < 0, "upto": self.upto, "what": self.what, "header": "X-Confirm-Credits",
                **({"short_text": self.short_text} if self.short_text else {})}


def set_header(value):
    """Called by the app middleware for each request. Returns the token for reset."""
    try: v = float(value) if value not in (None, "") else None
    except (TypeError, ValueError, OverflowError): v = None
    if v is not None and (not math.isfinite(v) or v < 0):
        v = None
    return _CONFIRMED.set(v)


def reset(tok):
    try: _CONFIRMED.reset(tok)
    except Exception: pass


def require(action, qty=1, what="", upto=False):
    """Raise ConfirmCost unless the member already confirmed at least this many credits for this request."""
    from . import credits
    credits.require(action)   # F-002: at 0 credits every confirmed build answers 402 (M-1), never a template
    try:
        if not credits._charged() or not credits._v2(): return 0.0
        price = credits.cost(action, qty)
    except Exception as exc:
        raise PriceUnavailable() from exc
    cost = checked_amount(price)
    if cost < THRESHOLD: return cost
    bal = spendable()
    ok = _CONFIRMED.get()
    if ok is not None and min(ok, bal) >= cost - 1e-9: return cost
    raise ConfirmCost(action, cost, bal, what, upto)


def checked_amount(value):
    """Zero is an explicit price. Unknown amounts cannot authorise a purchase."""
    try:
        amount = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise PriceUnavailable() from exc
    if isinstance(value, bool) or not math.isfinite(amount) or amount < 0:
        raise PriceUnavailable()
    return amount


def spendable():
    """A missing wallet must never turn into a message asking for a top-up."""
    from . import credits
    try:
        wallet = credits.balance()
        if "available" in wallet:
            value = wallet["available"]
        elif wallet.get("reserved"):
            value = None
        else:
            value = wallet["balance"]
    except Exception as exc:
        raise PriceUnavailable() from exc
    return checked_amount(value)


def confirmed_build(action, user, answers, *, what, thread_id=None, extra=None):
    """Keep a confirmed hosted build resumable if other work consumed its funds."""
    from . import paused_builds

    try:
        require(action, what=what)
    except ConfirmCost as exc:
        # Only the approved current price may create a paused draft. No charge,
        # hold or build here. An expired price still needs fresh confirmation.
        approved = _CONFIRMED.get()
        if approved is None or approved < exc.credits or exc.balance >= exc.credits:
            raise
        row = paused_builds.pause(action, user, answers, thread_id, extra, need=exc.credits)
        raise paused_builds.BuildPaused(row) from None
    return paused_builds.billed_build(action, user, answers, thread_id=thread_id, extra=extra)
