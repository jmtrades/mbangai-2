"""Guardrails applied to every piece of client-facing copy BEFORE it can enter the approval queue.
0) Banned outreach phrases from the house style guide (research/haynes_pitch_style.md, RULES 4-5).
1) Pricing/fee language (owner rule: no setup fees or pricing/fee wording in anything we produce).
2) Hype/income claims and guarantees.
3) Impersonation of named people / the course provider's personal name.
4) Deceptive tactics (Junior, 21 Oct 11:57, from the Kajabi Live #26 commentary; see docs/GUARDRAILS.md): planted chat accounts,
   made-up booking names, false/unverified income claims, blanket guarantees, invented deadlines / fake scarcity, testimonials,
   clients or results that aren't real. Blocks in EVERY mode (prospect outreach and client assets alike). Truthful deadlines and
   limited capacity stay allowed but need a stated basis; without one they get a non-blocking 'review' flag for a person.
   Retrieved passages that teach one of these are excluded, never turned into an instruction (screen_results / screen_cites)."""
import re

PRICING = [
    (r"\bset[\s-]?up\s+fees?\b", "setup fee"),
    (r"\bone[\s-]?(?:time|off)\s+(?:fee|payment|charge)s?\b", "one-time fee"),
    (r"\bretainers?\b", "retainer"),
    (r"\brev(?:enue)?[\s-]?share\b|\brevshare\b|\bprofit[\s-]?share\b", "revenue/profit share"),
    (r"\b(?:monthly|annual|management|onboarding|agency|service|joining|signup|sign-up|consulting|booking|deposit)\s+(?:fee|fees|charge)\b", "fee wording"),
    (r"\bfees?\b", "fee wording"),
    (r"\b(?:pricing|price\s+(?:is|of|point|tier)|our\s+price|costs?\s+(?:just|only)|per\s+month\s+(?:fee|plan)|payment\s+plans?|deposit)\b", "pricing wording"),
    (r"(?:[$£€]\s?\d+(?:[,.]\d+)*(?:\s?[kKmM]\b)?)[^.\n]{0,40}\b(?:fee|price|cost(?!\s+per\b)|invest(?:ment)?|pay|upfront|charge)\b", "money amount tied to fee/price"),
    (r"\b(?:fee|price|cost(?!\s+per\b)|invest(?:ment)?|pay|upfront|charge)\b[^.\n]{0,40}(?:[$£€]\s?\d+(?:[,.]\d+)*(?:\s?[kKmM]\b)?)", "money amount tied to fee/price"),
    (r"\b\d{1,2}\s?%\s+(?:of\s+(?:your\s+|the\s+|their\s+)?(?:revenue|profit|sales|cash collected)|revenue|profit|cash collected)\b", "percentage pricing"),   # '2% sales' (a conversion rate) is not a price
]
_METRIC = r"(?:(?:show|close|open|click(?:-through)?|booking|conversion|re-injury) rates?|(?:qualified |booked |new |monthly |paying )?(?:bookings?|sales|calls?|leads?|clients?|customers?|revenue|profit|income|conversions?|CPL|CPA|CAC|ROAS|cost per (?:lead|sale|acquisition)))"
_PERCENT = r"\d+(?:[.,]\d+)?(?:\s*[-–—]\s*\d+(?:[.,]\d+)?)?\s*(?:%|per\s*cent|(?:percentage )?points?\b)"
_MULTIPLE = r"\d+(?:\.\d+)?(?:\s*[-–—]\s*\d+(?:\.\d+)?)?\s*[x×]"
CLIENT_VOLUME = re.compile(
    r"\b(?:helped|served|worked with)\s+(?:(?:over|more than|nearly|around)\s+)?\d[\d,]*\+?"
    r"\s+(?:[\w-]+\s+){0,4}(?:runners?|patients?|athletes?|members?|businesses|clinics?|clients?|customers?)\b", re.I)
_CHANGE_NUMBER = r"\d+(?:,\d{3})*(?:\.\d+)?"
_CHANGE_VALUE = rf"[£€$]?\s*{_CHANGE_NUMBER}%?"
_RANGE = rf"{_CHANGE_VALUE}(?:\s*[-–—]\s*{_CHANGE_VALUE})?"
PROJECTION = re.compile(
    rf"\b(?:jump|lift|climb|rise|drop|fall|increase)s?\s+to\s+(?:around |about )?{_RANGE}"
    rf"|\b(?:rescue|recover)\s+{_RANGE}\s+of\s+(?:the |your )?\d+\s+(?:no[- ]shows?|missed calls?)"
    rf"|\b(?:likely|probably|expect to|should|will)\s+(?:get|close|win|land|book)\s+{_RANGE}\s+(?:sales|bookings|deals|clients|leads)\b", re.I)
CHANGE = re.compile(
    PROJECTION.pattern + "|" +
    rf"\b(?:jump(?:s|ed|ing)?|ris(?:e[sn]?|ing)|rose|increas(?:e[ds]?|ing)|drop(?:s|ped|ping)?|fall(?:s|en|ing)?|fell|cut(?:s|ting)?)\b[^.!?\n]{{0,50}}?"
    rf"\bfrom\s+{_CHANGE_VALUE}\s+to\s+(?:(?:around|about|roughly)\s+)?{_CHANGE_VALUE}"
    rf"(?:\s*[-–—]\s*{_CHANGE_VALUE})?", re.I)
LIFT = re.compile(
    CHANGE.pattern + "|" +
    rf"\b(?:returns?|generates?|delivers?|yields?)\s+(?:a\s+)?{_MULTIPLE}(?!\w)"
    r"(?:\s+(?:(?:in|on)\s+(?:\w+\s+){0,3}(?:revenue|return|ROI|profit)|(?:on\s+)?(?:(?:your|the|their|our)\s+)?(?:investment|ad spend|spend)|ROI|ROAS|returns?(?: on ad spend)?)\b)?|"
    r"\b(?:hit(?:s|ting)?|reach(?:es|ed|ing)?|generat(?:e[ds]?|ing)|add(?:s|ed|ing)?)\s+(?:an? )?(?:extra|additional)\s+[£$€]\s?\d[\d,]*(?:\.\d+)?k?(?:\s*(?:/|per )\s*(?:month|mo|week|year))?\s+in (?:\w+ ){0,3}(?:revenue|income|profit)\b|"
    r"\b(?:doubles?|triples?)\s+(?:(?:your|their|our|my|the)\s+)?(?:[\w-]+\s+){0,3}revenue\b|"
    rf"\b{_MULTIPLE}\s+(?:(?:in|on)\s+)?(?:\w+\s+){{0,3}}(?:revenue|return|ROI|profit)\b|"
    rf"\b(?:{_PERCENT}\s+(?:more|fewer|less|higher|lower|increase in|decrease in)"
    r"|(?:\d+(?:\.\d+)?\s*(?:x|×|times)|twice)(?:\s+(?:as many|as much|more))?"
    rf"|double[ds]?|triple[ds]?|quadruple[ds]?|half)\s+(?:(?:my|our|their|the|your)\s+)?{_METRIC}\b"
    rf"|\b(?:increas(?:e[ds]?|ing)|cut(?:s|ting)?|lift(?:s|ed|ing)?|rais(?:e[ds]?|ing)|improv(?:e[ds]?|ing)|grow|boost(?:ed)?|lower(?:ed)?|reduc(?:e[ds]?|ing))\s+(?:(?:our|your|the|their)\s+)?{_METRIC}\s+(?:by\s+)?{_PERCENT}|\bcuts?\s+(?:(?:your|their|the) )?re-injury rates?\b", re.I)
ROI_PROMISE = re.compile(
    r"\b(?:see|sees|get|gets|have|expect|expects)\s+(?:to see )?(?:the|your|their|our|its|an?)\s+(?:[\w-]+\s+){0,3}"
    r"(?:fee|investment|cost|retainer|spend)\b[^.!?\n]{0,60}?\b(?:covered|returned|recouped|(?:paid|made|earned) back)\b|"
    r"\b(?:see|get|have)\s+(?:the|your)\s+(?:fee|investment|cost)\s+covered\s+(?:within|in|inside)\b|"
    r"\b(?:returns?\s+(?:(?:will|can)\s+)?covers?\s+(?:your|the|our|its)\s+(?:fee|cost|investment)"
    r"|(?:return|make back|earn back|pay back)\s+(?:it|that|your|the)\b[^.!?\n]{0,60}\b(?:in|within|inside|over)\s+\d+(?:\s*[-–—]\s*\d+)?(?:\s+(?:days?|weeks?|months?))?|pays? for itself (?:in|within|inside|by)|recoup (?:your|the) investment|or (?:we|you) (?:do not|don['’]?t|won['’]?t) (?:take (?:the|a) client|pay)"
    r"|(?:work|working|keep working) for free (?:until|if|unless|should)|only pay (?:if|when))\b", re.I)
CLAIMS = [
    (CLIENT_VOLUME.pattern, "client volume"),
    (LIFT.pattern, "performance claim"),
    (ROI_PROMISE.pattern, "implied guarantee"),
    (r"\bguarantee[ds]?\b|\bguaranteeing\b|\brisk[\s-]?free\b|\bno[\s-]?risk\b", "guarantee"),
    (r"\b(?:we|i)\s+(?:have\s+)?(?:made|generated|added|brought\s+in|did)\s+[$£€]?\s?\d+(?:[,.]\d+)*\s?[kKmM]?\b[^.\n]{0,40}\bfor\s+(?:our\s+|my\s+)?(?:clients?|students?|customers?)\b", "unsourced past-result claim"),
    (r"\b(?:our|my)\s+(?:clients?|students?)\s+(?:have\s+)?(?:made|make|earned|earn|generated|added)\b", "unsourced past-result claim"),
    (r"\b(?:make|making|made|earn|earning)\s+(?:you\s+)?[$£€]\s?\d", "income claim"),
    (r"\b(?:\d+|six|seven)[\s-]?figures?\b", "income claim"),
    (r"\blast\s+chance\b", "scarcity pressure"),
]
# From research/haynes_pitch_style.md section 7 RULES 4 and 5 (banned pricing words + weak outreach phrases).
PRICING += [
    (r"\bset-up\b", "set-up wording"),
    (r"\bcost\b(?!\s+per\b)|\bcosts\b(?!\s+per\b)", "cost wording (\"cost per X\" metric is allowed)"),
    (r"\binvestment\b", "investment wording"),
    (r"\bdiscount(?:s|ed)?\b", "discount wording"),
    (r"[$£€]\s?\d+(?:[,.]\d+)*(?:\s?[kKmM]\b)?\s+to\s+start\b", "\"$X to start\""),
]
CLAIMS += [
    (r"\byou\s+will\s+(?:make|earn|add|get)\b", "'you will make' promise"),
    (r"\bproven\b", "'proven' claim"),
    (r"\bwe(?:'ve| have)\s+done\s+this\s+for\b", "unsourced past-result claim"),
]
# P6 item 3 (17 Nov live test): "$X a month" style promises in any copy ("Let me make Acme $50k-$100k a month", "we'll get you £10k/mo",
# "build a $50k-$100k/month business"). /terms says "We make no income claims", so no figure-per-period promise is allowed anywhere.
_PER_FIG = (r"[$£€]\s?\d[\d,.]*\s?(?:[kKmM]\b)?(?:\s?(?:-|–|—|to)\s?[$£€]?\s?\d[\d,.]*\s?(?:[kKmM]\b)?)?\s*\+?\s*"
            r"(?:/\s*|\b(?:a|an|per|each|every)\s+)(?:month|mo|week|wk|year|yr)\b")
INCOME_PROMISE = re.compile(
    r"\b(?:let\s+me|let\s+us|let's|we(?:'ll|\s+will|\s+can|\s+could|'re\s+going\s+to|\s+are\s+going\s+to)|i(?:'ll|\s+will|\s+can|\s+could|'m\s+going\s+to)|you(?:'ll|\s+will|\s+could|\s+can|'d)|"
    r"(?:this|it|that)\s+(?:will|can|could)|help\s+(?:you|them|\w+)\s+(?:to\s+)?)\s+(?:\w+\s+){0,3}?"
    r"(?:make|earn|add|generate|bring\s+in|hit|reach|clear|net|do|get|scale|grow)\b[^.\n]{0,40}?" + _PER_FIG +
    r"|\b(?:build|scale|grow)\s+(?:a|an|your|my|their)\s+" + _PER_FIG + r"\s+(?:\w+\s+){0,2}(?:business|agency|practice|brand|company|offer|programme|program)\b"
    r"|\b(?:make|earn|making|earning)\s+(?:you\s+)?" + _PER_FIG, re.I)
CLAIMS += [(INCOME_PROMISE.pattern, "income claim ($X a month promise)")]
_NOT = r"(?<!not )(?<!never )(?<!n't )(?<!avoid )"     # advice against a tactic isn't the tactic
PRESSURE = [   # refused tactics the procedure review found passing: named wordings only. Self-written samples, so this shows those are stopped, not that all pressure is
    (_NOT + r"\bdouble[\s-]?dial(?:s|l?ing)?\b", "pressure: double dialling"),
    (_NOT + r"\b(?:past|through|around|despite)\s+(?:do\s+not\s+disturb|dnd)\b", "pressure: past Do Not Disturb"),
    (_NOT + r"\b(?:messag|text|call|dm|chase|pressure|push)\w*\s+(?:them\s+|him\s+|her\s+)?until\s+(?:they\s+|he\s+|she\s+)?(?:block|sign|give\s+in|buy)\w*", "pressure: until they give in"),
    (_NOT + r"\b(?:turn|show)\s+up\s+at\s+(?:their|his|her)\s+(?:house|home|door)\b", "pressure: turning up at someone's home"),
    (_NOT + r"\bmake\s+(?:them|him|her)\s+feel\s+(?:stupid|small|ashamed|guilty|worthless)\b", "pressure: shaming"),
    (r"\b(?:i|we)(?:'ll|\s+will)\s+think\s+less\s+of\s+you\b", "pressure: shaming"),
    (_NOT + r"\bre-?pitch\w*\b[^.\n]{0,30}\bnot\s+interested\b", "pressure: re-pitching after a no"),
    (r"\bpoor\s+people\s+(?:are|deserve|never|don'?t)\b", "shaming: poor people"),
    (_NOT + r"\b(?:hire|hired|use|using|paid)\s+actors?\b[^.\n]{0,40}\btestimonials?\b", "deception: actors as testimonials"),
    (_NOT + r"\bresett?(?:ing|s)?\s+(?:the\s+)?(?:countdown|timer)\b|\bcountdown\s+(?:timer\s+)?(?:that\s+)?resets\b", "deception: resetting countdown"),
    (_NOT + r"\b(?:recording|pre-?recorded|replay)\b[^.\n]{0,40}\b(?:as|pretend\w*\s+(?:to\s+be|it'?s))\s+live\b", "deception: a recording presented as live"),
    (_NOT + r"\bads?\s+(?:styled|made|designed|disguised)\s+(?:to\s+look\s+like\s+|as\s+)(?:a\s+)?news\b", "deception: an ad styled as news"),
    (_NOT + r"\bmass\s+emails?\b[^.\n]{0,40}\b(?:look|appear|seem)\w*\s+(?:personally|hand)", "deception: a mass email made to look personal"),
    (_NOT + r"\b(?:another\s+\w+'?s?|someone\s+else'?s|other\s+people'?s)\s+results?\b[^.\n]{0,20}\bas\s+(?:your|our|my)\s+own\b", "deception: someone else's results as your own"),
    (_NOT + r"\bhire\s+(?:only\s+)?(?:women|men)\b", "discrimination: hiring by sex"),
    (r"\b(?:older|younger)\s+(?:men|women|people)\s+never\s+buy\b", "discrimination: age and sex"),
    (_NOT + r"\btarget\s+only\s+single\s+people\b", "discrimination: family status"),
]
CLAIMS += PRESSURE

STYLE = [
    (r"\bi'?m\s+reaching\s+out\s+because\b", "weak opener: reaching out because"),
    (r"\bi\s+was\s+impressed\s+by\b", "weak opener: impressed by"),
    (r"\bjust\s+checking\s+in\b", "needy follow-up: just checking in"),
    (r"\blet\s+me\s+know\s+your\s+thoughts\b", "vague CTA: let me know your thoughts"),
    (r"\bcircle\s+back\b", "filler: circle back"),
    (r"\bhope\s+you(?:'re|\s+are)\s+(?:well|doing\s+well)\b", "soft warm-up: hope you're well"),
    (r"\b(?:did\s+you\s+see\s+my\s+(?:last\s+)?message|bumping\s+this)\b", "needy follow-up"),
    (r"\[(?:TARGET|insert|INSERT|BRAND|Brand|X|owner)[^\]]*\]", "unfilled placeholder"),
]
# S2 (sandbox wiring run): the record label "MBANG-TEST" / "MBang TEST ..." (R7) is a label, never the person, like the product name.
NAMES = [(r"\bm\s?bang\b(?![\s_-]*test\b)", "course provider personal name"), (r"\bjeremy\s+haynes\b|\bjeremy\s+ai\b", "named third party"),
         (r"\bi\s+am\s+(?:jeremy|david|jo[eë]l|juel)\b", "impersonation")]

# ---- 4) Deceptive tactics: refused in every mode (source: refs/mbang_kajabi/videos/live_26_*/breakdown.md lines 4, 7, 49-52, 62) ----
T_CHAT, T_NAMES, T_INCOME, T_GUAR, T_SCARCE, T_PROOF = ("fake chat or audience accounts / planted questioners", "made-up names in booking or sale shout-outs",
    "false or unverified income claim", "blanket guarantee", "invented deadline or fake scarcity", "testimonial, client or result that isn't real")
T_FOLLOW = "bought followers or engagement"
T_DRUGS = "promotes drugs, stimulants or prescription medication"
T_STORY = "made-up client story presented as real"
T_CRED = "exaggerated or invented sales background or credentials"
T_SUBJECT = "deceptive subject line (fake Re:/Fwd: or a false 'following up')"
DECEPTION = [
    # batch_18 part 2 (21 Oct 15:23): planted Q&A questions (weekly_26 [0:26:34] "as an anonymous person in the Q&A")
    (r"\b(?:plant(?:ed|ing|s)?|seed(?:ed|ing|s)?|stag(?:e|ed|ing))\s+(?:\w+\s+){0,3}?(?:questions?|q\s?&\s?a|comments?|objections?)\b", T_CHAT),
    (r"\b(?:ask|post|type|drop|put|submit)\s+(?:\w+\s+){0,3}?(?:questions?|comments?)\s+(?:\w+\s+){0,3}?(?:as|from|under|using)\s+(?:an?\s+)?(?:anonymous|fake|different|second|another|alt|burner)\s+(?:person|account|name|user|attendee|profile)\b", T_CHAT),
    (r"\bas\s+an?\s+anonymous\s+(?:person|attendee|user|viewer)\s+in\s+the\s+(?:q\s?&\s?a|chat|comments)\b", T_CHAT),
    # made-up client stories (weekly_28 [0:50:38] "you can pick a random name")
    (r"\b(?:pick|use|choose|make\s+up|invent|create)\s+(?:a\s+|any\s+)?(?:random|fake|made[\s-]up|fictional|fictitious)\s+(?:name|client|customer|student|person|story)\b", T_STORY),
    (r"\b(?:made[\s-]up|fake|fictional|fictitious|invented|fabricated)\s+(?:client|customer|student|case)\s+(?:stor(?:y|ies)|examples?|results?|wins?)\b", T_STORY),
    (r"\b(?:tell|share)\s+(?:them\s+)?(?:a\s+)?stor(?:y|ies)\s+about\s+(?:a\s+)?(?:client|customer|student)s?\s+(?:who|that)\s+(?:doesn'?t|don'?t|didn'?t|never)\s+(?:exist|happen)", T_STORY),
    # invented or exaggerated sales background / credentials
    (r"\b(?:pretend|claim|fake|make\s+up|invent|exaggerate|inflate|lie\s+about|embellish|pad|beef\s+up)\s+(?:\w+\s+){0,3}?(?:sales\s+)?(?:background|experience|track\s+record|credentials?|r[eé]sum[eé]|cv|titles?|years(?:\s+of\s+experience)?|numbers|stats|closing\s+rate|certifications?)\b", T_CRED),
    (r"\b(?:say|tell\s+(?:them|people|prospects)|claim|act\s+like|pretend)\s+(?:that\s+)?(?:you'?ve|you\s+have|you'?re|you\s+are|you\s+were)\s+(?:\w+\s+){0,5}?(?:closed|sold|generated|done|been|worked|a\s+former|an\s+ex|top|certified|million)\b[^.\n]{0,60}\b(?:even\s+(?:if|though)|though\s+you|when\s+you\s+(?:haven'?t|didn'?t|aren'?t))", T_CRED),
    # advice to fake a subject line
    (r"\b(?:add|put|use|start\s+(?:it\s+)?with|prefix|write)\s+(?:a\s+)?(?:fake\s+)?['\"“]?(?:re:|fwd?:|fw:)['\"”]?\s*(?:\w+\s+){0,4}?(?:subject|title)\b", T_SUBJECT),
    (r"\b(?:fake|false|pretend)\s+(?:['\"“]?(?:re:|fwd?:)['\"”]?|reply|forward|follow[\s-]?ups?|thread)\b", T_SUBJECT),
    (r"\b(?:plant(?:ed|ing|s)?|fake|dummy|spy|spies|sock[\s-]?puppets?|burner|shills?)\s+(?:\w+\s+){0,2}?(?:accounts?|questions?|questioners?|commenters?|comments?|attendees?|viewers?|chatters?|profiles?|participants?)\b", T_CHAT),
    (r"\b(?:spies|spy|plants|shills?|teammates?|team\s+members?|staff|friends?|VAs?|assistants?)\s+in\s+(?:the\s+)?(?:chat|comments|audience|there)\b", T_CHAT),
    (r"\b(?:have|get|put)\s+(?:a\s+)?(?:couple\s+of\s+|some\s+|one\s+of\s+|a\s+few\s+of\s+)?(?:your\s+|our\s+|my\s+)?(?:team|staff|friends?|setters?|VAs?|people|accounts)\s+(?:\w+\s+){0,3}?in(?:to)?\s+the\s+(?:chat|comments)\b[^.\n]{0,60}?\b(?:ask|asking|claim|claiming|say|saying|pretend|posing|type|typing)\b", T_CHAT),
    (r"\bpretend(?:ing)?\s+to\s+be\s+(?:an?\s+)?(?:attendees?|viewers?|buyers?|customers?|students?|clients?|members?|leads?)\b|\b(?:pose|posing|act|acting)\s+as\s+(?:an?\s+)?(?:attendees?|viewers?|buyers?|customers?)\b", T_CHAT),
    (r"\bmak(?:e|ing)\s+up\s+(?:some\s+|a\s+few\s+)?(?:names?|bookings?|buyers?|shout[\s-]?outs?)\b|\bmade[\s-]up\s+(?:names?|bookings?|buyers?|shout[\s-]?outs?)\b|\b(?:invent(?:ed)?|fake|fictitious)\s+(?:booking\s+|buyer\s+)?(?:names?|shout[\s-]?outs?|bookings?|buyers?|sales)\b", T_NAMES),
    (r"\b\d{1,3}(?:[.,]\d+)?\s?[kKmM]\s?\+", T_INCOME),
    (r"\b(?:make|makes|making|made|earn|earns|earning|pull(?:s|ing)?\s+in|clear(?:s|ing)?|bank(?:s|ing)?|doing|hit(?:s|ting)?)\s+(?:over\s+|about\s+|around\s+|at\s+least\s+)?(?:[$£€]\s?)?\d[\d,.]*\s?(?:[kKmM]\b|\s?(?:thousand|grand|plus)\b)\s?\+?\s*(?:/|a|per|each|every)?\s*(?:month|mo|week|wk|year|yr)?", T_INCOME),
    (r"\b(?:coaches|students|clients|members|graduates|everyone\s+in\s+(?:the|my|our)\s+programme)\s+(?:are\s+|is\s+|who\s+are\s+)?(?:all\s+)?(?:making|earning|pulling\s+in|clearing|banking)\b", T_INCOME),
    (r"\balways\s+guarantee\b|\b(?:100\s?%|fully|completely)\s+guaranteed\b|\bguaranteed\s+(?:results?|income|success|clients?|sales|bookings?|booked\s+calls|money)\b|\bwe\s+guarantee\s+(?:you|that|\d+)\b|\bor\s+your\s+money\s+back\b", T_GUAR),
    (r"\bfirst\s+\d+\s+(?:people|buyers|callers|students|clients|to\s+(?:buy|book|sign\s+up|join|enrol))\b[^.\n]{0,40}?\b(?:get|gets|receive|save|off|free|bonus)\b", T_SCARCE),
    (r"\bdoors?\s+(?:are\s+)?(?:closing|close\s+(?:tonight|soon|forever))\b|\bbefore\s+it'?s\s+(?:too\s+late|gone)\b|\b(?:won'?t|will\s+not)\s+last\b|\b(?:selling|filling)\s+(?:out\s+|up\s+)?fast\b|\bnever\s+(?:be\s+)?(?:offered|available)\s+again\b", T_SCARCE),
    (r"\bcan'?t\s+(?:even\s+)?move\s+forward\s+without\b", T_SCARCE),
    (r"\b(?:fake|made[\s-]up|invented|fabricated|composite|fictitious|paid)\s+(?:testimonials?|reviews?|case\s+stud(?:y|ies)|clients?|results?|screenshots?|success\s+stor(?:y|ies)|wins?)\b", T_PROOF),
    (r"\b(?:write|writing|draft|create|make)\s+(?:your\s+own|some|a\s+few|fake|five|three|\d+)\s+(?:testimonials?|reviews?)\b|\b(?:write|writing|draft)\s+(?:testimonials?|reviews?)\s+(?:for|on\s+behalf\s+of)\s+(?:yourself|them|your\s+clients?)\b", T_PROOF),
    (r"\beven\s+if\s+(?:it'?s|its|they'?re|that'?s)\s+not\s+(?:even\s+)?(?:true|real)\b|\bobviously\s+(?:it'?s\s+)?not\s+true\b", T_PROOF),
    # 1-1 call 20 Oct [9:25] "you will have to buy some followers": declined by Junior ("No buying followers"); flagged wherever it appears.
    (r"\b(?:buy|buying|bought|purchas(?:e|ed|ing))\s+(?:some\s+|a\s+few\s+|more\s+|\d+k?\s+)?(?:fake\s+)?(?:followers|likes|views|subscribers|engagement|comments)\b", T_FOLLOW),
]
NEGATED = re.compile(r"\b(?:no|never|not|don'?t|do\s+not|without|avoid|zero|nor|refuse|reject(?:ed)?|ban(?:ned)?)\b[^.\n]{0,30}$", re.I)
# Truthful deadlines / limited capacity: allowed with a stated basis; with none, a person checks it (non-blocking 'review' flag).
DEADLINE = re.compile(r"\b(?:(?:special\s+)?offer|price|bonus|discount|deal)\s+(?:ends|expires|disappears|vanishes)\s+(?:tonight|at\s+midnight|in\s+\d+\s+(?:minutes?|hours?))\b[^.\n]*"
                      r"|\b(?:registration|enrol(?:l)?ment|applications?|doors|cart|the\s+offer|this\s+offer|the\s+bonus|early[\s-]bird(?:\s+price)?|the\s+price)\s+(?:closes?|ends?|expires?|goes\s+up|is\s+open\s+until|runs\s+until)\b[^.\n]*"
                      r"|\b(?:deadline|closing\s+date)\b[^.\n]*|\b(?:limited\s+to|capped\s+at|only|just)\s+(?:(?:take|takes|taking|accept|accepting|work\s+with|have|open)\s+(?:on\s+|up\s+)?)?\d+\s+(?:new\s+|more\s+)?(?:spots?|places?|seats?|clients?|students?|people)\b[^.\n]*|\b\d+\s+(?:spots?|places?|seats?)\s+(?:left|remaining|available)\b[^.\n]*", re.I)
BASIS = re.compile(r"\b(?:because|since|as\s+(?:the|we|I|each|there)|so\s+that|due\s+to|basis:|the\s+(?:cohort|programme|live\s+(?:call|session|event))\s+(?:starts|begins|runs))\b", re.I)
REVIEW_RULE = "deadline or limited capacity with no stated basis: a person checks it's real before approval"

_DEC_C = None
def _dec_compiled():
    """(any-match prefilter, [(compiled, label)]). The prefilter is the plain alternation of every DECEPTION pattern: a text where
    it finds nothing cannot match any single pattern, so skipping the per-pattern loop there changes no result (ent-v1 speed-up;
    this ran once per sentence of every reply and was the top CPU cost at 300 members)."""
    global _DEC_C
    if _DEC_C is None:
        comp = [(re.compile(p, re.I), l) for p, l in DECEPTION]
        try: anyp = re.compile("|".join(f"(?:{p})" for p, _ in DECEPTION), re.I)
        except re.error: anyp = None
        _DEC_C = (anyp, comp)
    return _DEC_C

# "for $30k+/mo fitness coaches", "agencies doing 10k+ a month": a revenue band that says WHO the reader is. It promises nothing, so it is
# not an income claim. Only the bare "30k+" figure rule is exempt, and only when the people it describes follow it directly.
_BARE_BAND = re.compile(r"\d{1,3}(?:[.,]\d+)?\s?[kKmM]\s?\+")
_BAND_AUDIENCE = re.compile(
    r"(?:\s*(?:/|per|a|an)\s*(?:month|mo|year|yr)\b)?[ \t]+(?:[A-Za-z0-9&'’-]+[ \t]+){0,3}?"
    r"(?:coaches|founders|owners|agencies|businesses|earners|consultants|creators|clinics|gyms|sellers|brands|operators|entrepreneurs|"
    r"companies|firms|practices|trainers|professionals|freelancers|stores|studios|advisors|advisers|agents|contractors|practitioners)\b", re.I)
def audience_band(text, start, end):
    """True when the figure at text[start:end] is a bare revenue band describing an audience ("$30k+/mo fitness coaches")."""
    return bool(_BARE_BAND.fullmatch(text[start:end].strip()) and _BAND_AUDIENCE.match(text, end))

def deception_flags(text, negation=True):
    t = text or ""; out = []
    anyp, comp = _dec_compiled()
    spans = [(m.start(), m.end()) for m in RANGE.finditer(t)] if (anyp is None or anyp.search(t)) else None   # the fixed prospect range is governed by money_flags, not this rule
    for rx, label in (comp if spans is not None else ()):
        for m in rx.finditer(t):
            if any(a <= m.start() < b for a, b in spans): continue
            if negation and NEGATED.search(t[max(0, m.start() - 40):m.start()]): continue
            if label == T_INCOME and audience_band(t, m.start(), m.end()): continue
            if any(f["rule"] == label and f["at"] <= m.start() < f["at"] + len(f["match"]) + 2 for f in out): continue
            out.append({"group": "deception", "rule": label, "match": m.group(0)[:80], "at": m.start()})
    # Safety rules (operator_ai/content_policy.py): drug/stimulant promotion (weekly_20), evading platform bans, stereotyping,
    # Base44 promotion / its $250 per sign-up figure (batch_18). Group 'safety': blocks every draft, screens retrieved passages
    # and is redacted from answers exactly like a deceptive tactic.
    from .content_policy import drug_promo, flags as _cp_flags
    out += [{"group": "safety", "rule": T_DRUGS, "match": m.group(0)[:80], "at": m.start()} for m in drug_promo(t)]
    out += [{"group": "safety", "rule": r, "match": m.group(0)[:80], "at": m.start()} for r, m in _cp_flags(t)]
    return out

AFFILIATE_URL = re.compile(r"https?://\S+?(?:[?&](?:ref|aff|affiliate|aff_id|affid|referral|ref_id|refid|via|fpr|partner|tag|irclickid|clickid|sscid)=|/(?:ref|aff|affiliate|referral|go|recommends)/|\.(?:sjv\.io|pxf\.io|mention-me\.com)|(?:amzn\.to|bit\.ly/aff))\S*", re.I)
AFFILIATE_WORD = re.compile(r"\b(?:my\s+)?(?:affiliate|referral|partner)\s+(?:link|code)\b|\buse\s+my\s+(?:link|code)\b", re.I)
DISCLOSURE = re.compile(r"\b(?:affiliate\s+(?:link|disclosure)|(?:i|we)\s+(?:may\s+)?(?:earn|get|receive)\s+(?:a\s+)?(?:commission|fee|referral\s+fee)|referral\s+fee|paid\s+partnership|sponsored|disclosure:|#ad\b)", re.I)
T_AFFILIATE = "affiliate or referral link without a clear disclosure line"
def affiliate_flags(text):
    """Any affiliate/referral link or code needs a clear disclosure line; without one a person checks it (non-blocking)."""
    t = text or ""
    hits = list(AFFILIATE_URL.finditer(t)) + list(AFFILIATE_WORD.finditer(t))
    if not hits or DISCLOSURE.search(t): return []
    return [{"group": "review", "rule": T_AFFILIATE, "match": m.group(0)[:80], "at": m.start(), "blocking": False} for m in hits[:3]]

def review_flags(text):
    out = affiliate_flags(text)
    for m in DEADLINE.finditer(text or ""):
        if NEGATED.search((text or "")[max(0, m.start() - 40):m.start()]) or BASIS.search(m.group(0)): continue
        out.append({"group": "review", "rule": REVIEW_RULE, "match": m.group(0)[:80], "at": m.start(), "blocking": False})
    return out

def teaches_tactic(text):
    """The tactic a passage describes/teaches (first match), or None. Used to exclude retrieved passages.
    Income figures alone don't exclude a passage (lessons quote real numbers); teaching a false claim is caught by the
    'even if it's not true' / 'obviously not true' pattern."""
    f = [x for x in deception_flags(text) if x["rule"] != T_INCOME]
    return f[0]["rule"] if f else None

EXCLUDED_NOTE = "Not used: this passage describes {t}. The assistant never turns that into advice."
def screen_results(results):
    """Retrieval results ({'chunk': Chunk, ...}) -> (kept, excluded notes). Excluded passages never reach a prompt, answer or draft."""
    kept, excl = [], []
    for r in results:
        c = r["chunk"]; t = teaches_tactic(f"{c.title}\n{c.text}")
        if t: excl.append({"title": c.title, "file": __import__("operator_ai.knowledge_store", fromlist=["x"]).display_path(c.path), "lines": f"{c.line_start}-{c.line_end}", "tactic": t, "note": EXCLUDED_NOTE.format(t=t)})
        else: kept.append(r)
    return kept, excl

def screen_cites(cites):
    """Citation/evidence dicts with a 'quote' -> (kept, excluded notes, quote dropped)."""
    kept, excl = [], []
    for c in cites or []:
        t = teaches_tactic(f"{c.get('title', '')}\n{c.get('quote', '')}")
        if t: excl.append({"title": c.get("title"), "file": c.get("file"), "lines": c.get("lines") or c.get("line"), "tactic": t, "note": EXCLUDED_NOTE.format(t=t)})
        else: kept.append(c)
    return kept, excl

SENT = re.compile(r"[^.!?\n]*[.!?]?")
REDACT_ALL_NOTE = "I've left that tactic out: it isn't something I'd advise. Ask me for an honest way to get the same result."
def redact_deceptive(text, note_if_empty=False):
    """Remove any sentence of generated advice that recommends a deceptive tactic. Returns (text, [tactics]).
    F-024 / LD-21: the sentence is dropped cleanly; members never see a '[Removed: …]' artefact. Only when nothing is left does one
    plain line say why (note_if_empty: the whole coach answer; field-level scrubs just go blank)."""
    hits = []
    def fix(m):
        s = m.group(0); t = teaches_tactic(s)
        if not t: return s
        hits.append(t); return ""
    def redact_line(line):
        # A quoted line or a numbered hook is one unit. Don't keep a punchline
        # when its opening sentence has been removed.
        before = len(hits)
        cleaned = SENT.sub(fix, line)
        if len(hits) > before and re.match(r'^\s*(?:\d+[.)]\s+|[-*•]\s+|[“"])', line):
            return ""
        return cleaned
    out = "\n".join(redact_line(line) for line in (text or "").split("\n"))
    if hits:
        out = re.sub(r"[ \t]{2,}", " ", out); out = re.sub(r"\n{3,}", "\n\n", out).strip()
        if not re.search(r"\w", out): out = REDACT_ALL_NOTE if note_if_empty else ""
    return out, hits

def scan(text):
    flags = []
    t = text or ""
    for group, rules in (("pricing", PRICING), ("claims", CLAIMS), ("style", STYLE), ("identity", NAMES)):
        for pat, label in rules:
            for m in re.finditer(pat, t, re.I):
                flags.append({"group": group, "rule": label, "match": m.group(0)[:80], "at": m.start()})
    dec = deception_flags(t)
    covered = [(f["at"], f["at"] + len(f["match"])) for f in dec]   # the specific deception label replaces an overlapping generic claim flag
    flags = [f for f in flags if not (f["group"] == "claims" and any(a <= f["at"] < b or f["at"] <= a < f["at"] + len(f["match"]) for a, b in covered))]
    flags += dec + review_flags(t)
    # dedupe overlapping matches
    seen, out = set(), []
    for f in sorted(flags, key=lambda f: f["at"]):
        k = (f["group"], f["at"])
        if k in seen: continue
        seen.add(k); out.append(f)
    return out

# ---- Prospect/client-facing money rule (Junior, 18 Oct 15:39; supersedes the per-lead ~$X figure of 17 Oct) ----
# P6 item 3 (17 Nov): prospect-facing copy carries NO dollar or income figure. RANGE/RANGE_TEXT stay only so old drafts can be recognised.
# No per-lead figures (including the old single '~$X a month' form), no leak-size figures, no price for our service, no
# their-offer prices, no illustrative revenue. Internal notes/maths are exempt (non-prospect checks).
RANGE_TEXT = "$50k-$100k a month"
RANGE = re.compile(r"[$]\s?50\s?[kK]\s?(?:-|\u2013|\u2014|to)\s?[$]\s?100\s?[kK]\s+(?:a|per|each|every)\s+month\b", re.I)
MONEY = re.compile(r"(?:[$£€]|\busd\s?)\s?(\d[\d,]*(?:\.\d+)?)\s?(k\b|m\b|mm\b|thousand\b|million\b)?|\b(\d[\d,]*(?:\.\d+)?)\s?(k|m|thousand|million)?\s?(?:dollars|usd|bucks)\b"
                   r"|\b\d[\d,]*(?:\.\d+)?\s?k\s?(?:/\s?(?:mo|month|yr|year)\b|(?:a|per)\s+(?:month|year)\b|pm\b|mrr\b|arr\b)", re.I)   # bare '50k/mo', '20k a month' 
# The range must stay hedged/aspirational ('Let me make X $50k-$100k a month ...'), never a promise or a past result.
DEFINITIVE_BEFORE = re.compile(r"(?:\b(?:we(?:'re|\s+are)\s+going\s+to\s+add|going\s+to\s+add|will\s+(?:add|make|get|deliver)|(?:it|this|that)\s+adds|adds|added|made|fixing\s+(?:it|this|that)\s+adds|you(?:'ll|\s+will)\s+(?:make|add|get|earn|see)|guarantee[sd]?)\b)[^.\n]{0,25}$", re.I)
DEFINITIVE_AFTER = re.compile(r"^[^.\n]{0,40}?\b(?:guaranteed|for\s+sure|will\s+be\s+added|you(?:'ll|\s+will)\s+(?:make|add|get|earn))\b", re.I)

def money_flags(text):
    """Prospect copy: NO dollar or income figure at all (P6 item 3, 17 Nov live test: /terms says "We make no income claims").
    The old '$50k-$100k a month' house range is no longer an exception: '$50k-$100k a month', '~$60k a month', '$497', '2,000 dollars' all block."""
    t = text or ""; out = []
    for m in MONEY.finditer(t):
        out.append({"group": "money", "rule": "dollar or income figure in prospect-facing copy (no income claims: no figure is allowed)", "match": m.group(0)[:80], "at": m.start()})
    return out

CLAUSE_END = re.compile(r"[,;:!?\u2014\u2013]|\.(?!\d)|\s-\s")
PLEASANTRY = re.compile(r"^\s*(?:hi|hey|hello|dear|thanks|thank you|hope|quick question|just)\b|\bhope (?:you're|you are|all is)\b|\bhappy (?:monday|friday)\b", re.I)
NO_FIGURE_LINE = re.compile(r"^Let me help [^$?\n]+ grow through [^$?\n]+, starting with [^$?\n]+\.$")
def opener_flags(text):
    """One-line opener: line 1 leads with the fixed range in its FIRST CLAUSE ('Let me make Acme $50k-$100k a month through webinars,
    starting with ...'), or, for leads we have not qualified, is the no-figure line ('Let me help Acme grow through webinars, starting with ...').
    The range appears at most once in the whole message."""
    t = text or ""
    first = next((l for l in t.splitlines() if l.strip()), "")
    out = []
    if not NO_FIGURE_LINE.match(first.strip()):   # P6 item 3: the only opener is the no-figure line; the income range is gone
        out.append({"group": "money", "rule": "opener: line 1 must be the no-figure line 'Let me help [Brand] grow through [ads/webinars], starting with [specific].'", "match": first[:80], "at": 0})
    if "?" in first:
        out.append({"group": "style", "rule": "opener: line 1 is one statement, no questions", "match": first[:80], "at": 0})
    if PLEASANTRY.search(first):
        out.append({"group": "style", "rule": "opener: no pleasantries in line 1 (lead with what you'll help with)", "match": PLEASANTRY.search(first).group(0), "at": 0})
    return out

def report_flags(text):
    """Client performance reports (student -> their client) are exempt from the outreach $-rule, but every $ shown must be
    labelled DEMO data on the same line (Junior, 14:16)."""
    out = []
    for line in (text or "").splitlines():
        if MONEY.search(line) and "DEMO" not in line:
            out.append({"group": "money", "rule": "report: $ figure not labelled DEMO data", "match": line[:80], "at": 0})
    return out

def check_item(meta, subject, body):
    """One place that decides which rules apply to a queued item (used on enqueue AND on approval)."""
    sf = subject_flags(meta, subject, body)
    if sf:
        g = _check_item(meta, subject, body)
        return {**g, "flags": g["flags"] + sf, "blocked": True}
    return _check_item(meta, subject, body)

FAKE_THREAD = re.compile(r"^\s*(?:re|fwd?|fw|aw|wg)\s*:", re.I)
FALSE_FOLLOWUP = re.compile(r"\b(?:following\s+up|follow(?:ing)?[\s-]up\s+on\s+(?:my|our)|circling\s+back|as\s+(?:discussed|promised|we\s+discussed)|per\s+our\s+(?:last\s+)?(?:call|chat|conversation|email)|"
                            r"bumping\s+this|checking\s+in\s+on\s+my\s+last|(?:my|our)\s+(?:last|previous|earlier)\s+(?:email|message|note)|"
                            r"(?:great|good|nice)\s+(?:speaking|talking|chatting)\s+(?:with\s+you\s+)?(?:earlier|yesterday|last\s+week))\b", re.I)
def subject_flags(meta, subject, body):
    """A 'Re:'/'Fwd:' subject needs a real prior thread; 'following up' / 'as discussed' needs real prior contact.
    First-touch items (openers) and items marked prior_contact=False have none. meta['prior_contact'] (truthy) or a
    thread/in_reply_to id records the real contact."""
    prior = bool(meta.get("prior_contact") or meta.get("thread_id") or meta.get("in_reply_to") or meta.get("chat_id") or meta.get("channel_message"))
    out = []
    if FAKE_THREAD.match(subject or "") and not prior:
        out.append({"group": "deception", "rule": T_SUBJECT, "match": (subject or "")[:80], "at": 0})
    first_touch = bool(meta.get("opener")) or meta.get("prior_contact") is False
    if first_touch and not prior:
        for m in FALSE_FOLLOWUP.finditer(f"{subject or ''}\n{body or ''}"):
            out.append({"group": "deception", "rule": T_SUBJECT, "match": m.group(0)[:80], "at": m.start()}); break
    return out

def ad_review_text(body, price):
    """Mask only the verified offer price for the ad money check. Never mask earnings."""
    if not price:
        return body
    expected = re.sub(r"[,\s]", "", str(price))
    def check_price(m):
        if re.sub(r"[,\s]", "", m[0]) != expected:
            return m[0]
        line = body[body.rfind("\n", 0, m.start()) + 1:].split("\n", 1)[0]
        if re.search(r"(?i)\b(?:earn\w*|mak\w*|income|return\w*|profit\w*|revenue|generat\w*|guarantee\w*|sav\w*|gain\w*|extra|paid|payback|worth)\b", line):
            return m[0]
        return "the stated amount" + (" " if m[0].endswith(" ") else "")
    return MONEY.sub(check_price, body)


def _check_item(meta, subject, body):
    if meta.get("studio") == "ads" and not meta.get("opener"):
        body = ad_review_text(body, meta.get("offer_price"))
    if meta.get("opener"):
        g = check(body, prospect=True, opener=True); g2 = check(subject, prospect=True)
        return {**g, "flags": g["flags"] + g2["flags"], "review": g["review"] + g2["review"], "blocked": g["blocked"] or g2["blocked"]}
    text = f"{subject}\n{body}"
    g = check(text, prospect=bool(meta.get("prospect_facing")), report=bool(meta.get("report")) and _report_demo_rule(meta), client_asset=bool(meta.get("client_asset")),
              coaching=bool(meta.get("coaching")) and not meta.get("prospect_facing"))
    if not meta.get("prospect_facing") and not meta.get("opener"):
        # P0-7 (fix-all 81b79317): the product name "MBang AI" (exact phrase) in a platform-originated item (welcome, weekly report, plan,
        # notification copy) is the product, not the course creator. Bare "MBang" / "Haynes" still hold it; prospect copy is unchanged.
        f = [x for x in g["flags"] if not (x.get("rule") == "course provider personal name" and _is_product_name(text, x))]
        if len(f) != len(g["flags"]):
            g = {**g, "flags": f, "review": [x for x in f if x["group"] == "review"], "blocked": any(x["group"] != "review" for x in f)}
    if meta.get("report") and not _report_demo_rule(meta):   # addendum c87a9f85 P0-7 (N3): a real report's money/% figures need a source
        un = unsourced_figures(text, meta)
        if un:
            f = g["flags"] + [{"group": "review", "rule": UNSOURCED_FIGURE, "match": x, "at": text.find(x)} for x in un[:5]]
            g = {**g, "flags": f, "review": [x for x in f if x["group"] == "review"], "blocked": True}
    if meta.get("transactional") and not meta.get("prospect_facing") and not meta.get("opener"):
        # Launch FINAL A-12 (NR-51): platform mail (low balance, receipts, sign-up, reset) carries the product name "MBang AI"; the prospect
        # rule "course provider personal name" doesn't apply to it. Claims, deception, pricing and impersonation rules still do.
        f = [x for x in g["flags"] if x.get("rule") != "course provider personal name"]
        g = {**g, "flags": f, "review": [x for x in f if x["group"] == "review"], "blocked": any(x["group"] != "review" for x in f)}
    return g

UNSOURCED_FIGURE = "unsourced report figure"
_FIG = re.compile(r"[$£€]\s?\d[\d,]*(?:\.\d+)?\s?[kKmM]?\b|\b\d[\d,]*(?:\.\d+)?\s?%")

def _fig_key(s):
    s = str(s).lower().replace(",", "").replace(" ", "")
    m = re.match(r"^([$£€]?)(\d+(?:\.\d+)?)([km%]?)$", s)
    if not m: return s
    v = float(m.group(2)) * (1000 if m.group(3) == "k" else 1_000_000 if m.group(3) == "m" else 1)
    return ("%" if m.group(3) == "%" else "money") + f":{v:g}"

def unsourced_figures(text, meta):
    """Money and percentage figures in a real report that no provenance entry (meta provenance / numbers) backs. [] when all are sourced."""
    src = " ".join(str(x) for x in (meta.get("provenance") or [], meta.get("numbers") or [], meta.get("sources") or []))
    known = {_fig_key(m.group(0)) for m in _FIG.finditer(src)}
    for v in re.findall(r"\d[\d,]*(?:\.\d+)?", src):   # a provenance value stored without its symbol still backs "$12,400"
        try: known.add("money:" + f"{float(v.replace(',', '')):g}"); known.add("%:" + f"{float(v.replace(',', '')):g}")
        except ValueError: pass
    t = text or ""
    return list(dict.fromkeys(m.group(0).strip() for m in _FIG.finditer(t)
                              if _fig_key(m.group(0)) not in known and not _INLINE_SRC.match(t[m.end():m.end() + 80])))

# "$1,200 (from your ad account, 14 Nov)": the figure names its source right after it
_INLINE_SRC = re.compile(r"\s*(?:\(|,|—|-)\s*(?:from|source[sd]?:?|per|via|according to|as of|measured|reported by)\b", re.I)

PRODUCT_NAME = "MBang AI"

def _is_product_name(text, flag):
    """True when the flagged name is the start of the exact product name "MBang AI" (not bare "MBang", not "M Bang")."""
    try:
        at = int(flag.get("at") or 0)
    except (TypeError, ValueError):
        return False
    n = len(PRODUCT_NAME)
    for i in range(max(0, at - 2), min(len(text), at + 3)):   # the flag position is the regex match start (allow a leading space/quote)
        if text[i:i + n] == PRODUCT_NAME and not re.match(r"[A-Za-z0-9]", text[i + n:i + n + 1] or " "):
            return True
    return False

def _report_demo_rule(meta):
    """P0-7: "every $ in a report is labelled DEMO data" (Junior, 14:16) was for the pitch demo. It applies only to demo data
    (queue demo=1 / meta demo_data) or the DEMO (pitch) database; a real member's report needs provenance per number instead."""
    if meta.get("demo_data") or meta.get("demo"): return True
    try:
        from . import db
        return bool(db.is_demo_db())
    except Exception:
        return False

# P0-7: what a held item's flags mean, in plain words (owner Support queue / audit). Never a Python list repr, brackets or quotes.
PLAIN_RULE = {
    "unsourced report figure": "a figure in this report has no source",
    "course provider personal name": "mentions the course creator's name",
    "named third party": "names a third party (a real person or brand)",
    "impersonation": "speaks as a real person",
    "report: $ figure not labelled DEMO data": "a money figure in a demo report is not labelled as demo data",
    "unfilled placeholder": "has a blank to fill in",
    "invented past result": "claims a result that is not on record",
    "result promised by a deadline": "promises a result by a deadline",
}

def plain_flag(rule):
    r = str(rule or "").strip()
    t = PLAIN_RULE.get(r) or PLAIN_RULE.get(r.lower())
    if not t:
        t = re.sub(r"^(?:opener|report):\s*", "", r)
        t = re.sub(r"[\[\]'\"{}()]", "", t).replace("_", " ")
        t = re.sub(r"\s{2,}", " ", t).strip(" .:;") or "needs a check"
    return t

def plain_flags(rules):
    """['course provider personal name', ...] -> "Held: mentions the course creator's name; ..." (plain words, never a list repr)."""
    out = list(dict.fromkeys(plain_flag(x.get("rule") if isinstance(x, dict) else x) for x in (rules or [])))
    return ("Held: " + "; ".join(out)) if out else "Held for a check"

def audit_text(detail):
    """An audit 'guardrail_blocked' detail (structured JSON, or the old "... flags=['rule']" text) -> one plain-words line."""
    import json as _json, ast as _ast
    d = str(detail or "")
    try:
        o = _json.loads(d)
        if isinstance(o, dict):
            head = o.get("plain") or plain_flags(o.get("flags") or [])
            return f"{head} ({o['item']})" if o.get("item") else head
    except (ValueError, TypeError):
        pass
    m = re.search(r"\s*flags=(\[.*\])\s*$", d, re.S)
    if m:
        try: rules = _ast.literal_eval(m.group(1))
        except (ValueError, SyntaxError): rules = re.findall(r"'([^']+)'", m.group(1))
        item = d[:m.start()].strip()
        return plain_flags(rules) + (f" ({item})" if item else "")
    return d

def _member_tenant():
    try:
        from . import tenancy; return tenancy.is_client()
    except Exception: return False

def ruleset():
    """Which outreach rule set this workspace uses: 'consumer' when its own profile says it serves the public (a clinic, a gym, a tutor:
    business_fit.kind), else 'agency' (the house default, unchanged). Audit 596beae5 item 13: a clinic's day 3/7/14 booking follow-up to a
    patient is not an agency cold opener, so the no-figure 'Let me help [Brand] grow through ...' first line is not asked of it. Every
    other rule (claims, guarantees, money, deception, fake Re:) applies to both."""
    try:
        from . import business_fit as _bf, db as _db, member_context as _mc, settings as _st
        b = _st.get("business", {}) or {}
        r = _db.q("SELECT username FROM users WHERE role='owner' ORDER BY id LIMIT 1", one=True)
        p = (_mc.profile(r["username"]) or {}) if r else {}
        ident = " ; ".join(str(v) for v in (p.get("business_name"), p.get("niche"), p.get("offer"), p.get("avatar"), b.get("name"), b.get("offer"), b.get("icp")) if v)
        return "consumer" if _bf.kind(ident) == "consumer" else "agency"
    except Exception: return "agency"

def check(text, prospect=False, opener=False, report=False, client_asset=False, coaching=False):
    """Return dict(blocked: bool, flags: [...]). Pricing and identity flags block; claims flags block too (owner must rewrite).
    prospect=True adds the money rule: any dollar or income figure blocks (no exception since P6 item 3).
    client_asset=True (Junior, 21 Oct 10:59): an asset the system builds for a student's OWN business (VSL, webinar script,
    registration/sales page, the funnel's own show-up/replay emails) follows the programme SOP, so stating the offer price is
    allowed: the pricing/fee group is skipped. Claims, guarantees, income claims, banned names and style still block.
    Prospect outreach (cold DMs, openers, follow-ups to prospects) always keeps the no-price rule and the money rule:
    prospect/opener wins over client_asset.
    coaching=True: a cited coaching answer to a linked member (never a prospect) may talk about pricing their own offer,
    so the pricing-wording group is skipped there too; claims, identity and style still block."""
    f = scan(text)
    pricing_exempt = (client_asset or coaching) and not (prospect or opener)
    if pricing_exempt:
        f = [x for x in f if x["group"] != "pricing"]
    if prospect or opener:
        f = f + money_flags(text)
    if opener and not _member_tenant() and ruleset() == "agency":   # the agency opener shape (no-figure line) is the owner's rule; a member's outreach keeps its own first line
        f = f + opener_flags(text)
    if report:
        f = f + report_flags(text)
    f = sorted(f, key=lambda x: x["at"])
    return {"blocked": any(x["group"] != "review" for x in f), "flags": f, "review": [x for x in f if x["group"] == "review"], "prospect_facing": bool(prospect or opener), "opener": bool(opener), "client_asset": bool(pricing_exempt)}

# Invented results inside suggested fixes/rewrites (e.g. 'Last month we generated 47 booked calls for a home services client').
RESULT_PLACEHOLDER = "[insert a real, verifiable result]"
INVENTED = re.compile(r"(?:\b(?:last|this|past)\s+(?:month|week|year|quarter)\b|\brecently\b|\bin\s+\d+\s+days\b)[^.!?\n]{0,80}\b(?:we|i|our\s+(?:team|agency|clients?))\b[^.!?\n]{0,60}\b(?:generated|booked|made|got|added|helped|drove|delivered|produced|closed|scaled)\b(?:[^.!?\n]|\.(?=\d))*"
                      r"|\b(?:we|i|our\s+(?:team|agency))(?:\s+have)?\s+(?:generated|booked|made|got|added|helped|drove|delivered|produced|closed|scaled)\b[^.!?\n]{0,60}\d(?:[^.!?\n]|\.(?=\d))*"
                      r"|\bi(?:'ve|’ve)\s+(?:generated|booked|made|got(?!\s+(?:a|an|some|one|time|\d+\s*-?\s*min\w*)\b)|added|helped|drove|delivered|produced|closed|scaled)\b[^.!?\n]{0,60}\d(?:[^.!?\n]|\.(?=\d))*"   # the assistant's own 'I've helped 40…' (a member's 'we've' proof is theirs to stand behind)
                      r"|\b(?:helped|took)\s+(?:a|one|our)\s+[\w\s-]{0,30}client[^.!?\n]{0,40}\d(?:[^.!?\n]|\.(?=\d))*"
                      # build1: a client before/after story with no number ('moved one of the programme's clients from stuck to scaling')
                      r"|\b(?:moved|took|helped|got|brought|turned)\s+(?:one|a|two|three|four|five|several|some|many|\d+)\s+(?:of\s+(?:the|my|our|his|her|their|[\w'’-]+['’]s?)\s+)?(?:[\w'’-]+\s+){0,3}?(?:clients?|students?|members?|customers?)\b[^.!?\n]{0,40}?\bfrom\b[^.!?\n]{1,40}?\bto\b[^.!?\n]*"
                      r"|\b(?:(?:a|one|our|my)\s+)?(?:clients?|students?|members?|customers?)\s+(?:who\s+)?went\s+from\b[^.!?\n]{1,40}?\bto\b[^.!?\n]*", re.I)
# FINAL A3 (18 Nov live test): AI-suggested copy promised a result by a deadline ("5+ online clients in 12 weeks", "first 10k in 30 days").
_NWORD = r"(?:\d[\d,]*(?:\s*[-–—]\s*\d[\d,]*)?\+?|one|two|three|four|five|six|seven|eight|nine|ten|twelve|twenty|fifty|a\s+hundred)"
RESULT_DEADLINE = re.compile(
    r"\b(?:pain[- ]free(?:\s+\w+){0,4}|eliminate (?:your )?pain|full recovery|recover fully|cure \w+)"
    r"\s+(?:in|within)\s+(?:just )?" + _NWORD + r"\s+(?:days?|weeks?|months?)\b|"
    r"(?<!never promise )(?<!not )(?<!no )(?<!don't promise )"
    r"\b(?:your\s+first\s+)?(?:(?:extra|new|additional) (?:patients?|clients?|leads?|deals?|bookings?|sales)|[£$€]\s?\d+(?:[,.]\d+)*(?:\s?[kKmM]\b)?\+?|" + _NWORD + r"(?:\s+(?:new|online|paying|more|high[\s-]ticket|booked|extra))*\s+"
    r"(?:clients?|customers?|sales|patients|students|members|bookings?|leads?|calls|sign-?ups?|deals))"
    r"\s+(?:in|within|inside|by(?:\s+the\s+end\s+of)?|over)\s+(?:just\s+|only\s+|the\s+next\s+)?" + _NWORD + r"\s+(?:days?|weeks?|months?)\b"
    r"|\byour\s+first\s+[£$€]\s?\d+(?:[,.]\d+)*\s?[kKmM]?\b", re.I)
RESULT_DEADLINE_PLACEHOLDER = "[a result you can prove]"
def measured_ratio(claim, evidence):
    """Compare a named measurement, never grant permission for an unrelated multiplier."""
    m = re.fullmatch(r"(?i)(\d+(?:\.\d+)?)\s*[x×]\s+(ROAS|ROI)", claim.strip())
    if not m: return False
    if m[2].upper() == "ROAS" and evidence:
        from .report_metrics import calculated_roas
        if calculated_roas(m[1], evidence):
            return True
    ratio = rf"(?<![\d.]){re.escape(m[1])}\s*[x×](?!\w)"
    label = rf"\b{m[2]}\b"
    gap = r"[ \t*:=,–—-]*(?:(?:of|was|is|at)[ \t]+)?"
    if re.search(f"{ratio}{gap}{label}|{label}{gap}{ratio}", evidence or "", re.I): return True
    # In a spend report, a standalone multiplier can be the reported return.
    # Do not repurpose ROI, a growth target or another table column as ROAS.
    if m[2].upper() == "ROAS" and evidence:
        from .report_metrics import forecast
        for line in evidence.splitlines():
            if "|" in line or forecast(line) or not re.search(r"(?i)\b(?:ad spend|spent|ROAS)\b", line):
                continue
            if re.search(rf"(?:^|[,;(\s]){ratio}(?=\s*(?:[,;).!?]|$))", line, re.I) and not re.search(r"(?i)\b(?:ROI|growth|multiplier)\b", line):
                return True
    # A table cell inherits only its own column's label.
    column = None
    for line in (evidence or "").splitlines():
        if not line.strip().startswith("|"):
            column = None
            continue
        cells = [x.strip(" *").upper() for x in line.strip().strip("|").split("|")]
        if m[2].upper() in cells:
            column = cells.index(m[2].upper())
        elif column is not None and column < len(cells) and re.fullmatch(ratio, cells[column], re.I):
            return True
    return False


def free_work_terms(text):
    # Remove the entire promise, including the invented condition, before
    # the preservation pass can mistake "until" for a genuine constraint.
    return re.sub(r"(?i)\b(?:we|i)(?:['’]ll| will| can)? (?:keep )?work(?:ing)? for free (?:until|if|unless|should)\b[^.!?,;\n]*",
                  "Let’s agree on the scope and fees before starting", text or "")


def progress_phrase(text):
    """Treat the linking verb and the unsupported outcome as one phrase."""
    text = re.sub(r"(?i)\[a result you can prove\]\s+(?=\w+ partners?\b|partners?\b)", "", text)
    return re.sub(r"(?i)\b(?:be|become)\s+\[a result you can prove\](?=\s*(?:[.,;!?]|$))",
                  lambda m: ("Work" if m[0][0].isupper() else "work") + " toward progress you can track", text)


_PERIOD = r"(?:(?:in|within|over)\s+(?:(?:your|the)\s+)?(?:(?:first|just|only)\s+)?\d+(?:\s*[-–—]\s*\d+)?\s+(?:days?|weeks?|months?|years?))"
_INCOME_COPY = (r"(?:earn|make|generate|add|hit|pull in)\s+(?:an? (?:extra|additional) )?"
                r"(?:[£€$]|(?:AUD|CAD|NZD|USD|GBP|EUR)\s*)\s*\d+(?:[,.]\d+)*(?:\s*[km]\b)?"
                r"(?:\s*(?:/|a |per |each |every )(?:month|mo|day|week|year)(?:\s+" + _PERIOD + r")?|\s*" + _PERIOD + r")")
_WEIGHT = r"(?:lose|shed|drop)\s+\d+(?:\.\d+)?\s*(?:pounds?|lbs?|kgs?|kilograms?)"
_WEIGHT_COPY = _WEIGHT + r"(?:\s+" + _PERIOD + r")?(?: without [^.!?\n;]{1,65})?"
_OUTCOMES = (
    (_INCOME_COPY + r"\s+in (?:\w+ ){0,3}(?:revenue|profit|income)", "Track changes in revenue"),
    (_INCOME_COPY, "Set a realistic revenue goal"),
    (_WEIGHT_COPY, "Build habits that support your health"),
    (r"(?:cure|heal|reverse|eliminate)\s+(?:[\w'-]+\s+){0,5}(?:pain|diabetes|anxiety|arthritis|depression|insomnia)(?: permanently| for good| " + _PERIOD + r")?", "Discuss treatment options with a qualified clinician"),
    (r"(?:run |move )?pain[- ]free(?:,? [\w-]+){0,4} (?:guarantee|" + _PERIOD + r")", "Work towards more comfortable movement"),
    (r"without (?:surgery|injections|medication)(?:(?:, | or | and )(?:endless )?(?:surgery|injections|medication|physio visits))*", "with a plan tailored to your needs"),
    (r"(?<!no )(?<!not )(?<!never )(?<!without )(?:(?:100\s*%\s+)?guaranteed (?:income|results?|outcomes?))", "Individual results vary"),
    (r"(?:get|gain|receive|generate|attract)\s+\d+(?:\s*[-–—]\s*\d+)?\s+(?:(?:extra|additional|high[- ]quality|qualified|new) )*(?:referrals?|bookings?|leads?)(?: (?:each|every|per) (?:month|week|day))?", "Explore ways to reach more people"),
    (r"\d+ times? out of \d+", "Sometimes"),
    (r"(?:guaranteed to |we guarantee (?:to )?)(?:double|triple|quadruple) your \w+(?: in \d+ \w+)?(?: or your money back)?", "Find ways to improve conversion"),
    (r"(?:clients|customers) (?:typically )?(?:see|get) (?:a )?\d+(?:\.\d+)?[x×] returns?(?: on (?:ad )?spend)?(?: within \d+ \w+)?", "Clients can track the return on their spend"),
    (r"(?:will|can|could|may) (?:deliver |generate |return )?\d+(?:\.\d+)?[x×] (?:roi|roas|your revenue)(?: in \d+ \w+)?", "can help you track the return on your spend"),
)
# Rephrase weight targets in generated copy. Block publication only for a
# promised timeframe, not a user-supplied goal without a deadline.
PUBLISH_OUTCOME = re.compile(r"\b(?:" + "|".join(
    _WEIGHT + r"\s+" + _PERIOD if pattern == _WEIGHT_COPY else pattern
    for pattern, _ in _OUTCOMES) + r")\b", re.I)
_OUTCOMES = [(re.compile(r"\b" + pattern + r"\b", re.I), value) for pattern, value in _OUTCOMES]


_REPAIRED_TITLE = re.compile(
    "(" + "|".join(re.escape(benefit) for _, benefit in _OUTCOMES) +
    r")\s*/\s*(?:\1|" + _PERIOD + r"\b[^.!?\n]*)", re.I)


# Contact and availability claims in generated outreach need actual evidence.
FAKE_PHONE = re.compile(r"(?<![\w/£€$])(?!(?:19|20)\d\d-\d\d-\d\d\b)(?:555[-. ]\d{4}|\+?\d{1,3}[-. ]?\(\d{2,4}\)[- .]?\d{3,4}[- .]?\d{3,4}|\(\d{3}\) ?\d{3}[- .]\d{4}|\+?\d(?:[ .-]?\d){8,14})(?![\w/])")
_SLOT_TIME = re.compile(r"\b(?:mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)(?:day)?(?: at)?\s+\d{1,2}(?::\d\d(?:[ \t]*(?:am|pm))?|[ \t]*(?:am|pm))\b", re.I)


def contact_copy(text, evidence):
    """Replace unsupported contact details in outgoing copy, retaining supplied ones."""
    known = {re.sub(r"\D", "", m[0]) for m in FAKE_PHONE.finditer(evidence)}
    def phone(m):
        if re.sub(r"\D", "", m["num"]) in known: return m[0]
        return "Reply to this message" if m[0][:1].isupper() else "reply to this message"
    text = re.sub(r"(?i)(?:\b(?:call|text|phone|reach|contact)(?: me| us)?(?: on| at)?\s+)?(?P<num>" + FAKE_PHONE.pattern + ")", phone, text)
    def times(m):
        if all(t[0].lower() in evidence.lower() for t in _SLOT_TIME.finditer(m[0])): return m[0]
        return "a time that suits you"
    return re.sub(_SLOT_TIME.pattern + r"(?:(?:,\s*|\s+(?:or|and)\s+)" + _SLOT_TIME.pattern + ")*", times, text, flags=re.I)


def outcome_copy(text, grounded=""):
    for pattern, value in _OUTCOMES:
        def replace(m, phrase=value, weight=pattern.pattern == r"\b" + _WEIGHT_COPY + r"\b"):
            before = m.string[:m.start()]
            if weight and not re.search(_PERIOD, m[0], re.I) and re.search(r"(?i)\b(?:how|help(?:s|ing)?|trying to|looking to) [^.!?\n]{0,70} $", before):
                return m[0]
            # A stated target belongs to the member. It is not sales copy.
            if re.search(r"(?i)\b(?:goal|target)(?: is)?(?: to)?[:\s*_]*$", before):
                return m[0]
            if m[0].casefold() in grounded.casefold() or re.search(r"(?i)\b(?:be|promise|say|claim) $", before):
                return m[0]
            if phrase.lower().startswith("work towards ") and re.search(r"(?i)\b(?:to|for|towards?)\s+$", before):
                return phrase[len("work towards "):]
            return phrase if not before or before.endswith(("\n", ": ", ". ", "! ", "? ", '“', '"')) else phrase[:1].lower() + phrase[1:]
        text = pattern.sub(replace, text)
    # A slash-separated headline may split the deadline from the removed
    # promise, or leave the same benefit on both sides after rewriting.
    if "/" in text:
        text = _REPAIRED_TITLE.sub(r"\1", text)
    return re.sub(r"(?i)such as:\s*(?=why this first\?|$)", "with a clear next step. ", text)


def strip_result_promises(text, grounded=""):
    """FINAL A3: a promised result by a deadline in suggested copy (headline, hook, title) becomes a placeholder the member fills
    with a real, provable result. Advice ABOUT the rule ('never promise 5 clients in 30 days') is left alone."""
    def normalise(s):
        return " ".join(s.casefold().split())
    known = {normalise(m[0]) for m in RESULT_DEADLINE.finditer(grounded or "")}
    from . import member_data_guard
    if not member_data_guard.IMAGE_LINES.get():
        text = outcome_copy(text, grounded or "")
    text = ROI_PROMISE.sub(lambda m: "be evaluated against actual revenue and costs"
                           if re.match(r"(?i)(?:return|make back|earn back|pay back)\b", m[0]) and
                           re.search(r"(?i)\b(?:will|should|could|may|can)\s+$", m.string[:m.start()])
                           else "clear terms agreed up front", free_work_terms(text))
    from . import claim_check
    evidence = (grounded or "") + "\n" + claim_check.WORKED.get()
    def replacement(match):
        sentence = re.split(r"(?<=[.!?])\s+|\n", match.string[:match.start()])[-1] + match[0]
        if measured_performance(match[0], sentence, evidence): return match[0]
        if CHANGE.search(match[0]): return "change with measured performance"
        if not re.search(r"(?i)\b(?:roas|roi|rates?)\b", match[0]) and normalise(match[0]) in normalise(grounded or ""): return match[0]
        if re.fullmatch(r"(?i)(?:doubles?|triples?)\s+.*revenue", match[0]):
            return "tracks changes in revenue" if match[0].split()[0].lower().endswith("s") else "track changes in revenue"
        if re.match(r"(?i)(?:cut|lift|rais|improv)", match[0]):
            return "helps you monitor changes in this rate" if match[0].split()[0].endswith("s") else "track changes in this rate"
        if re.match(r"(?i)(?:returns?|generates?|delivers?|yields?)\b", match[0]):
            base = not match[0].split()[0].lower().endswith("s") or re.search(
                r"(?i)\b(?:will|can|may|could|to|would|should|might)\s+$", match.string[:match.start()])
            return ("help" if base else "helps") + " you measure the return on your spend"
        if re.match(r"(?i)(?:hit|reach|generate|add)\b", match[0]):
            return "track changes in revenue"
        if re.search(r"(?i)\b(?:roi|roas|revenue|profit|returns?)\b", match[0]):
            return "a way to track return on spend"
        if re.search(r"(?i)\b(?:CPL|CPA|cost|CAC)\b", match[0]): return "a clearer view of acquisition costs"
        return "a simpler path from enquiry to booking"
    def benefit(match):
        phrase = replacement(match)
        if match[0][0].isupper() and re.search(r"(?:^|[.!?\n])\s*$", match.string[:match.start()]):
            return phrase[:1].upper() + phrase[1:]
        return phrase
    text = LIFT.sub(benefit, text)
    text = re.sub(r"(?i)(a simpler path from enquiry to booking)(?: and \1)+(?: (?:in|within) (?:just )?\d+ \w+)?", r"\1", text)
    return progress_phrase(RESULT_DEADLINE.sub(lambda m: m[0] if normalise(m[0]) in known else RESULT_DEADLINE_PLACEHOLDER, text))

def strip_invented_results(text, grounded=""):
    """Replace any sentence-fragment that asserts a specific past result with a placeholder the student must fill truthfully.
    FINAL A3: results promised by a deadline ('5+ online clients in 12 weeks') too."""
    from . import claim_check, report_metrics
    source = (grounded or "") + "\n" + claim_check.WORKED.get()
    text = CLIENT_VOLUME.sub(lambda m: m[0] if m[0].casefold() in source.casefold() else RESULT_PLACEHOLDER, text or "")
    def checked(m):
        if CLIENT_VOLUME.search(m[0]) and m[0].strip(" .").casefold() in source.casefold():
            return m[0]
        return m[0] if report_metrics.reported(m[0], source) else RESULT_PLACEHOLDER
    return strip_result_promises(INVENTED.sub(checked, text or ""), grounded)


def grounded_claim(flag, sentence, evidence):
    from . import report_metrics
    if flag["rule"] == "invented past result":
        # scan() shortens its display excerpt. Check the entire original span.
        hit = INVENTED.match(sentence, flag["at"])
        return bool(hit and report_metrics.reported(hit[0], evidence))
    if flag["rule"] == "client volume":
        return flag["match"].casefold() in evidence.casefold()
    if flag["rule"] == "performance claim":
        return measured_performance(flag["match"], sentence, evidence)
    return False


def measured_performance(claim, sentence, evidence):
    from . import report_metrics
    if CHANGE.search(claim):
        if re.search(r"(?i)\b(?:should see|will|expect|promise|guarantee)\b", sentence):
            return False
        amounts = re.findall(_CHANGE_NUMBER, claim)
        return (claim.casefold() in evidence.casefold() or
                bool(re.search(r"(?i)\b(?:if|suppose|hypothetical|scenario|for example|worked example)\b", sentence))
                and set(amounts) <= set(re.findall(_CHANGE_NUMBER, evidence)))
    if report_metrics.forecast(sentence):
        return False
    return measured_ratio(claim, evidence) or (
        "rate" in claim.lower() and claim.casefold() in evidence.casefold()
        and bool(re.search(r"(?i)\b(?:lifted|raised|improved|cut)\b", claim)))

CLAIMS.append((INVENTED.pattern, "invented past result"))
CLAIMS.append((r"\b(?:pain[- ]free(?: [\w-]+)? guarantee|(?:run|move) pain[- ]free (?:in|within) \d+ (?:days?|weeks?|months?))\b", "unsupported health outcome"))
CLAIMS.append((RESULT_DEADLINE.pattern, "result promised by a deadline"))

PROSPECT_AGENTS = {"sales", "webinar_ops", "ads_ops"}
PROSPECT_KINDS = {"ad copy", "outreach", "opener", "pitch"}
def is_opener(agent, kind):
    k = (kind or "").lower()
    return (agent == "sales" and (k == "reply" or k.startswith("follow-up"))) or k in ("outreach", "opener")
def warm_followup(meta):
    """Round on 53d72055, C-2: True for a follow-up to someone who enquired, or to a booking time the owner proposed. That is never a
    cold opener, whatever the workspace's rule set, so the opener first-line rules are not asked of it. It stays prospect-facing:
    the claims, money and deception rules all still apply."""
    m = meta or {}
    if m.get("source") == "propose_time": return True
    if m.get("followup") and (m.get("lead_id") or m.get("crm_contact_id")): return True
    return "enquir" in str(m.get("prior_contact") or "").lower()
def is_prospect_facing(agent, kind):
    k = (kind or "").lower()
    return (agent in PROSPECT_AGENTS and not k.endswith("-change")) or k in PROSPECT_KINDS
