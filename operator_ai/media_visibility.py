"""Presentation boundary for render jobs, including records from older releases.

The worker keeps its original reason for accounting and owner alerts. A workspace
wallet pause and a rejected supplier order are different decisions.
"""
import re

UNAVAILABLE = "This render couldn't finish. Try again later."
COPY_READY = ("This render couldn't finish. The copy and the creative briefs are ready. "
              "We took no credits from your MBang AI balance for this render. Try again later.")
_CODES = {"no_credits", "empty_balance", "insufficient_provider_funds", "provider_balance"}
_HINT = re.compile(r"credits?|balance|funds|payment required|\b402\b|budget", re.I)
_VENDOR = r"(?:higgsfield|xai|grok imagine|(?:professional |video |ad )?(?:renders?|renderer|studio)|media provider|supplier)"
_ISSUE = r"(?:no credits?|out of credits?|low (?:on )?(?:credits?|funds)|insufficient (?:credits?|funds|balance)|(?:balance|credits?|funds|budget) (?:is |are )?(?:low|empty|depleted|exhausted|used up|insufficient|too low|unavailable)|payment required)"
_DISCLOSURE = re.compile(rf"\b{_VENDOR}\b[^.!?\n]{{0,52}}?\b{_ISSUE}\b|\b{_ISSUE}\b (?:on|at|for|from) (?:the )?{_VENDOR}\b", re.I)
_LEGACY = re.compile(r"The studio has no credits right now, so no image or video was made\. The copy and the creative briefs are ready; top up and press Generate on any card\. Nothing was charged\.", re.I)


def display_text(text):
    if not isinstance(text, str) or not _HINT.search(text):
        return text
    text = _LEGACY.sub(COPY_READY, text)
    if not _DISCLOSURE.search(text):
        return text
    # Drop the associated top-up instruction too. Keep adjacent paragraphs.
    return "\n".join(UNAVAILABLE if _DISCLOSURE.search(line) else line for line in text.split("\n"))


_RAW = re.compile(r"\b(?:no_credits|empty_balance|402|insufficient[_ ](?:funds|balance|credits?)|payment required)\b", re.I)


def member_job(job):
    """Produce a copy for a render card, poll result, cut or model context."""
    status = job.get("status")
    if status in ("paused_for_credits", "needs_choice", "needs_credits", "needs_quote") or job.get("wallet_blocked") is True:
        return job
    fields = ("reason", "stage", "message", "fail", "error", "detail", "renderer")
    if str(status) not in _CODES and not any(
        str(job.get(k) or "").lower() in _CODES or
        _RAW.search(str(job.get(k) or ""))
        or _DISCLOSURE.search(str(job.get(k) or "")) for k in fields if job.get(k)
    ):
        return job
    out = {k: v for k, v in job.items() if k not in (*fields, "provenance", "owner_note", "choice")}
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
