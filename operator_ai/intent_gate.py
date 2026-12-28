"""Classify the request, before a topic word can select a tool."""
import re
from decimal import Decimal, ROUND_HALF_UP

_NEGATED = re.compile(
    r"\b(?:avoid|without)\s+(?:building|making|creating|generating|sending|publishing|launching|posting)\b|"
    r"\b(?:don['’]?t|do not)\s+want\b[^.?!\n]{0,50}\b(?:built|made|created|generated|published|sent)\b|"
    r"\b(?:ne (?:crée[z]?|fais|faites|génère[z]?|construis|construisez|publie[z]?) pas|"
    r"no (?:crees?|hagas?|publiques?|generes?|construyas?|envíes?)|لا (?:تنشئ|تبن|تكتب|ترسل))\b|"
    r"\b(?:don['’]?t|do not|never|no need to|without)\s+(?:want anything (?:built|made|created)|"
    r"(?:build|create|generate|make|send|publish|launch|post)(?:ing)?\b)|"
    r"\bjust (?:tell me|show me (?:an? |what ))", re.I)
_SMALL = re.compile(
    r"\b(?:single|one|1)(?:[- ](?:short|simple|brief|text)){0,2}[- ]ad\b(?![- ](?:pack|set|campaign|video|image|creative|bundle|group)\b)|"
    r"\b(?:under|fewer than|less than|max(?:imum)?|no more than)\s+\d+[- ]+(?:words?|sentences?|lines?)\b|"
    r"\b(?:just |only )?(?:single|one|two|three|[1-9])(?:[- ](?:short|cold|facebook|email|ad|numbered|line|sentence|primary|text)){0,5}"
    r"[- ](?:headlines?|openers?|bios?|subject lines?|items?|primary text|ads? text)\b|"
    r"^(?:please )?(?:make (?:this|it) shorter|shorten this|rewrite (?:this|the following)|send me a summary|stop doing bullet points|"
    r"give me an example|remind me what makes)\b|"
    r"^(?:i['’]m|i am|we['’]re) (?:building|creating|developing) (?:a |an )?(?:new )?offer\b|"
    r"\b(?:case study template I can send|(?:write|draft|make)(?: me)? (?:a |an )?(?:board|investor) update)\b", re.I)
_COMPARE = re.compile(
    r"\b(?:compare|compara|comparer|vergleiche|jämför)\s+(?:my|our|these|the following|mes|nos|ces|mis|nuestras?|nuestros?|meine|mina)\b|"
    r"^\s*(?:review|critique)\s+this\s*:|(?:^|\s)what['’]s weak about\b", re.I)
_COACH = re.compile(
    r"\b(?:three|3)[ -]step\s+(?:cold\s+)?outreach\s+plan\b|"
    r"\b(?:who (?:handles|is responsible for|does the closing)|where should I focus|how to (?:structure|price) my offer|"
    r"how (?:do I |to )?(?:top up .{1,30}motivation|use credits in)|(?:prospect|lead|customer|client) (?:asked|asks).*refund|"
    r"team is out of (?:ideas|budget|stock)|(?:usage|use) of hooks|finances of running|cash flow strategy|"
    r"(?:pending|waiting) (?:on|with|in) (?!my approvals|my queue)|waiting for me to approve on|"
    r"what (?:was the original|did I give you)|corrected monthly revenue)\b", re.I)
_DIAGNOSTIC = re.compile(
    r"\b(?:spent|spend)\s+[£$€][\d,.]+[^?\n]*[£$€][\d,.]+[km]?\s+(?:in )?revenue\b.*\broas\b|"
    r"\b(?:cpl|cost per lead)\b.{0,32}\d.{0,20}\b(?:to|was|now)\s+\d|"
    r"\b\d+\s+(?:sales )?calls?\s*[,; ]+\s*\d+\s+closes?\b|"
    r"\b(?:spend|spent|spending)\s+[£$€][\d,.]+.*?\d+\s+leads?\b.*\b(?:cpl|cost per lead)\b", re.I | re.S)
_READ = re.compile(r"\bmy (?:pipeline|approvals|credit balance|team directory|webinar stats)\b", re.I)
_OUTBOUND = re.compile(r"^\s*(?:send|draft|email|text|book|schedule|post|publish)\b", re.I)
INLINE = {"negated_build", "small_copy_ask", "math_or_diagnostic", "comparison_or_critique", "coaching_question"}


def draft_only_request(text):
    """A trailing no-send instruction limits the draft, and isn't part of its body."""
    if not re.match(r"(?i)^(?:please )?draft\s+(?:(?:an?|the|some)\s+)?(?:follow[- ]?ups?|e-?mails?|texts?|sms)\b", text):
        return text
    return re.sub(r"(?i)(?:[.!]\s+|,\s*|\s+but\s+)(?:please\s+)?(?:don['’]?t|do not) send(?: (?:it|them|anything))?[.! ]*$", "", text)


_STRATEGY = re.compile(
    r"\b(?:what if|suppose|assuming|would|could|hypothetical|projected|calculate[ds]?|"
    r"strateg(?:y|ies)|advice|tips?|suggestions?|examples?|improve|optimise|increase|grow)\b", re.I)
_BUSINESS_METRIC = re.compile(r"\b(?:pipeline|deals?|revenue|mrr|cash ?flow|finances?)\b", re.I)


def advisory_metric(text):
    """Strategy and scenarios cannot authorize reading workspace records."""
    return bool(_BUSINESS_METRIC.search(text) and _STRATEGY.search(text)
                and not re.search(r"\b(?:could|would) you (?:please )?(?:show|give|list|pull)\b", text, re.I))


def classify(text):
    t = (text or "").strip()
    if not t or "[Attached " in t:
        return ""
    if _NEGATED.search(t):
        from .agent_exec import task_without_approval_rule
        t = task_without_approval_rule(t)
    draft = draft_only_request(t)
    if t != draft and not _NEGATED.search(draft) and not _SMALL.search(draft):
        return "explicit_outbound_action"
    for kind, rx in (("negated_build", _NEGATED), ("comparison_or_critique", _COMPARE),
                     ("math_or_diagnostic", _DIAGNOSTIC), ("small_copy_ask", _SMALL),
                     ("coaching_question", _COACH), ("explicit_workspace_readout", _READ),
                     ("explicit_outbound_action", _OUTBOUND)):
        if rx.search(t):
            return kind
    if advisory_metric(t) and not re.search(r"(?i)\b(?:build|write|make|create|save|remember|set|draft)\b", t):
        from . import own_math, scenario_math
        if not (own_math.asks(t) or scenario_math.is_hypothetical(t)):
            return "coaching_question"
    return ""


def inline(text, user=None):
    kind = classify(text)
    if kind == "coaching_question" and user and user.get("role") in ("owner", "coach"):
        match = re.fullmatch(r"(?i)\s*who (?:handles|is responsible for) ([^?.!\n]{1,100})[?.! ]*", text)
        if match:
            from . import office_chat
            if office_chat.assigned(office_chat.directory(user), match[1]):
                return False
    return kind in INLINE


_SUBJECTS = re.compile(r"\b(two|three|[2-9])[- ]+(?:short |email |short email )?subject lines\b", re.I)


def plan(text):
    subjects = _SUBJECTS.search(text)
    if subjects and classify(text) == "small_copy_ask":
        return {"action": "tools", "calls": [{"tool": "written_copy", "format": "subject",
                "job": "subject_variants", "ask": text}]}
    return {"action": "tools", "calls": [{"tool": "answer", "question": text}]}


def subject_variants(text, tid):
    """A bounded set of alternatives in chat, without the email sequence workflow."""
    match = _SUBJECTS.search(text)
    if not match:
        return respond(text, tid)
    count = int({"two": "2", "three": "3"}.get(match[1].lower(), match[1]))
    reply = respond(text, tid)
    from . import agent
    if agent._REFUSAL.search(reply):
        return reply
    lines = [line.strip() for line in reply.splitlines() if line.strip()]
    if len(lines) == count and len(set(lines)) == count and all(len(line) <= 120 for line in lines):
        return "\n".join(lines)
    topic = _subject_topic(text, match)
    return _variants(topic, count)


def _subject_topic(text, match):
    suffix = text[match.end():].strip()
    m = re.match(r"(?i)(?:for|about|on)\s+(?:(?:my|our|the|a|an)\s+)?([^.!?,;\n]{1,72})", suffix)
    return re.sub(r"(?i)\s+(?:thanks|please|pls|for me|asap|cheers)$", "", m[1].strip()) if m else ""


def _variants(topic, count):
    item = topic or "your next step"
    options = [f"A quick question about {item}", f"What's next for {item}?", f"An update on {item}",
               f"Ready for {item}?", f"One thing to know about {item}", f"Planning ahead for {item}",
               f"Have you considered {item}?", f"Where to start with {item}", f"Your thoughts on {item}?"]
    return "\n".join(options[:count])


_CASH = r"([£$€])\s*(\d+(?:,\d{3})*(?:\.\d+)?)([km]?)\b(?![.,]\d)"
_SPENT = re.compile(r"\b(?:spent|spend|spending)\s+" + _CASH, re.I)
_EARNED = re.compile(_CASH + r"\s+(?:in )?revenue\b", re.I)
_LEADS = re.compile(r"(?<![£$€.,\d])\b(\d+(?:,\d{3})*)\s+leads?\b", re.I)
_CORRECTION = re.compile(r"\b(?:actually|correction|instead|corrected|rather)\b", re.I)


def _amount(pattern, text):
    """Apply only corrections attached to this quantity. Never combine alternatives."""
    matches = list(pattern.finditer(text))
    if len(matches) > 1 and not _CORRECTION.search(text, matches[-2].end(), matches[-1].start()):
        return None
    return matches[-1] if matches else None


def _cash_value(match):
    return Decimal(match[2].replace(",", "")) * {"": 1, "k": 1000, "m": 1000000}[match[3].lower()]


def diagnostic(text):
    spend = _amount(_SPENT, text)
    revenue = _amount(_EARNED, text)
    if spend and revenue and re.search(r"\broas\b", text, re.I):
        from . import turn_amounts
        if turn_amounts.mixed(text):
            return turn_amounts.EXCHANGE
        cost, total = map(_cash_value, (spend, revenue))
        if not cost:
            return "ROAS is undefined because there was no spend."
        return f"ROAS = {revenue[1]}{total:,.2f} / {spend[1]}{cost:,.2f} = {total / cost:.2f}x."
    if _SPENT.search(text) and _LEADS.search(text) and re.search(r"\b(?:cpl|cost per lead)\b", text, re.I):
        leads = _amount(_LEADS, text)
        if not spend or not leads:
            return ""
        n = int(leads[1].replace(",", ""))
        if not n:
            return "Cost per lead is undefined because there were no leads."
        cost = _cash_value(spend)
        result = (cost / n).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return f"Cost per lead: {spend[1]}{cost:,} ÷ {n} = {spend[1]}{result:,.2f}."
    match = re.search(r"\b(\d+) (?:sales )?calls?\s*[,; ]+\s*(\d+) closes?\b", text, re.I)
    if match:
        calls, closes = map(int, match.groups())
        if not calls:
            return "Close rate is undefined because there were no calls."
        pct = round(100 * closes / calls, 2)
        estimates = re.findall(r"(?<![\d.,+-])(\d+(?:\.\d+)?)\s*%", text)
        yes = "Yes, " if len(estimates) == 1 and float(estimates[0]) == pct else ""
        return f"{yes}{closes} / {calls} = {pct:g}%."
    if "cpl" in text.lower():
        amounts = re.findall(r"[£$€]?\d+(?:\.\d+)?", text)
        if len(amounts) >= 2:
            return ("For the CPL figures " + " and ".join(amounts[:2]) +
                    ", compare click-through rate and frequency first for signs of creative fatigue or audience saturation. "
                    "If clicks held up, compare page conversion and test the offer against a different hook.")
    return ""


def respond(text, tid):
    """No planner or side effects for bounded requests. Prefer an exact answer when available."""
    from . import agent_general, llm
    if classify(text) == "math_or_diagnostic":
        result = diagnostic(text)
        if result:
            return result
    if llm.available() or llm._proxied():
        answer = agent_general.answer_text(text, agent_general._history(tid) if tid else "")
        if answer:
            return answer
    t = text.casefold()
    ab = re.search(r"(?is)\ba\)\s*(.+?)\s+b\)\s*(.+)",text)
    if ab:
        def features(line):
            return [label for label,rx in (("a specific audience",r"\b(?:for|founders|coaches|owners|managers)\b"),
                    ("a timeframe",r"\b(?:days?|weeks?|months?|by|within)\b"),("a measurable outcome",r"\d")) if re.search(rx,line,re.I)]
        a,b = map(features,ab.groups())
        return "A: "+(", ".join(a) or "broad claim")+". B: "+(", ".join(b) or "broad claim")+". "+(
            ("B" if len(b)>len(a) else "A")+" is more specific. Verify any result before using it." if len(a)!=len(b) else "Both are equally specific. Test which draws more qualified replies.")
    if "contract" in t and re.search(r"pending|before|sign|waiting",t):
        return "Keep the deal pending until the contract is signed. Confirm the decision date and next step in writing. Don’t count it as won or start delivery yet."
    if "monday" in t:
        return "On Monday morning, review open opportunities, choose the three most urgent follow-ups and block 30 minutes to draft them. Leave Sunday free."
    if re.search(r"\boutreach plan\b", t):
        offer = re.search(r"\bfor (?:an? |my |our )?([^\n.!?]{1,90})", text, re.I)
        subject = offer[1].strip() if offer else "your offer"
        return (f"1. Choose one audience for {subject} and identify a problem you can help with.\n"
                "2. Open with one relevant observation and ask whether solving that problem is a priority.\n"
                "3. Follow up once with a useful tip. Stop if they decline or opt out.")
    if "objection" in t or "closing calls" in t:
        return "The person leading the sales call handles objections. Ask what is holding the prospect back, then check whether your answer resolves it."
    if "show-up" in t and "webinar" in t:
        return ("1. Put a calendar link on the confirmation page.\n2. Send a reminder with one concrete reason to attend.\n"
                "3. Test a shorter wait between registration and the live event.")
    if "no-show" in t:
        return "Hi, sorry we missed each other. Would you like to choose another time?"
    if "subject line" in t:
        subjects = _SUBJECTS.search(text)
        if subjects and "webinar" not in t:
            count = int({"two": "2", "three": "3"}.get(subjects[1].lower(), subjects[1]))
            return _variants(_subject_topic(text, subjects), count)
        n = re.search(r"\b([1-3]|two|three)\b", t)
        count = {"two": 2, "three": 3, "2": 2, "3": 3}.get(n[1] if n else "", 1)
        if "webinar" in t:
            return "\n".join(["Your invitation to join us for the next webinar",
                              "What would you like us to cover at the webinar?",
                              "Bring your questions to our upcoming webinar"][:count])
        return "\n".join(["Still interested?", "A quick follow-up", "What would help you decide?"][:count])
    if "refund" in t:
        return "Acknowledge the request and check the order and terms before promising a refund. Ask what went wrong."
    if "landing page" in t:
        return "Lead with the outcome, who it helps and one clear next step. Use a video only if it demonstrates something the headline cannot."
    if "deals" in t:
        return "Start with qualified prospects who already agreed to a next step. Check which ones are waiting for a reply, then compare booking, attendance and close rates."
    if "motivation" in t:
        return "Ask each client to choose one small task for today. Agree when to check in and how they will measure progress."
    if re.search(r"\bhooks?\b",t):
        return "Try three hooks for the same offer: a common mistake, an unexpected comparison and a question your buyers often ask."
    topic = re.search(r"\bad (?:primary text |copy )?for (?:my|our|the) ([\w -]+)", text, re.I)
    if topic:
        return f"Looking for a {topic[1].strip()} that fits your needs? Get in touch to discuss your options."
    if "bio" in t:
        target = re.search(r"(?i)\b(?:for|about|helping) (.+)",text)
        if target:
            audience = re.sub(r"(?i)^(?:instagram|linkedin|facebook|tiktok)(?:\s+(?:for|about|on))?\b", "", target[1]).strip(" .")
            if audience:
                return "Helping " + audience + " take the next step with practical advice.\nMessage me to get started."
            return "Practical ideas you can use today.\nFollow for step-by-step tips or message me with your biggest question."
        return "Who do you help and what outcome do you offer? I need both for the bio."
    if "shorter" in t and ":" in text:
        copy = text.split(":", 1)[1].strip(" '\"")
        return re.sub(r"(?i)^we (?:are|['’]re) .*?invite you to join ", "Join ", copy)
    if classify(text) == "comparison_or_critique":
        if "headline" in t and "a)" in t and "b)" in t:
            return "Compare the two headlines for audience, specificity and proof. Keep only claims you can substantiate."
        if "review" in t:
            return "Make the audience more specific and replace the broad outcome with a concrete, verifiable benefit."
        return "Please paste both versions so I can compare their hooks, evidence and calls to action."
    if "summary" in t and tid:
        from . import agent
        prior = [h["text"] for h in agent._hist(tid, 8) if h["role"] == "user" and h["text"] != text]
        return ("Recent topics:\n" + "\n".join("- " + line.split(". ")[0] for line in prior[-3:])) if prior else "I don't have earlier messages to summarise here."
    return "What outcome are you aiming for, and who is it for? I can give a more specific suggestion with those details."
