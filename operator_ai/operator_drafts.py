"""Pure operator drafts. The caller saves one deliverable and one internal review card."""
from . import content_engine, guardrails, outreach_loop, vslfunnel, webinarrun

DOMAINS = {"page": "funnel", "title": "webinar", "opener": "outreach", "messages": "outreach",
           "show-up reminders": "funnel", "posts": "organic"}


def build(kind, profile, baseline=None):
    """Return the builder name and reviewable copy. Never manufacture a recipient or a meeting."""
    p = profile
    who, offer = p.get("avatar"), p.get("offer")
    if not (who and offer):
        return None, "What are you offering and who should it reach?"
    if kind in ("page", "title", "posts") and not p.get("result"):
        return None, "What result is the offer designed to help with?"
    args = {**p, "who": who}
    brand = p.get("business_name") or ""
    if kind == "page":
        page = vslfunnel.rules_copy(args, brand)
        # Isolate the headline change. Preserve the control page's other fields.
        new = next((h for h in page["headlines"] if h != baseline), None)
        if not new:
            return None, "Which headline is on the current page?"
        return "landing_page", f"## Headline to test\n{new}\n\nKeep the existing body, form and call to action."
    if kind == "title":
        args["voice"] = webinarrun.voice_of(p.get("tone") or "")
        web = webinarrun.rules_web(args, brand)
        title = web["title"] if web["title"] != baseline else web["headline"]
        return "webinar_title", f"## Webinar title\n{title}\n\n{web['sub']}"
    if kind == "show-up reminders":
        ladder = outreach_loop.draft_ladder(brand, profile=p)["drafts"]
        return "booking_reminders", "\n\n".join(f"## {x['when'].capitalize()}\n{x['text']}" for x in ladder)
    if kind == "posts":
        posts = []
        for i in range(3):
            post = content_engine.script_for({"key": "demonstration", "round": i, "angle": baseline}, p)
            posts.append(f"## Post {i + 1}\n{post['hook']}\n\n{post['body']}\n\n{post['cta']}")
        return "organic_posts", "\n\n".join(posts)
    if kind in ("opener", "messages"):
        # A recorded variant name is a tracking label, never the prospect's business name.
        trial = outreach_loop.draft_opener("", profile=p)
        if trial["guard"]["blocked"]:
            return None, "Review the claims in your offer before drafting messages."
        copy = f"## Opening message\n{trial['body']}"
        if kind == "opener":
            return "outreach_opener", copy
        for day in (3, 7, 14):
            follow = outreach_loop.draft_followup("", day=day, profile=p)
            if follow["guard"]["blocked"]:
                return None, "Review the proposed follow-up with your team."
            copy += f"\n\n## Day {day}\n{follow['body']}"
        return "outreach_sequence", copy
    raise ValueError("Unsupported operator draft")


def checked(kind, profile, baseline):
    builder, text = build(kind, profile, baseline)
    if builder and (guardrails.check(text, client_asset=True)["blocked"] or vslfunnel.bad_text(text)):
        return None, "Review the offer and its evidence before using this draft."
    return builder, text
