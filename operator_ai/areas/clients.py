"""Chat side of client memory (client_memory.py): add / remove / list / profile / note / research, by name, at any time.
Not an executor area: it registers chat tools only and never sends anything anywhere."""
import re
from .. import client_memory as CM

URL = r"(?P<url>https?://\S+|(?:www\.)?[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,24}(?:/\S*)?)"
R_ADD = [re.compile(r"^\s*(?:please\s+)?(?:(?:can|could)\s+(?:you|u)\s+(?:please\s+)?)?(?:add|save|create|onboard|set up)\s+(?:a\s+|my\s+|our\s+)?(?:new\s+)?(?:client|creator)\s*(?:called|named|:|-)?\s+(?!(?:list|lists|details|data|notes?|info|base)\b)(?P<name>.+?)" r"(?:\s*(?:,|\(|\s-\s|\s+with|\s+at|\s+website|\s+site)\s*(?:website|site|url)?:?\s*" + URL + r"\)?)?\s*[.!]?\s*$", re.I),
         re.compile(r"^\s*(?:please\s+)?(?:add|save|onboard)\s+(?P<name>.+?)\s+as\s+(?:a\s+)?(?:new\s+)?(?:client|cilent|clinet|cleint|clent)(?:\s+(?:pls|please|thanks|ty))?(?:\s*(?:,|\(|-|\s+with|\s+at|\s+website|\s+site)\s*(?:website|site|url)?:?\s*" + URL + r"\)?)?\s*[.!]?\s*$", re.I),
         re.compile(r"^\s*new client\s*[:\-]\s*(?P<name>.+?)(?:\s*(?:,|\(|\s-\s)\s*" + URL + r"\)?)?\s*$", re.I)]
R_REMOVE = [re.compile(r"^\s*(?:please\s+)?(?P<purge>permanently\s+)?(?:remove|delete|drop|archive|offboard|forget)\s+(?:the\s+)?(?:client\s+)(?P<name>.+?)\s*[.!]?\s*$", re.I),
            re.compile(r"^\s*(?:please\s+)?(?P<purge>permanently\s+)?(?:remove|delete|drop|archive|offboard|forget)\s+(?P<name>.+?)\s+(?:as\s+a\s+client|from\s+(?:my|our|the)\s+clients?(?:\s+list)?)\s*[.!]?\s*$", re.I),
            re.compile(r"^\s*(?:we\s+)?(?:lost|fired|parted ways with|stopped working with)\s+(?P<name>.+?)(?:\s+as\s+a\s+client)?\s*[.!]?\s*$", re.I)]
R_LIST = re.compile(r"^\s*(?:(?:list|show|see)\s+(?:me\s+)?(?:all\s+)?(?:my|our|the)\s+clients|who are my clients|what clients do i have|my clients)(?P<more>\s+and\s+[^?.!]{3,120})?\s*[?.!]?\s*$", re.I)
BIZ = re.compile(r"\b(?:ltd|limited|llc|inc|co|company|group|agency|studio|studios|clinic|academy|school|shop|store|services?|solutions|consulting|media|digital|"
                 r"training|fitness|gym|salon|cafe|restaurant|plumbing|builders?|homes?|properties|partners|labs?|hq|uk|global|&)\b", re.I)

# Sweep 15 Dec: "Create a client testimonial request email" saved a client called "testimonial request email". A thing to be written
# (an email, a form, a plan ...) is not a business. A real name that carries one of these words still saves when it is in quotes or
# carries a business word ("Welcome Pack Ltd").
_WORK_ITEM = re.compile(r"\b(?:e-?mails?|sequences?|scripts?|templates?|forms?|surveys?|questionnaires?|checklists?|messages?|letters?|contracts?|agreements?|invoices?|"
                        r"proposals?|reports?|dashboards?|portals?|documents?|docs?|decks?|presentations?|pages?|plans?|onboarding|intake|testimonials?|"
                        r"feedback|reminders?|welcome\s+packs?|case\s+stud(?:y|ies))\s*$", re.I)

def work_item_not_client(name, said=""):
    """said: the whole instruction. "called" / "named" / a colon marks a name; so does a capitalised name after add / save / onboard."""
    n = re.sub(r"[\s.!?]+$", "", str(name or ""))
    if not n or re.search(r"[\"\u201c\u201d]", n) or BIZ.search(n) or not _WORK_ITEM.search(n): return False
    if re.search(r"\bclient\s*(?:called|named|:)", str(said or ""), re.I): return False
    made = re.match(r"^\s*(?:please\s+)?(?:(?:can|could)\s+(?:you|u)\s+(?:please\s+)?)?(?:create|set\s+up)\b", str(said or ""), re.I)
    return bool(made) or n[:1].islower()

def _person_like(name):
    """A private person's name (no website): searching the web would only find strangers with the same name."""
    w = re.sub(r"^\s*DEMO\s+", "", name or "").split()
    return 1 <= len(w) <= 3 and all(re.fullmatch(r"[A-Z][a-z'’-]+", x) for x in w) and not BIZ.search(name or "")
R_PROFILE = re.compile(r"^\s*(?:what do (?:you|we) know about|(?:show|open|pull up)\s+(?:the\s+)?(?:client\s+)?profile\s+(?:for|of)|client profile(?:\s+for)?|(?:show|open)\s+client)\s+(?P<name>.+?)\s*[?.!]?\s*$", re.I)
R_NOTE = re.compile(r"^\s*(?:add\s+a\s+)?note\s+(?:for|on|about)\s+(?P<name>[^:]{1,80}):\s*(?P<text>.+)$", re.I | re.S)
R_FIELD = re.compile(r"^\s*(?P<name>[^.?!]{1,80}?)['’]s\s+(?P<field>offer|audience|funnel|ads|tone|niche|pain|mechanism|result|brand style|voice samples|deliverables|objections)\s+(?:is|are)\s*:?\s+(?P<text>.+)$", re.I | re.S)
R_RESEARCH = re.compile(r"^\s*(?:re-?)?research\s+(?:the\s+)?(?:client\s+)?(?P<name>.+?)\s*[.!]?\s*$", re.I)

def _known(user, name):
    try: return CM._get(CM._who(user), CM.clean_name(name))
    except Exception: return None

def _removed(user, name):
    try:
        c = CM._get(CM._who(user), CM.clean_name(name), include_removed=True)
        return c if c and c.get("status") == "removed" else None
    except Exception: return None

def _entity_add(t):
    from ..chat_capture import MEMORY
    if MEMORY.search(t): return None
    """'Add new DEMO Northstar Mindset Coaching fictional demo no website' -> the business, not the whole instruction.
    Only that shape: an add of a named demo business. 'Add a row to Airtable' and 'add X to Mailchimp' stay their own tools."""
    from .. import intent_gate
    if intent_gate.inline(t) or re.match(r"(?i)^\s*add (?:a |an )?(?:note|reminder|fact|preference)\b", t): return None
    if not re.match(r"^\s*(?:please\s+)?(?:add|save|onboard)\b", t or "", re.I): return None
    if not re.search(r"\b(?:fictional|demo|no website|without a website)\b", t, re.I): return None
    if re.search(r"\b(?:invoice|mailchimp|airtable|ghl|row|table|tagged|tag|list|headline|hook|email|script|page|funnel|ad|post)\b", t, re.I):
        return None
    if re.search(r"\b(?:to|in|into|on|onto)\s+(?:my\s+|the\s+|our\s+)?(?:team|staff)?\s*(?:directory|team|staff|pipeline|calendar|diary)\b", t, re.I): return None   # it names another place to add to: "demo" is only part of the name
    try:
        from ..deep_research import parse_target
        ent = parse_target(t)
    except Exception: return None
    name = (ent.get("name") or "").strip()
    if len(name.split()) < 2: return None
    return {"name": name, "website": None if ent.get("no_website") else (ent.get("site") or None)}

# 15 Dec next round: "is this where I type? ok so new client: Acme Roofing - is that right?" was answered as a question and no client was
# added. An unsure member's lead-in and "is that right?" tail are not part of the instruction (adding only; removing stays strict).
_UNSURE_LEAD = re.compile(r"^\s*(?:(?:sorry\b[^,.!?\n]{0,40}[,.]\s*)|(?:i\s+do?n'?t\s+(?:really\s+)?(?:get|understand|know)\b[^,.!?\n]{0,40}\bbut\s+)|"
                          r"(?:is\s+this\s+(?:where|how)\s+i\s+[^?\n]{0,30}\?\s*)|(?:ok(?:ay)?\s+so\s+|so\s+|ok(?:ay)?[,\s]+))+", re.I)
_UNSURE_TAIL = re.compile(r"\s*[-\u2013\u2014,.]?\s*(?:is\s+that\s+(?:right|ok(?:ay)?|correct)|did\s+i\s+do\s+that\s+right|where\s+do\s+i\s+click)\s*\??\s*$", re.I)
_EMOJI_EDGE = re.compile("^[\\s\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]+|[\\s\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]+$")   # emoji around the instruction are not part of a name

def parse(text, user):
    """-> (tool, args) or (None, None). Profile/note/field/research only fire for a client the user actually has."""
    t = (text or "").strip()
    if t and "[Attached " not in t and (len(t) > 600 or not any(rx.match(t) for rx in R_ADD)):
        # a long preamble, then the instruction as the last sentence: "...it has been up and down since. Add Acme Roofing as a client"
        last = re.split(r"(?<=[.!?])\s+|\n+", t)[-1].strip()
        if last != t and 8 <= len(last) <= 200 and re.match(r"^(?:please\s+)?(?:add|new client\b|save|onboard)", last, re.I) and any(rx.match(last) for rx in R_ADD): t = last
    if not t or len(t) > 600: return None, None
    t_add = _EMOJI_EDGE.sub("", _UNSURE_TAIL.sub("", _EMOJI_EDGE.sub("", _UNSURE_LEAD.sub("", t, count=1)), count=1)).strip() or t
    for rx in R_ADD:
        m = rx.match(t) or (rx.match(t_add) if t_add != t else None)
        if m:   # "Add a new client called Sam Patel. He prefers morning calls." -> name Sam Patel + that sentence kept as a note
            nm, note = m.group("name"), None
            if rx is R_ADD[0] and work_item_not_client(nm, t_add): return None, None   # a request to write something, not a client to save
            try:
                from ..deep_research import quoted_name
                qn = quoted_name(nm)
            except Exception: qn = ""
            if qn:   # a name in quotes is saved exactly; what follows the closing quote is a note or an instruction, never part of the name
                rest = re.sub(r"^[\s.,;:!\u2026\"\u201d\u00bb-]+", "", nm.split(qn, 1)[1]).strip().rstrip(".")
                rest = None if not rest or re.match(r"^(?:and\s+)?(?:please\s+)?(?:research|look\s+(?:up|into)|add|save)\b", rest, re.I) else rest
                return "client_add", {"name": qn, "website": m.groupdict().get("url"), **({"note": rest} if rest else {})}
            sp = re.match(r"^(.{2,80}?)(?:\.\s+|\s*[;:]\s+|,\s+(?:who|he|she|they)\b\s*|,\s+(?=(?:\S+\s+){2,}\S))(.+)$", nm)
            # "Acme Co. Ltd" / "Smith & Co. Building Services" is one name: what follows the full stop is a note only when it reads as a sentence
            if sp and not (re.search(r"\.\s+$", nm[:sp.start(2)]) and not re.search(r"(?:^|\s)[a-z]", sp.group(2))): nm, note = sp.group(1).strip(), sp.group(2).strip().rstrip(".") or None
            return "client_add", {"name": nm, "website": m.groupdict().get("url"), **({"note": note} if note else {})}
    added = _entity_add(t)
    if added: return "client_add", added
    m = R_LIST.match(t)
    if m: return "client_list", ({"more": m.group("more").strip()} if m.group("more") else {})
    for rx in R_REMOVE:
        m = rx.match(t)
        if m and (rx is R_REMOVE[0] or _known(user, m.group("name"))):
            return "client_remove", {"name": m.group("name"), "purge": bool(m.groupdict().get("purge"))}
    m = R_NOTE.match(t)
    if m and _known(user, m.group("name")): return "client_note", {"name": m.group("name"), "text": m.group("text")}
    m = R_FIELD.match(t)
    if m and _known(user, m.group("name")): return "client_note", {"name": m.group("name"), "field": m.group("field").lower().replace(" ", "_"), "text": m.group("text")}
    m = R_PROFILE.match(t)
    if m and (_known(user, m.group("name")) or _removed(user, m.group("name"))): return "client_profile", {"name": m.group("name")}
    m = R_RESEARCH.match(t)
    if m and _known(user, m.group("name")): return "client_research", {"name": m.group("name")}
    return None, None

def route(t, tid, user):
    tool, args = parse(t, user)
    return ({"action": "tools", "say": "", "calls": [{"tool": tool, **args}]}, "fast") if tool else None

def _args(turn, c, user, want):
    tool, args = parse(turn.user_text or "", user)
    return {**(args if tool == want else {}), **{k: v for k, v in (c or {}).items() if k != "tool" and v is not None}}

def _list_card(turn, user, note=""):
    turn.emit({"t": "card", "kind": "clients", "mode": "list", "clients": CM.list_clients(user), "note": note})

def _profile_card(turn, c):
    turn.emit({"t": "card", "kind": "clients", "mode": "profile", "client": {k: c.get(k) for k in ("id", "name", "website", "status", "research_status", "profile", "sources", "history", "updated")}})

def chat(X):
    def t_add(turn, sid, c, user):
        a = _args(turn, c, user, "client_add")
        creator = re.search(r"\b(?:add|save|onboard)\s+(?:(?:a|my|our)\s+)?(?:new\s+)?creator\b", turn.user_text or "", re.I)
        person = not creator and not a.get("website") and _person_like(CM.clean_name(a.get("name") or "") if hasattr(CM, "clean_name") else a.get("name"))
        try: cl, created = CM.add(user, a.get("name"), a.get("website"), research=not person and not (not a.get("website") and re.match(r"(?i)^DEMO\b", a.get("name") or "")))
        except ValueError as e: turn.say(str(e)); return {"tool": "client_add", "final": True}
        restored = bool(cl.get("history")) and cl["history"][0]["kind"] == "restored"
        if a.get("note"):
            try: CM.add_note(user, cl["id"], a["note"]); cl = CM.get(user, cl["id"]) or cl
            except Exception: pass
        r = cl.get("research_status")
        turn.say((f"Added {cl['name']} as a client." if created else f"{cl['name']} is already on your list" + (" (added back)." if restored else "."))
                 + (" I'm reading their public website and search results now (read-only) to fill in the profile; I'll recall it whenever you mention them." if r == "running"
                    else " Public research is done. Check the matches in the profile." if r == "done"
                    else " I haven't searched the web for them (with no website I'd only find strangers with the same name); everything you tell me goes on their profile." if person and created else "")
                 + (f" Noted: \"{a['note']}\"." if a.get("note") else "")
                 + " Tell me their offer, audience or funnel in your words any time and that takes priority.")
        _profile_card(turn, cl)
        return {"tool": "client_add", "id": cl["id"], "final": True}
    def t_remove(turn, sid, c, user):
        a = _args(turn, c, user, "client_remove")
        if not str(a.get("name") or "").strip():   # 14 Dec real-user round: no name given read "I can't find a client called None on your list."
            turn.say("Which client should I remove? Tell me their name as it shows on your list."); _list_card(turn, user); return {"tool": "client_remove", "final": True}
        try: r = CM.remove(user, CM.clean_name(a.get("name")), purge=bool(a.get("purge")))
        except (KeyError, ValueError):
            turn.say(f"I can't find a client called {a.get('name')!s} on your list."); _list_card(turn, user); return {"tool": "client_remove", "final": True}
        bits = [f"Removed {r['name']}."]
        if r["cancelled_research"]: bits.append("The research that was still running is cancelled and nothing from it was saved.")
        bits.append("Everything about them is deleted." if r["purged"] else "I won't bring them up or use their profile any more; their history is kept in case you add them back (say 'permanently remove client …' to delete it).")
        if r["linked_ads_runs"]: bits.append(f"{r['linked_ads_runs']} earlier ads analysis{'es' if r['linked_ads_runs'] != 1 else ''} stay in your history, untouched.")
        turn.say(" ".join(bits)); _list_card(turn, user)
        return {"tool": "client_remove", "final": True, **r}
    def t_list(turn, sid, c, user):
        cs = CM.list_clients(user); more = _args(turn, c, user, "client_list").get("more")
        if cs and more:   # "show me my clients and what's next for each": list card + a short next step per client, from what's on file
            _list_card(turn, user)
            info = []
            for x in cs[:12]:
                try: full = CM.get(user, x["id"]) or x
                except Exception: full = x
                info.append({"name": x.get("name"), "profile": (CM.profile_text(full, 400) if hasattr(CM, "profile_text") else "")})
            return {"tool": "client_list", "n": len(cs), "clients": info, "ask": more,
                    "note": "The clients card is already shown. Answer the ask for EACH client in 1-3 short lines using only what's on file; never say there is no clients screen."}
        turn.say(f"You have {len(cs)} client{'s' if len(cs) != 1 else ''}." if cs else "You haven't added any clients yet. Say 'add client <name>' (a website helps).")
        _list_card(turn, user); return {"tool": "client_list", "n": len(cs), "final": True}
    def t_profile(turn, sid, c, user):
        a = _args(turn, c, user, "client_profile"); cl = _known(user, a.get("name"))
        if not cl:
            gone = _removed(user, a.get("name"))
            turn.say(f"{gone['name']} was removed from your clients, so I'm not using anything about them any more. Say 'add client {gone['name']}' to bring them back with their history." if gone
                     else "I don't have that client. Say 'add client <name>'.")
            return {"tool": "client_profile", "final": True}
        cl = CM.get(user, cl["id"]); turn.say(f"Here's what I have on {cl['name']}: " + (CM.profile_text(cl, 500) or "nothing yet.")); _profile_card(turn, cl)
        return {"tool": "client_profile", "id": cl["id"], "final": True}
    def t_note(turn, sid, c, user):
        a = _args(turn, c, user, "client_note"); cl = _known(user, a.get("name"))
        if not cl: turn.say("I don't have that client yet."); return {"tool": "client_note", "final": True}
        try: cl = CM.set_field(user, cl["id"], a["field"], a["text"]) if a.get("field") else CM.add_note(user, cl["id"], a.get("text"))
        except ValueError as e: turn.say(str(e)); return {"tool": "client_note", "final": True}
        turn.say(f"Saved to {cl['name']}'s profile."); _profile_card(turn, cl); return {"tool": "client_note", "final": True}
    def t_research(turn, sid, c, user):
        a = _args(turn, c, user, "client_research"); cl = _known(user, a.get("name"))
        if not cl: turn.say("I don't have that client yet."); return {"tool": "client_research", "final": True}
        CM.start_research(user, cl["id"]); cl = CM.get(user, cl["id"])
        turn.say(f"Re-reading {cl['name']}'s public pages (read-only)." + (" Done." if cl["research_status"] == "done" else "")); _profile_card(turn, cl)
        return {"tool": "client_research", "final": True}
    X.add_area_chat({"client_add": t_add, "client_remove": t_remove, "client_list": t_list, "client_profile": t_profile, "client_note": t_note, "client_research": t_research},
                    "Clients", route,
                    "- client_add / client_remove / client_list / client_profile / client_note / client_research: the user's own client memory (per user). args: name, website, text, field")
