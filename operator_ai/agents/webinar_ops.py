"""Webinar Ops Agent: forecast registrations/show-up, run-of-show, show-up sequence, live-chat moderation + offer-moment prompts,
replay + close sequences, and post-webinar handoff to sales with lead heat scores.
G25: in a real or member workspace attendance comes from the webinar the member hosts in the app (webinarrun's web_regs: live watch time,
chat messages, offer clicks, applications, replay), never from a demo generator. The hand-off writes to the member's own Leads (heat score,
tier, what they did in the room) and drafts one value-led follow-up per hot lead into the approval queue (lead_followups.draft: a real asset
or held with a reason; nothing is sent). An uploaded export (attendees_csv) is only a fallback when no hosted room has attendance yet.
The fictional DEMO attendees and the mock CRM writes are only for the pitch demo database, never a member workspace."""
from .. import mbang_method as _mm
import json, random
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
    from .. import live_ops, tenancy
    return live_ops.real() or tenancy.is_client()   # G25: a member workspace is always real (never the DEMO attendee generator)

def room_attendees(slug=None):
    """G25: attendance from the member's own hosted webinar room (webinarrun web_regs), newest webinar when no slug is given.
    Returns (slug, [attendee]). Each attendee keeps its lead_id (registration created the lead) so the hand-off updates that lead."""
    try:
        if not db.q("SELECT name FROM sqlite_master WHERE name='web_regs'"): return None, []
        if not slug:
            r = db.q("SELECT slug FROM web_regs WHERE COALESCE(demo,0)=0 ORDER BY created DESC LIMIT 1", one=True)
            slug = r and r["slug"]
        if not slug: return None, []
        cols = {c["name"] for c in db.q("PRAGMA table_info(web_regs)")}
        rows = db.q("SELECT * FROM web_regs WHERE slug=? AND COALESCE(demo,0)=0 ORDER BY created", (slug,))
    except Exception:
        return None, []
    out = []
    for r in rows:
        out.append({"name": r.get("name") or "Registrant", "email": r.get("email") or "", "lead_id": r.get("lead_id"), "token": r.get("token"),
                    "minutes": int(r.get("live_s") or 0) // 60, "chat_msgs": int(r.get("chat_n") or 0), "clicked_offer": bool(r.get("offer_click")),
                    "applied": bool(str(r.get("applied") or "").strip()), "replay": bool(r.get("replay_s")), "attended": bool(r.get("attended")),
                    "opted_out": bool(r.get("opted_out")) if "opted_out" in cols else False, "source": f"webinar room {slug}"})
    return slug, out

def tier_of(h): return "hot" if h >= 60 else "warm" if h >= 35 else "cold"

def handoff_to_leads(att, slug, by="webinar_ops"):
    """G25: write each scored attendee onto the member's own lead (score, tier, what they did in the room) and draft one value-led follow-up
    per hot lead into the approval queue. Opted-out people get nothing. Returns one row per attendee. Nothing is sent."""
    from .. import lead_followups as LF, followup_cadence as FC
    out = []
    for a in att:
        lid = a.get("lead_id")
        row = db.q("SELECT * FROM leads WHERE id=?", (lid,), one=True) if lid else None
        if not row:
            out.append({"name": a["name"], "heat": a["heat"], "tier": tier_of(a["heat"]), "lead_id": None, "followup": "no lead record for this registrant"}); continue
        try: ans = json.loads(row.get("answers") or "{}")
        except Exception: ans = {}
        ans = ans if isinstance(ans, dict) else {}
        ans["webinar"] = {"slug": slug, "heat": a["heat"], "live_minutes": a["minutes"], "chat_messages": a["chat_msgs"], "clicked_offer": a["clicked_offer"],
                          "applied": a["applied"], "watched_replay": a["replay"], "attended": a.get("attended"), "source": "your hosted webinar room"}
        t = tier_of(a["heat"])
        db.x("UPDATE leads SET score=?, tier=?, answers=? WHERE id=?", (a["heat"], t, json.dumps(ans), lid))
        fu = None
        if t == "hot" and not a.get("opted_out"):
            res = LF.draft({**row, "tier": t, "answers": json.dumps(ans)}, n_days=FC.days()[0], kind="webinar follow-up", by=by,
                           extra_meta={"webinar": slug, "heat": a["heat"]})
            fu = f"queue {res['queue_id']}" if res.get("queue_id") else f"held: {res.get('held')}"
        out.append({"name": a["name"], "heat": a["heat"], "tier": t, "lead_id": lid, "followup": fu or ("opted out: nothing drafted" if a.get("opted_out") else None)})
    try: db.audit(by, "webinar_handoff", f"webinar:{slug}", f"{len(out)} leads updated, {sum(1 for x in out if str(x.get('followup') or '').startswith('queue'))} follow-ups drafted; nothing sent")
    except Exception: pass
    return out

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
    real = bool(w.get("for_client")) or _real()
    r = Run("webinar_ops", f"Webinar Ops: {w.get('title') or ('Your webinar' if real else 'DEMO webinar')}", w)
    if _started: _started(r.id)
    r.plan(["Forecast registrations and show-up (3 scenarios)", "Prepare the webinar playbook (run-of-show, reminders, chat, offer, replay)",
            "Draft run-of-show, show-up sequence, chat + offer prompts, replay + close sequences", "Queue sequences for approval (guardrailed)",
            "Post-webinar: score attendee heat (" + ("your hosted webinar room" if real else "DEMO data") + ")",
            "Hand off to sales: " + ("update your Leads + draft follow-ups for hot leads" if real else "DEMO CRM upserts + setter tasks for hot leads")])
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
    if w.get("mode") == "scratch": custom += "MODE: write a fully custom pack from scratch for this webinar and these instructions; background notes is background only.\n"
    elif w.get("mode") == "method": custom += "Apply the review framework without mentioning internal material.\n"
    wq = {k: v for k, v in w.items() if k not in ("for_client", "attendees_csv", "instructions", "revise_run", "mode")}
    try:
        out, _ = r.tool("llm.draft_webinar_pack", {}, lambda: _chat(tools.persona("copy") + (
            "\nYou are the Webinar Ops agent. Use background notes [E#] as the method (EXTERNAL [X#] only as labelled external best practice). "
            "No fake scarcity, no invented testimonials/results, no prices or fees, no guarantees. MONEY RULE: no dollar amounts at all in any message, chat prompt or offer-moment line (no offer prices, no revenue examples). Messages: short, specific, no refs inside message bodies. "
            "VOICE: write like a senior webinar operator. Every reminder gives ONE concrete reason to show up live (a specific thing they will see, get or be able to do), in plain words, under 30 words; never open with 'Reminder:', never 'don't miss out', no hype. Run-of-show items read 'mm:ss - Segment: what happens and why [E#]'. Chat and offer prompts are exact lines the host or moderator can say. "
            "JSON: {\"run_of_show\":[\"mm:ss - Segment: what happens and why [E#]\"],\"show_up_sequence\":[{\"when\":..,\"channel\":\"email|sms\",\"body\":..}],"
            "\"chat_moderation\":[\"prompts for the moderator\"],\"offer_moment\":[\"prompts at the offer\"],\"replay_sequence\":[{\"when\":..,\"body\":..}],\"close_sequence\":[{\"when\":..,\"body\":..}],\"notes\":\"[E#]/[X#] cited rationale\"}"),
            f"{custom}WEBINAR: {json.dumps(wq)}\nFORECAST: {json.dumps(fc)}\n\nbackground notes:\n{tools.fmt_evidence(ev, 500)}\n\n{external.fmt(ext)}", json_mode=True, max_tokens=2200), plan_idx=2,
            summarize=lambda o: {k: len(v) if isinstance(v, list) else 1 for k, v in o[0].items()})
        if not isinstance(out, dict) or not out.get("run_of_show"): raise llm.LLMError("AI returned no run of show")
        r.llm_used.append("pack"); pack = out
    except (llm.LLMError, TimeoutError):
        ai_note = (("AI is unavailable right now, so your instructions were NOT applied and this is the standard webinar template (a fallback). Try again in a minute. " if custom else
                    "AI drafting is off in this workspace right now, so this is the standard webinar template (a fallback). ") +
                   "Your forecast, queue and attendee scoring below are still real.")
        pack = {"run_of_show": ["00:00 Welcome + promise", "05:00 Who this is for", "10:00 Teaching block 1", "35:00 Teaching block 2", "60:00 Permission to share the offer", "65:00 Offer", "75:00 Q&A"],
                "show_up_sequence": [{"when": "on registration", "channel": "email", "body": "You're in. Here's what you'll leave with, and the link."}, {"when": "24h before", "channel": "email", "body": "Tomorrow: the one question to bring."}, {"when": "1h before", "channel": "sms", "body": "Starting in 1 hour. Link inside."}, {"when": "live", "channel": "sms", "body": "We're live now."}],
                "chat_moderation": ["Ask attendees where they're joining from", "Pin the one question to answer"], "offer_moment": ["Ask permission before sharing the offer"],
                "replay_sequence": [{"when": "+2h", "body": "Replay is up for 48 hours."}], "close_sequence": [{"when": "+24h", "body": "Questions about whether this fits? Reply here."}], "notes": ""}   # C-04: no fallback note in any member view
        r.note(ai_note)
    for k in ("run_of_show",): pack[k] = [tools.verify_citations(str(x), ev + [{"ref": e["ref"]} for e in ext])[0] for x in pack.get(k, [])]
    pack["notes"] = tools.verify_citations(pack.get("notes", ""), ev + [{"ref": e["ref"]} for e in ext])[0]
    from .. import member_face
    from .. import claim_check
    pack = claim_check.generated(member_face.clean_draft(pack, json.dumps([wq,ev],default=str)),wq)
    from .. import webinar_copy
    pack = webinar_copy.clean(pack, json.dumps([wq, w.get("instructions")], default=str, ensure_ascii=False))
    def queue():
        ids = []
        for seq in ("show_up_sequence", "replay_sequence", "close_sequence"):
            for m in pack.get(seq, [])[:6]:
                body = tools.REF.sub("", m.get("body", "")) if isinstance(m, dict) else str(m)
                ids.append(db.enqueue(r.id, "webinar_ops", seq.replace("_", " "), (m.get("channel") if isinstance(m, dict) else None) or "email", "registrants" if real else "DEMO registrants", f"{seq.split('_')[0]}: {m.get('when','') if isinstance(m, dict) else ''}", body, {"when": m.get("when") if isinstance(m, dict) else None}, not real))
        return [q for q in ids if q]   # c87 E-15
    qids = r.tool("queue_sequences", {}, queue, plan_idx=3)
    slug, room = room_attendees(w.get("slug")) if real and not w.get("for_client") else (None, [])
    src = room if room else (parse_attendees(w.get("attendees_csv")) if real else demo_attendees())
    where = (f"{len(src)} from your hosted webinar room" if room else f"{len(src)} from your export") if real else "DEMO x40"
    att = r.tool("score_attendee_heat", {"attendees": where}, lambda: sorted([{**a, "heat": heat(a, int(w.get("length_min", 90)))} for a in src], key=lambda a: -a["heat"]), plan_idx=4,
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
        if room:   # G25: the member's own Leads, from the room's real attendance; hot leads get a value follow-up draft
            hand = r.tool("handoff_to_sales (your Leads)", {"webinar": slug}, lambda: handoff_to_leads(att, slug), plan_idx=5,
                          summarize=lambda x: f"{len(x)} leads updated; {sum(1 for h in x if str(h.get('followup') or '').startswith('queue'))} follow-ups drafted for hot leads")
        else:
            hand = r.tool("handoff_to_sales", {"min_heat": 35}, lambda: [{"contact": None, "name": a["name"], "heat": a["heat"]} for a in att if a["heat"] >= 35][:15], plan_idx=5,
                          summarize=lambda x: f"{len(x)} warm/hot attendees listed from your export (not linked to leads)")
        return r.finish({"for_client": w.get("for_client"), "forecast": fc, "pack": pack, "ai": not ai_note, "ai_note": ai_note, "queued": qids, "attendees": att[:20], "handoff": hand, "evidence": ev, "external": ext,
                         "attendance_source": "hosted webinar room" if room else ("your export" if att else None), "webinar": slug,
                         "attendee_note": None if att else "No attendance yet: host the webinar in the app and attendance is read from the room automatically after it runs.",
                         "crm_note": "Hand-off written to your Leads." if room else "Connect your CRM to hand off attendees.", "ads_note": f"Ad costs {connections.needs('meta_ads')}"})
    hand = r.tool("handoff_to_sales (mock CRM)", {"min_heat": 35}, handoff, plan_idx=5, summarize=lambda x: f"{len(x)} contacts upserted, {sum(h['heat'] >= 60 for h in x)} setter tasks")
    return r.finish({"forecast": fc, "pack": pack, "ai": not ai_note, "ai_note": ai_note, "queued": qids, "attendees": att[:20], "handoff": hand, "evidence": ev, "external": ext})
