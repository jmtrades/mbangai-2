"""Audit of 596beae5, blocker 3: approval cards addressed to placeholders.

The queue held "Onboarding message" to "[client name]" and to "[your email]", Outreach to "[gym owner first name]", a job post
addressed to its own title, and executor cards with recipient "". A send can only be approved when it names who it goes to.

  placeholder(r)  -> "[client name]", "{first_name}", "<email>", "", "recipient", "TBC"...: never a recipient.
  real(r, meta)   -> an email address, a phone number, an @handle, a contact / lead id, or the name of a stored lead or contact.
  is_send(row)    -> the item goes to a person (prospect-facing, a message kind, a person channel), as opposed to an internal
                     change, a report for the owner, or a post the member publishes themselves.
  problem(row)    -> "needs a recipient" for a send without a real recipient, else None.

db.enqueue never queues a send whose recipient is a placeholder (the caller keeps the draft and says who it still needs);
POST /api/queue/{id}/decide refuses to approve one that needs a recipient (409); GET /api/queue marks it so the card says
"needs a recipient" and Approve is disabled."""
import re

NEEDS = "needs a recipient"
REFUSAL = ("This draft needs a recipient before it can be approved: it isn't addressed to a real person yet. "
           "Tell me who it is for (their email, phone or the lead's name) and I'll queue it properly. Nothing was sent.")

_BRACKETS = re.compile(r"[\[\]{}<>]|\(\s*(?:name|email|recipient|client|first name)\b", re.I)
_GENERIC = re.compile(r"^\s*(?:the\s+|your\s+|a\s+|an\s+|my\s+)?(?:recipient|client(?:'s)?(?: name)?|customer(?: name)?|prospect(?: name)?|lead(?: name)?|contact(?: name)?|first[ _-]?name|full[ _-]?name|"
                      r"name|their name|email|e-mail|email address|phone|phone number|number|address|someone|somebody|anyone|everyone|person|member|patient(?: name)?|"
                      r"tbc|tbd|todo|to do|n/?a|none|null|unknown|unset|not set|to set|placeholder|x+|\?+|-+)\s*$", re.I)
EMAIL = re.compile(r"^[^@\s<>\[\]{}]+@[^@\s<>\[\]{}]+\.[a-z]{2,24}$", re.I)
PHONE = re.compile(r"^\+?[\d\s().-]{7,20}$")
HANDLE = re.compile(r"^@[A-Za-z0-9._]{2,40}$")
ID = re.compile(r"^(?:(?:contact|lead|student|deal|user|cus|sub)[:_-])?[A-Za-z0-9_-]{6,64}$")
PERSON_CHANNELS = {"email", "sms", "text", "instagram", "instagram_dm", "dm", "linkedin", "whatsapp", "telegram", "messenger", "facebook", "phone", "voice", "call"}
MESSAGE_KIND = re.compile(r"\b(?:outreach|opener|pitch|onboarding message|retention message|follow-?up|reply|dm|e-?mail|sms|text message|message|invite|reminder|nurture|check-?in)\b", re.I)
NOT_A_SEND = re.compile(r"-change$|^client report$|^report$|publish|^brain-|^goal-|^flow-|^meta-|^calendar-|job (?:post|ad)|^post$|social post|scheduled post|ad copy|^booking$", re.I)
PAYLOAD_KEYS = ("to", "email", "phone", "contact_id", "contact_ids", "contact", "recipient", "recipients", "attendee", "attendees", "invitee")


_NAME_ADDR = re.compile(r"^[^<>\[\]{}]{0,80}<([^<>\s]+@[^<>\s]+\.[a-z]{2,24})>$", re.I)   # "Jane Smith <jane@example.com>"

def placeholder(r):
    s = str(r if r is not None else "").strip()
    if _NAME_ADDR.match(s): return False
    return (not s) or bool(_BRACKETS.search(s)) or bool(_GENERIC.match(s))


def _stored_contact(name):
    """True when the name is a lead / student / contact this workspace has on record."""
    n = str(name or "").strip()
    if len(n) < 2: return False
    try:
        from . import db
        for sql in ("SELECT 1 FROM leads WHERE lower(name)=lower(?) OR lower(email)=lower(?) LIMIT 1", "SELECT 1 FROM students WHERE lower(name)=lower(?) OR lower(email)=lower(?) LIMIT 1",
                    "SELECT 1 FROM crm_contacts WHERE lower(name)=lower(?) OR lower(email)=lower(?) OR id=? LIMIT 1", "SELECT 1 FROM clients WHERE lower(name)=lower(?) LIMIT 1",
                    "SELECT 1 FROM users WHERE lower(username)=lower(?) OR lower(display)=lower(?) LIMIT 1"):
            try:
                if db.q(sql, (n,) * sql.count("?"), one=True): return True
            except Exception: continue
    except Exception: pass
    return False


def invalid_name(value):
    s = str(value or "").strip()
    if EMAIL.fullmatch(s) or PHONE.fullmatch(s) or HANDLE.fullmatch(s): return False
    return bool(not s or s[0] in "'\"‘“" or "?" in s or len(s.split())>5
                or re.match(r"(?i)^(?:are you|is your|do you|can you|would you|how to|new lead(?:$|:))",s))


def real(r, meta=None):
    if (meta or {}).get("needs_recipient"): return False
    meta = meta or {}
    if any(meta.get(k) not in (None, "", 0) and not placeholder(meta.get(k)) for k in ("lead_id", "contact_id", "student_id", "registrant_id", "to_email")):
        return True   # the row carries the id / address of who it is for, whatever the display label says
    s = str(r if r is not None else "").strip()
    if placeholder(s): return False
    parts = [p.strip() for p in re.split(r"[,;]", s) if p.strip()]
    if parts and all(EMAIL.match(p) or PHONE.match(p) or HANDLE.match(p) for p in parts): return True
    m = re.search(r"<([^<>\s]+@[^<>\s]+)>", s)
    if m and EMAIL.match(m.group(1)): return True
    if " " not in s and re.search(r"\d", s) and ID.match(s): return True
    return _stored_contact(s)


def is_send(row):
    """Does this queue item go to a person?"""
    meta = row.get("meta") or {}
    if isinstance(meta, str):
        try:
            import json; meta = json.loads(meta or "{}")
        except Exception: meta = {}
    kind = str(row.get("kind") or ""); ch = str(row.get("channel") or "").lower()
    if kind.startswith("ex-"): return bool(meta.get("needs_person"))   # executor cards say so themselves (exec_hub.propose)
    if NOT_A_SEND.search(kind): return False
    if meta.get("report") and not meta.get("prospect_facing"): return False
    if meta.get("prospect_facing") or meta.get("opener"): return True
    return bool(MESSAGE_KIND.search(kind)) and (ch in PERSON_CHANNELS or not ch)


def problem(row):
    meta = row.get("meta") or {}
    if isinstance(meta, str):
        try:
            import json; meta = json.loads(meta or "{}")
        except Exception: meta = {}
    if not is_send(row): return None
    if meta.get("needs_recipient"): return NEEDS
    # a named person or a short id the workspace typed is a recipient; only a placeholder / nobody is refused (the same rule db.enqueue applies)
    if real(row.get("recipient"), meta): return None
    return NEEDS if placeholder(row.get("recipient")) or sentence(row.get("recipient")) else None   # v5 P2-1: "Are you an accounting firm" is an opener, not a person


_OPENER = re.compile(r"(?i)^\W*(?:are|is|do|does|did|can|could|would|will|have|has|what|why|how|who|when|where|quick question|hi|hey|hello|re:)\b")
NOBODY = "No recipient yet"

def sentence(r):
    s = str(r or "").strip()
    return "?" in s or bool(_OPENER.match(s) and len(s.split()) > 2)

def label(row):
    """v5 P2-1: who a card says it is for: an address or a name, or 'No recipient yet'. Never a subject line or an opener."""
    meta = row.get("meta") or {}
    if isinstance(meta, str):
        try:
            import json; meta = json.loads(meta or "{}")
        except Exception: meta = {}
    for k in ("to_email", "email", "to"):
        v = str(meta.get(k) or "").strip()
        if EMAIL.fullmatch(v): return v
    s = re.sub(r"^['\"\u2018\u201c]+|['\"\u2019\u201d]+$", "", str(row.get("recipient") or "").strip())
    if real(s, {k: v for k, v in meta.items() if k == "needs_recipient"}): return s
    send = is_send(row)
    if not s or placeholder(s): return NOBODY if send or not s else s
    if sentence(s) or (send and invalid_name(s)): return NOBODY
    return s


def of_payload(payload):
    """(has_person_field, recipient text) for an executor-hub payload: who the op is addressed to, when it is addressed to anyone."""
    p = payload if isinstance(payload, dict) else {}
    keys = [k for k in PAYLOAD_KEYS if k in p]
    vals = []
    for k in keys:
        v = p.get(k)
        for x in (v if isinstance(v, (list, tuple)) else [v]):
            if isinstance(x, dict): x = x.get("email") or x.get("id") or x.get("phone") or x.get("name")
            if x not in (None, ""): vals.append(str(x).strip())
    return bool(keys), ", ".join(vals)[:120]
