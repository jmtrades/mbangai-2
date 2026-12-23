"""live-fixes-2 (#11): "Set up my CRM pipeline" ended in "What do you want me to build or fix first?" with AI off (and "build me a CRM
pipeline" wrote an acquisition plan and asked what they sell). Setting up a pipeline needs no AI: the workspace has a built-in pipeline
(office.STAGES). This answer lays out the stages with the rule that moves a lead into each one, the follow-up rule and the numbers to
watch, saves it as a document, and says plainly what it did NOT do: nothing is created or changed in an outside CRM (GoHighLevel etc.)
from here, nobody is messaged."""
import re

ASK = re.compile(r"\b(?:set\s?up|setup|build|create|make|design|map\s+out|organi[sz]e|structure|plan)\b[^.?!\n]{0,40}?\b(?:crm\s+)?(?:sales\s+)?pipeline\b"
                 r"|\bcrm\s+set\s?up\b", re.I)
NOT = re.compile(r"\b(?:what(?:'s| is)\s+in|pull|get|check|live numbers|meta ads?|roas|campaigns?|show|report|summary|summari[sz]e|how many|export|download|excel|spreadsheet|csv|pdf|review|data\s+pipeline|content\s+pipeline|"
                 r"hiring\s+pipeline|recruit\w*|add\s+\w+\s+to|move\s+\w+\s+to)\b", re.I)

STAGES = [("Lead", "a new enquiry, form fill or reply lands", "reply within 24 hours"),
          ("Contacted", "you've sent the first personal reply or called", "follow up on day 2 and day 5 if they go quiet"),
          ("Call booked", "a call is on the calendar", "send the reminder and the pre-call questions"),
          ("Proposal", "you've made the offer with a price", "follow up within 48 hours with one clear next step"),
          ("Won", "they've paid or signed", "start onboarding the same day"),
          ("Lost", "they said no or went quiet after the follow-ups", "tag the reason; re-contact in 60-90 days")]


def wants(text):
    t = str(text or "")
    return bool(t and len(t) < 500 and ASK.search(t) and not NOT.search(t) and "[Attached " not in t)


_LIST = re.compile(r"\bstages?\s*(?:are|as|like|of|named|called)?\s*[:=-]\s*(.+)|\bstages?\s+(?:named|called|are|of)\s+(.+)", re.I | re.S)
_ABOUT = [(s.lower(), w, n) for s, w, n in STAGES] + [
    ("showed", "they turned up to the call", "make the offer, or agree the next step before you hang up"),
    ("no show", "they missed the call", "message within the hour with two new times"),
    ("qualified", "they fit who you help and have the problem now", "offer two times for a call"),
    ("nurture", "they aren't ready yet", "send one useful message every two weeks"),
    ("follow up", "they need a reply or more time", "set the date of the next message")]
_SAME = (("new lead", "lead"), ("new", "lead"), ("enquiry", "lead"), ("inquiry", "lead"), ("booked", "call booked"), ("call scheduled", "call booked"), ("scheduled", "call booked"),
         ("closed won", "won"), ("closed", "won"), ("paid", "won"), ("signed", "won"), ("closed lost", "lost"), ("dead", "lost"), ("showed up", "showed"), ("show", "showed"), ("attended", "showed"),
         ("no-show", "no show"), ("offer made", "proposal"), ("proposal sent", "proposal"), ("offer", "proposal"), ("follow-up", "follow up"), ("reached out", "contacted"))


def named_stages(text):
    """The stages the member typed ("stages: new lead, booked, showed, closed"), in their order and words. [] when they named none."""
    m = _LIST.search(str(text or ""))
    if not m: return []
    body = (m.group(1) or m.group(2)).strip()
    multi = [x for x in body.split("\n") if x.strip()]
    if len(multi) >= 2 and not re.search(r",|->|\u2192|>", multi[0]): parts = multi
    else: parts = re.split(r"\s*(?:,|;|->|=>|\u2192|>|\||/)\s*", re.split(r"(?<=\w)[.!?](?:\s|$)|\n", body, maxsplit=1)[0])
    if len(parts) >= 2 and re.search(r"\s+(?:and|then)\s+", parts[-1], re.I): parts[-1:] = re.split(r"\s+(?:and\s+then|and|then)\s+", parts[-1], flags=re.I)
    out = []
    for p in parts:
        p = re.sub(r"^\s*(?:[-*\u2022]|\d{1,2}[.)])?\s*(?:(?:and\s+then|and|then)\s+)?", "", p, flags=re.I).strip(" .\"'")
        if p and len(p) <= 40 and p.lower() not in [x.lower() for x in out]: out.append(p[:1].upper() + p[1:])
    return out[:15] if len(out) >= 2 else []


def rows(names):
    """(stage, when a lead moves in, what to do next) for the member's own stage names. A name we have no rule for says so."""
    if not names: return STAGES
    about = {s: (w, n) for s, w, n in _ABOUT}; same = dict(_SAME); out = []
    for s in names:
        k = re.sub(r"\s+", " ", s.lower()).strip(); w = about.get(k) or about.get(same.get(k, ""))
        out.append((s, *(w or (f"the {k} step has happened", "decide the next step and give it a date"))))
    return out


def pipeline_md(biz="", stages=None):
    L = [f"# Sales pipeline{(': ' + biz) if biz else ''}", "", "| Stage | A lead moves here when | What you do next |", "| --- | --- | --- |"]
    L += [f"| {s} | {w} | {n} |" for s, w, n in (stages or STAGES)]
    lost = any(s.lower() in ("lost", "closed lost", "dead") for s, _, _ in (stages or STAGES))
    L += ["", "## Rules", "- Every open deal has a next step and a due date; anything quiet for 7 days shows up in your daily list.",
          "- Move a deal the moment the event happens, not at the end of the week.",
          "- A lead that never replies after the day-5 follow-up goes to Lost (reason: no reply)." if lost else "- Tag a lead that never replies after the day-5 follow-up, so it isn't counted as open.",
          "", "## Numbers to watch each week"]
    L += ["- Leads in, contacted within 24 hours (%)", "- Calls booked and show rate", "- Proposals made and close rate", "- Cash collected"] if not stages or stages is STAGES else \
         ["- New leads in"] + [f"- How many move from {a[0]} to {b[0]} (%)" for a, b in zip(stages, stages[1:])] + ["- Cash collected"]
    return "\n".join(L)


def chat_turn(turn, tid, user, text):
    if not wants(text): return False
    turn.emit({"t": "plan", "how": "rules", "tools": ["Set up your pipeline"]})
    _set_up(turn, "s1", user, text)
    return True


def t_crm_setup(turn, sid, c, user):
    """The same answer when a plan names it as a tool."""
    _set_up(turn, sid, user, str(c.get("request") or getattr(turn, "user_text", "") or ""))
    return {"tool": "crm_setup", "final": True}


def _set_up(turn, sid, user, text):
    from .roles import core
    from . import job_noun
    p = job_noun._profile(user); biz = job_noun._biz(p)
    turn.step(sid, label="Setting up your pipeline", tool="crm_setup", status="running", detail="built-in pipeline; nothing outside is changed")
    names = named_stages(text); stages = rows(names); md = pipeline_md(biz, stages)
    did = None
    try:
        did = core.save(user, "crm_pipeline", "Sales pipeline", text, md, meta={"ai": False})
        core.emit_deliverable(turn, did, user)
    except Exception:
        import traceback; traceback.print_exc()
    try:
        from . import crm
        prov = crm.provider()
    except Exception:
        prov = None
    turn.step(sid, label=f"Pipeline {'planned' if names else 'set up'}: {len(stages)} stages", status="done", detail=", ".join(s for s, _, _ in stages))
    ext = (f"{prov.label[:1].upper()}{prov.label[1:]} is connected, but I haven't created or changed anything in it: map these stages onto your pipeline there, or tell me "
           "which of its stages match and I'll use those names." if prov else
           "If you use a CRM, connect it on the Connections page and I'll read your pipeline from it. Nothing was created there.")
    lead = (f"Here's your {len(stages)}-stage pipeline, in the order you gave, saved as a document. The Pipeline page in Office keeps its own standard stages, so use this as your working plan:\n\n" if names else
            "Your workspace's built-in pipeline (Office, Pipeline) is ready with these stages, and the plan is saved as a document:\n\n")
    turn.say(lead + md.split("\n", 2)[2]
             + "\n\nAdd a deal on the Pipeline page and move it as each step happens. " + ext + " Nobody was messaged.")
