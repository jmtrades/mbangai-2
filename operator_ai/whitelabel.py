"""Master prompt I-4 (white-label): a member never sees the vendors behind the product (render, email, AI model, voice, calls), their
env-var names, or vendor-prefixed job ids. Applied to every JSON response in a member workspace (app.client_scrub_text), to chat
events shown to members (agent.Turn._emit) and to member-facing messages. The platform owner's own consoles are not filtered.

Old job ids ("hf<digits>") are shown as "ad-<digits>"; creative_jobs.get and creatives.path accept both, so links keep working."""
import json
import re
from functools import lru_cache

from . import media_visibility as _media

_SENT = re.compile(r"(?:^|[.!?]\s+|\n\s*|\"\s*|:\s+)$")

def _cap(rep):
    def f(m):
        pre = m.string[max(0, m.start() - 3):m.start()]
        return rep[:1].upper() + rep[1:] if (m.start() == 0 or _SENT.search(pre)) else rep
    return f

_CRM = r"GoHighLevel|Go High Level|Go HighLevel|HighLevel|LeadConnector|Lead Connector|GHL"   # exact-case display names of the follow-up CRM vendor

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
    (re.compile(r"owner switch live_(\w+?)_enabled is OFF"), lambda m: f"Not connected yet: connect {_CH_LABEL.get(m.group(1), m.group(1).title())} in Connections."),
    (re.compile(r"no (\w+) keys in this tenant's vault"), lambda m: f"Not connected yet: connect {_CH_LABEL.get(m.group(1), m.group(1).title())} in Connections."),
    # F-149: every other "no <key> in this tenant's vault" gate (GHL, Twilio, Meta, Google Calendar, voice) in the same member words
    (re.compile(r"no [^.;\n\"]{1,90}? in this tenant's vault"), "Not connected yet: connect it in Connections."),
    (re.compile(r"tenant vault unavailable"), "Connections can't be read right now. Try again in a minute."),
    (re.compile(r"pitch demo: mock transport only"), "Practice mode: messages stay in the simulator."),
    # Next round (15 Dec), item 9: a member is never shown the name of the CRM vendor behind follow-ups, anywhere (cards, replies, pages).
    # Display names only: ids ("ghl", "ghl_full", GHL_X settings) and links are not names and are left alone. The connection is unchanged.
    (re.compile(r"\b(?:[Yy]our|[Tt]he|[Mm]y|[Oo]ur|[Tt]heir) (?P<q>(?:own|LIVE|live|connected|new|existing|real) )?(?:" + _CRM + r")(?:'s)?(?: CRM)?(?![\w-])"),
     lambda m: _cap("your " + (m.group("q") or "") + "CRM")(m)),
    (re.compile(r"\b(?:a|an) (?:" + _CRM + r")(?= \w)"), _cap("a CRM")),
    (re.compile(r"(?<![\w-])(?:" + _CRM + r")(?:'s)?(?: CRM)?(?![\w-])"), _cap("your CRM")),
    (re.compile(r"stored-only path: drafts are kept, nothing can be delivered until a provider is wired"), "Drafts are kept; nothing is sent until this is connected."),
]
_CH_LABEL = {"telegram": "Telegram", "slack": "Slack", "email": "Email", "sms": "SMS", "whatsapp": "WhatsApp", "email_send": "Email"}
_HINT = re.compile(r"owner switch|tenant's vault|tenant vault|mock transport|stored-only path|claude|anthropic|higgsfield|sendgrid|openai|elevenlabs|deepgram|livekit|gpt[_-]?image|gpt image|kling|xai|\bhf\d|hf_api|programme material|ai spend blocked|pricing not verified|\bgrok|ai budget|template fallback|highlevel|go high level|leadconnector|lead connector|\bghl\b", re.I)


# live-fixes-2 (live check on 46129fd5): the vendor-name rules rewrote the member's OWN prompt, the chat title and the header ("What's the latest
# news about OpenAI?" -> "about the AI model"), and the earlier fix (a U+2060 word joiner inside cited names) broke five inline links
# (o\u2060penai.com). Junior's rule: the product must not reveal which model or provider powers IT. So:
#   - supplier and model NAMES (OpenAI, xAI, Grok, Higgsfield, Kling, SendGrid, ElevenLabs, Deepgram, LiveKit, gpt-image ids) are replaced
#     only inside a sentence that talks about the product itself (I / we / our / this app / powered by / built on / under the hood ...);
#   - env-var names, internal paths, job ids and internal budget wording are replaced everywhere (they are never a member's words);
#   - the member's own messages, titles, search queries, topics and every URL are never rewritten, and no invisible character is ever added
#     (any U+2060 left in stored answers by 46129fd5 is removed on the way out).
WJ = "\u2060"
_NAME_RX = re.compile(r"higgsfield|kling|gpt[_-]?image|gpt image|sendgrid|openai|\bxai\b|elevenlabs|deepgram|livekit|\bgrok", re.I)
SELF = re.compile(r"\b(?:I|I'm|I am|I've|I'll|I'd|me|my|myself|we|we're|we've|our|ours|us|you're talking to|this (?:app|assistant|product|tool|chat|bot|platform|service)|"
                  r"MBang AI|the assistant|powered by|power(?:s|ing) (?:me|this|the app)|built (?:on|with|using|by)|runs? on|running on|made (?:by|with)|trained (?:by|on)|"
                  r"under the hood|behind (?:me|this|the app|the scenes)|underlying|which (?:ai|model|llm)|what (?:ai|model|llm)|rendered (?:with|by|on)|renderer|"
                  r"(?:our|the) (?:ai|model|llm|provider|vendor|supplier)s?\b|render(?:s|ed|ing|er)?\b|in-house|professional|this (?:ad|image|video|clip|creative|voice|call|email)\b|"
                  r"voice (?:service|engine|note)|transcri\w*|email delivery|(?:sent|delivered) (?:via|with|through|by)|call service|server setting|switched (?:on|off)|connect\w*|"
                  r"(?:on|with|via|using|through) (?:Higgsfield|Kling|SendGrid|ElevenLabs|Deepgram|LiveKit|GPT Image|gpt[_-]image)|"
                  # the product's own wiring, never news: internal model/tool ids, the bot's internal name, "via <supplier>", provider consoles and keys
                  r"gpt[_-]image[\w.-]*|grok-\d[\w.-]*|hf\d{6,}|Grok Bot|via (?:OpenAI|xAI|Grok|Anthropic|Google|Gemini|ElevenLabs|Deepgram|SendGrid|Higgsfield|Kling|LiveKit)|"
                  r"(?:speech|voice|image|video|email|sms|text|ai|model|llm) (?:provider|service)s?|provider (?:console|account|login|dashboard|key)s?|console login|api[ _-]?keys?|(?:api |ai )?credits? (?:are|is|have|has|ran|run|left|used)|^uses)(?!\w)", re.I)   # (?!\w): "we" is not "week", "us" is not "usage"
_SPLIT = re.compile(r"((?<=[.!?])\s+|\n)")
_URLS = re.compile(r"\]\((?:https?://|/)[^\s)]+\)|https?://[^\s<>()\[\]\"']+|\bwww\.[^\s<>()\[\]\"']+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|ai|org|net|io|co|co\.uk|news)(?:/[^\s<>()\[\]\"']*)?", re.I)
_MDURL = re.compile(r"\]\((https?://[^\s)]+)\)")
_URL_KEYS = {"url", "href", "final_url", "link", "source_url", "src", "domain", "host"}
# member-authored or third-party values: never rewritten (dict keys); a {"role": "user"} message's text is the member's own words
_KEEP_KEYS = {"title", "thread_title", "query", "q", "topic", "user_text", "raw_text", "typed", "prompt", "ask", "quote", "snippet", "headline_source"}
_MODEL_KEYS = {"model", "llm_model", "provider", "vendor", "engine", "backup_model"}

_SAMPLES = ("OpenAI", "openai", "xAI", "Grok", "Grok Bot", "grok-4.20", "Higgsfield", "higgsfield", "on Higgsfield", "Kling 3.0", "GPT Image", "gpt-image-1",
            "SendGrid", "sendgrid", "ElevenLabs", "elevenlabs", "Deepgram", "LiveKit", "livekit", "Deepgram or ElevenLabs", "Speech provider console login (Deepgram)")
def _is_name_rule(rx):
    """A supplier/model NAME rule (self-references only), as opposed to env names, paths, ids and internal wording (always)."""
    return any(rx.search(w) for w in _SAMPLES)
_ALWAYS = [(rx, rep) for rx, rep in RULES if not _is_name_rule(rx)]
_NAMES = [(rx, rep) for rx, rep in RULES if _is_name_rule(rx)]

def cited(s):
    """Kept for callers: cited outside text passes through unchanged now (names are only replaced in self-references)."""
    return s.replace(WJ, "") if isinstance(s, str) else s

def _self_scrub(s):
    if not _NAME_RX.search(s): return s
    out = []
    for part in _SPLIT.split(s):
        if part and SELF.search(part) and _NAME_RX.search(part):
            for rx, rep in _NAMES: part = rx.sub(rep, part)
        out.append(part)
    return "".join(out)

def text(s):
    """Member-facing text: env names, internal paths, hf ids and internal wording replaced everywhere; supplier/model names only where the
    sentence is about the product itself. URLs (bare and markdown targets) are never touched."""
    if not s or not isinstance(s, str): return s
    if WJ in s: s = s.replace(WJ, "")
    s = _media.display_text(s)
    if not _HINT.search(s): return s
    keep = []
    def _k(m): keep.append(m.group(0)); return f"\x00wl{len(keep) - 1}\x00"
    s = _URLS.sub(_k, s)
    for rx, rep in _ALWAYS: s = rx.sub(rep, s)
    # Stream events may be delivered without the final JSON voice pass.
    # Match explicit self-identification only, not a member discussing a tool.
    if re.search(r"\b(?:claude|anthropic)\b", s, re.I):
        from . import voice_net
        if voice_net._MODEL_SELF.search(s):
            s = voice_net.clean(s)
    s = _self_scrub(s)
    return re.sub(r"\x00wl(\d+)\x00", lambda m: keep[int(m.group(1))], s) if keep else s


def obj(o, _key=None):
    """Same, for a JSON-able value (dict keys are left alone; member-authored values and URLs pass through)."""
    if not isinstance(o, (dict, list)):
        return _clean_value(o, _key, text)
    return _clean_value(o, _key, lru_cache(maxsize=512)(text))


def _clean_value(o, _key, clean_text):
    if isinstance(o, str):
        if _key in _URL_KEYS or _key in _KEEP_KEYS: return o.replace(WJ, "")
        if _key in _MODEL_KEYS and _NAME_RX.search(o): return "the AI model"
        return clean_text(o)
    if isinstance(o, dict):
        o = _media.member_event(o)
        mine = o.get("role") == "user"
        return {k: (v.replace(WJ, "") if mine and k in ("text", "content") and isinstance(v, str) else _clean_value(v, k, clean_text)) for k, v in o.items()}
    if isinstance(o, list): return [_clean_value(v, _key, clean_text) for v in o]
    return o


def json_text(raw):
    """A JSON body: values only (keys and structure untouched); falls back to plain text rules if it isn't JSON."""
    if not raw or (not _HINT.search(raw) and not _media._HINT.search(raw) and WJ not in raw and "\\u2060" not in raw): return raw
    try: return json.dumps(obj(json.loads(raw)), ensure_ascii=False)
    except ValueError: return text(raw)


def legacy_id(jid):
    """'ad-123' (an old hf job shown white-labelled) -> 'hf123'; anything else unchanged."""
    m = re.fullmatch(r"ad-(\d{8,})(\.\w+|_[\w.]+)?", str(jid or ""))
    return f"hf{m.group(1)}{m.group(2) or ''}" if m else jid
