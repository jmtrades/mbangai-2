"""Presentation boundary for render jobs, including records from older releases.

The worker keeps its original reason for accounting and owner alerts. A workspace
wallet pause and a rejected supplier order are different decisions.
"""
import re

UNAVAILABLE = "This render couldn't finish. Try again later."
COPY_READY = ("This render couldn't finish. The copy and the creative briefs are ready. "
              "We took no credits from your MBang AI balance for this render. Try again later.")
_CODES = {"no_credits", "empty_balance", "insufficient_provider_funds", "provider_balance",
          "insufficient_balance", "insufficient_credits", "insufficient_funds", "payment_required"}
_HINT = re.compile(r"credits?|balance|funds|payment[ _-]required|\b402\b|budget|quota", re.I)
_VENDOR = r"(?:higgsfield|xai|grok imagine|(?:professional |video |ad )?(?:renders?|renderer|studio)|(?:media |video )?provider|supplier)"
_ISSUE = (r"(?:(?:no|out of|not enough|insufficient|low(?: on)?)[ _-](?:credits?|funds|balance|budget)"
          r"|(?:balance|credits?|funds|budget|quota)[ _-](?:is |are )?"
          r"(?:low|empty|depleted|exhausted|exceeded|used up|insufficient|too low|unavailable)"
          r"|payment[ _-]required|(?:HTTP )?402)")
_DISCLOSURE = re.compile(rf"\b{_VENDOR}\b[^.!?\n]{{0,52}}?\b{_ISSUE}\b|\b{_ISSUE}\b (?:on|at|for|from) (?:the )?{_VENDOR}\b", re.I)
_TOP_UP = re.compile(r"^\s*(?:[-*•]\s*)?(?:please\s+)?(?:top[ -]?up|add funds|buy more credits|recharge)\b", re.I)
_LEGACY = re.compile(r"The studio has no credits right now, so no image or video was made\. The copy and the creative briefs are ready; top up and press Generate on any card\. Nothing was charged\.", re.I)


def display_text(text):
    if not isinstance(text, str) or not _HINT.search(text):
        return text
    text = _LEGACY.sub(COPY_READY, text)
    if not _DISCLOSURE.search(text):
        return text
    # An old assistant message may put the supplier's top-up instruction
    # on its own line. Preserve unrelated paragraphs and member notices.
    lines = []
    after_issue = False
    for line in text.split("\n"):
        if _DISCLOSURE.search(line):
            lines.append(UNAVAILABLE)
            after_issue = True
            continue
        if after_issue and _TOP_UP.search(line) and "mbang ai" not in line.lower():
            continue
        if line.strip():
            after_issue = False
        lines.append(line)
    return "\n".join(lines)


_RAW = re.compile(r"\b(?:no_credits|empty_balance|provider_balance|402|insufficient[_ -](?:provider_)?(?:funds|balance|credits?)|payment[ _-]required)\b", re.I)
_FIELDS = ("reason", "stage", "message", "fail", "error", "detail", "renderer", "note", "provenance", "owner_note")
_WALLET_CODES = re.compile(r"\b(?:no_credits|empty_balance|provider_balance|HTTP\s*402|insufficient_(?:provider_)?(?:funds|balance|credits?)|payment[ _-]required)\b", re.I)


def _diagnostic(value):
    if not value:
        return False
    text = str(value)
    return bool(_RAW.search(text) or _DISCLOSURE.search(text))


def member_job(job):
    """Produce a copy for a render card, poll result, cut or model context."""
    status = job.get("status")
    wallet = status in ("paused_for_credits", "needs_choice", "needs_credits", "needs_quote") or job.get("wallet_blocked") is True
    if wallet:
        # A genuine wallet pause can coexist with a stale upstream failure.
        # Retain the member's action, amount and clean notice independently.
        hidden = {k for k in _FIELDS if k not in ("stage", "message") and _diagnostic(job.get(k))}
        for key in ("stage", "message"):
            text = str(job.get(key) or "")
            if _WALLET_CODES.search(text) or _DISCLOSURE.search(text):
                hidden.add(key)
        if not hidden:
            return job
        out = {k: v for k, v in job.items() if k not in hidden}
        if "message" in hidden:
            out["message"] = "Review the price and your MBang AI balance before continuing."
        return out
    if str(status).lower() not in _CODES and not any(_diagnostic(job.get(k)) for k in _FIELDS):
        return job
    out = {k: v for k, v in job.items() if k not in (*_FIELDS, "choice")}
    if status == "done":
        out.update(stage="Ready", message="Ready to download.")
    elif status in ("queued", "generating", "checking", "rendering"):
        out.update(stage="Preparing your ad", message="Your render is in progress.")
    elif status == "unconfirmed":
        out.update(stage="Checking status", message="We couldn't confirm the render yet. Check again before starting another.")
    else:
        out.update(status="failed", stage="Render unavailable", message=UNAVAILABLE)
    out["reason"] = "unavailable"
    return out


def member_event(value):
    # Older saved cuts described a missing editing tool in terms of the
    # provider's credits. Keep that diagnostic out of both chat and polls.
    if isinstance(value, dict) and value.get("status") == "blocked" and "plan" in value:
        caps = value.get("capabilities")
        if isinstance(caps, dict) and caps.get("ffmpeg") == "unavailable":
            value = {**value, "message": "Video editing is unavailable right now. No shots were ordered or charged."}
            value.pop("capabilities", None)
    if isinstance(value, dict) and "plan" in value and isinstance(value.get("jobs"), list):
        value = {**value, "jobs": [member_job(x) if isinstance(x, dict) else x for x in value["jobs"]]}
    if isinstance(value, dict) and (
        (value.get("kind") in ("video", "presenter", "image", "carousel") and "status" in value)
        or (value.get("tool") == "creative") or ("plan" in value and "jobs" in value and "status" in value)
    ):
        clean = member_job(value)
        if clean is not value and value.get("tool") == "creative":
            return {k: v for k, v in clean.items() if k not in ("source", "note")}
        return clean
    return value
