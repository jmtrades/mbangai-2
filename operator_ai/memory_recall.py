"""v5 P1-5: "what do you remember about me?" is answered from everything that is saved, once. When something is stored it is listed; the reply
never says nothing is stored next to a stored fact, and never ends on an unrelated question."""
import re

_FIELDS = (("business_name", "Business"), ("niche", "Niche"), ("offer", "Offer"), ("price", "Price"), ("avatar", "Who you help"), ("ideal_client", "Ideal client"), ("result", "Result you deliver"),
           ("pain", "Their main problem"), ("revenue", "Revenue"), ("close_rate", "Close rate"), ("show_rate", "Show rate"), ("ad_spend", "Ad spend"), ("goal_90d", "90-day goal"), ("bottleneck", "What feels stuck"),
           ("channels", "Channels"), ("tone", "Tone"))
NOTHING = "I don't have anything saved about you yet. Tell me something like \"remember my close rate is 22%\" and I'll use it in everything I build for you."
_CONTRADICTS = re.compile(r"(?:\bI\s+(?:currently\s+)?(?:have|'ve got|\u2019ve got)\s+nothing\s+(?:stored|saved)|\bI\s+do(?:n't|n\u2019t| not)\s+have\s+anything\s+(?:stored|saved)|\bThere(?:'s| is|\u2019s)\s+nothing\s+(?:stored|saved))"
                          r"[^.!?\n]{0,90}?\b(?:beyond|except(?: for)?|other than|apart from|besides)\s+what\s+(?:you(?:'ve|\u2019ve| have)|I(?:'ve|\u2019ve| have)|you)\s+(?:already\s+)?(?:told me|been told|shared)(?:\s+(?:before|already|so far))?\s*(?:[:,;\u2014\u2013-]\s*)?", re.I)


def consistent(text):
    """A written reply that says nothing is stored and then quotes what it knows keeps only the true half."""
    if not isinstance(text, str) or not _CONTRADICTS.search(text): return text
    out = _CONTRADICTS.sub("Here's what you've told me: ", text)
    return re.sub(r"(Here's what you've told me: )\s*[.]\s*", "Here's what you've told me. ", out)


_REVENUE = re.compile(r"\b(?:my|our|the)\s+(?:\w+\s+){0,3}(?:makes?|does|earns?|brings? in|turns? over|is (?:at|on|doing)|generates?)\s+(?:about |around |roughly |over )?([$\u00a3\u20ac]\s?\d[\d,.]*\s?[kKmM]?(?:\s*(?:a|per|/)\s*(?:month|mo|year|yr|week))?)", re.I)


def _own(fact):
    """The member's saved line. Their own turnover is a fact about them, so it is named plainly rather than hidden with result claims."""
    from . import member_memory
    out = member_memory.echo(fact)
    if out == member_memory.SAVED:
        m = _REVENUE.search(fact)
        if m: return "Revenue: " + m[1].strip()
        return member_memory.echo_you(fact)
    return out


# ---- v7 item 7: one named client, person or subject ----
_SUBJECT = re.compile(r"\b(?:what\s+(?:do|can|did|have|has)\s+(?:you|we|i)\s+(?:(?:already|currently|still|actually)\s+)?(?P<v>know|remember|recall|have\s+(?:saved|stored|noted|on\s+file)|saved?|stored?|noted?|told\s+you|tell\s+you|said|say|got\s+saved)"
                      r"(?:\s+(?:saved|stored|noted|on\s+file))?\s+(?:about|on|for|regarding)"
                      r"|remind\s+me\s+(?:what\s+(?:you\s+(?P<k>know|remember|have)|i\s+(?:said|told\s+you))\s+)?(?:about|on)"
                      r"|(?:do|can)\s+you\s+(?:still\s+)?(?:remember|recall)\s+(?:anything|something|what\s+i\s+(?:said|told\s+you))\s+(?:about|on|for)"
                      r"|(?:tell|show|give)\s+me\s+(?:what|everything|anything)\s+(?:that\s+)?(?:you|i)\s+(?:(?:have\s+)?(?:remember|saved|recall|noted)|told\s+you)\s+(?:about|on|for))"
                      r"\s+(?P<s>[^?!.\n]{2,80}?)(?:\s+(?:so\s+far|please|again|from\s+(?:last\s+time|before|earlier)|in\s+(?:your\s+)?memory))?\s*[?.!]*\s*$", re.I)
_PLAIN = {"client", "clients", "customer", "company", "business", "demo", "the", "my", "our", "your", "this", "that", "their", "one", "called", "named", "and", "for", "about", "with", "ltd", "llc", "inc", "limited", "test"}
_VAGUE = re.compile(r"^(?:(?:all|any|the|this|that|these|those|my|our|it|them|us|me|you|yourself|everything|anything|things?|stuff|past|previous|last|earlier|recent|chats?|conversations?|sessions?|time|week|month|day|yesterday|today|files?|of)\s*)+$", re.I)


def _words(text):
    return [w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w for w in re.findall(r"[^\W_]+", str(text or "").lower())]


def _matches(subject, text):
    want = [w for w in dict.fromkeys(_words(subject)) if w not in _PLAIN and len(w) > 1] or list(dict.fromkeys(_words(subject)))
    have = set(_words(text)); hit = sum(w in have for w in want)
    return bool(want) and (hit == len(want) if len(want) < 4 else hit >= len(want) * 0.75)


def _their_line(fact):
    """A saved line about someone else's business, with their own turnover named plainly ("£180k/mo") and no result promised."""
    out = _own(fact)
    from . import member_memory
    if out == fact: return out
    if out == member_memory.SAVED: out = member_memory.echo_you(fact)
    if out != member_memory.SAVED: return out
    plain = re.sub(r"\b(?:does|makes?|earns?|brings?\s+in|turns?\s+over|generates?|is\s+(?:at|on|doing))\s+((?:about|around|roughly|over)\s+)?(?=[$\u00a3\u20ac]\s?\d)", r"revenue \1", str(fact), flags=re.I)
    return plain if plain != fact and member_memory._guard_keeps(plain) else out


def about(user, text, tid=None):
    """-> (the saved items about the one subject they named, the reply), or None when the message is not that question."""
    m = _SUBJECT.search(str(text or "").strip())
    if not m: return None
    subject = re.sub(r"^(?:my|our|the)\s+(?=client\b)", "", m["s"].strip(" \"'\u201c\u201d"), flags=re.I)
    if not subject or _VAGUE.match(subject): return None
    from . import agent_memory, member_memory
    name = user["username"]; facts, notes, seen = [], [], set()
    def add(to, line):
        k = re.sub(r"\W+", " ", str(line or "")).strip().casefold()
        if k and k not in seen: seen.add(k); to.append(line)
    for x in agent_memory.items(name):
        if _matches(subject, x.get("fact")): add(facts, _their_line(re.sub(r"\s+", " ", str(x["fact"])).strip()))
    for r in member_memory.list_(name, None, 400):
        if r["kind"] in member_memory.ABOUT:
            if _matches(subject, r["text"]): add(facts, _their_line(r["text"]))
        elif r["kind"] == "deliverable":
            if _matches(subject, r["text"]): add(notes, "Built: " + member_memory.plain_title(member_memory._shown(r["text"])))
        elif r["thread_id"] != tid:
            line = member_memory.brief(r["text"]).partition(" Gist: ")[0].rstrip(" .")
            asked = re.search(r"you asked \"(.*?)\"", line, re.S)
            if _matches(subject, line) and not (asked and (_SUBJECT.search(asked[1]) or re.match(r"\W*(?:remember|note|forget)\b", asked[1], re.I))): add(notes, line)
    try:
        from . import client_memory
        for c in client_memory.list_clients(user):
            if _matches(subject, c.get("name")):
                details = client_memory.profile_text(client_memory.get(user, c["id"]) or {})
                if details: add(facts, details.strip())
    except Exception:
        from . import guard_events
        guard_events.crashed("memory_subject_clients")
    items = facts + notes[:4]
    if not items:
        if (m["v"] or m["k"] or "").lower() == "know": return None   # "what do you know about Facebook ads?" is an ordinary question
        return [], f"I don't have anything saved about {subject}. Tell me something like \"remember {subject} has a 40% show rate\" and I'll keep it."
    parts = []
    if facts: parts.append(f"**What you've told me about {subject}**\n" + "\n".join(f if f.startswith(("-", "*")) else "- " + f for f in facts[:12]))
    if notes: parts.append(("**Related work**\n" if facts else f"**What I have on {subject}**\n") + "\n".join("- " + n for n in notes[:4]))
    return items, "\n\n".join(parts) + "\n\nYou can see, edit or delete any of this in your memory settings (Office > Memory)."


def answer(user, bullets=lambda it: "\n".join("- " + str(x) for x in it[-12:])):
    """-> (the remembered facts, the reply)."""
    from . import agent_memory, member_context, member_memory
    name = user["username"]; facts = []
    for x in agent_memory.items(name):
        f = re.sub(r"\s+", " ", str(x.get("fact") or "")).strip()
        if f and f.casefold() not in {y.casefold() for y in facts}: facts.append(_own(f))
    try: prof = member_context.profile(name) or {}
    except LookupError: raise
    except Exception: prof = {}
    lines = []
    for k, label in _FIELDS:
        v = prof.get(k)
        if k == "price" and v: v = member_context.price_text(prof, "") or v
        if isinstance(v, (list, tuple)): v = ", ".join(map(str, v))
        v = re.sub(r"\s+", " ", str(v or "")).strip()
        if v: lines.append(f"- {label}: {v[:200]}")
    parts = []
    if lines: parts.append("**From your business profile**\n" + "\n".join(lines))
    if facts: parts.append(f"**What you've told me**{' (the latest 12)' if len(facts) > 12 else ''}\n" + bullets(facts))
    if not parts:
        try: parts = [member_memory.recall_answer(name)]
        except Exception: parts = []
        if not (parts and parts[0]): return [], NOTHING
        return facts, parts[0]
    return facts, "\n\n".join(parts) + "\n\nYou can see, edit or delete any of this in your memory settings (Office > Memory)."
