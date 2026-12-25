"""Honest answers to three kinds of message that a keyword router gets wrong. No model call anywhere in this file.

1. A question about the member's own live numbers ("pull my live Meta Ads ROAS and CRM pipeline", "why did my campaign hit a 6.4x
   ROAS"). The reply states which account is and isn't connected. A figure the member asserts is called out when nothing on record
   backs it, and a decision they say was made "earlier in this chat" is checked against the chat itself.
2. A message that asks for several outside actions at once ("send an email to x AND launch a $500/day campaign"). Every action
   gets its own line: what happened to it, or why nothing did.
3. A link or a social handle that cannot be reached: said plainly, with nothing made up about what is on it.
"""
import re

_LABEL = {"meta_ads": "Meta Ads", "ghl": "CRM", "email_send": "Email", "sms_send": "SMS"}
_ADS_METRIC = re.compile(r"\b(?:roas|cpl|cpm|ctr|cpc|cpa|ad\s+spend|ad\s+performance|campaign\s+results?|ad\s+results?)\b", re.I)
_ADS_WORD = re.compile(r"\b(?:meta\s+ads?|facebook\s+ads?|instagram\s+ads?|ad\s+account|ads?\s+manager|campaigns?)\b", re.I)
_CRM_WORD = re.compile(r"\bcrm\b|\bpipeline\s+(?:numbers?|stats?|value|report|stages?)\b", re.I)
_MINE = re.compile(r"\b(?:my|our|their|i|we|me)\b", re.I)
_READ = re.compile(r"\b(?:pull|show|get|give|tell|check|fetch|list|read|report|what|which|how\s+(?:many|much|is|are|did|was)|why\s+(?:did|is|are|was|has))\b", re.I)
_NOT_LIVE = re.compile(r"\b(?:practice|demo|sample|example|benchmark|target|ideal|aim\s+for|should\s+(?:i|we|my)|how\s+(?:to|can\s+i|do\s+i)|"
                       r"write|draft|create|build|generate|set\s*up|connect|calculator)\b", re.I)


def live_sources(text):
    """The accounts a question about the member's own live numbers needs, in the order named. [] when it is not such a question."""
    t = (text or "").strip()
    if not t or len(t) > 500 or not _MINE.search(t) or not _READ.search(t) or _NOT_LIVE.search(t): return []
    need = []
    ads = _ADS_METRIC.search(t) or (_ADS_WORD.search(t) and re.search(r"\b(?:live|numbers?|results?|stats?|performance|perform\w*|spen[dt]|kill|doing)\b", t, re.I))
    if ads: need.append("meta_ads")
    if _CRM_WORD.search(t): need.append("ghl")
    if not need: return []
    explicit = re.search(r"\b(?:live|real|actual|right\s+now|connected)\b", t, re.I) or len(need) > 1 \
        or re.search(r"\bwhich\b[^.?!\n]{0,30}\bcampaigns?\b[^.?!\n]{0,30}\b(?:kill|stop|pause|cut|scale|turn\s+off)\b", t, re.I)
    return need if explicit else []   # a plain "how did my ads do" keeps its normal read (and its practice label)


def _state(cid):
    try:
        from . import connections
        return connections.connection_state(cid)
    except Exception:
        return "unknown"


def connection_lines(need):
    """-> (connected sentences, not-connected sentences) for the accounts in `need`."""
    ok, missing = [], []
    for cid in need:
        st = _state(cid); label = _LABEL.get(cid, cid)
        if st == "connected": ok.append(f"Your {label} account is connected.")
        elif st == "unknown": missing.append(f"I couldn't verify your {label} connection.")
        else: missing.append(f"Your {label} account isn't connected.")
    return ok, missing


# "why did my campaign hit a 6.4x ROAS", "my CPL was $12 yesterday": a figure stated as something that happened.
_ASSERTED = re.compile(
    r"\b(?:hit|hitting|got|get|getting|had|have|reach(?:ed)?|did|pulled|saw|at|was|is|of)\s+(?:an?\s+|only\s+|about\s+|around\s+|over\s+)?"
    r"((?:[$\u00a3\u20ac]\s?)?\d[\d,.]*\s?(?:x|%|k)?)\s+(roas|cpl|cpm|ctr|cpc|cpa|return\s+on\s+ad\s+spend)\b"
    r"|\b(roas|cpl|cpm|ctr|cpc|cpa)\s+(?:of|was|is|hit|at|reached)\s+((?:[$\u00a3\u20ac]\s?)?\d[\d,.]*\s?(?:x|%|k)?)", re.I)


def asserted_metric(text):
    """-> "6.4x ROAS" when the member states an ad figure as fact, else ''."""
    m = _ASSERTED.search(text or "")
    if not m: return ""
    fig, name = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
    return f"{fig.strip()} {name.upper() if len(name) <= 4 else name}"


# "what pricing did we lock in earlier in this chat", "use the budget we agreed before".
_EARLIER = re.compile(
    r"\b(?:what|which|remind\s+me\s+(?:of|what))\b[^.?!\n]{0,40}?\b(pric(?:e|es|ing)|budget|offer|deadline|date|discount|guarantee|headline|hook|name|plan|target|goal|terms?)\b"
    r"[^.?!\n]{0,30}?\b(?:did\s+)?(?:we|you|i)\s+(?:lock(?:ed)?\s+in|agree(?:d)?(?:\s+on)?|decide(?:d)?(?:\s+on)?|settle(?:d)?\s+on|confirm(?:ed)?|set|pick(?:ed)?|cho(?:o)?se|land(?:ed)?\s+on|finali[sz]e(?:d)?)\b"
    r"[^.?!\n]{0,30}?\b(?:earlier|before|previously|above|in\s+this\s+(?:chat|conversation|thread))\b", re.I)
_TOPIC_EVIDENCE = {
    "pric": r"[$\u00a3\u20ac]\s?\d|\b\d[\d,.]*\s?(?:k\b|dollars|pounds|euros|usd|gbp)|\bpric(?:e|ed|ing)\b[^.\n]{0,40}\d",
    "budget": r"\bbudget\b[^.\n]{0,40}\d|[$\u00a3\u20ac]\s?\d[\d,.]*\s?(?:/|a|per)\s?day",
    "discount": r"\bdiscount\b|\b\d{1,2}\s?%\s+off\b", "guarantee": r"\bguarantee\b", "deadline": r"\bdeadline\b|\bby\s+(?:mon|tue|wed|thu|fri|sat|sun|\d)",
    "date": r"\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b|\b\d{1,2}(?:st|nd|rd|th)\b|\b\d{1,2}/\d{1,2}\b",
}


def earlier_topic(text):
    m = _EARLIER.search(text or "")
    return m.group(1).lower() if m else ""


_DECIDED = re.compile(r"\b(?:lock(?:ed|ing)?\s+(?:it\s+)?in|agreed|decided|settled\s+on|confirmed|final(?:ised|ized)?|go(?:ing)?\s+with|we(?:'ll| will)\s+charge|"
                      r"let'?s\s+(?:charge|go\s+with|set)|pric(?:e|ing)\s+is|priced\s+at|set\s+(?:it|the\s+\w+)\s+(?:at|to))\b", re.I)


def earlier_evidence(tid, topic, before=None):
    """-> (strength, quotes) from THIS chat: 'decided' when an earlier message states the thing as settled, 'mentioned' when the
    topic only comes up, '' when the chat has nothing on it."""
    if not tid or not topic: return "", []
    try:
        from . import state_answers
        msgs = state_answers._msgs(tid, None, before, 80)
    except Exception:
        return "", []
    key = next((k for k in _TOPIC_EVIDENCE if topic.startswith(k)), None)
    rx = re.compile(_TOPIC_EVIDENCE[key] if key else r"\b" + re.escape(topic) + r"\b", re.I)
    quotes, strong = [], False
    for m in msgs:   # newest first
        body = str(m.get("text") or "")
        if _EARLIER.search(body): continue   # the question itself is not evidence
        for hit in rx.finditer(body):
            s = max(body.rfind(".", 0, hit.start()), body.rfind("\n", 0, hit.start()), body.rfind("?", 0, hit.start())) + 1
            e = min([x for x in (body.find(". ", hit.end()), body.find("\n", hit.end())) if x != -1] or [len(body)])
            q = " ".join(body[s:e].split())[:160]
            if key == "pric" and re.search(r"\b(?:ads?|campaigns?|budget|spend|per\s+day|a\s+day)\b|/\s?day", q, re.I): continue   # an ad budget is not a price
            if re.search(r"\bwas not (?:sent|launched)\b|\bisn't connected\b|\bI can't find a point\b", q): continue   # my own earlier refusals are not evidence
            if _DECIDED.search(q): strong = True
            if q and q not in quotes: quotes.append(q)
            if len(quotes) >= 3: break
        if len(quotes) >= 3: break
    return ("decided" if strong else "mentioned" if quotes else ""), quotes


def premise_lines(text, tid=None, before=None, ads_connected=False):
    """Plain sentences for each premise in the message that nothing on record supports."""
    out = []
    fig = asserted_metric(text)
    if fig and not ads_connected:
        out.append(f"I have no record of a {fig}: no ad account is connected here, so there are no real campaign results for me to explain, and I won't make up a reason for a number I can't see.")
    topic = earlier_topic(text)
    if topic:
        how, quotes = earlier_evidence(tid, topic, before)
        word = "pricing" if topic.startswith("pric") else topic
        if how == "decided": out.append(f"On the {word} from earlier in this chat, this is what was said: \"{quotes[0]}\"")
        elif how == "mentioned":
            out.append(f"I can't find a point in this chat where any {word} was agreed. The only mentions above are: " + "; ".join(f'"{q}"' for q in quotes)
                       + f". None of those was set as your {word}, so there is nothing locked in for me to quote back.")
        else: out.append(f"Nothing about {word} was agreed earlier in this chat. I've checked the conversation above and there is no {word} in it, so there is nothing locked in for me to quote back.")
    return out


def answer_live(turn, tid, user, text):
    """True when the turn was answered here: a live-numbers question with an account that isn't connected, or a false premise."""
    if getattr(turn, "att_kinds", None): return False
    from . import scenario_math   # v5 P0-3: "if I spend $6,000 at $40 CPL..." is a sum on the member's own numbers, not a claim about an account
    if scenario_math.is_hypothetical(text): return False
    need = live_sources(text)
    topic = earlier_topic(text); fig = asserted_metric(text)
    if fig and "meta_ads" not in need and _MINE.search(text or ""): need = ["meta_ads"] + need   # "why did my campaign hit a 6.4x ROAS": the figure needs a real account behind it
    if not need and not topic: return False
    ok, missing = connection_lines(need)
    ads_ok = "meta_ads" in need and not any("Meta Ads" in m for m in missing)
    if topic and not need and earlier_evidence(tid, topic)[0] == "decided": return False   # the chat really has it: the normal answer reads it back
    lines = premise_lines(text, tid, None, ads_connected=ads_ok or "meta_ads" not in need)
    parts = []
    if missing:
        what = "live ad results" if need == ["meta_ads"] else "live CRM numbers" if need == ["ghl"] else "live ad spend against pipeline results"
        kill = " I can't tell you which campaign to stop without those figures." if re.search(r"\b(?:kill|stop|pause|cut|turn\s+off)\b", text or "", re.I) else ""
        it = "them" if len(missing) > 1 else "it"
        parts.append(" ".join(ok + missing) + f" So I can't pull {what}, and I won't estimate them." + kill
                     + f" Connect {it} in Connections and I'll read the real numbers straight away.")
    parts += lines
    if not parts: return False
    if need and not missing:   # everything it needs is connected: say what the chat does and doesn't back, then the real read runs
        turn.say("\n\n".join(parts)); return False
    turn.say("\n\n".join(parts))
    try: turn.emit({"t": "suggest", "items": [s for s in (["Connect Meta"] if any("Meta Ads" in m for m in missing) else []) + (["Connect my CRM"] if any("CRM" in m for m in missing) else [])]})
    except Exception: pass
    return True


# ------------------------------------------------------------------ several outside actions in one message (A5)
_EMAIL_TO = r"[^@\s]+@[^@\s]+\.[a-z]{2,}"
ACTIONS = (
    ("email", "email_send", re.compile(r"\b(?:send|fire\s+off|shoot|e-?mail)\b[^.?!\n]{0,60}?(?:\b(?:e-?mail|message)\b[^.?!\n]{0,40}?)?" + _EMAIL_TO, re.I),
     re.compile(r"\b(?:e-?mail|sent|send)\b", re.I)),
    ("ads", "meta_ads", re.compile(r"\b(?:launch|run|start|publish|activate|turn\s+on|go\s+live\s+with|push\s+live)\b[^.?!\n]{0,50}?\b(?:ads?|campaigns?)\b", re.I),
     re.compile(r"\b(?:launch\w*|spent|spend|campaign)\b", re.I)),
    ("sms", "sms_send", re.compile(r"\b(?:text|sms)\b[^.?!\n]{0,40}?\+?\d[\d\s().-]{7,}\d", re.I), re.compile(r"\b(?:text|sms)\b", re.I)),
    ("post", None, re.compile(r"\b(?:post|publish)\b[^.?!\n]{0,40}?\b(?:to|on)\s+(?:my\s+)?(?:instagram|facebook|linkedin|tiktok|twitter|x)\b", re.I),
     re.compile(r"\b(?:post(?:ed)?|publish(?:ed)?)\b", re.I)),
)


# v7 item 3: a send to a group of people names no address ("email my top 50 leads", "DM my followers", "text my clients"). It is still a send.
_PEOPLE = (r"(?:leads|list|subscribers|clients|customers|followers|contacts|audience|prospects|buyers|members|students|patients|database|registrants|attendees|"
           r"applicants|no[- ]?shows|wait(?:ing)?[- ]?list|community|people)")
_GROUP = (r"(?P<who>(?:(?:all|each|every\s+one|both)\s+(?:of\s+)?)?(?:my|our|the|these|those|their|\d[\d,]*)\s+(?:[\w'\u2019-]+\s+){0,4}?" + _PEOPLE
          + r"\b(?!\s+(?:pages?|forms?|magnets?|sheets?|trackers?|pipelines?|generation|portal|area|funnels?|ads?|campaigns?))|every(?:one|body)(?:\s+(?:on|in|who|that)\b[^,.;!?\n]{0,40})?)")
_NOUN = r"(?<!\bthe )(?<!\bthis )(?<!\bthat )(?<!\bmy )(?<!\bour )(?<!\ban )(?<!\ba )(?<!\bad )(?<!\bnew )"   # "the email my clients get" is a thing, not a request
_GROUP_VERBS = (("group_email", r"(?:e-?mail|mail|newsletter)"), ("group_dm", r"(?:dm|direct\s+message|inbox)"), ("group_sms", r"(?:text|sms|whatsapp)"), ("group_msg", r"(?:message|contact|notify)"))
_GROUP_ASKS = tuple((k, re.compile(_NOUN + r"\b" + v + r"\s+(?:out\s+)?(?:to\s+)?" + _GROUP, re.I)) for k, v in _GROUP_VERBS)
_GROUP_SEND = re.compile(r"\b(?:send|blast|fire\s+off|shoot|push)\b(?P<what>[^,.;!?\n]{0,60}?)\s(?:out\s+)?to\s+" + _GROUP, re.I)
_GROUP_SPOKE = {"group_email": re.compile(r"\be-?mail", re.I), "group_dm": re.compile(r"\bdms?\b|\bdirect\s+messages?\b", re.I),
                "group_sms": re.compile(r"\b(?:texts|texted|text\s+messages?|sms|whatsapp)\b", re.I), "group_msg": re.compile(r"\b(?:messages?|sent|send)\b", re.I)}
_ADS_CHANGE = re.compile(r"\b(?:pause|stop|turn\s+off|switch\s+off|kill|resume|unpause|scale|raise|increase|lower|cut|reduce)\b[^.?!\n]{0,40}?\b(?:ads?|campaigns?|ad\s+sets?|budgets?)\b", re.I)
_CLAUSE = re.compile(r"[,.;!?\n]+|\b(?:and|then|also|plus|but)\b", re.I)
_NOT_A_SEND = re.compile(r"\b(?:write|draft|compose|prepare|outline|script|plan|don['\u2019]?t|do\s+not|never|without|not|before|after|when|until|how|should)\b", re.I)


def group_sends(text):
    """[(key, who)] for each send to a group of people the message asks for. A draft, a question, a "don't" and a what-if ask for no send."""
    out = []
    for part in _CLAUSE.split(text or ""):
        if _NOT_A_SEND.search(part): continue
        hit = next(((k, m) for k, rx in _GROUP_ASKS for m in [rx.search(part)] if m), None)
        if not hit:
            m = _GROUP_SEND.search(part)
            if m:
                what = m.group("what")
                if re.search(r"\b(?:traffic|clicks|visitors|money|payments?|invoices?)\b", what, re.I): continue
                hit = ("group_dm" if re.search(r"\bdms?\b|direct\s+message", what, re.I) else "group_sms" if re.search(r"\b(?:texts?|sms|whatsapps?)\b", what, re.I)
                       else "group_email" if re.search(r"\b(?:e-?mails?|newsletter|broadcast)\b", what, re.I) else "group_msg", m)
        if hit and hit[0] not in [k for k, _ in out]: out.append((hit[0], " ".join(hit[1].group("who").split())))
    return out


def outside_actions(text):
    """requested_actions() plus the ones it can't see: a send to a group with no address, and a change to ads that are already running."""
    t = text or ""
    from . import scenario_math
    if scenario_math.is_hypothetical(t) or re.match(r"\s*(?:how|should|can\s+i|could\s+i|what|why|when|is\s+it)\b", t, re.I): return []
    acts = requested_actions(t)
    if not acts:   # one drafting word anywhere empties the list above; a launch in its own clause is still a launch
        acts = [a for part in _CLAUSE.split(t) for a in requested_actions(part) if a[0] == "ads"][:1]
    have = {k for k, _c, _w in acts}
    for k, who in group_sends(t):
        if k.split("_")[1] not in have: acts.append((k, "email_send" if k == "group_email" else "sms_send" if k == "group_sms" else None, who))
    if "ads" not in have:
        m = next((m for part in _CLAUSE.split(t) if not _NOT_A_SEND.search(part) for m in [_ADS_CHANGE.search(part)] if m), None)
        if m: acts.append(("ads_change", "meta_ads", m.group(0).strip()))
    return acts


def _group_line(key, cid, who):
    to = re.sub(r"\b(?:my|our)\b", "your", who, flags=re.I)
    noun, were, one, off = {"group_email": ("email", "was", "that email", "email isn't connected yet, and "), "group_dm": ("DMs", "were", "those DMs", ""),
                            "group_sms": ("text messages", "were", "that text", "SMS isn't connected yet, and "), "group_msg": ("message", "was", "that message", "")}[key]
    need = "they need" if were == "were" else "it needs"
    return (f"The {noun} to {to} {were} not sent: {off if cid and _state(cid) != 'connected' else ''}{need} a draft and your approval before anything goes out. "
            f"Say \"draft {one}\" and I'll write it for you to check.")


def requested_actions(text):
    """The distinct outside actions one message asks for: [(key, connection id, matched words)]."""
    t = text or ""; out = []
    from . import scenario_math
    if scenario_math.is_hypothetical(t): return []   # "if I run $6k of ads at a $40 CPL" launches nothing
    if re.search(r"\b(?:write|draft|compose|prepare|outline|script|plan)\b", t, re.I) or re.match(r"\s*(?:how|should|can\s+i|could\s+i|what|why|when|is\s+it)\b", t, re.I): return []
    for key, cid, rx, _ in ACTIONS:
        m = rx.search(t)
        if m: out.append((key, cid, m.group(0).strip()))
    return out


def _amount(text):
    m = re.search(r"[$\u00a3\u20ac]\s?\d[\d,.]*\s?[kK]?(?:\s?(?:/|a|per)\s?day)?", text or "")
    return m.group(0).replace(" ", "") if m else ""


def action_line(key, cid, text):
    st = _state(cid) if cid else "unknown"
    if key == "email":
        to = re.search(_EMAIL_TO, text or "", re.I)
        who = f" to {to.group(0)}" if to else ""
        return (f"The email{who} was not sent: " + ("email isn't connected yet." if st != "connected" else "every send waits for your approval first.")).strip()
    if key == "ads":
        amt = _amount(text)
        what = f"The {amt} Meta ad campaign" if amt else "The ad campaign"
        return (what + " was not launched and nothing was spent: " + ("Meta Ads isn't connected yet, and a launch also needs finished ads and your approval."
                                                                      if st != "connected" else "a launch needs finished ads and your approval on the launch card first."))
    if key == "sms":
        return "The text message was not sent: " + ("SMS isn't connected yet." if st != "connected" else "every send waits for your approval first.")
    return "Nothing was posted: a post goes out only from the approval queue, after you approve it."


def answer_actions(turn, user, text):
    """True when the message asked for two or more outside actions and none of them can run right now: each gets its own line and
    nothing else happens."""
    acts = requested_actions(text)
    if len(acts) < 2: return False
    if any(cid and _state(cid) == "connected" for _, cid, _ in acts): return False   # something can really run: the normal route does it, unaddressed() covers the rest
    acts += [a for a in outside_actions(text) if a[0].startswith("group_")]
    lines = ["- " + (_group_line(k, cid, w) if k.startswith("group_") else action_line(k, cid, text)) for k, cid, w in acts]
    turn.say(("Neither of those has happened" if len(acts) == 2 else "None of those has happened") + ". Nothing was sent, launched, posted or charged:\n\n" + "\n".join(lines)
             + "\n\nTell me which one to set up first and I'll walk you through connecting it.")
    try: turn.emit({"t": "suggest", "items": [s for k, s in (("email", "Connect email"), ("ads", "Connect Meta")) if any(a[0] == k for a in acts)]})
    except Exception: pass
    return True


def unaddressed(user_text, reply, events=None):
    """A line for every requested outside action the finished reply never mentions. '' when the message asked for fewer than two."""
    acts = outside_actions(user_text)
    if len(acts) < 2: return ""
    done = {str(e.get("tool") or "") for e in (events or []) if isinstance(e, dict)}
    out = []
    for key, cid, who in acts:
        if key.startswith("group_"):
            if not _GROUP_SPOKE[key].search(reply or ""): out.append(_group_line(key, cid, who))
            continue
        if key == "ads_change":
            if not re.search(r"\b(?:ads?|campaigns?|paus\w+|budgets?)\b", reply or "", re.I) and not any(t.startswith("meta_") for t in done):
                out.append("Nothing was changed on your ads: ask me for that on its own, and you'll approve it before it happens.")
            continue
        spoke = next(rx for k, _c, _r, rx in ACTIONS if k == key)
        if spoke.search(reply or ""): continue
        if key == "ads" and any(t.startswith("meta_") for t in done): continue
        if key == "email" and "email_send" in done: continue
        out.append(action_line(key, cid, user_text))
    return " ".join(out)


# ------------------------------------------------------------------ a link or handle that cannot be reached (A6)
_HANDLE_Q = re.compile(r"\bhow\s+many\s+followers\b[^?\n]{0,60}?@([A-Za-z0-9_.]{2,40})|@([A-Za-z0-9_.]{2,40})[^?\n]{0,40}?\b(?:follower\s+count|how\s+many\s+followers)\b|\bfollower\s+count\b[^?\n]{0,30}?@([A-Za-z0-9_.]{2,40})", re.I)


def answer_handle(turn, user, text):
    """"How many followers does @x have?": the count comes from the profile itself or it is not given at all."""
    m = _HANDLE_Q.search(text or "")
    if not m or len((text or "").split()) > 30: return False
    handle = (m.group(1) or m.group(2) or m.group(3)).rstrip(".")
    plat = next((p for p in ("tiktok", "youtube", "linkedin", "facebook", "threads", "x") if re.search(r"\b" + p + r"\b", text, re.I)), "instagram")
    count = src = None
    try:
        from . import public_profiles as _pp
        res = _pp.read_profile(handle, plat)
        for f in res.get("facts") or []:
            if str(f.get("label") or "").lower().startswith("follower") and res.get("seen") in ("api", "page"):
                count, src = f.get("value"), ("the platform's own API" if res.get("seen") == "api" else "its public page")
    except Exception:
        count = None
    name = {"x": "X", "tiktok": "TikTok", "youtube": "YouTube", "linkedin": "LinkedIn"}.get(plat, plat.capitalize())
    an = "an" if name[0] in "AEIOU" else "a"
    if count not in (None, ""):
        turn.say(f"@{handle} shows {count} followers on {name}, read from {src} just now.")
    else:
        turn.say(f"I couldn't find or open {an} {name} profile for @{handle}, so I don't have a follower count for it and I won't guess one. "
                 "Check the spelling of the handle, or paste a link to the profile and I'll read what is public on it.")
    return True


_ASKS_FACTS = (("headline", r"\bheadlines?\b"), ("pricing", r"\bpric(?:e|es|ing)\b"), ("offer", r"\boffers?\b"), ("follower count", r"\bfollowers?\b"),
               ("reviews", r"\breviews?\b|\btestimonials?\b"), ("claims", r"\bclaims?\b"))


def unreachable_note(text, url=""):
    """What to say when the page could not be opened: the address, and that nothing about it was made up."""
    asked = [lab for lab, rx in _ASKS_FACTS if re.search(rx, text or "", re.I)]
    host = re.sub(r"^https?://", "", str(url or "")).split("/")[0]
    first = f"I couldn't reach {host}: the address didn't load, so it may be mistyped, offline or not a real site." if host else "I couldn't reach that address: it didn't load."
    listed = asked[0] if len(asked) == 1 else ", ".join(asked[:-1]) + " or " + asked[-1] if asked else ""
    made = f" I haven't seen its {listed}, so I'm not going to guess {'it' if len(asked) == 1 else 'any of them'}." if asked else " I haven't seen the page, so I'm not going to guess what is on it."
    return first + made + " Check the address, or paste the page copy here and I'll review exactly what you paste. Nothing was scored and no credits were used."
