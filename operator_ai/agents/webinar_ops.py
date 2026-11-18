"""Webinar Ops Agent: forecast registrations/show-up, run-of-show, show-up sequence, live-chat moderation + offer-moment prompts,
replay + close sequences, and post-webinar handoff to sales with lead heat scores (mock CRM writes + setter tasks).
Pitch demo: attendee data is fictional DEMO. Real owner: attendees come only from an export the owner uploads (attendees_csv:
name/email optional, minutes, chat_msgs, clicked_offer, applied); CRM hand-off needs the GHL login. Messages are drafts in the approval queue."""
from .. import mbang_method as _mm
import json, math, random
from .. import llm, tools, db, actions, retrieval, external
from ..runtime import Run, scrub

# P9 #11: the method's first rule is "ask for the one missing number, never guess". A forecast is built only from numbers the member
# gave; with one missing it asks for it. If they ask for a rough picture anyway (w["rough"]), every assumed input is listed and
# labelled "assumption, not your data".
FC_INPUTS = [("registrants", "How many people have registered so far?", 0), ("days_left", "How many days until the webinar?", 7),
             ("daily_registrations", "About how many new registrations do you get a day?", 10), ("show_rate", "What share of registrants usually show up (e.g. 25%)?", .25)]
FC_OPTIONAL = {"stay_to_pitch": .6, "apply_rate": .15}
ASSUMED = "assumption, not your data"

def _given(w, k): return w.get(k) not in (None, "")

def forecast(w):
    w = w or {}
    missing = [k for k, _, _ in FC_INPUTS if not _given(w, k)]
    if missing and not w.get("rough"):
        k = missing[0]
        return {"needs": k, "ask": dict((a, q) for a, q, _ in FC_INPUTS)[k], "missing": missing,
                "note": "No forecast yet: one number is missing and it isn't guessed. Answer it, or ask for a rough picture with every assumption labelled."}
    val = {k: (w[k] if _given(w, k) else d) for k, _, d in FC_INPUTS}
    opt = {k: (w[k] if _given(w, k) else d) for k, d in FC_OPTIONAL.items()}
    sr = float(val["show_rate"]); sr = sr / 100 if sr > 1 else sr
    reg, days, rate = int(float(val["registrants"])), int(float(val["days_left"])), float(val["daily_registrations"])
    out = {}
    for name, f in (("conservative", .8), ("expected", 1.0), ("strong", 1.2)):
        total = reg + int(days * rate * f); show = min(.6, sr * f)
        att = int(total * show); stay = int(att * float(opt["stay_to_pitch"]))
        out[name] = {"registrants": total, "show_rate": round(show, 3), "attendees": att, "at_offer": stay, "applications": int(stay * float(opt["apply_rate"]))}
    assumed = {k: f"{val[k]} ({ASSUMED})" for k in missing}
    assumed.update({k: f"{v} ({ASSUMED})" for k, v in opt.items() if not _given(w, k)})
    out["assumptions"] = assumed
    out["label"] = "A forecast from your numbers, not a result." + (" Rough picture: the inputs listed under assumptions are not your data." if missing else "")
    return out

def demo_attendees(n=40, seed=3):
    rnd = random.Random(seed); first = ["Alex", "Bea", "Cal", "Dee", "Eli", "Fay", "Gus", "Hal", "Ivy", "Jo", "Kai", "Lou", "Max", "Nia", "Oli", "Pam", "Quin", "Ray", "Sol", "Tia"]
    out = []
    for i in range(n):
        out.append({"name": f"{rnd.choice(first)} {chr(65 + i % 26)}. (DEMO)", "email": f"att{i}.demo@example.invalid", "minutes": rnd.randint(3, 110),
                    "chat_msgs": rnd.choice([0, 0, 1, 2, 3, 6]), "clicked_offer": rnd.random() < .3, "applied": rnd.random() < .12, "replay": rnd.random() < .25})
    return out

def heat(a, length=90):
    s = min(40, a["minutes"] / length * 40) + min(15, a["chat_msgs"] * 5) + (20 if a["clicked_offer"] else 0) + (25 if a["applied"] else 0) + (5 if a["replay"] else 0)
    return int(round(s))

def _real():
    from .. import live_ops
    return live_ops.real()

def parse_attendees(csv_text):
    """Owner's own webinar-platform export -> attendee rows. Names are replaced by anonymous ids before anything is stored."""
    import csv, io, hashlib
    out = []
    for i, row in enumerate(csv.DictReader(io.StringIO(csv_text or ""))):
        g = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        key = g.get("email") or g.get("name") or str(i)
        aid = "att-" + hashlib.sha1(("webinar|" + key.lower()).encode()).hexdigest()[:8]
        yes = lambda v: str(v).strip().lower() in ("1", "y", "yes", "true")
        try: mins = int(float(g.get("minutes") or g.get("minutes_watched") or 0))
        except ValueError: mins = 0
        try: chats = int(float(g.get("chat_msgs") or g.get("chat") or 0))
        except ValueError: chats = 0
        out.append({"name": aid, "email": "", "minutes": mins, "chat_msgs": chats, "clicked_offer": yes(g.get("clicked_offer")), "applied": yes(g.get("applied")), "replay": yes(g.get("replay"))})
    return out

@_mm.applies(kind='webinar', text=0)
def run(w, _started=None):
    real = _real()
    r = Run("webinar_ops", f"Webinar Ops: {w.get('title') or ('Your webinar' if real else 'DEMO webinar')}", w)
    if _started: _started(r.id)
    r.plan(["Forecast registrations and show-up (3 scenarios)", "Retrieve course webinar playbook (run-of-show, reminders, chat, offer, replay)",
            "Draft run-of-show, show-up sequence, chat + offer prompts, replay + close sequences", "Queue sequences for approval (guardrailed)",
            "Post-webinar: score attendee heat (" + ("your attendee export" if real else "DEMO data") + ")", "Hand off to sales: CRM upserts + setter tasks for hot leads"])
    fc = r.tool("forecast_show_up", {k: w.get(k) for k in ("registrants", "days_left", "daily_registrations", "show_rate")}, lambda: forecast(w), plan_idx=0)
    def ev_fn():
        res = []
        for q in ("webinar run of show length agenda pitch", "webinar reminder emails texts show up rate", "live chat engagement webinar", "permission based pitch offer webinar",
                  "webinar replay follow up close", "confirmation page video show rate"):
            res += retrieval.recall(q, [], pool=2)[:1]
        return tools.evidence_from(res, prefix="E")
    ev = r.tool("search_course_playbook", {}, ev_fn, plan_idx=1, summarize=lambda e: [f"{x['ref']} {x['file']} L{x['lines']}" for x in e])
    ext = external.snippets("webinar")[:3]
    def _chat(*a, **k):
        # perfect-v1: the DEMO workspace (data/demo.db, budget 0 there) used to fall straight to the template. Like coach.run and
        # mbang.run, it now drafts with the AI on the owner's EXISTING budget via demo_proxy (daily cap + deadline + switch-off).
        if db.is_demo_db() and not llm.available():
            from .. import demo_ai
            if demo_ai.on():
                with llm.demo_proxy(60.0): return llm.chat(*a, **k)
        return llm.chat(*a, **k)
    ai_note = None
    custom = ""   # t208u: free-text instructions, a fully custom (scratch) pack, or a revision of an earlier pack, all with the AI
    if w.get("revise_run"):
        try:
            prev = json.loads((db.q("SELECT output FROM runs WHERE id=? AND agent='webinar_ops'", (int(w["revise_run"]),), one=True) or {})["output"] or "{}").get("pack") or {}
            if prev: custom += f"PREVIOUS PACK (revise it; keep what the instructions don't touch): {json.dumps(prev)[:5000]}\n"
        except Exception: pass
    if w.get("instructions"): custom += f"MEMBER INSTRUCTIONS (follow these exactly, within the rules): {scrub(str(w['instructions']))[:800]}\n"
    if w.get("mode") == "scratch": custom += "MODE: write a fully custom pack from scratch for this webinar and these instructions; COURSE EVIDENCE is background only.\n"
    elif w.get("mode") == "method": custom += "MODE: build it step by step on the method in COURSE EVIDENCE: follow its structure and order closely and cite [E#] on every line you take from it.\n"
    wq = {k: v for k, v in w.items() if k not in ("attendees_csv", "instructions", "revise_run", "mode")}
    try:
        out, _ = r.tool("llm.draft_webinar_pack", {}, lambda: _chat(tools.persona("copy") + (
            "\nYou are the Webinar Ops agent. Use COURSE EVIDENCE [E#] as the method (EXTERNAL [X#] only as labelled external best practice). "
            "No fake scarcity, no invented testimonials/results, no prices or fees, no guarantees. MONEY RULE: no dollar amounts at all in any message, chat prompt or offer-moment line (no offer prices, no revenue examples). Messages: short, specific, no refs inside message bodies. "
            "VOICE: write like a senior webinar operator. Every reminder gives ONE concrete reason to show up live (a specific thing they will see, get or be able to do), in plain words, under 30 words; never open with 'Reminder:', never 'don't miss out', no hype. Run-of-show items read 'mm:ss - Segment: what happens and why [E#]'. Chat and offer prompts are exact lines the host or moderator can say. "
            "JSON: {\"run_of_show\":[\"mm:ss - Segment: what happens and why [E#]\"],\"show_up_sequence\":[{\"when\":..,\"channel\":\"email|sms\",\"body\":..}],"
            "\"chat_moderation\":[\"prompts for the moderator\"],\"offer_moment\":[\"prompts at the offer\"],\"replay_sequence\":[{\"when\":..,\"body\":..}],\"close_sequence\":[{\"when\":..,\"body\":..}],\"notes\":\"[E#]/[X#] cited rationale\"}"),
            f"{custom}WEBINAR: {json.dumps(wq)}\nFORECAST: {json.dumps(fc)}\n\nCOURSE EVIDENCE:\n{tools.fmt_evidence(ev, 500)}\n\n{external.fmt(ext)}", json_mode=True, max_tokens=2200), plan_idx=2,
            summarize=lambda o: {k: len(v) if isinstance(v, list) else 1 for k, v in o[0].items()})
        if not isinstance(out, dict) or not out.get("run_of_show"): raise llm.LLMError("AI returned no run of show")
        r.llm_used.append("pack"); pack = out
    except (llm.LLMError, TimeoutError) as e:
        ai_note = (("AI is unavailable right now, so your instructions were NOT applied and this is the standard webinar template (a fallback). Try again in a minute. " if custom else
                    "AI drafting is off in this workspace right now, so this is the standard webinar template (a fallback). ") +
                   "Your forecast, queue and attendee scoring below are still real.")
        pack = {"run_of_show": ["00:00 Welcome + promise", "05:00 Who this is for", "10:00 Teaching block 1", "35:00 Teaching block 2", "60:00 Permission to share the offer", "65:00 Offer", "75:00 Q&A"],
                "show_up_sequence": [{"when": "on registration", "channel": "email", "body": "You're in. Here's what you'll leave with, and the link."}, {"when": "24h before", "channel": "email", "body": "Tomorrow: the one question to bring."}, {"when": "1h before", "channel": "sms", "body": "Starting in 1 hour. Link inside."}, {"when": "live", "channel": "sms", "body": "We're live now."}],
                "chat_moderation": ["Ask attendees where they're joining from", "Pin the one question to answer"], "offer_moment": ["Ask permission before sharing the offer"],
                "replay_sequence": [{"when": "+2h", "body": "Replay is up for 48 hours."}], "close_sequence": [{"when": "+24h", "body": "Questions about whether this fits? Reply here."}], "notes": "Template (AI unavailable)."}
        r.note(ai_note)
    for k in ("run_of_show",): pack[k] = [tools.verify_citations(str(x), ev + [{"ref": e["ref"]} for e in ext])[0] for x in pack.get(k, [])]
    pack["notes"] = tools.verify_citations(pack.get("notes", ""), ev + [{"ref": e["ref"]} for e in ext])[0]
    def queue():
        ids = []
        for seq in ("show_up_sequence", "replay_sequence", "close_sequence"):
            for m in pack.get(seq, [])[:6]:
                body = tools.REF.sub("", m.get("body", "")) if isinstance(m, dict) else str(m)
                ids.append(db.enqueue(r.id, "webinar_ops", seq.replace("_", " "), (m.get("channel") if isinstance(m, dict) else None) or "email", "registrants" if real else "DEMO registrants", f"{seq.split('_')[0]}: {m.get('when','') if isinstance(m, dict) else ''}", body, {"when": m.get("when") if isinstance(m, dict) else None}, not real))
        return ids
    qids = r.tool("queue_sequences", {}, queue, plan_idx=3)
    src = parse_attendees(w.get("attendees_csv")) if real else demo_attendees()
    att = r.tool("score_attendee_heat", {"attendees": f"{len(src)} from your export" if real else "DEMO x40"}, lambda: sorted([{**a, "heat": heat(a, int(w.get("length_min", 90)))} for a in src], key=lambda a: -a["heat"]), plan_idx=4,
                 summarize=lambda x: {"hot(>=60)": sum(a["heat"] >= 60 for a in x), "warm(35-59)": sum(35 <= a["heat"] < 60 for a in x), "top3": [(a["name"], a["heat"]) for a in x[:3]]})
    def handoff():
        done = []; setters = [u["username"] for u in db.q("SELECT username FROM users WHERE role='setter' LIMIT 5")] if db.q("SELECT name FROM sqlite_master WHERE name='users'") else []
        setters = setters or ["setter_demo_1"]
        for i, a in enumerate([a for a in att if a["heat"] >= 35][:15]):
            c = actions.propose("crm", "upsert_contact", {"name": a["name"], "email": a["email"], "stage": "qualified" if a["heat"] >= 60 else "nurture", "heat": a["heat"]}, f"Webinar attendee heat {a['heat']}", account="crm", run_id=r.id)
            cid = (c.get("result") or {}).get("id")
            if cid and a["heat"] >= 60:
                actions.propose("crm", "create_task", {"title": f"Call within 1h: heat {a['heat']} ({a['minutes']} min watched{', clicked offer' if a['clicked_offer'] else ''})", "assignee": setters[i % len(setters)], "due": "today"}, "hot lead handoff", account="crm", target=cid, run_id=r.id)
            done.append({"contact": cid, "name": a["name"], "heat": a["heat"]})
        return done
    if real:
        from .. import connections
        hot = [{"contact": None, "name": a["name"], "heat": a["heat"]} for a in att if a["heat"] >= 35][:15]
        hand = r.tool("handoff_to_sales", {"min_heat": 35}, lambda: hot, plan_idx=5,
                      summarize=lambda x: f"{len(x)} warm/hot attendees listed; CRM write-back {connections.needs('ghl')}")
        return r.finish({"forecast": fc, "pack": pack, "ai": not ai_note, "ai_note": ai_note, "queued": qids, "attendees": att[:20], "handoff": hand, "evidence": ev, "external": ext,
                         "attendee_note": None if att else "No attendee export yet: upload one after the webinar to score heat.",
                         "crm_note": f"CRM hand-off {connections.needs('ghl')}", "ads_note": f"Ad costs {connections.needs('meta_ads')}"})
    hand = r.tool("handoff_to_sales (mock CRM)", {"min_heat": 35}, handoff, plan_idx=5, summarize=lambda x: f"{len(x)} contacts upserted, {sum(h['heat'] >= 60 for h in x)} setter tasks")
    return r.finish({"forecast": fc, "pack": pack, "ai": not ai_note, "ai_note": ai_note, "queued": qids, "attendees": att[:20], "handoff": hand, "evidence": ev, "external": ext})
