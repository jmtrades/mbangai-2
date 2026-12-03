"""Master prompt I-4 (white-label): a member never sees the vendors behind the product (render, email, AI model, voice, calls), their
env-var names, or vendor-prefixed job ids. Applied to every JSON response in a member workspace (app.client_scrub_text), to chat
events shown to members (agent.Turn._emit) and to member-facing messages. The platform owner's own consoles are not filtered.

Old job ids ("hf<digits>") are shown as "ad-<digits>"; creative_jobs.get and creatives.path accept both, so links keep working."""
import json
import re

_SENT = re.compile(r"(?:^|[.!?]\s+|\n\s*|\"\s*|:\s+)$")

def _cap(rep):
    def f(m):
        pre = m.string[max(0, m.start() - 3):m.start()]
        return rep[:1].upper() + rep[1:] if (m.start() == 0 or _SENT.search(pre)) else rep
    return f

# Order matters: paths and env names first, then phrases, then bare words. Each rule must leave valid JSON (plain words only).
RULES = [
    (re.compile(r"/api/mbang/higgsfield/panel"), "/api/mbang/render/panel"),
    (re.compile(r"\b(?:OPERATOR_)?(?:HIGGSFIELD|SENDGRID|OPENAI|ELEVENLABS|DEEPGRAM|LIVEKIT)_[A-Z0-9_]+\b|\bHF_API_KEY_(?:ID|SECRET)\b"
                r"|\bOPERATOR_SIGNUP_MAIL_[A-Z_]*KEY\b|\bXAI_API_KEY\b"), "a server setting"),
    (re.compile(r"\b(?:not )?on Higgsfield\b"), lambda m: "not with the professional renderer" if m.group(0).startswith("not") else "with the professional renderer"),
    (re.compile(r"\bHiggsfield(?:'s)?\b"), _cap("the professional renderer")),
    (re.compile(r"\bhiggsfield\b", re.I), "pro"),
    (re.compile(r"\bgpt[_-]image[\w.-]*", re.I), "pro-image"),
    (re.compile(r"\bGPT Image\b"), "Pro image"),
    (re.compile(r"\bKling(?: \d+(?:\.\d+)?)?\b"), "Pro video"),
    (re.compile(r"\bxAI\b"), "AI"),
    (re.compile(r"\bSendGrid\b"), _cap("email delivery")),
    (re.compile(r"\bsendgrid\b", re.I), "email"),
    (re.compile(r"\bOpenAI\b"), _cap("the AI model")),
    (re.compile(r"\bopenai\b", re.I), "ai"),
    # C6 (248be6d9): "Speech provider console login (Deepgram or ElevenLabs)" became "(the voice service or the voice service)"
    (re.compile(r"\bSpeech provider console login \((?:Deepgram|ElevenLabs)(?: or (?:Deepgram|ElevenLabs))?\)"), _cap("your speech service account")),
    (re.compile(r"\b(?:Deepgram or ElevenLabs|ElevenLabs or Deepgram)\b"), "ElevenLabs"),   # one name -> one "the voice service", never a pair
    (re.compile(r"\b(?:ElevenLabs|Deepgram)\b"), _cap("the voice service")),
    (re.compile(r"\b(?:elevenlabs|deepgram)\b", re.I), "voice"),
    (re.compile(r"\bLiveKit\b"), _cap("the call service")),
    (re.compile(r"\blivekit\b", re.I), "calls"),
    # v4 L-W1: spend-ledger wording and model ids never reach a member (the owner console is not filtered)
    (re.compile(r"AI spend blocked:[^\"\n]*?(?:verified_by/verified_at/source|(?=\.(?:\s|$)|[\"\n]|$))"), _cap("this AI feature isn't switched on for your workspace yet")),
    (re.compile(r"pricing not verified for '[^']*' \([^)]*\): placeholder price, no verified_by/verified_at/source"), "this AI feature isn't switched on for your workspace yet"),
    (re.compile(r"\bgrok[-\w.]*\d[-\w.]*", re.I), "the AI model"),
    (re.compile(r"\bGrok(?: Bot)?\b"), _cap("the AI model")),
    # LB-13 (F-29/N19): budget and fallback wording is internal; members read what it means for them
    (re.compile(r"\bneeds AI budget\b"), "needs AI writing switched on"),
    (re.compile(r"\bAI budget is (?:0|zero|off|switched off)\b"), _cap("AI writing is off")),
    (re.compile(r"\bNo AI budget is approved\b"), "AI writing isn't switched on"),
    (re.compile(r"\b(?:the |an |owner's existing )?AI budget\b"), _cap("AI writing")),
    (re.compile(r"\*{0,2}TEMPLATE FALLBACK:?\*{0,2}:?"), "Note:"),
    (re.compile(r"\b(?:the )?(?:labelled |labeled )?template fallback\b", re.I), "the copy built from your profile"),
    (re.compile(r"\bhf(\d{8,})"), r"ad-\1"),
    (re.compile(r"\bprogramme materials?\b"), "course materials"),   # master v2 I-9: member copy says course materials
    (re.compile(r"\bProgramme materials?\b"), "Course materials"),
    # Launch FINAL A-13 (NR-17): channel gates in member language, never a switch name or "vault"
    (re.compile(r"owner switch live_(\w+?)_enabled is OFF"), lambda m: f"Not connected yet: connect {_CH_LABEL.get(m.group(1), m.group(1).title())} in Settings → Connections."),
    (re.compile(r"no (\w+) keys in this tenant's vault"), lambda m: f"Not connected yet: connect {_CH_LABEL.get(m.group(1), m.group(1).title())} in Settings → Connections."),
    # F-149: every other "no <key> in this tenant's vault" gate (GHL, Twilio, Meta, Google Calendar, voice) in the same member words
    (re.compile(r"no [^.;\n\"]{1,90}? in this tenant's vault"), "Not connected yet: connect it in Settings → Connections."),
    (re.compile(r"tenant vault unavailable"), "Connections can't be read right now. Try again in a minute."),
    (re.compile(r"pitch demo: mock transport only"), "Practice mode: messages stay in the simulator."),
    (re.compile(r"stored-only path: drafts are kept, nothing can be delivered until a provider is wired"), "Drafts are kept; nothing is sent until this is connected."),
]
_CH_LABEL = {"telegram": "Telegram", "slack": "Slack", "email": "Email", "sms": "SMS", "whatsapp": "WhatsApp", "email_send": "Email"}
_HINT = re.compile(r"owner switch|tenant's vault|tenant vault|mock transport|stored-only path|higgsfield|sendgrid|openai|elevenlabs|deepgram|livekit|gpt[_-]?image|gpt image|kling|xai|\bhf\d|hf_api|programme material|ai spend blocked|pricing not verified|\bgrok|ai budget|template fallback", re.I)


# system-builder (live 2 Dec): a live-web answer said "the AI model" where its cited source said "OpenAI". The vendor rules above exist so
# the product never names ITS OWN suppliers; a third-party company named in a cited web fact is not that. cited() marks such names with an
# invisible word joiner (U+2060) after the first letter, so no rule above (and no later pass of this module, in chat events or in the
# member JSON middleware) matches them, while the member still reads "OpenAI". People-name scrubs (client_scrub_text) are untouched.
WJ = "\u2060"
_VENDOR_WORDS = re.compile(r"\b(?:OpenAI|xAI|Grok(?=\b)|SendGrid|ElevenLabs|Deepgram|LiveKit|Higgsfield|Kling|GPT Image|gpt[_-]image[\w.-]*|grok[-\w.]*\d[-\w.]*)", re.I)

_MDURL = re.compile(r"\]\((https?://[^\s)]+)\)")
_URL_KEYS = {"url", "href", "final_url", "link", "source_url"}

def cited(s):
    """Text quoted from cited outside sources (live web, research briefs): third-party company names pass the vendor rules unchanged."""
    if not s or not isinstance(s, str): return s
    return _VENDOR_WORDS.sub(lambda m: m.group(0)[0] + WJ + m.group(0)[1:], s)


def text(s):
    """Member-facing text with vendor names, env names and hf ids replaced by product language."""
    if not s or not isinstance(s, str) or not _HINT.search(s): return s
    keep = []   # system-builder: a markdown link target (a cited source's address) is never rewritten: that broke the link
    def _k(m): keep.append(m.group(1)); return f"](wlurl{len(keep) - 1}x)"
    s = _MDURL.sub(_k, s)
    for rx, rep in RULES: s = rx.sub(rep, s)
    return re.sub(r"\]\(wlurl(\d+)x\)", lambda m: f"]({keep[int(m.group(1))]})", s) if keep else s


def obj(o):
    """Same, for a JSON-able value (dict keys are left alone)."""
    if isinstance(o, str): return text(o)
    if isinstance(o, dict): return {k: (v if (k in _URL_KEYS and isinstance(v, str) and v.startswith(("http://", "https://"))) else obj(v)) for k, v in o.items()}
    if isinstance(o, list): return [obj(v) for v in o]
    return o


def json_text(raw):
    """A JSON body: values only (keys and structure untouched); falls back to plain text rules if it isn't JSON."""
    if not raw or not _HINT.search(raw): return raw
    try: return json.dumps(obj(json.loads(raw)), ensure_ascii=False)
    except ValueError: return text(raw)


def legacy_id(jid):
    """'ad-123' (an old hf job shown white-labelled) -> 'hf123'; anything else unchanged."""
    m = re.fullmatch(r"ad-(\d{8,})(\.\w+|_[\w.]+)?", str(jid or ""))
    return f"hf{m.group(1)}{m.group(2) or ''}" if m else jid
