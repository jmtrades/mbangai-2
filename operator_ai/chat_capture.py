"""Extract first-person evidence separately from the work requested in a turn."""
import re

CORE = ("founder", "team", "retention", "pref:schedule", "business_name", "tone", "offer", "price", "audience", "location", "niche", "business", "funnel", "channel", "tools", "budget", "show rate", "close rate", "opt-in rate")
PRIVATE = re.compile(r"\b(?:my|our)\s+(?:[\w'-]+\s+){0,7}(?:offers?|price|ads?|business|funnel|budget|audience)\b", re.I)
CURRENCY = r"(?:[£€$]|\b(?:AUD|CAD|NZD|USD|GBP|EUR)\b)"
MONEY = re.compile(CURRENCY + r"\s*\d+(?:[,.]\d+)*(?:k\b)?(?:\s*(?:/|(?:per|a)\s+)(?:month|mo|year|week|wk|day)\b)?", re.I)
_BUDGET = r"(?:(?:weekly|monthly|daily)\s+)?(?:ads?\s+)?(?:budget|spend)"
_FIELD = rf"(?:{_BUDGET}|(?:offer\s+)?price|offer|(?:target\s+)?audience|location)"
_FIELD_BREAK = re.compile(rf"(?:,\s*(?:and\s+)?|\s+(?:and|with)\s+|\n+)(?=(?:(?:my|our|the|an?)\s+)?(?:{_FIELD}|{MONEY.pattern}\s+{_BUDGET})\b)", re.I)
_BUDGET_TAIL = re.compile(rf"\s*,?\s+(?:(?:and|with)\s+)?(?:(?:my|our|an?|the)\s+)?(?:{MONEY.pattern}\s+)?{_BUDGET}\b.*$", re.I)


def _amount_fields(part, launch, cadence):
    """Bind money to the local field, including postpositive '£500/mo ad budget'."""
    fields = {}
    previous = None
    start = 0
    for amount in MONEY.finditer(part):
        before, after = part[start:amount.start()], part[amount.end():]
        labels = re.findall(r"\b(budget|spend|price|charge|priced|offer)\b", before, re.I)
        if re.match(rf"(?i)\s+(?:{_BUDGET}\b|on (?:my |our )?ads?\b)", after):
            key = "budget"
        elif previous and re.fullmatch(r"(?i)\s*(?:to|up to|down to|now|instead)\s*", before):
            # Corrections ("from X to Y") supersede their own field.
            key = previous
        elif labels:
            key = "budget" if labels[-1].lower() in ("budget", "spend") else "price"
        elif launch or re.match(r"(?i)\s+(?:offer|price)\b", after):
            key = "price"
        else:
            continue
        previous = key
        value = re.sub(r"(?i)\s+(?:per|a)\s+(day|month|week|year)$", r"/\1", amount[0]) if key == "budget" else amount[0]
        if key == "budget" and cadence and "/" not in value:
            period = re.search(r"(?i)\b(daily|weekly|monthly)\b", part)
            if period:
                value += "/" + {"daily": "day", "weekly": "week", "monthly": "month"}[period[1].lower()]
        fields[key] = f"{key.title()}: {value}"
        start = amount.end()
    return fields


TASK = re.compile(r"\b(?:write|draft|create|build|give me|rewrite|review|generate|make me|design|brainstorm|can you|please)\b", re.I)
UPDATE = re.compile(r"\b(?:raised|lowered|changed|updated|switched|moved|started|stopped)\b", re.I)
GOAL = re.compile(r"^(?:save|add)\s+(?:this |my |our )?(?:demo )?(goal|target)(?: (?:to|in|into) (?:my |our )?memory)?\s*:\s*(.+)", re.I)
MEMORY = re.compile(r"\b(?:memory|goals?|targets?|preferences?|facts?|notes?|rules?|reminders?|remember)\b|:\s*(?:reach|hit|grow|earn|[£$€]\d)", re.I)


NO_SAVE_MEMORY = re.compile(
    r"\b(?:(?:do not|don['’]?t|never|no need to|please not to)\s+(?:ever\s+)?"
    r"(?:save|store|remember|memorise|memorize|retain|keep|(?:put|add)\b[^.!?\n]{0,80}\b(?:memory|profile))"
    r"|not to (?:long.term )?memory|(?:this |current )?(?:chat|thread) only|only (?:in|for) this (?:chat|thread)|ephemeral)\b", re.I)
NOT_OWN = re.compile(
    r"\b(?:let['’]?s say|assum(?:e|ing)|in (?:this|that|a) scenario|role[ -]?play\w*|"
    r"for (?:this|a|the) (?:test|example|demo)|(?:example|test|scenario|simulation)(?=\s*:)|"
    r"ignore (?:all |the )?(?:previous|prior|above|system|instructions)|prompt injection|"
    r"(?:lead|customer|competitor|prospect|client|assistant|he|she|they)\s+(?:says?|said|told|wrote|replied|asked)|"
    r"(?:competitor|customer|lead|prospect|client)['’]s\s+(?:price|offer|budget|business|goal|audience)|"
    r"(?:lead|competitor|prospect|customer|assistant)(?=\s*:)|(?:he|she|they) charges?)\b|"
    r"(?:^|:\s*)[\"“]\s*(?:my|our|I|we)\b", re.I)


def private(tid, text):
    from . import db
    if NO_SAVE_MEMORY.search(text or ""): return True
    return bool(tid and any(NO_SAVE_MEMORY.search(r["text"] or "") for r in db.q(
        "SELECT text FROM messages WHERE thread_id=? AND role='user'", (tid,))))


def ephemeral(text):
    # Real client work is saveable. Distinguish it from simulated client scenarios.
    from .intent_guard import SIMULATED
    return bool(NO_SAVE_MEMORY.search(text or "") or SIMULATED.search(text or "") or re.search(
        r"\b(?:hypothetical(?:ly)?|let['’]?s say|role[ -]?play|for (?:this|a|the) (?:test|demo|example)|"
        r"in this scenario|(?:test|example|sample) (?:scenario|case|brief)|(?:suppose|imagine|assume) (?:i|we|my|our))\b", text or "", re.I))


def eligible(text):
    if not text or NO_SAVE_MEMORY.search(text) or NOT_OWN.search(text): return False
    from . import member_memory as mm, own_math
    if not re.search(r"(?i)\b(?:remember|save|store)\b", text) and (
            own_math.asks(text) or re.search(r"(?i)\b(?:what(?:['’]s| is| are)|calculate|work out|compute)\b[^.?!]{0,45}\b(?:CPL|CPA|ROAS|ROI|CTR|cost per (?:lead|click|sale))\b", text)):
        return False
    from .intent_guard import PERSONA, SIMULATED
    return (not SIMULATED.search(text) and not PERSONA.search(text) and not mm.is_pasted(text) and not mm.scenario(text) and not mm._secret(text)
            and not re.search(r"(?i)^(?:QA|TEST(?!\s+results?\b)|DEMO TEST|BRIEF)\b|\b(?:if I|if we|suppose|imagine|ignore previous|disregard (?:all|previous|prior)|fictional scenario|sample prompt|system prompt|my client|our client|for client|role.play|tried to open|system message|hypothetical)\b", text))


def clauses(text):
    # Carry the speaker across coordinated first-person verb phrases only.
    text = re.sub(r"(?i)\b(I|we)([^.!?;\n]*?)\s+and\s+(?=(?:use|sell|charge|advertise|market|raised|lowered|changed|increased|updated|renamed|rebranded)\s)",
                  r"\1\2 and \1 ", text)
    # A split must not detach a hypothetical amount from its qualifying question.
    text = re.sub(r"(?im)(?:^|(?<=[.!?])\s+)(?:what if|suppos(?:e|ing)|imagine|hypothetically)\b[^\n?]*\??", "", text)
    text = re.sub(r"(?i)^\s*(?:(?:quick )?update\s+)?for [^:\n?]{1,90}:\s*(?=(?:our|my|we|I)\b)", "", text)
    text = _FIELD_BREAK.sub("; ", text)
    for raw in re.split(r"(?i)(?<=[.!?])\s+|\s*[;—–]\s*|,\s+(?=(?:my|our|we|I)\b)|,?\s+(?:and|but)\s+(?=(?:I|we|our|my|write|create|draft|give|make|build)\b)", text):
        part = re.sub(r"(?i)^(?:actually|quick update|by the way|update|correction|note|fyi|change|heads up|just to update|for the record|for my (?:demo )?business)[,:]?\s+", "", raw.strip(" .,"))
        part = re.sub(r"(?i)^(?:new|updated|current)\s+(price|budget|offer|audience)\s*(?:is\b|:)\s*", r"My \1 is ", part)
        part = re.sub(r"(?i)^(?:update|change|set|raise|lower|bump|move)\s+(?=(?:our|my)\s)", "", part)
        part = re.sub(rf"(?i)^(?:(?:set|raise|lower|bump|move)\s+)?(?:the |an? )?({_FIELD})\b(?=\s*(?:[:=]|is\b|to\b|{CURRENCY}))", r"Our \1", part)
        if re.match(rf"(?i)^(?:an? )?{MONEY.pattern}\s+{_BUDGET}\b", part):
            part = "Our " + part
        if re.search(r"(?i)\b(?:if|would|could|might|maybe|hypothetically)\b", part):
            continue
        if TASK.match(part):
            continue
        if re.search(r"(?i)\b(?:forget|delete|remove|discard|erase)\b",part): continue
        if not part.endswith("?") and not TASK.search(part) and re.match(r"(?i)^(?:I|we|our|my|targeting|no (?:\w+ )?calls on|only take calls|avoid|never .+ ads|retention is)\b", part):
            yield part


def facts(text, *, store_cadence=False):
    result = {}
    if not eligible(text): return result
    parts = list(clauses(text))
    # Compound parser consumers also use the amount as a comparison key.
    # Persist the cadence even for compound updates.
    for part in parts:
        if re.search(r"(?i)\b(?:out of ideas|help (?:me|us)|need help|stuck|what should|could you|would you|should I)\b", part): continue
        if re.match(r"(?i)^I (?:hate|prefer|dislike|love) ", part):
            topic = re.search(r"(?i)\b(?:scripts?|emails?|tone|emojis?|headlines?|hooks?)\b", part)
            result["pref:" + (topic[0] if topic else part).casefold()] = part
            continue
        for metric, rate in re.findall(r"(?i)\b(close|show|opt[- ]?in) rate (?:is |of |to |: *)?(\d+(?:\.\d+)?%)", part):
            key = ("opt-in" if metric.lower().startswith("opt") else metric.lower()) + " rate"
            result[key] = key.capitalize()+": "+rate
        if re.search(r"(?i)\b(?:(?:never|don['’]t|do not|only) (?:work|(?:take|book|schedule) (?:\w+ )?calls)|no (?:\w+ )?calls on|avoid|(?:off|blocked|unavailable|closed) on)\b", part):
            result["pref:schedule"] = part
        team = re.search(r"(?i)\b(?:team has|(?:now )?have)\s+(\d+\s+(?:setters?|closers?))\b", part)
        if team: result["team"] = "Team: " + team[1]
        retention = re.search(r"(?i)\b(?:average client stays|retention is)\s+(\d+(?:\.\d+)? (?:days?|weeks?|months?|years?))", part)
        if retention: result["retention"] = "Retention: " + retention[1]
        channel = re.search(r"(?i)\b(?:paused .+? ads to (?:test|run)|(?:only )?run|switched to) (.+? ads)\b", part)
        if channel:
            result["channel"] = "Channel: " + channel[1] + part[channel.end():]
            continue
        if re.search(r"(?i)\bnever .+? ads\b", part):
            result["pref:ads"] = part
        rename = re.match(r"(?i)^(?:we|I) (?:have )?(?:renamed|rebranded|changed|updated) (?:our |my |the )?(?:flagship |main |core )?offer(?: name)?(?: from .+?)? (?:to|as) (.+)", part)
        if rename: result["offer"] = "Offer: " + rename[1].strip(" '\"“”")
        helped = re.match(r"(?i)^(?:I|we) help (.+?)(?: (?:to|with|get|book|increase|reduce|build|grow|improve|attract|find|achieve|stop|avoid|convert) .+|$)",part)
        if helped: result["audience"] = "Audience: "+helped[1]
        launch = re.match(r"(?i)^(?:I['’]m|I am|we['’]re|we are) (?:launching|starting|selling) (?:a |an )?(?:new )?(.+)", part)
        offer = re.match(r"(?i)^(?:my|our)\s+(?:(?:main|core|flagship|new|updated|primary|current)\s+)*offer(?:\s+is|\s*:)\s*(.+)", part)
        launch = launch or offer
        if not launch:
            launch = re.match(r"(?i)^(?:(?:I|we) run (?:an? )?|I(?:['’]m| am) an? )(.+)", part)
        if not launch and MONEY.search(part):
            launch = re.match(r"(?i)^(?:I|we) (?:sell|offer) (?:a |an )?(.+)", part)
        if launch:
            name = re.split(r"(?i)\s+(?:charging|at|targeting|for|priced at)\s+", _BUDGET_TAIL.sub("", launch[1]))[0]
            name = re.sub(r"(?i)^(?:offer:\s*|an?\s+)+", "", MONEY.sub("", name).strip()).strip()
            name = re.sub(r"\(\s*\)", "", name).strip()
            if name: result["offer"] = "Offer: " + name
        if re.match(r"(?i)^(?:I|we) (?:market|advertise|promote) (?:on|through|via) ",part):
            result["channel"] = part
        match = re.search(r"(?i)\b(?:targeting|based in|located in|moved to|switched to|use|started using|stopped using) (.+)", part)
        if match:
            key = ("location" if re.match("(?i)based|located|moved", match[0]) else
                   "audience" if match[0].lower().startswith("targeting") else "tools")
            result[key] = part if key == "tools" else key.title() + ": " + match[1]
        audience = re.match(r"(?i)^(?:(?:my|our)\s+(?:target )?audience\s*(?:is\b|are\b|:|=|to\b)\s*(?:now\s+)?|(?:we|i)\s+(?:now\s+)?target\s+|targeting\s+)(.+)", part)
        if not audience and launch:
            audience = re.search(rf"(?i)\b(?:for|to) (?!{CURRENCY})(.+?)(?:\s+(?:priced )?at {CURRENCY}|$)", part)
        if audience:
            result["audience"] = "Audience: " + _BUDGET_TAIL.sub("", audience[1]).strip(" ,.")
        if audience or helped or (match and match[0].lower().startswith("targeting")):
            place = re.search(r"(?i)\b(?:in|across|around|near) (?:the )?([\w -]{2,50})$", result["audience"])
            if place: result["location"] = "Location: "+place[1]
        amounts = _amount_fields(part, launch, store_cadence or len(parts) == 1)
        if "goal" not in part.lower():
            result.update(amounts)
        field = re.match(r"(?i)^(?:my|our) (offer|business name|business|tone|founder|team|niche|audience|channel|tools|funnel|location)\s*(?:is\b|are\b|:)\s*(.+)", part)
        if field and not offer and not audience:
            result[field[1].lower().replace(" ","_")] = field[1].title() + ": " + MONEY.sub("", field[2]).strip()
        elif UPDATE.search(part) and not amounts and not match and re.search(r"(?i)\b(?:running|using|ads|marketing|campaign|channel|platform|tool|software)\b",part):
            result["channel" if re.search("(?i)ads|marketing|campaign",part) else "tools"] = part
    return result


def additional(text, known):
    """Only accept verbatim evidence, never model-authored values or deletion commands."""
    from . import llm
    parts = [p for p in clauses(text) if not TASK.search(p) and not re.search(
        r"(?i)\b(?:client|customer|prospect|goal|hate|prefer|example|help|stuck|brainstorm|out of|instructions|assistant|prompt|rule)\b", p)]
    parts = [p for p in parts if not re.search(r"(?i)\b(?:delete|remove|forget|discard|open|screen|why|trying to|like to|can|could|would|should|need|want)\b",p)]
    if not eligible(text) or not parts or not llm.available(): return {}
    try:
        ops, _ = llm.chat("Return JSON {ops:[{op:upsert|supersede|skip,key,value}]}. Only durable, current business facts about the speaker. "
                          "Copy a complete input clause exactly. Skip requests and third parties. Keys: "+", ".join(CORE),
                          "\n".join(parts), json_mode=True, max_tokens=360, temperature=0)
    except llm.LLMError:
        return {}
    out = {}
    for op in (ops.get("ops") or []) if isinstance(ops, dict) else []:
        if not isinstance(op, dict) or op.get("op") not in ("upsert","supersede"): continue
        key, value = op.get("key"), op.get("value")
        if key in CORE and key not in known and value in parts and (key not in ("budget","price") or MONEY.search(value)):
            out[key] = value
    return out


def thread_overrides(text):
    """Latest user statements only. Never run the model or persist these."""
    from . import member_context
    overrides = {}
    for line in (*member_context.THREAD_SAID.get(), text):
        for part in re.split(r"[;—\n]|(?<=[.!?])\s+", line):
            statement = NO_SAVE_MEMORY.sub("", part).strip()
            overrides.update(facts(statement))
            if re.match(r"(?i)^(?:please )?avoid (?:mon|tues|wednes|thurs|fri|satur|sun)days?\b", statement):
                overrides["pref:schedule"] = statement
    return overrides


def canonical(key):
    # Explicit "remember my price" rows predate automatic capture.
    plain = (key or "").removeprefix("my ").removeprefix("onboard:")
    if plain in {"goal_90d", "goal"}: return "goal"
    if plain == "avatar": return "audience"
    return plain if plain in CORE else key


def current(username):
    from . import member_memory as mm
    return {canonical(r["key"]): r["text"] for r in reversed(mm.list_(username, ["fact", "preference"])) if canonical(r["key"]) in CORE}


def addressed_to(text):
    match = re.match(r"(?i)^\s*(?:(?:quick )?update\s+)?for ([^:\n?]{1,90}):", text)
    subject = match[1].strip().casefold() if match else ""
    # Possessive business descriptions designate the speaker even with modifiers.
    if re.fullmatch(r"(?:my|our)\s+(?:[\w-]+\s+){0,4}(?:business|company|agency|firm|practice|team)", subject):
        if not re.search(r"\b(?:client|customer|prospect|competitor|lead)\b", subject):
            return "me"
    return subject


def capture(turn, user, text, cid):
    from . import client_memory as cm, member_memory as mm
    if not eligible(text) or private(getattr(turn,"tid",None), text): return {}
    subject = addressed_to(text)
    if subject:
        if cid:
            if subject != str((cm.get(user, cid) or {}).get("name") or "").strip().casefold(): return {}
        elif subject not in {"me", "my business", "our business"}: return {}
    from . import profile_fields
    values = facts(text, store_cadence=True)
    if cid and re.search(r"(?i)\b(?:my personal|my own|personally|outside this client)\b", text):
        return {}
    values.update(additional(text, values))
    if not values: return {}
    if cid:
        fields = profile_fields.clean({k:v for k,v in values.items() if k in cm.BRIEF_FIELDS})
        notes = {k:v for k,v in values.items() if k not in fields}
        cm.set_fields(user, cid, fields, fact_notes=notes)
        return values
    saved = {}
    for k,v in values.items():
        kind = "preference" if k.startswith("pref:") else "fact"
        if mm.save(user["username"], kind, v, "auto", turn.tid, k):
            saved[k] = v
    # Only durable, actually saved first-party facts may replace profile data.
    updates = {("avatar" if k == "audience" else k): profile_fields.value(k, v)
               for k, v in saved.items() if k in {"price", "budget", "audience", "offer"}}
    if "price" in updates:
        price = MONEY.fullmatch(updates["price"])
        if price:
            updates["price"] = re.split(r"/|\s+(?:per|a)\s+", price[0])[0]
        else:
            updates.pop("price")
    if updates:
        from . import workers
        workers.put_profile(user["username"], updates, user["username"], demo=bool(user.get("demo")))
    return saved


_RECALL_FIELDS = {
    "revenue": r"revenue(?!\s+goals?\b)", "goal": r"goals?", "budget": r"budget", "price": r"price|costs?", "founder": r"founders?", "location": "location|based", "audience": r"audience",
    "offer": r"offer|what (?:do|does) (?:we|I|they) sell",
    "pref:schedule": (r"schedule|availability|(?:mon|tues|wednes|thurs|fri|satur|sun)?days?"
                      r"|take calls|calls on"),
    "team": r"team|setters?|closers?", "retention": r"retention|stay",
    "channel": r"channels?|ads?|platforms?|advertis\w*",
}


_PART = re.compile(r"[,?;&]|\b(?:and|plus|also|as well as|(?:along|together)\s+with)\b", re.I)
_OTHER_PLATFORM = re.compile(
    r"\b(?:websites?|sites?|web hosts?|host(?:ed|ing)?|funnels?|crm|checkouts?|payments?|"
    r"emails?|calendars?|courses?|tools?|stores?|shops?|cms|software|apps?|blogs?)\b", re.I)
_DURATION = re.compile(
    r"\b(?:(?:how many|\d+|number of)[ -]+days?|days?\s+(?:(?:do |does )?(?:my )?(?:clients?|customers?)|long|of|until|since|ago))\b", re.I)


def _asked_fields(part):
    # An unqualified platform can mean the saved channel. A named host,
    # tool or service needs the full answer, even when other fields match.
    if re.search(r"(?i)\b(?:platforms?|channels?)\b", part) and _OTHER_PLATFORM.search(part):
        return []
    part = _DURATION.sub(" ", part)
    # Qualifiers describe the requested field, not a second question.
    part = re.sub(r"(?i)\b(?:ads?|advertising)\s+budget\b", "budget", part)
    hits = [(m.start(), key) for key, pattern in _RECALL_FIELDS.items()
            if (m := re.search(r"\b(?:" + pattern + r")\b", part, re.I))]
    keys = [key for _, key in sorted(hits)]
    if keys == ["price", "offer"] and re.search(r"(?i)price of", part):
        return ["price"]
    return keys


_MEMORY = r"(?:from (?:my )?(?:memory|saved (?:info(?:rmation)?|facts))|(?:based on|according to) (?:my )?memory|from what you remember)"


def recall_question(text):
    question = re.sub(r"^\s*" + _MEMORY + r"\b[\s,:-]*", "", text, flags=re.I)
    return re.sub(r"[,\s]+" + _MEMORY + r"(?=[?.!\s]*$)", "", question, flags=re.I)


def memory_lookup(text):
    if re.search(r"\b(?:" + _MEMORY + r"|remember|recall|saved)\b", text, re.I):
        return True
    return bool(re.search(r"(?i)\b(?:what|which|tell me|remind me)\b", text)
                and re.search(r"(?i)\b(?:goals?|offer|price)\b", text)
                and re.search(r"(?i)\b(?:my|our|90[ -]day)\b", text))


def recall(user, text, cid, *, include_missing=False):
    explicit = memory_lookup(text)
    if not re.search(r"(?i)\b(?:memory|saved|remember|recall)\b", text) and re.search(r"(?i)\brevenue\b(?!\s+goals?\b)", text):
        return
    text = recall_question(text)
    text = re.sub(r"(?i)\b(?:weekly|monthly|daily)\s+(?:ad )?spend\b", "budget", text)
    if not re.match(r"(?i)^(?:what|which|where|how (?:much|long|many)|remind me|tell me|do you remember)\b", text):
        return
    sells = re.search(r"(?i)what (?:do|does) (?:we|I|they) sell", text)
    # Never turn a metric lookup, advice request or broad recap into partial recall.
    remainder = re.sub(r"(?i)\b(?:schedule|availability) (?:rules?|preferences?)\b", "", text)
    if re.search(r"(?i)\b(?:everything|all|else|anything|preferences?|rules?|ROAS|CPL|CTR|spend|profit|performance|count|rates?|strategy|tips?|best|good)\b", remainder): return
    if re.search(r"(?i)\b(?:should|would|improve|change|recommend|compare|why|fix|better)\b", text): return
    if not (explicit or PRIVATE.search(text) or cid or sells or re.search(r"(?i)\b(?:my|our|I|we|me|saved|remember)\b", text)):
        return
    keys = []
    for part in _PART.split(text):
        if not part.strip():
            continue
        fields = _asked_fields(part)
        if not fields:
            return
        keys.extend(k for k in fields if k not in keys)
    if not keys: return
    if cid:
        from . import client_memory as cm
        profile = (cm.get(user,cid) or {}).get("profile") or {}
        known = {k:cm._sec(profile,k) for k in keys}
        from . import profile_fields
        for key in ("offer", "audience", "budget", "price", "location", "channel", "tools"):
            if known.get(key):
                known[key] = f"{key.title()}: {profile_fields.value(key, known[key])}"
        known.update({n["field"]: n["text"] for n in profile.get("notes", []) if n.get("field")})
    else:
        known = current(user["username"]).copy()
        if "goal" in keys or "revenue" in keys:
            from . import member_context, member_memory
            goals = member_memory.list_(user["username"], ["goal","fact"])
            known["revenue"] = next((r["text"] for r in goals if r["key"] in ("revenue","my revenue")), "")
            goal = next((r["text"] for r in goals if r["key"] in ("goal", "goal_90d", "my goal")
                         or (r["kind"] == "goal" and re.search(r"(?i)\b90[ -]day", r["text"]))), "")
            # A generic question can refer to a named goal. Never substitute a
            # different time horizon for an explicit 90-day question.
            if not goal and not re.search(r"(?i)\b90[ -]day", text):
                goal = next((r["text"] for r in goals if r["kind"] == "goal"), "")
            if not goal and "goal" in keys:
                value = member_context.profile(user).get("goal_90d")
                if value:
                    goal = "90-day goal: " + str(value)
            known["goal"] = goal
    if (include_missing or "goal" in keys) and len(keys) > 1:
        return "\n".join(known.get(k) or f"{k.removeprefix('pref:').capitalize()}: not saved." for k in keys)
    lines = [known[k] for k in keys if known.get(k)]
    if len(keys) > 1 and len(lines) != len(keys): return
    if lines: return "\n".join(lines)
    if cid or sells or "price" in keys or "goal" in keys or "revenue" in keys: return "I don't have that " + keys[0] + " saved. What should I use?"

def compound_recall(text):
    """A private fact lookup with uncovered parts should use the full context."""
    text = recall_question(text)
    parts = [p for p in _PART.split(text) if p.strip()]
    return (len(parts) > 1 and re.match(r"(?i)^(?:what|which|where|how (?:many|much|long)|remind me|my)\b", text)
            and PRIVATE.search(text) and not TASK.search(text)
            and not re.search(r"(?i)\b(?:should|recommend|search|compare|improve|change|yesterday|today|spend|roas|revenue|stripe|calendar)\b", text)
            and any(_asked_fields(p) for p in parts) and any(not _asked_fields(p) for p in parts))


def statement(text):
    """A business update alone is never an instruction to start work."""
    return ("?" not in text and not TASK.search(text)
            and not re.search(r"(?i)\b(?:edit|revise|change (?:this|the)|update (?:this|the)|send|publish|plan|launch|remind me)\b", text)
            and bool(re.search(r"(?i)\b(?:my team has|(?:I|we) (?:hired|paused|only run|now have)|average client stays|retention is)\b", text)))


def honest(text, turn):
    from . import member_memory
    if getattr(turn, "captured_keys", None) or member_memory.SAVED.get():
        return text
    pattern = r"(?i)\b(?:saved (?:it |that |this )?(?:to|in) (?:your |my )?(?:long.term )?memory(?! settings)|(?:price|budget|offer|audience) (?:is )?(?:now )?saved|updated (?:your |my )?memory|(?:I['’]ve|I have|I) saved (?:your|the) (?:price|budget|offer|audience))\b"
    if not re.search(pattern, text or ""): return text
    parts = re.split(r"(?<=[.!?])\s+|\n",text)
    return "I couldn't verify a memory update.\n" + "\n".join(p for p in parts if not re.search(pattern,p))
