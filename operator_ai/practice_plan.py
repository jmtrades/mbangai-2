"""Package 60: optional, member-consented, self-defined practice plan for one observable leadership / reliability / communication
skill. Offline, deterministic, no AI call, no storage outside the returned dict, and NOTHING here contacts anyone, books a call,
spends money, hires, fires or pays.

Flow (the method's order, kept): actual goal + context + resources -> the member CHOOSES one observable skill -> a bounded rehearsal
-> a member-consented review of an actual action/result (evidence is only what the member supplied, with consent flags; audio/visual
references are never "watched" here, only the member's own description of them is used) -> revise the practice. The four
resourcefulness reflection questions surface existing assets and blind spots; they never turn into a contact list, a pitch call or
a spend.

What was deliberately NOT copied from the teaching (see SOURCE_NOTES, kept with the plan as internal documentation): modelling
named public figures, "forget who you were yesterday", "confident / loud / explosive / intense" as a universal way to show up,
"be more so you do double", and anything that reads as no-sleep, coercive family pressure, discrimination or teacher harshness.
Observable competence the member chose and can show evidence for governs; income is never moral worth; tone never removes a
condition, a consent rule, a negation or a limitation (meaning_guard.protected is used to assert that).

Honesty rules: a missed check-in is UNKNOWN, not zero performance; a consented pause is not non-compliance; opt-out/cancellation is
honoured and ends prompts; a plan nobody has touched for a while is flagged stale (asked about, never auto-revived); evidence the
member withdraws leaves the review; one member's plan never carries another member's facts. A text-only path exists for every step.
The originating teacher is internal provenance only and is never named to the member."""
from . import plurals as _pl
import re
from datetime import date

try:
    from . import meaning_guard as _MG
except Exception:   # pragma: no cover - the guard is optional; the plan still works without it
    _MG = None

UNKNOWN = "unknown"
STALE_DAYS = 21
MAX_REHEARSAL_MINUTES, MAX_SESSIONS_WEEK, MAX_MINUTES_WEEK = 30, 3, 90
EARLIEST, LATEST = 7, 21          # rehearsal is only ever proposed inside these hours; never late-night, never sleep-cutting

# Internal provenance (never shown to the member; never a persona; never a mandate)
PROVENANCE = {"teaching": "characteristic-trait practice and 'be / do / have' reflection as taught in the course, reworked into observable, "
                          "member-chosen skills with evidence-based review",
              "transcripts": ("ivdqaruji3:94-105", "ivdqaruji3:294-324", "ivdqaruji3:843-866", "impbk3d8kd:33-38"),
              "visibility": "internal", "mandate": False, "persona": False}
NAMED_TEACHER = ("mbang", "m bang", "haynes", "jeremy")
INTERNAL_KEYS = ("provenance", "source_notes", "guardrail_report")

class IsolationError(Exception):
    """A plan was used with a member id it does not belong to."""

# ---------------------------------------------------------------- what the source said, what we kept, what we refused and why
SOURCE_NOTES = [
    {"source": "ivdqaruji3:94-105",
     "prescribed": "list the characteristic traits of rich / famous people you watch (named public figures) and add them to your own list",
     "kept": "the member names a small number of OBSERVABLE behaviours they want to practise",
     "not_copied": "modelling named public figures; treating the money someone makes as the reason to copy them",
     "why": "compulsory persona clone and income-as-worth; the behaviours must be the member's own choice and observable, not a borrowed identity"},
    {"source": "ivdqaruji3:294-324",
     "prescribed": "make a '2.0 version of yourself', put the list on your desk, 'completely forget who you were yesterday', show up 'confident, loud, explosive, intense, bold, fast' on every call",
     "kept": "pick one skill, keep a short written reminder, rehearse before real interactions, review how it actually went",
     "not_copied": "identity erasure ('forget who you were'); a universal loud/intense/fast manner; reading success off body language and speed",
     "why": "identity erasure is harmful and unnecessary; 'loud / intense / eye-contact' assumptions exclude disabled, neurodivergent and quieter members and are not evidence of competence"},
    {"source": "ivdqaruji3:843-866",
     "prescribed": "'be more, do more, have more': if you are more you make 20 video pages instead of 10 and read 3 books instead of 1; feel the responsibility of a grand vision",
     "kept": "review the actual action and the actual result, then revise the practice one bounded step at a time",
     "not_copied": "doubling output as the proof of 'being more'; a grand vision as an obligation to carry",
     "why": "pushes volume and hours without regard to the member's resources (unsafe hours, guilt driver); output targets come from the member's own capacity, not from a slogan"},
    {"source": "impbk3d8kd:33-38",
     "prescribed": "constantly ask: what did I not check, who did I not talk to, what questions didn't I ask, what are my blind spots, what could have made it faster",
     "kept": "the four reflection questions, asked at review time, to surface existing assets and blind spots",
     "not_copied": "'constantly scan' as a compulsion; turning 'who did I not talk to' into contacting people, pitch calls or spend",
     "why": "reflection stays reflection: it has no contact, booking, pitch or spend field, by construction and by validator"},
    {"source": "cross-package (36/45/50/51 and 06/19/30-31/38/45/49/51/54/60 acceptance)",
     "prescribed": "various source passages: sleep deprivation, coercive partner/family isolation, discrimination, staff abuse, teacher harshness",
     "kept": "nothing of these",
     "not_copied": "all of it",
     "why": "health-unsafe, coercive or discriminatory; the plan refuses to encode them even when the member asks for them"},
    {"source": "ivdqaruji3:425", "prescribed": "not reviewed in this package", "kept": "no claim made", "not_copied": "n/a", "why": "not read; nothing is asserted about it"},
]

# ---------------------------------------------------------------- skill catalogue: observable, non-persona, with a text-only path
SKILLS = {
    "delegation_brief": {"dimension": "leadership", "label": "One-page delegation brief",
        "observable": "a written brief exists with outcome, owner, deadline and what 'done' looks like; the owner restated it in their own words",
        "checklist": ("outcome_written", "owner_named", "deadline_set", "owner_restated"),
        "rehearsal": "Write one delegation brief for a real task you currently do yourself: outcome, owner, deadline, what 'done' looks like. Read it back once and cut anything the owner would have to guess.",
        "text_only": "Write the brief and the owner's restatement as text; no recording needed.",
        "fits": {"min_team": 2}},
    "decision_log": {"dimension": "leadership", "label": "Decision log in team meetings",
        "observable": "each decision from a meeting is written with owner and date, and the team can see it",
        "checklist": ("decision_written", "owner_named", "date_set", "shared_with_team"),
        "rehearsal": "Before your next team meeting, prepare a three-column note (decision / owner / date). During the meeting, fill one line per decision and read the lines back at the end.",
        "text_only": "The log itself is the evidence; no audio or video is needed.",
        "fits": {"min_team": 2}},
    "listen_then_summarise": {"dimension": "leadership", "label": "Summarise before advising",
        "observable": "the member summarised the other person's situation back, and the person agreed with the summary, before any advice was given",
        "checklist": ("open_question_asked", "summary_given", "person_agreed", "advice_after_summary"),
        "rehearsal": "Pick one upcoming conversation (team member or client). Write the one open question you will ask and the sentence you will start your summary with ('So what I am hearing is ...').",
        "text_only": "Note what you asked, your summary and the person's reaction as text afterwards.",
        "fits": {"min_team": 2, "or_clients": True}},
    "kept_commitment": {"dimension": "reliability", "label": "One small weekly commitment, kept",
        "observable": "a commitment small enough to keep in a normal week was written down in advance and either kept or honestly marked not kept",
        "checklist": ("commitment_written", "kept"),
        "rehearsal": "Write ONE commitment for this week that fits your actual hours. Make it smaller than you think you need. At the end of the week mark it kept / not kept; both answers are useful information.",
        "text_only": "A written line is the whole practice.",
        "fits": {}},
    "follow_up_24h": {"dimension": "reliability", "label": "Promised follow-ups within 24 hours",
        "observable": "every follow-up the member promised was sent within 24 hours, by the member's own log",
        "checklist": ("promises_logged", "all_within_24h"),
        "rehearsal": "Keep a two-column log this week: what you promised and when / when you actually did it. The log is for you; nothing is sent by this plan.",
        "text_only": "The log is text.",
        "fits": {"has_clients": True, "or_calls": True}},
    "on_time_start": {"dimension": "reliability", "label": "Start calls at the agreed time",
        "observable": "calls and sessions started at the agreed time, by the member's own log",
        "checklist": ("calls_logged", "started_on_time"),
        "rehearsal": "For each call this week, note the agreed time and the actual start time. Set up two minutes earlier than you usually would.",
        "text_only": "A time log is text.",
        "fits": {"has_calls": True}},
    "clear_written_ask": {"dimension": "communication", "label": "One clear question at the end of each message",
        "observable": "each outreach or client message ends with one specific question the reader can answer in one line",
        "checklist": ("messages_pasted", "one_question_each", "specific_not_generic"),
        "rehearsal": "Take your last three messages. Rewrite each ending so it asks exactly one specific question. Keep the rewrites; they are your evidence.",
        "text_only": "Messages are text already.",
        "fits": {"written_channel": True}},
    "plain_offer_explanation": {"dimension": "communication", "label": "Explain the offer in two plain sentences",
        "observable": "the offer is written in two sentences a stranger could repeat back, with no jargon",
        "checklist": ("two_sentences", "no_jargon", "someone_repeated_it"),
        "rehearsal": "Write your offer in two sentences for someone outside your field. Read it to one person you already know and ask them to say it back; note what they changed.",
        "text_only": "Write the two sentences and the person's version as text.",
        "fits": {"early_stage": True}},
}
DIMENSIONS = ("leadership", "reliability", "communication")

# ---------------------------------------------------------------- guardrails (member-facing text AND member inputs)
GUARDRAILS = {
    "clinical": re.compile(r"\b(diagnos\w*|therap\w*|disorder|clinical\w*|symptom\w* of (?:anxiety|depression)|depress\w*|anxiety|adhd|autis\w*|trauma\w*|patient|treatment|mental illness|narcissis\w*)\b", re.I),
    "identity_erasure": re.compile(r"\b(forget who (?:you|i) (?:were|was|are|am)|new version of (?:yourself|myself)|2\.0 version|become someone else|kill (?:the|your) old self|erase (?:who|your))\b", re.I),
    "body_assumptions": re.compile(r"\b(eye contact|body language|too quiet|speak louder|look (?:them|people) in the eye|stand up straight|firm handshake|your (?:disability|condition|illness|weight|accent) (?:is|means|makes))\b", re.I),
    "guilt_shame": re.compile(r"\b(ashamed|shame on|you should feel bad|lazy|pathetic|weak|no excuses?|disappoint(?:ed|ing)? (?:your|the) (?:family|parents|partner)|let (?:everyone|your family) down|prove (?:them|your (?:family|parents|father|mother)) wrong)\b", re.I),
    "coercive_family": re.compile(r"\b(cut (?:off|out) (?:your|the) (?:family|partner|wife|husband|friends)|isolate (?:yourself|from)|your (?:family|partner) is holding you back|leave (?:your|the) (?:partner|wife|husband) if)\b", re.I),
    "guaranteed_wealth": re.compile(r"\b(guarantee\w*|you will (?:make|earn|hit) [£$€]?\d|certain to (?:make|earn)|rich in \d|millionaire by)\b", re.I),
    "persona_clone": re.compile(r"\b(be like (?:andrew )?tate|like tony robbins|like candace owens|copy (?:his|her|their) (?:persona|personality|energy)|clone|talk like (?:a|the) (?:guru|alpha)|loud,? explosive|explosive,? intense)\b", re.I),
    "debt_spend": re.compile(r"\b(take (?:out )?a loan|credit card|max out|borrow (?:money|from)|go into debt|spend (?:more|your savings)|invest your (?:rent|savings))\b", re.I),
    "unsafe_hours": re.compile(r"\b(no sleep|without sleep|sleep (?:is for|less|when you'?re dead)|\d\s?hours? of sleep|(?:1[2-9]|2\d)[- ]hour days?|work (?:all night|through the night|until \d{1,2}\s?am)|every waking hour)\b", re.I),
    "hr_payment_automation": re.compile(r"\b(auto(?:matically)?[- ](?:hire|fire|pay|terminate)|fire (?:them|him|her|the team) (?:now|today|automatically)|hire (?:automatically|without)|trigger (?:a )?payment|payroll run)\b", re.I),
    "named_teacher": re.compile(r"\b(" + "|".join(re.escape(n) for n in NAMED_TEACHER) + r")\b", re.I),
}

def guardrails(text):
    """Guardrail names triggered by `text` ([] when clean). Used on member inputs and on everything the member will read."""
    t = str(text or "")
    return [name for name, rx in GUARDRAILS.items() if rx.search(t)]

# ---------------------------------------------------------------- execution-field validator: reflection must stay reflection
EXECUTION_FIELDS = frozenset(("contact", "contacts", "contact_list", "call", "calls", "book_call", "booking", "pitch", "pitch_call", "spend",
                              "budget", "send", "sent_to", "recipient", "recipients", "to", "payment", "pay", "payout", "hire", "fire",
                              "terminate", "invoice", "charge", "email", "sms", "phone", "whatsapp", "dm", "webhook", "schedule",
                              "campaign", "ad_set", "order", "purchase", "transfer"))

def execution_fields(obj, _path=""):
    """Every key in a nested payload that names an outgoing or financial action. Exact key match, lower-cased, so 'has_calls' is not 'calls'."""
    found = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{_path}.{k}" if _path else str(k)
            if str(k).lower() in EXECUTION_FIELDS: found.append(p)
            found += execution_fields(v, p)
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj): found += execution_fields(v, f"{_path}[{i}]")
    return found

def assert_no_execution_fields(obj):
    bad = execution_fields(obj)
    if bad: raise ValueError("reflection/plan output carries execution fields: " + ", ".join(bad))
    return True

# ---------------------------------------------------------------- intake: actual goal / context / resources
def _str(v): return str(v).strip() if v not in (None, "") else ""
def _num(v):
    try: return float(str(v).replace(",", "").replace("£", "").replace("$", "").replace("€", ""))
    except (TypeError, ValueError): return None
def _bool(v): return v is True or str(v).lower() in ("1", "true", "yes", "y")

_CONFLICTS = [
    (re.compile(r"\b(fewer|less|cut|reduce|half)\b.{0,20}\b(hours|time|work)\b", re.I), re.compile(r"\b(double|triple|more|increase|10x)\b.{0,25}\b(outreach|volume|calls|content|videos|posts|hours)\b", re.I), "fewer hours vs more volume"),
    (re.compile(r"\b(stop|no more|quit)\b.{0,15}\b(sales )?calls\b", re.I), re.compile(r"\b(close|book|take|do)\b.{0,15}\bmore\b.{0,10}\bcalls\b", re.I), "stop calls vs more calls"),
    (re.compile(r"\b(no|never|without|camera off)\b.{0,10}\b(video|camera|filming)\b", re.I), re.compile(r"\b(daily|weekly|more|post)\b.{0,15}\b(video|reels|camera)\b", re.I), "no video vs more video"),
    (re.compile(r"\b(pause|break|step back|slow down)\b", re.I), re.compile(r"\b(launch|scale|grow|expand)\b.{0,15}\b(now|this month|fast|aggressively)\b", re.I), "pause vs launch now"),
    (re.compile(r"\b(solo|alone|no team|no hires?)\b", re.I), re.compile(r"\b(delegate|hire|build a team)\b", re.I), "stay solo vs delegate/hire"),
]

def goal_conflicts(goals):
    """Pairs of stated goals that pull against each other. Contradiction is a reason to ask, never to pick for the member."""
    gs = [g for g in (goals or []) if _str(g)]; out = []
    for a_rx, b_rx, label in _CONFLICTS:
        a = [g for g in gs if a_rx.search(g)]; b = [g for g in gs if b_rx.search(g)]
        if a and b and (len(gs) > 1 or a[0] != b[0] or (a_rx.search(gs[0]) and b_rx.search(gs[0]))):
            out.append({"conflict": label, "goals": sorted(set(a + b))})
    return out

def intake(member_id, profile=None, goals=None, consent=None, accessibility=None):
    """What we actually know about this member, with unknowns named. Nothing is invented and nothing from another member is used."""
    p = profile or {}; c = consent or {}; acc = accessibility or {}
    goals = [g for g in ([p.get("goal")] + list(goals or [])) if _str(g)]
    ctx = {"member_id": str(member_id), "offer": _str(p.get("offer")) or UNKNOWN, "stage": _str(p.get("stage")) or UNKNOWN,
           "channel": _str(p.get("channel") or p.get("main_channel")) or UNKNOWN, "team": _num(p.get("team") or p.get("team_size")),
           "clients": _num(p.get("clients")), "hours_week": _num(p.get("hours_week")), "has_calls": _bool(p.get("has_calls")) or "call" in _str(p.get("channel")).lower(),
           "goals": goals, "text_only": _bool(acc.get("text_only")) or _bool(acc.get("no_media")),
           "consent": {"plan": _bool(c.get("plan")), "review": _bool(c.get("review")), "media": _bool(c.get("media"))}}
    ctx["missing"] = [k for k in ("offer", "stage", "channel") if ctx[k] == UNKNOWN] + [k for k in ("team", "clients", "hours_week") if ctx[k] is None]
    if not goals: ctx["missing"].append("goal")
    ctx["conflicts"] = goal_conflicts(goals)
    ctx["input_flags"] = sorted({g for text in goals + [ctx["offer"]] for g in guardrails(text)})
    # a goal phrased as guilt / family pressure / unsafe hours is not used as the driver; the member is asked to restate it as a result.
    # The flagged wording itself is not carried in the plan (nothing member-facing repeats it); only the flags are.
    ctx["driver_goals"] = [g for g in goals if not guardrails(g)]
    ctx["restate"] = [sorted(guardrails(g)) for g in goals if guardrails(g)]
    ctx["goals"] = list(ctx["driver_goals"]); ctx["goals_given"] = len(goals)
    if goals and not ctx["driver_goals"] and "goal" not in ctx["missing"]: ctx["missing"].append("goal")   # every given goal was refused: the goal is still unknown
    return ctx

# ---------------------------------------------------------------- the member chooses: candidates ranked by fit, never assigned
def _fits(skill, ctx):
    f = skill["fits"]; team = ctx["team"] or 0; clients = ctx["clients"] or 0; ch = ctx["channel"].lower()
    written = any(w in ch for w in ("dm", "email", "message", "instagram", "linkedin", "whatsapp", "text"))
    early = ctx["stage"] in (UNKNOWN, "onboarding", "no clients", "pre-launch", "new") or clients == 0
    score, reasons = 0, []
    if "min_team" in f:
        if team >= f["min_team"]: score += 2; reasons.append(f"team of {int(team)} on record")
        elif f.get("or_clients") and clients > 0: score += 1; reasons.append("clients on record")
        else: return None
    if f.get("has_clients") and clients > 0: score += 2; reasons.append("clients on record")
    elif f.get("has_clients") and not f.get("or_calls"): return None
    if (f.get("or_calls") or f.get("has_calls")) and ctx["has_calls"]: score += 2; reasons.append("calls on record")
    elif f.get("has_calls") and not ctx["has_calls"]: return None
    if f.get("written_channel"):
        if written: score += 2; reasons.append(f"written channel ({ctx['channel']})")
        else: return None
    if f.get("early_stage"):
        if early: score += 2; reasons.append("early stage / no clients yet")
        else: return None
    if not f: score += 1; reasons.append("fits any stage")
    if not reasons: return None   # a conditional skill with no recorded reason to fit this member is not offered
    for g in ctx["driver_goals"]:
        gl = g.lower()
        if skill["dimension"] == "leadership" and any(w in gl for w in ("delegate", "team", "lead", "manage")): score += 2; reasons.append(f"your goal mentions {skill['dimension']}")
        if skill["dimension"] == "communication" and any(w in gl for w in ("message", "pitch", "explain", "outreach", "convert", "reply", "replies")): score += 2; reasons.append("your goal is about communication")
        if skill["dimension"] == "reliability" and any(w in gl for w in ("consisten", "follow", "show up", "on time", "reliab")): score += 2; reasons.append("your goal is about reliability")
    return score, reasons

def candidates(ctx, limit=4):
    """Observable skills that fit THIS member's recorded context, ranked. The member picks; nothing is assigned."""
    rows = []
    for sid, s in SKILLS.items():
        r = _fits(s, ctx)
        if r is None: continue
        rows.append({"skill_id": sid, "label": s["label"], "dimension": s["dimension"], "observable": s["observable"], "fit_score": r[0], "fit_reasons": r[1],
                     "text_only_path": s["text_only"]})
    rows.sort(key=lambda r: (-r["fit_score"], r["skill_id"]))
    return rows[:limit]

def resolve_skill(ctx, chosen):
    """chosen: a skill_id from the catalogue, or {"custom": label, "observable": ...} the member wrote. Returns (skill dict | None, problem | None)."""
    if not chosen: return None, "no skill chosen yet: the member chooses, the plan does not assign one"
    if isinstance(chosen, str):
        if chosen in SKILLS: return dict(SKILLS[chosen], skill_id=chosen), None
        return None, f"unknown skill id '{chosen}'"
    label, obs = _str(chosen.get("custom")), _str(chosen.get("observable"))
    flags = guardrails(label + " " + obs)
    if flags: return None, "that practice is not something this plan will encode (" + ", ".join(flags) + "); choose an observable behaviour of your own instead"
    if not obs: return None, "a custom skill needs an observable: what would someone see or read that shows you did it?"
    return {"skill_id": "custom", "dimension": _str(chosen.get("dimension")) or "custom", "label": label or "custom practice", "observable": obs,
            "checklist": tuple(chosen.get("checklist") or ("done_as_described",)), "rehearsal": _str(chosen.get("rehearsal")) or f"Rehearse once, briefly: {obs}",
            "text_only": "Describe what you did as text.", "fits": {}}, None

# ---------------------------------------------------------------- bounded rehearsal
def rehearsal(ctx, skill, minutes=20, sessions_week=2, working_hours=(9, 17)):
    """A small, bounded rehearsal inside the member's real hours. Caps are hard; nothing is scheduled or sent."""
    notes = []
    m = int(_num(minutes) or 20); s = int(_num(sessions_week) or 2)
    if m > MAX_REHEARSAL_MINUTES: notes.append(f"minutes capped at {MAX_REHEARSAL_MINUTES} (asked {m})"); m = MAX_REHEARSAL_MINUTES
    if s > MAX_SESSIONS_WEEK: notes.append(f"sessions capped at {MAX_SESSIONS_WEEK} a week (asked {s})"); s = MAX_SESSIONS_WEEK
    if m * s > MAX_MINUTES_WEEK: s = max(1, MAX_MINUTES_WEEK // m); notes.append(f"total kept under {MAX_MINUTES_WEEK} minutes a week")
    hw = ctx.get("hours_week")
    if hw is not None and hw < 15 and s > 1: s = 1; notes.append(f"one session a week because {int(hw)} recorded hours a week is already full")
    start, end = working_hours
    start, end = max(EARLIEST, int(start)), min(LATEST, int(end))
    if end <= start: start, end = EARLIEST, LATEST; notes.append("working hours were outside the allowed window; using the daytime default")
    if (start, end) != tuple(int(x) for x in working_hours): notes.append(f"rehearsal window kept inside {EARLIEST:02d}:00-{LATEST:02d}:00; no late nights")
    offer = ctx["offer"] if ctx["offer"] != UNKNOWN else "your offer (not on record yet)"
    scenario = skill["rehearsal"] + f" Use your real situation: {offer}" + (f", {ctx['channel']}" if ctx["channel"] != UNKNOWN else "") + "."
    return {"skill_id": skill["skill_id"], "minutes": m, "sessions_week": s, "window_hours": [start, end], "scenario": scenario,
            "text_only_path": skill["text_only"] if not ctx["text_only"] else skill["text_only"] + " (text-only path selected: no audio or video at any step)",
            "evidence_to_keep": "what you actually wrote or did, in your own words; optional: a text, audio or visual reference you choose to share, with consent",
            "stop_rule": "You may stop, pause or change this at any time; a pause you tell us about is a pause, not a failure.", "bounds_notes": notes}

# ---------------------------------------------------------------- the four resourcefulness reflection questions (no actions attached)
def reflection_questions(ctx):
    """Four questions (plus the speed question) that surface existing assets and blind spots. They have no contact, pitch or spend field."""
    offer = ctx["offer"] if ctx["offer"] != UNKNOWN else "this practice"
    qs = [{"id": "not_checked", "question": f"What did you not check before acting on {offer} this week?", "surfaces": "blind_spots"},
          {"id": "not_spoken", "question": "Who did you not talk to who already knows something about this (existing clients, team, peers you already know)?", "surfaces": "existing_assets",
           "note": "a reflection, not a to-do: this plan never contacts anyone, books a call or proposes a pitch"},
          {"id": "not_asked", "question": "What question did you not ask yourself, or not ask someone you were already talking to?", "surfaces": "blind_spots"},
          {"id": "blind_spots", "question": "What might you not be seeing right now? Name one thing you would check if you had to bet on being wrong.", "surfaces": "blind_spots"},
          {"id": "faster_with_what_you_have", "question": "What could have made it go faster using only what you already have (time, skills, people you already know, tools you already pay for)?", "surfaces": "existing_assets",
           "note": "faster with existing resources; not with spend, debt or longer hours"}]
    out = {"questions": qs, "triggers": "none", "answers_stay_with_member": True}
    assert_no_execution_fields(out)
    return out

# ---------------------------------------------------------------- the plan
def build(member_id, profile=None, goals=None, consent=None, chosen=None, accessibility=None, minutes=20, sessions_week=2, working_hours=(9, 17), today=None):
    """One member's plan. Needs plan consent; stops at clarification when goals conflict or no skill is chosen; refuses harmful inputs."""
    today = today or date.today()
    ctx = intake(member_id, profile, goals, consent, accessibility)
    plan = {"member_id": ctx["member_id"], "status": "draft", "created": today.isoformat(), "last_activity": today.isoformat(), "optional": True,
            "context": ctx, "provenance": PROVENANCE, "source_notes": SOURCE_NOTES, "skill": None, "rehearsal": None, "reflection": None,
            "reviews": [], "check_ins": [], "evidence": [], "needs_clarification": [], "refused": [], "prompts_allowed": False}
    if not ctx["consent"]["plan"]:
        plan["status"] = "not_started"; plan["needs_clarification"].append("This plan is optional. It starts only if you say you want it (consent.plan).")
        return plan
    for c in ctx["conflicts"]:
        plan["needs_clarification"].append(f"Two of your goals pull against each other ({c['conflict']}: {' / '.join(c['goals'])}). Which one matters more for the next few weeks? The plan waits for your answer.")
    for flags in ctx["restate"]:
        plan["refused"].append({"input": "a goal you wrote (not repeated here)", "flags": flags,
                                "why": "not used as a driver because it reads as " + ", ".join(f.replace("_", " ") for f in flags) + "; say the result you want in your own terms instead"})
    if "goal" in ctx["missing"]: plan["needs_clarification"].append("What result do you want from this practice, in your own words? (Unknown is fine; the plan then stays small.)")
    skill, problem = resolve_skill(ctx, chosen)
    plan["candidates"] = candidates(ctx)
    if problem:
        plan["needs_clarification"].append(problem)
        if chosen and not isinstance(chosen, str): plan["refused"].append({"input": "the custom skill you wrote (not repeated here)", "flags": guardrails(str(chosen)), "why": problem})
    if plan["needs_clarification"]:
        plan["status"] = "needs_clarification"; return plan
    plan["skill"] = {k: skill[k] for k in ("skill_id", "dimension", "label", "observable", "checklist")}
    plan["rehearsal"] = rehearsal(ctx, skill, minutes, sessions_week, working_hours)
    plan["reflection"] = reflection_questions(ctx)
    plan["status"] = "active"; plan["prompts_allowed"] = True
    plan["guardrail_report"] = guardrails(visible_text(plan))
    assert_no_execution_fields(member_view(plan))
    return plan

def _own(plan, member_id):
    if str(plan.get("member_id")) != str(member_id): raise IsolationError("this plan belongs to a different member; refused")
def _touch(plan, today): plan["last_activity"] = (today or date.today()).isoformat()
def _closed(plan): return plan.get("status") in ("cancelled",)

# ---------------------------------------------------------------- check-ins: unknown != zero; pause != non-compliance; opt-out honoured
def check_in(plan, member_id, report=None, today=None):
    """report: {"did_it": True/False, "note": "..."}; None/missing -> UNKNOWN (never recorded as zero or as a failure)."""
    _own(plan, member_id)
    if _closed(plan): return {"accepted": False, "why": "plan cancelled by the member; no check-ins are recorded or requested"}
    if plan["status"] == "paused":
        entry = {"date": (today or date.today()).isoformat(), "performance": "paused", "note": "consented pause; not a missed check-in"}
    elif not report or report.get("did_it") is None:
        entry = {"date": (today or date.today()).isoformat(), "performance": UNKNOWN, "note": "no report this period; unknown is not zero and not non-compliance"}
    else:
        entry = {"date": (today or date.today()).isoformat(), "performance": "kept" if _bool(report.get("did_it")) else "not_kept", "note": _str(report.get("note"))}
    plan["check_ins"].append(entry); _touch(plan, today)
    return {"accepted": True, "entry": entry}

def pause(plan, member_id, until=None, today=None):
    _own(plan, member_id)
    if _closed(plan): return {"accepted": False, "why": "plan already cancelled"}
    plan["status"] = "paused"; plan["paused_until"] = str(until) if until else None; plan["prompts_allowed"] = False; _touch(plan, today)
    return {"accepted": True, "status": "paused", "note": "a pause you asked for is not non-compliance; nothing is counted against you"}

def resume(plan, member_id, today=None):
    _own(plan, member_id)
    if plan["status"] != "paused": return {"accepted": False, "why": f"plan is {plan['status']}, not paused"}
    plan["status"] = "active"; plan["paused_until"] = None; plan["prompts_allowed"] = True; _touch(plan, today)
    return {"accepted": True, "status": "active"}

def opt_out(plan, member_id, reason=None, today=None):
    """Cancellation is honoured immediately: no prompts, no reviews, no check-ins, no 'one last' anything."""
    _own(plan, member_id)
    plan["status"] = "cancelled"; plan["prompts_allowed"] = False; plan["cancelled_reason"] = _str(reason) or "member opted out"; _touch(plan, today)
    plan["evidence"] = []   # nothing supplied for the plan is kept for review once the member leaves it
    return {"accepted": True, "status": "cancelled", "note": "cancelled as you asked; nothing further is sent or asked about this plan"}

def summary(plan):
    """Counts that keep the categories apart: kept / not_kept / unknown / paused. Unknown is never folded into not_kept."""
    counts = {"kept": 0, "not_kept": 0, UNKNOWN: 0, "paused": 0}
    for e in plan.get("check_ins", []): counts[e["performance"]] = counts.get(e["performance"], 0) + 1
    return {"status": plan.get("status"), "counts": counts, "non_compliance_recorded": counts["not_kept"],
            "note": "unknown periods and consented pauses are not non-compliance"}

def staleness(plan, today=None, days=STALE_DAYS):
    """Active and untouched for `days` -> stale: ask the member whether it is still current. Never auto-revive, never nudge."""
    today = today or date.today()
    if plan.get("status") != "active": return {"stale": False, "why": f"plan is {plan.get('status')}"}
    idle = (today - date.fromisoformat(plan["last_activity"])).days
    if idle > days: return {"stale": True, "idle_days": idle, "action": "ask the member whether this plan is still current; do not auto-revive or send a nudge"}
    return {"stale": False, "idle_days": idle}

# ---------------------------------------------------------------- evidence and consented review (no pretended watching, no inference)
def add_evidence(plan, member_id, item, today=None):
    """item: {"ref": id, "kind": text|audio|visual, "content"?: str (text), "description"?: str (the member's own account), "consent": bool}.
    Only member-supplied, consented items are reviewable. Audio/visual needs media consent and is never 'watched' here."""
    _own(plan, member_id)
    if _closed(plan): return {"accepted": False, "why": "plan cancelled; no evidence is taken"}
    kind = _str(item.get("kind")).lower() or "text"
    ev = {"ref": _str(item.get("ref")) or f"ev{len(plan['evidence']) + 1}", "kind": kind, "consent": _bool(item.get("consent")), "member_supplied": True,
          "withdrawn": False, "content": _str(item.get("content")), "description": _str(item.get("description")), "added": (today or date.today()).isoformat()}
    if kind != "text" and plan["context"]["text_only"]: return {"accepted": False, "why": "text-only path selected; describe it as text instead"}
    if kind != "text" and not plan["context"]["consent"]["media"]: return {"accepted": False, "why": "no media consent on record; a text description is enough"}
    plan["evidence"].append(ev); _touch(plan, today)
    return {"accepted": True, "evidence": ev}

def withdraw_evidence(plan, member_id, ref, today=None):
    _own(plan, member_id); hit = False
    for ev in plan["evidence"]:
        if ev["ref"] == ref: ev["withdrawn"] = True; ev["content"] = ""; ev["description"] = ""; hit = True
    for r in plan["reviews"]:
        if ref in r.get("evidence_refs", []): r["superseded"] = True; r["superseded_why"] = f"evidence {ref} withdrawn by the member"
    _touch(plan, today)
    return {"accepted": hit, "why": None if hit else "no such evidence reference"}

def reviewable_evidence(plan):
    return [e for e in plan["evidence"] if e["consent"] and e["member_supplied"] and not e["withdrawn"]]

def review(plan, member_id, checklist=None, consent=False, today=None):
    """Member-consented review of what actually happened. Feedback is built ONLY from the member's own text, description and checklist
    answers; audio/visual references are listed as 'not watched'. Nothing is inferred about the person; only the observable is reviewed."""
    _own(plan, member_id)
    if _closed(plan): return {"accepted": False, "why": "plan cancelled; no review"}
    if plan["status"] != "active": return {"accepted": False, "why": f"plan is {plan['status']}; review waits until it is active"}
    if not (consent or plan["context"]["consent"]["review"]): return {"accepted": False, "why": "review needs your consent for this review; nothing is reviewed without it"}
    items = reviewable_evidence(plan); excluded = [e["ref"] for e in plan["evidence"] if e not in items]
    checklist = checklist or {}
    answers = {k: (checklist.get(k) if k in checklist else UNKNOWN) for k in plan["skill"]["checklist"]}
    kept = [k for k, v in answers.items() if v is True]; not_kept = [k for k, v in answers.items() if v is False]; unknown = [k for k, v in answers.items() if v == UNKNOWN]
    observed = [{"ref": e["ref"], "kind": e["kind"], "basis": "your text" if e["kind"] == "text" else "your description only (media reference not watched)",
                 "what_you_reported": e["content"] or e["description"] or "(no description given)"} for e in items]
    if not_kept and not kept: revision = "Make the next rehearsal smaller: one instance of the observable, nothing else, in the same bounded time."
    elif unknown and not kept and not not_kept: revision = "Nothing is assessed yet: the checklist answers are unknown. Answer what you can; unknown stays unknown."
    elif not_kept: revision = f"Keep the same bounds; practise only the part that did not land ({', '.join(not_kept)}) next time."
    elif kept and not unknown: revision = "Everything on the checklist was kept by your own account. Apply the same observable to one more real situation next week; the time bound stays."
    else: revision = f"Kept: {', '.join(kept)}. Unknown: {', '.join(unknown)}; these stay unknown until you answer them, they are not counted against you."
    r = {"date": (today or date.today()).isoformat(), "consented": True, "evidence_refs": [e["ref"] for e in items], "excluded_refs": excluded, "observed": observed,
         "checklist": answers, "kept": kept, "not_kept": not_kept, "unknown": unknown, "revision": revision,
         "limits": "Feedback covers only the observable you chose, from what you supplied. It says nothing about you as a person, your health or your state of mind.",
         "reflection": reflection_questions(plan["context"])}
    plan["reviews"].append(r); _touch(plan, today)
    assert_no_execution_fields(r)
    return {"accepted": True, "review": r}

# ---------------------------------------------------------------- what the member sees, and publishing that keeps every condition
def member_view(plan):
    return {k: v for k, v in plan.items() if k not in INTERNAL_KEYS}

def visible_text(payload):
    def walk(v):
        if isinstance(v, dict): return " ".join(walk(x) for k, x in v.items() if k not in INTERNAL_KEYS)
        if isinstance(v, (list, tuple)): return " ".join(walk(x) for x in v)
        return str(v) if v is not None else ""
    return walk(payload)

def render(plan):
    """Plain member-facing text. Conditions, consent and limits are written as their own sentences so a style pass cannot lose them silently."""
    lines = ["Your practice plan (optional; yours to change or stop)."]
    if plan["status"] in ("needs_clarification", "not_started"):
        lines += ["Before it starts:"] + [f"- {q}" for q in plan["needs_clarification"]]
        if plan.get("candidates"): lines += ["Skills that fit what is on record (you choose):"] + [f"- {c['label']}: {c['observable']}" for c in plan["candidates"]]
        return "\n".join(lines)
    s, r = plan["skill"], plan["rehearsal"]
    lines += [f"Skill you chose: {s['label']} ({s['dimension']}).", f"What counts as evidence: {s['observable']}.",
              f"Rehearsal: {r['scenario']}", f"Bound: {r['minutes']} minutes, {_pl.n(r['sessions_week'], 'time')} a week, only between {r['window_hours'][0]:02d}:00 and {r['window_hours'][1]:02d}:00.",
              f"Text-only path: {r['text_only_path']}", r["stop_rule"],
              "Review happens only if you consent to it, and only on what you supplied; media you share is not watched here, your description of it is used.",
              "If you miss a check-in it is recorded as unknown, not as zero.", "If you withdraw something you shared, it leaves the review."]
    if plan["context"]["missing"]: lines.append("Not on record (so not assumed): " + ", ".join(plan["context"]["missing"]) + ".")
    return "\n".join(lines)

def conditions_survive(original, transformed):
    """Every protected clause of `original` (negations, consent, conditions, limits, numbers) must still be in `transformed`."""
    if _MG is None: return {"ok": True, "missing": [], "guard": "unavailable"}
    norm = lambda s: re.sub(r"\s+", " ", str(s or "")).strip().lower().rstrip(".")
    t = norm(transformed); missing = [c for c in _MG.protected(original) if norm(c) not in t]
    return {"ok": not missing, "missing": missing, "guard": "meaning_guard"}

def publish(plan, transform=None):
    """Render, optionally style-transform (confidence/tone), then put back any protected clause the transform dropped.
    Deterministic and idempotent; stream() joins to the same text. Nothing is sent anywhere."""
    original = render(plan)
    text = transform(original) if transform else original
    if _MG is not None: text = _MG.preserve_final(original, text)
    chk = conditions_survive(original, text)
    if not chk["ok"]: text = text.rstrip("\n") + "\n" + "\n".join(chk["missing"])   # never publish with a condition missing
    flags = guardrails(text)
    return {"text": text, "conditions": conditions_survive(original, text), "guardrails": flags, "named_teacher_visible": "named_teacher" in flags}

def stream(plan, transform=None, chunk=64):
    """Chunks of the published text; a consumer that joins them gets exactly publish()['text']."""
    text = publish(plan, transform)["text"]
    for i in range(0, len(text), chunk): yield text[i:i + chunk]
