"""Narrow chat requests with explicit duration, placement or a saved image."""
import re



def static_spec(text):
    found = re.fullmatch(
        r"(?:please\s+)?(?:make|create|generate|render)(?: me)?\s+([1-3]|one|two|three)"
        r"\s+static (?:ads?|ad images?)(?:\s+(?:in|at|for)\s+(4:5|9:16|1:1|16:9))?[.! ]*",
        text.strip(), re.I)
    if found:
        value, aspect = found.groups()
        return {"count": int(value) if value.isdigit() else
                "zero one two three".split().index(value.lower()), "aspect": aspect or "4:5"}
    return None


def animate(text):
    return bool(re.fullmatch(r"(?:please )?animate (?:this|the last|that) (?:image|photo|picture)"
                             r"(?: (?:for |into (?:a )?)?\d{1,2}[- ]?(?:s|seconds?)(?: (?:clip|video))?)?[.! ]*",
                             text.strip(), re.I))


def request(text):
    if static_spec(text):
        return {"tool": "build", "skill": "ads", "request": text}
    if animate(text) or re.fullmatch(
            r"(?:please )?(?:make|create|generate|render)(?: me)? (?:a |an )?\d+[- ]?(?:minutes?|mins?|seconds?|secs?|s)"
            r" (?:vsl|video sales letter|video ad)(?: (?:with|without) sound)?[.! ]*", text.strip(), re.I):
        return {"tool": "creative", "kind": "video", "prompt": text}
    return None


def thread_image(user, thread_id):
    """Never infer the reference from another chat or choose between several candidates."""
    from . import agent, creative_jobs, member_context
    if not thread_id:
        return None
    images = [row for row in agent.library(user)
              if row.get("type") == "creative" and row.get("kind") == "image"
              and str(row.get("thread_id")) == str(thread_id)]
    if not images:
        return None
    last = images[0]
    if (not last.get("message_id") or last.get("status") != "done"
            or last.get("aspect") not in ("9:16", "16:9", "1:1")
            or sum(row["message_id"] == last["message_id"] for row in images) != 1
            or not creative_jobs.can_reference(last["id"], user["username"], member_context.FOR_CLIENT.get())):
        return None
    return last
