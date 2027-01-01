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


_REVENUE = re.compile(r"\b(?:my|our|the)\s+(?:\w+\s+){0,3}(?:makes?|does|earns?|brings? in|turns? over|is (?:at|on|doing)|generates?)\s+(?:about |around |roughly |over )?([$\u00a3\u20ac]\s?\d[\d,.]*(?:\s?[kKmM]\b)?(?:\s*(?:a|per|/)\s*(?:month|mo|year|yr|week))?)", re.I)


def _own(fact):
    """The member's saved line. Their own turnover is a fact about them, so it is named plainly rather than hidden with result claims."""
    from . import member_memory
    out = member_memory.echo(fact)
    if out == member_memory.SAVED_ONLY:
        if re.search(r"\b(?:goal|target)\b", fact, re.I): return fact
        m = _REVENUE.search(fact)
        if m: return "Revenue: " + m[1].strip()
    return out


def answer(user, bullets=lambda it: "\n".join("- " + str(x) for x in it[-12:])):
    """-> (the remembered facts, the reply)."""
    from . import agent_memory, member_context, member_memory, memory_facts
    from .client_memory import active_facts
    scoped = active_facts(user)
    if scoped is not None:
        return list(scoped.values()), bullets(list(scoped.values())) or NOTHING
    name = user["username"]; facts = []
    for x in memory_facts.own(agent_memory.items(name)):
        f = re.sub(r"\s+", " ", str(x.get("fact") or "")).strip()
        if f and f.casefold() not in {y.casefold() for y in facts}: facts.append(_own(f))
    facts = [f for f in facts if f and f != member_memory.SAVED_ONLY]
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
    told = [f"- {c[0]}: {member_memory.echo(memory_facts.described(c[1], c[2]))}" for c in memory_facts.clients(name).values()]
    if told: parts.append("**Clients you've told me about**\n" + "\n".join(told[-12:]))
    if not parts:
        try: parts = [member_memory.recall_answer(name)]
        except Exception: parts = []
        if not (parts and parts[0]): return [], NOTHING
        return facts, parts[0]
    return facts, "\n\n".join(parts) + "\n\nYou can see, edit or delete any of this in your memory settings (Office > Memory)."


def clean_fields(text):
    labels = "|".join(re.escape(label) for _, label in _FIELDS)
    text = re.sub(rf"(?m)^- (?:{labels}):[ \t]*$\n?", "", text)
    return re.sub(r"\*\*From your business profile\*\*\s*(?=\*\*|$)", "", text).strip()
