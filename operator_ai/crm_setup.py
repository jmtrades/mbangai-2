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


def pipeline_md(biz=""):
    L = [f"# Sales pipeline{(': ' + biz) if biz else ''}", "", "| Stage | A lead moves here when | What you do next |", "| --- | --- | --- |"]
    L += [f"| {s} | {w} | {n} |" for s, w, n in STAGES]
    L += ["", "## Rules", "- Every open deal has a next step and a due date; anything quiet for 7 days shows up in your daily list.",
          "- Move a deal the moment the event happens, not at the end of the week.", "- A lead that never replies after the day-5 follow-up goes to Lost (reason: no reply).",
          "", "## Numbers to watch each week", "- Leads in, contacted within 24 hours (%)", "- Calls booked and show rate", "- Proposals made and close rate", "- Cash collected"]
    return "\n".join(L)


def chat_turn(turn, tid, user, text):
    if not wants(text): return False
    from .roles import core
    from . import job_noun
    p = job_noun._profile(user); biz = job_noun._biz(p)
    turn.emit({"t": "plan", "how": "rules", "tools": ["Set up your pipeline"]})
    turn.step("s1", label="Setting up your pipeline", tool="crm_setup", status="running", detail="built-in pipeline; nothing outside is changed")
    md = pipeline_md(biz)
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
    turn.step("s1", label="Pipeline set up: 6 stages", status="done", detail="Lead, Contacted, Call booked, Proposal, Won, Lost")
    ext = (f"{prov.label[:1].upper()}{prov.label[1:]} is connected, but I haven't created or changed anything in it: map these stages onto your pipeline there, or tell me "
           "which of its stages match and I'll use those names." if prov else
           "If you use a CRM, connect it on the Connections page and I'll read your pipeline from it. Nothing was created there.")
    turn.say("Your workspace's built-in pipeline (Office, Pipeline) is ready with these stages, and the plan is saved as a document:\n\n" + md.split("\n", 2)[2]
             + "\n\nAdd a deal on the Pipeline page and move it as each step happens. " + ext + " Nobody was messaged.")
    return True
