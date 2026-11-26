"""Delphi-parity section 4 / P1-1, P1-2: from a grounded coach answer to a real job in one tap.

offer()  the actions[] a finished coach answer carries. Only on a covered answer that kept a source; never on a refusal.
start()  begins the chosen job on the EXISTING agent path (agent.new_thread + agent.post). Nothing is sent or spent here: the
         agent's own builders meter themselves and put anything outbound in the approval queue, as they do from the chat.
No second approval system, no new sender. The coach never says a job was launched or sent.
"""
import json
import re

from . import db

NOTE = "I can build this next. Anything that would send or spend sits in your approval queue until you approve it."

# kind -> (id, label, what the question must be about, the request handed to the agent)
KINDS = [
    ("webinar", "build_webinar", "Build this webinar", r"\bwebinars?\b",
     "Build my webinar: the registration page, the running order and the follow-up drafts."),
    ("vsl", "build_vsl", "Draft this VSL", r"\bvsl\b|\bsales video\b|\bvideo sales letter\b",
     "Draft my VSL script."),
    ("funnel", "build_funnel", "Build this funnel", r"\bfunnels?\b|\blanding page\b|\bopt-?in page\b|\bconfirmation page\b|\bthank[- ]you page\b|\bapplication (?:form|page)\b",
     "Build my funnel pages as drafts."),
    ("ads", "build_ads", "Make these ads", r"\bads?\b|\bcreatives?\b|\bhooks?\b",
     "Draft an ad pack for my offer: hooks, copy and creative briefs."),
    ("outreach", "draft_outreach", "Draft these messages", r"\bfollow[- ]?ups?\b|\breminders?\b|\bemails?\b|\boutreach\b|\bdms?\b|\bno-?shows?\b|\bretarget\w*\b",
     "Write follow-up message drafts for my leads: the email and text wording only. Drafts only, nothing sent."),
    ("booking", "set_up_booking", "Set up booking", r"\bbook(?:ing|ed)?\b|\bcalendar\b|\bsetter\b",
     "Set up my booking flow as a draft."),
]
_BY_ID = {k[1]: k for k in KINDS}
MAX_ACTIONS = 2


def offer(question, out):
    """actions[] for a finished coach payload. [] unless the answer is covered and still carries a source."""
    if not isinstance(out, dict): return []
    if out.get("covered") not in ("yes", "partial") or out.get("not_covered_honest") or out.get("general_advice"): return []
    if not out.get("citations"): return []
    q = question or ""
    acts = []
    for kind, aid, label, pat, _req in KINDS:
        if re.search(pat, q, re.I):
            acts.append({"id": aid, "label": label, "kind": kind, "payload": {"brief": q[:400]}, "needs_approval": True, "note": NOTE})
        if len(acts) >= MAX_ACTIONS: break
    return acts


def _coach_run(run_id, user):
    r = db.q("SELECT input, output, subject FROM runs WHERE id=? AND agent='coach'", (int(run_id),), one=True)
    if not r: raise ValueError("That answer was not found. Ask the question again.")
    try: inp, outp = json.loads(r["input"] or "{}"), json.loads(r["output"] or "{}")
    except (TypeError, ValueError): raise ValueError("That answer was not found. Ask the question again.")
    owner_of_run = inp.get("student") or r["subject"] or ""
    if user.get("role") != "owner" and owner_of_run != user.get("username"):
        raise PermissionError("That answer belongs to another account.")
    return inp, outp


def start(run_id, action_id, user):
    """Start the action a coach answer offered. The action must be on that answer (a refused answer offers none).
    Returns {"thread_id", "message_id", "kind", "sent": False, "note"}: the job runs in the agent chat, under its approvals."""
    if action_id not in _BY_ID: raise ValueError("Unknown action.")
    inp, outp = _coach_run(run_id, user)
    act = next((a for a in outp.get("actions") or [] if a.get("id") == action_id), None)
    if not act: raise ValueError("That answer does not offer this action.")
    kind, _aid, label, _pat, request = _BY_ID[action_id]
    brief = str((act.get("payload") or {}).get("brief") or inp.get("question") or "")[:400]
    if kind == "outreach":   # the agent routes on build words; a message draft about a webinar must not start a webinar build
        for w, rep in (("webinars", "live sessions"), ("webinar", "live session"), ("funnels", "sign-up flows"), ("funnel", "sign-up flow"), ("vsl", "sales video")):
            brief = re.sub(rf"\b{w}\b", rep, brief, flags=re.I)
    from . import agent
    tid = agent.new_thread(user, label)
    text = f"{request}\n\nIt is for the question I just asked the coach: {brief}\n\nKeep everything as drafts. Anything that sends or spends must wait for my approval."
    mid = agent.post(tid, user, text)
    db.audit(user.get("username") or "", "coach_action_started", f"run:{int(run_id)}", f"{action_id} -> thread:{tid}")
    return {"thread_id": tid, "message_id": mid, "kind": kind, "sent": False, "note": NOTE}
