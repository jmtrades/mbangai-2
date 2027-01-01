"""Honest answers to three kinds of message that a keyword router gets wrong. No model call anywhere in this file.

1. A question about the member's own live numbers ("pull my live Meta Ads ROAS and CRM pipeline", "why did my campaign hit a 6.4x
   ROAS"). The reply states which account is and isn't connected. A figure the member asserts is called out when nothing on record
   backs it, and a decision they say was made "earlier in this chat" is checked against the chat itself.
2. A message that asks for several outside actions at once ("send an email to x AND launch a $500/day campaign"). Every action
   gets its own line: what happened to it, or why nothing did.
3. A link or a social handle that cannot be reached: said plainly, with nothing made up about what is on it.
"""
import re

_LABEL = {"booking":"Calendar", "stripe_pay":"Stripe", "meta_ads": "Meta Ads", "ghl": "CRM", "email_send": "Email", "sms_send": "SMS"}
_LABEL.update({"google_ads":"Google Ads", "tiktok_ads":"TikTok Ads", "kajabi":"Kajabi", "skool":"Skool"})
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
    if supplied_task(t):
        return []
    need = []
    ads = _ADS_METRIC.search(t) or (_ADS_WORD.search(t) and re.search(r"\b(?:live|numbers?|results?|stats?|performance|perform\w*|spen[dt]|kill|doing)\b", t, re.I))
    for cid, rx in (("google_ads", "google ads?"), ("tiktok_ads", "tiktok(?: ads?)?"), ("skool", "skool"),
                    ("kajabi","kajabi"), ("email_send", "email (?:opens?|replies|stats|clicks|results|open rate)")):
        if re.search(r"\b" + rx + r"\b", t, re.I): need.append(cid)
    if ads and (not {"google_ads","tiktok_ads"}.intersection(need) or re.search(r"(?i)\b(?:facebook|meta|instagram)\b",t)):
        need.append("meta_ads")
    if _CRM_WORD.search(t): need.append("ghl")
    if re.search(r"(?i)\b(?:calendar|bookings?|appointments?)\b",t): need.append("booking")
    if re.search(r"(?i)\bstripe\b",t) and re.search(r"(?i)\b(?:payments?|revenue|charges?|sales)\b",t):
        need.append("stripe_pay")
        if "booking" not in need and re.search(r"(?i)\b(?:calendar|bookings?|booked|appointments?)\b",t): need.append("booking")
        if len(need)==1: return []
    if "stripe_pay" in need and "booking" in need:
        need.sort(key=lambda key: key == "booking")
    if not need or (len(need)==1 and need[0] not in ("meta_ads","ghl")): return []
    explicit = re.search(r"\b(?:live|real|actual|right\s+now|connected)\b", t, re.I) or len(need) > 1 \
        or re.search(r"\bwhich\b[^.?!\n]{0,30}\bcampaigns?\b[^.?!\n]{0,30}\b(?:kill|stop|pause|cut|scale|turn\s+off)\b", t, re.I)
    return need if explicit else []   # a plain "how did my ads do" keeps its normal read (and its practice label)


def _state(cid):
    try:
        from . import connections
        state = connections.connection_state(cid)
        if state == "refresh_failed" and connections.refresh_unavailable(cid):
            return "unknown"
        return state
    except Exception:
        return "unknown"


def connection_lines(need):
    """-> (connected sentences, not-connected sentences) for the accounts in `need`."""
    ok, missing = [], []
    for cid in need:
        st = _state(cid); label = _LABEL.get(cid, cid)
        if cid in ("kajabi", "skool"):
            missing.append(f"I can't read live student counts from {label} here.")
        elif st == "connected": ok.append(f"Your {label} account is connected.")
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
    if supplied_task(text or ""):
        return ""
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


_WORK = re.compile(r"(?i)\b(?:write|rewrite|create|build|draft|make|give me|review|audit|plan|scripts?|hooks?|copy|creative|diagnos\w*|show rate|close rate|booked call|steps?|examples?|test|improve|lower|fix|optimi[zs]e|why (?:is|are))\b")
_SCALE = re.compile(r"(?i)\b(?:scale|scaling|spend more|(?:increase|raise|double|boost|up)\s+(?:(?:the|my|our|ad|daily) )*(?:budget|spend))\b")


_ASSET = re.compile(r"\b(?:build|create|make|generate|design|produce|spin up|put together|draft)\b[^.!?\n]{0,120}\b(?:vsl|funnels?|(?:landing|opt[- ]?in|sales) pages?|website|site|webinar|deck|slides?|presentation|pdf|docx|pptx|xlsx|spreadsheet)\b", re.I)
_COACH = re.compile(r"\b(?:handle|object(?:ions?)?|respond|advise|suggest|recommend|troubleshoot|lower|reduce|raise|improve)\b", re.I)


def metric_task(text):
    """Only inline work. Asset requests still need their normal builder."""
    return not _ASSET.search(text) and supplied_task(text)


def supplied_task(text):
    if not (_WORK.search(text) or _ASSET.search(text) or _COACH.search(text)) or re.search(r"(?i)\b(?:pull|fetch|check (?:my|the) account|verify|sync|connect|look up)\b", text):
        return False
    metric = r"(?:ctr|cpl|roas|cpa|(?:ad )?spend|spent|cost per lead|click.through rate)"
    amount = r"[£$€]?\s*\d+(?:[,.]\d+)*(?:[kK]\b)?\s*(?:%|x)?"
    if not re.search(rf"(?i)\b{metric}\b\s*(?:is|was|of|at|:|=|(?:dropped|fell|rose|increased|declined|went|down|up)(?: from| to)?)?\s*{amount}|{amount}\s*\b{metric}\b", text):
        return False
    from . import adset_diagnosis
    return not (adset_diagnosis.parse(text) or (adset_diagnosis.stated(text) or {}).get("gap"))


def scale_only(text):
    return bool(_SCALE.search(text) and not _WORK.search(text) and not _ASSET.search(text))


def _lead_cost(text):
    money = r"[£$€]?\s*\d+(?:,\d{3})*(?:\.\d+)?(?:[kK]\b)?"
    cpl = re.search(rf"(?i)(?:({money})\s*(?:cpl|(?:cost )?per lead)\b|\b(?:cpl|cost per lead)\s*(?:of|is|at|:|=)?\s*({money}))", text)
    return money, cpl


def break_even(text):
    """A computed fact for both the coaching context and the short budget answer."""
    money, cpl = _lead_cost(text)
    def amount(value):
        digits = value[1:].replace(",", "").strip().lower()
        return float(digits.removesuffix("k")) * (1000 if digits.endswith("k") else 1)
    offer = re.search(rf"(?i)({money})\s+(?:offer|service|package|product)\b", text)
    if cpl and offer:
        cost, value = (cpl[1] or cpl[2]).strip(), offer[1].strip()
        if cost[0] in "£$€" and cost[0] == value[0]:
            price = amount(value)
            if price:
                threshold = round(100 * amount(cost) / price, 2)
                return (f"At {cost} per lead on a {value} offer, you need {threshold:g}% of leads to buy "
                        "just to cover ad spend, before delivery costs.")
    return ""


def stated_strategy(text):
    """A decision from supplied measurements is distinct from fetching or verifying them."""
    if re.search(r"(?i)\b(?:pull|check my account|fetch|look up|verify|connect|sync)\b", text): return ""
    scaling = re.search(r"(?i)\b(?:scal(?:e|ing)|increas\w*|rais\w*|double|boost|spend more|up my budget)\b", text)
    if not re.search(r"(?i)\b(?:(?:should|would|can|do) (?:i|we|you)|what (?:to|next)|how (?:do|can|to|should)|why (?:is|are)|diagnose|advice|recommend|worth|wise|time to|safe to)\b", text):
        return ""
    # A what-if calculation ("what ROAS would I get?") must still reach
    # scenario_math. A question word alongside a figure alone isn't advice.
    if not scaling and not re.search(
            r"(?i)\b(?:fix|improve|lower|reduce|cut|test|change|try|optimise|optimize|diagnose|"
            r"prioriti[sz]e|advice|recommend|what next|why (?:is|are)|what (?:should|would) (?:we|i|you) do)\b", text):
        return ""
    ctr = re.search(r"(?i)(?:\b(?:ctr|click.through rate)\s*(?:of|is|at|:|=)?\s*(\d*\.?\d+)\s*%|(\d*\.?\d+)\s*%\s*(?:ctr|click.through rate)\b)", text)
    money, cpl = _lead_cost(text)
    roas = re.search(r"(?i)\b(?:roas\s*(?:of|is|at|:|=)?\s*\d|\d+(?:\.\d+)?x?\s*roas)", text)
    spend = re.search(rf"(?i)\b(?:spend|spent|spending|budget)\s*(?:of|is|at|:|=)?\s*{money}|{money}\s*(?:ad )?spend\b", text)
    if not (ctr or cpl or roas or (spend and _ADS_WORD.search(text))): return ""
    # Let the per-ad-set and stalled-funnel diagnoses keep their own detail.
    from . import adset_diagnosis
    if adset_diagnosis.parse(text) or (adset_diagnosis.stated(text) or {}).get("gap"):
        return ""
    decision = "Hold the budget steady until you’ve checked profitability."
    if ctr and float(ctr[1] or ctr[2]) < 1:
        decision = f"No, don’t scale the budget yet. At {ctr[1] or ctr[2]}% CTR, test a stronger opening and a tighter audience first."
    reasoning = ("Using your figures, divide cost per lead by the fraction of leads that buy. "
                 "Compare that cost per customer with what you keep after delivery.")
    if not scaling:
        if ctr and float(ctr[1] or ctr[2]) < 1:
            decision = f"At {ctr[1] or ctr[2]}% CTR, test a different opening first. Keep the audience and budget unchanged so you can compare."
        elif roas:
            decision = "Compare the return on ad spend with your gross margin before changing the ads."
        else:
            decision = "Check where clicks stop turning into qualified enquiries. Compare each ad’s message with its landing page."
    reasoning = break_even(text) or reasoning
    if not scale_only(text):
        return (decision + " " if ctr else "") + reasoning
    return f"{decision} {reasoning} Increase spend gradually only when that margin holds across several sales."


def answer_live(turn, tid, user, text):
    """True when the turn was answered here: a live-numbers question with an account that isn't connected, or a false premise."""
    if getattr(turn, "att_kinds", None): return False
    from . import scenario_math   # v5 P0-3: "if I spend $6,000 at $40 CPL..." is a sum on the member's own numbers, not a claim about an account
    if scenario_math.is_hypothetical(text): return False
    if supplied_task(text):
        return False
    advice = stated_strategy(text) if scale_only(text) else ""
    if advice:
        turn.say(advice)
        return True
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
        if set(need) - {"meta_ads","ghl"}:
            what = "the requested figures"
            if "meta_ads" in need:
                what += " including " + " and ".join(dict.fromkeys(_ADS_METRIC.findall(text))) if _ADS_METRIC.search(text) else ""
        kill = " I can't tell you which campaign to stop without those figures." if re.search(r"\b(?:kill|stop|pause|cut|turn\s+off)\b", text or "", re.I) else ""
        it = "them" if len(missing) > 1 else "it"
        parts.append(" ".join(ok + missing) + f" So I can't pull {what}, and I won't estimate them." + kill
                     + (" Share the figures here for a comparison." if set(need) & {"kajabi","skool"} else f" Connect {it} in Connections and I'll read the real numbers straight away."))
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
# "email my top 50 leads", "text my clients": a send to a group of people, with no address or number in the message
_GROUP = (r"(?P<group>(?:(?:all|every(?:one)?|each)\s+(?:of\s+)?(?:(?:on|in)\s+)?)?(?:my|our|the|all|every|these|those)\s+(?:(?:top|best|hottest|warmest|newest|latest|recent|old|cold|warm|past|previous|current|existing|whole|entire|"
          r"email|mailing|full|new|active|inactive|first|last|\d[\d,]*)\s+){0,4}"
          r"(?:leads?|lists?|clients?|customers?|subscribers?|contacts?|prospects?|members?|audience|database|followers?|students?|registrants?|attendees?|no[- ]?shows?|buyers?|patients?|users?|people\s+(?:on|in)\s+my\s+\w+)\b)")
_IMPER = r"(?<!\bi\s)(?<!\bwe\s)(?<!\bthey\s)(?<!\bwho\s)(?<!\balready\s)(?<!\busually\s)(?<!\balways\s)(?<!\bwhen\s)(?<!\bmy\s)(?<!\ban\s)(?<!\bthe\s)"   # "I email my list weekly" is not an order
GROUP_SENDS = (
    ("dm", re.compile(_IMPER + r"\b(?:(?:dm|message)|(?:send|fire\s+off|shoot)\b[^.?!\n]{0,40}?\b(?:dms?|direct\s+messages?)\s+to)\s+" + _GROUP, re.I)),
    ("sms", re.compile(_IMPER + r"\b(?:(?:text|sms|whatsapp)|(?:send|fire\s+off|shoot)\b[^.?!\n]{0,40}?\b(?:texts?|sms|text\s+messages?|whatsapps?)\s+to)\s+" + _GROUP, re.I)),
    ("email", re.compile(_IMPER + r"\b(?:(?:e-?mail|blast)|(?:send|fire\s+off|shoot)\b(?![^.?!\n]{0,40}\b(?:dms?|texts?|sms|whatsapps?)\b)[^.?!\n]{0,40}?\bto)\s+" + _GROUP, re.I)),
)
ACTIONS = (
    ("booking", "booking", re.compile(r"\b(?:book|schedule|arrange|add)\b.{0,38}?\b(?:call|appointment|meeting|calendar|slot)\b", re.I), re.compile(r"\b(?:calendar|booked|booking|scheduled)\b", re.I)),
    ("email", "email_send", re.compile(r"\b(?:send|fire\s+off|shoot|e-?mail)\b[^.?!\n]{0,60}?(?:\b(?:e-?mail|message)\b[^.?!\n]{0,40}?)?" + _EMAIL_TO, re.I),
     re.compile(r"\b(?:e-?mail|sent|send)\b", re.I)),
    ("ads", "meta_ads", re.compile(r"\b(?:launch|run|start|publish|activate|turn\s+on|go\s+live\s+with|push\s+live)\b[^.?!\n]{0,50}?\b(?:ads?|campaigns?)\b", re.I),
     re.compile(r"\b(?:launch\w*|spent|spend|campaign)\b", re.I)),
    ("sms", "sms_send", re.compile(r"\b(?:text|sms)\b[^.?!\n]{0,40}?\+?\d[\d\s().-]{7,}\d", re.I), re.compile(r"\b(?:text|sms)\b", re.I)),
    ("post", None, re.compile(r"\b(?:post|publish)\b[^.?!\n]{0,40}?\b(?:to|on)\s+(?:my\s+)?(?:instagram|facebook|linkedin|tiktok|twitter|x)\b", re.I),
     re.compile(r"\b(?:post(?:ed)?|publish(?:ed)?)\b", re.I)),
    ("ads_pause", "meta_ads", re.compile(_IMPER + r"\b(?:pause|stop|turn\s+off|switch\s+off|kill)\b[^.?!\n]{0,40}?\b(?:ads?|campaigns?)\b", re.I), re.compile(r"\bpaus\w*|\bstop\w*|\bturned?\s+off\b", re.I)),
    ("ads_budget", "meta_ads", re.compile(_IMPER + r"\b(?:raise|increase|double|cut|lower|reduce|change|set|scale)\b[^.?!\n]{0,30}?\b(?:ads?|campaigns?|daily)\b[^.?!\n]{0,15}?\bbudgets?\b", re.I), re.compile(r"\bbudget\b", re.I)),
)
_GROUP_SPOKE = {"email": re.compile(r"\be-?mails?\b", re.I), "sms": re.compile(r"\b(?:texts?|sms|whatsapp)\b", re.I), "dm": re.compile(r"\b(?:dms?|direct\s+messages?)\b", re.I)}


# "write a DM I can send to my followers" is a draft, in the same sentence
_TO_WRITE = re.compile(r"\b(?:write|draft|prepare|compose|create|make|give\s+me|need)\b[^.?!\n]{0,80}\b(?:i|we)(?:\s+(?:can|could|will|want\s+to|should|need\s+to)|['\u2019]ll)\s+$|\b(?:write|draft|prepare|compose|create|make)\b[^.?!\n]{0,60}\b(?:to|that\s+(?:i|we)|for\s+me\s+to)\s+$", re.I)


def group_sends(text):
    """{"email" | "sms" | "dm": "my top 50 leads"} for every send to a group of people the message orders."""
    out = {}
    t = str(text or "")
    for key, rx in GROUP_SENDS:
        m = next((m for m in rx.finditer(t) if not _TO_WRITE.search(t[:m.start()])), None)
        if m: out[key] = " ".join(m.group("group").split())
    return out


def requested_actions(text):
    """The distinct outside actions one message asks for: [(key, connection id, matched words)]."""
    from . import untrusted
    t = untrusted.instruction(text); out = []
    from . import scenario_math
    if scenario_math.is_hypothetical(t): return []   # "if I run $6k of ads at a $40 CPL" launches nothing
    if re.search(r"\b(?:write|draft|compose|prepare|outline|script|plan)\b", t, re.I) or re.match(r"\s*(?:how|should|can\s+i|could\s+i|what|why|when|is\s+it)\b", t, re.I): return []
    for key, cid, rx, _ in ACTIONS:
        m = rx.search(t)
        if m: out.append((key, cid, m.group(0).strip()))
    have = {k for k, _c, _w in out}
    for key, group in group_sends(t).items():
        if key not in have: out.append((key, {"email": "email_send", "sms": "sms_send"}.get(key), group))
    # a pause or a budget change is only listed next to a different kind of action; on its own the Meta route answers it
    keys = {k for k, _c, _w in out}
    if not keys - {"ads", "ads_pause", "ads_budget"}: return [a for a in out if a[0] == "ads"]
    return [a for a in out if not (a[0] == "ads_budget" and "ads" in keys)]


def _amount(text):
    m = re.search(r"[$\u00a3\u20ac]\s?\d+(?:[,.]\d+)*(?:\s?[kK]\b)?(?:\s?(?:/|a|per)\s?day)?", text or "")
    return m.group(0).replace(" ", "") if m else ""


def action_line(key, cid, text, state=None):
    st = state if state is not None else (_state(cid) if cid else "unknown")
    if cid and st == "unknown":
        return f"I couldn't verify your {_LABEL.get(cid, 'account')} connection. This action did not run."
    group = group_sends(text).get(key)
    if group and not (key == "email" and re.search(_EMAIL_TO, text or "", re.I)):
        who = re.sub(r"^(?:my|our)\b|\b(?<=all )(?:my|our)\b|\bmy\b", "your", group, flags=re.I)
        what = {"email": "The email", "sms": "The text message", "dm": "The DM"}[key]
        off = {"email": "Email", "sms": "SMS"}.get(key) if st != "connected" else None
        return f"{what} to {who} was not sent: it needs a draft first, then your approval before anything goes out." + (f" {off} isn't connected yet either." if off else "")
    if key == "ads_pause": return "Your ads were not paused: " + ("Meta Ads isn't connected yet." if st != "connected" else "say \"pause my ads\" on its own and I'll show you what would stop.")
    if key == "ads_budget": return "Your ad budget was not changed: " + ("Meta Ads isn't connected yet." if st != "connected" else "a budget change waits for your approval first.")
    if key == "email":
        to = re.search(_EMAIL_TO, text or "", re.I)
        who = f" to {to.group(0)}" if to else ""
        return (f"The email{who} was not sent: " + ("email isn't connected yet." if st != "connected" else "every send waits for your approval first.")).strip()
    if key == "ads":
        amt = _amount(text)
        what = f"The {amt} Meta ad campaign" if amt else "The ad campaign"
        return (what + " was not launched and nothing was spent: " + ("Meta Ads isn't connected yet, and a launch also needs finished ads and your approval."
                                                                      if st != "connected" else "a launch needs finished ads and your approval on the launch card first."))
    if key == "booking": return "No calendar event was booked."
    if key == "sms":
        return "The text message was not sent: " + ("SMS isn't connected yet." if st != "connected" else "every send waits for your approval first.")
    return "Nothing was posted: a post goes out only from the approval queue, after you approve it."


def answer_actions(turn, user, text):
    """True when the message asked for two or more outside actions and none of them can run right now: each gets its own line and
    nothing else happens."""
    acts = requested_actions(text)
    if len(acts) < 2: return False
    states = {cid: _state(cid) for cid in dict.fromkeys(cid for _, cid, _ in acts if cid)}
    if "connected" in states.values(): return False
    lines = ["- " + action_line(k, cid, text, states.get(cid)) for k, cid, _ in acts]
    if group_sends(text):
        from . import guard_events; guard_events.record("turn_honesty", "rewritten", "several_actions")
    turn.say(("Neither of those has happened" if len(acts) == 2 else "None of those has happened") + ". Nothing was sent, launched, posted or charged:\n\n" + "\n".join(lines)
             + ("\n\nTry again later so I can check the connection." if "unknown" in states.values()
                else "\n\nTell me which one to set up first and I'll walk you through connecting it."))
    items = [label for cid, label in (("email_send", "Connect email"), ("meta_ads", "Connect Meta"))
             if cid in states and states[cid] != "unknown"]
    if items:
        try: turn.emit({"t": "suggest", "items": items})
        except Exception: pass
    return True


def unaddressed(user_text, reply, events=None):
    """A line for every requested outside action the finished reply never mentions. '' when the message asked for fewer than two."""
    acts = requested_actions(user_text)
    if len(acts) < 2: return ""
    groups = group_sends(user_text)
    done = {str(e.get("tool") or "") for e in (events or []) if isinstance(e, dict)}
    out = []
    for key, cid, _ in acts:
        spoke = _GROUP_SPOKE[key] if key in groups else next(rx for k, _c, _r, rx in ACTIONS if k == key)
        if spoke.search(reply or ""): continue
        if key in ("ads", "ads_pause", "ads_budget") and any(t.startswith("meta_") for t in done): continue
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
