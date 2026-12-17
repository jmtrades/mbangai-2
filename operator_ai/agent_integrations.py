"""K-8 (round on 0811935b): every integration that has a card on the Connections page is reachable from chat.

A message that names an integration ("add a page to my Notion", "make a £50 Square payment link", "add x@y to my Mailchimp list")
is routed here before the generic words (so "Square payment link" is Square's, not Stripe's). Each intent maps to one of that
area's own ops and goes through hub.propose, so the gate, the approval card (R1) and practice/live labelling are the hub's, unchanged.
 - not connected: that area's Connect card and one honest sentence; nothing runs;
 - an op needs an id (audience, base, board, workspace...): taken from the area's own read op (the only one, or the one named in
   the message), otherwise the choices are shown and the owner is asked; nothing is guessed;
 - named but no intent matched: the area's card plus what it can do here. Never "I can't" about an integration that has a card.
Writing requests that merely mention a platform ("write me a LinkedIn post", "I tried to open Canva, so write captions") are left alone."""
import json, re, time
from . import exec_hub as hub

# Order matters: the more specific name first (Pinterest Ads before Pinterest, Outlook calendar before Outlook mail).
NAMES = [
    ("pinterest_ads", r"pinterest ads?"), ("pinterest", r"pinterest"),
    ("linkedin_ads", r"linked ?in ads?"), ("linkedin", r"linked ?in"),
    ("microsoft_calendar", r"outlook calendar|(?:microsoft|office) ?365 calendar|m365 calendar|microsoft calendar|outlook\b(?=.{0,40}\b(?:calendar|diary|meetings?|events?)\b)"),
    ("microsoft_files", r"one ?drive|sharepoint"),
    ("microsoft_teams", r"microsoft teams|ms teams|(?:in|on|to) teams(?= channel| chat|\s*$|[.?!,:])"),
    ("microsoft_mail", r"outlook(?: mail| email| inbox)?|(?:microsoft|office) ?365 (?:mail|email|inbox)"),
    ("notion", r"notion"), ("airtable", r"air ?table"), ("clickup", r"click ?up"), ("asana", r"asana"),
    ("monday", r"monday\.com|monday (?:boards?|items?|workspace|account)"),
    ("dropbox", r"drop ?box"), ("mailchimp", r"mail ?chimp"), ("klaviyo", r"klaviyo"),
    ("kit", r"convert ?kit|kit\.com|kit (?:subscribers?|tags?|broadcasts?|account|list|sequences?|forms?)|(?:in|to|into|on|from) (?:my )?kit(?= list| account|(?: [\w-]+){0,3} sequences?\b|\s*$|[.?!,])"),
    ("typeform", r"type ?form"), ("close", r"close\.com|close\.io|close crm"), ("salesforce", r"sales ?force|sfdc"),
    ("ghl_full", r"high ?level|gohighlevel|go high level|ghl"),   # t941u: tasks/notes/deal moves via the general path (its own tools keep add/enrol/pipeline)
    ("pipedrive", r"pipe ?drive"), ("keap", r"keap|infusionsoft"), ("activecampaign", r"active ?campaign"),
    ("clickfunnels", r"click ?funnels?"), ("community_discord", r"discord"),
    ("paypal_pay", r"pay ?pal"),
    ("square_pay", r"square(?= (?:payment|checkout|invoice|link|account|customer|refund|pay|up)\b)|(?:in|on|with|via|through|from|using) (?:my )?square\b"),
    ("quickbooks", r"quick ?books|qbo"), ("xero", r"xero"), ("whop", r"whop"), ("canva", r"canva"), ("vimeo", r"vimeo"),
    ("tiktok_content", r"tik ?tok (?:account|videos?|posts?|profile|inbox|drafts?)|(?:to|on) (?:my )?tik ?tok\b(?! ads?)"),
    ("figma", r"figma"),
]
_NAMES = [(a, re.compile(rf"\b(?:{w})", re.I)) for a, w in NAMES]

def named_area(t):
    """The integration the message names, or None."""
    hub.load_areas()
    for aid, rx in _NAMES:
        if aid in hub.AREAS and rx.search(t or ""): return aid
    return None

# ------------------------------------------------------------------ text helpers
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_Q = re.compile(r"[\"“]([^\"”]{2,160})[\"”]|‘([^’]{2,160})’|(?:^|[\s(:])'([^']{2,160})'(?=$|[\s.,!?):])")
_CALLED = re.compile(r"\b(?:called|named|titled)\s+(.+?)(?=\s+(?:to|in|on|into|for|under|with|at)\b|[.?!,]|$)", re.I)
_MONEY = re.compile(r"([£$€])\s?(\d{1,6}(?:[.,]\d{1,2})?)|(\d{1,6}(?:\.\d{1,2})?)\s?(gbp|usd|eur|pounds?|quid|dollars?|euros?)\b", re.I)
_CUR = {"£": "GBP", "$": "USD", "€": "EUR", "gbp": "GBP", "usd": "USD", "eur": "EUR", "pound": "GBP", "pounds": "GBP", "quid": "GBP",
        "dollar": "USD", "dollars": "USD", "euro": "EUR", "euros": "EUR"}
READ = re.compile(r"\b(?:list|show|see|view|pull|get|read|check|what(?:'s| is| are)?|which|how many|find|search|look ?up|any)\b", re.I)
WRITING = re.compile(r"\b(?:write|draft|rewrite|caption|captions|ideas?|script|copy(?:writing)?|hooks?|improve|tips|advice|strategy|plan|"
                     r"how (?:do|can|should|to)|why|should i|is it worth|vs\.?|versus|compare|best way|teach|explain)\b", re.I)
ACTION = re.compile(r"\b(?:add|create|make|put|send|post|publish|sync|push|update|log|list|show|pull|read|check|get|find|search|upload|share|"
                    r"export|import|move|pause|stop|cancel|invoice|charge|bill|subscribe|tag|book|schedule|open up|set up|"
                    r"assign|complete|mark|change|rename|edit|note|task|remind|set|enrol|enroll|draft|archive|close|win|lose|build|start|"
                    r"trigger|resume|untag|queue|switch|turn on|remove|enable|disable|go live|invite)\b", re.I)

def quoted(t):
    m = _Q.search(t or "")
    if m: return next(g for g in m.groups() if g).strip()
    m = _CALLED.search(t or "")
    return m.group(1).strip(" '\"") if m else ""

def money(t):
    m = _MONEY.search(t or "")
    if not m: return None, None
    if m.group(1): return float(m.group(2).replace(",", ".")), _CUR[m.group(1)]
    return float(m.group(3)), _CUR.get(m.group(4).lower(), "USD")

def after_colon(t):
    m = re.search(r":\s*(.{3,})$", t or "", re.S)
    return m.group(1).strip() if m else ""

def hex32(t):
    m = re.search(r"([0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12})(?![0-9a-f])", (t or "").lower())
    return m.group(1).replace("-", "") if m else ""

class Ask(Exception):
    """The op needs something only the owner can say (a page link, a table name). Shown as a question; nothing runs."""
    def __init__(self, q, rows=None, cols=None, title="", slot=""): super().__init__(q); self.rows, self.cols, self.title, self.slot = rows, cols, title, slot

# id resolution from the area's own read op: the only row, or the row named in the message
def resolve(turn, user, aid, op, rows_key, what, idk="id", namek="name", payload=None):
    a = hub.propose(aid, op, payload or {}, user, turn.tid)
    if a["status"] != "done": raise Ask((a.get("error") or {}).get("message") or f"I couldn't read your {what}s just now.")
    rows = a["result"].get(rows_key) or []
    if len(rows) == 1: return rows[0]
    low = (turn.user_text or "").lower()
    hit = [r for r in rows if str(r.get(namek) or "").strip() and str(r.get(namek)).lower() in low]
    if len(hit) == 1: return hit[0]
    if not rows: raise Ask(f"You don't have any {what}s there yet. Create one first, then ask again.")
    raise Ask(f"Which {what}? Say it again with the {what}'s name, for example \"…to {rows[0].get(namek)}\".",
              rows=[{"name": r.get(namek), "id": r.get(idk)} for r in rows[:20]], cols=[["name", what.capitalize()], ["id", "Id"]], title=f"Your {what}s")

# ------------------------------------------------------------------ intents: (regex, op, builder(turn, user) -> payload)
def _title(turn, what):
    t = quoted(turn.user_text)
    if not t: raise Ask(f"What should the {what} be called? Put the name in quotes, e.g. 'Add a {what} called \"Launch plan\"'.", slot="title")
    return t

def _email(turn):
    m = EMAIL.search(turn.user_text or "")
    if not m: raise Ask("Which email address? Include it in the message.")
    return m.group(0)

def b_notion_page(turn, user):
    title = _title(turn, "page"); t = turn.user_text
    pid = hex32(t)
    if not pid: raise Ask("Which Notion page should it go under? Paste that page's link (in Notion: Share → Copy link). Notion only lets me write to pages you shared with MBang AI.")
    key = "database_id" if re.search(r"\b(?:database|table|row|entry)\b", t, re.I) else "page_id"
    return {"title": title, key: pid, "text": after_colon(t) if ":" in t else ""}

def b_notion_query(turn, user):
    did = hex32(turn.user_text)
    if not did: raise Ask("Which Notion database? Paste its link (Share → Copy link).")
    return {"database_id": did, "limit": 25}

# live b03ed11a: reads of the member's own Notion / Airtable. Chat could add to both but not look in either ("what's in my Notion?").
_OWN = r".{0,80}?(?:\b(?:my|our)\s+(?:[\w-]+\s+){0,2}?%s\b|\b(?:in|inside|from)\s+(?:the\s+)?%s\b)"
_GENERIC = re.compile(r"^(?:(?:all|any|every|the|my|our|me|some|what(?:'s| is)?|which|connected|notion|air ?table|workspace|pages?|docs?|notes?|"
                      r"things?|stuff|everything|anything|titles?|list|rows?|records?|entries|tables?|bases?|data|leads?|contacts?|clients?|customers?|people|of|in|are|is|there|their|them|it)\b[\s,.?!]*)*$", re.I)

def _find_words(t, name):
    """The words being looked for: 'search my Notion for pages about webinar and list their titles' -> webinar. '' when the ask is
    for everything ('what pages are in my Notion?')."""
    m = _Q.search(t or "")
    if m: return next(g for g in m.groups() if g).strip()
    t = re.split(r"(?<=[.?!])\s+", (t or "").strip())[0]   # the ask itself, not an answer joined on after it
    tail = r"(?:\s+(?:and|then)\s+(?:list|show|give|tell|read|send|summari[sz]e)\b.*)?[\s.?!]*$"
    m = re.search(r"\b(?:for|about|called|named|titled|mentioning)\s+(?:(?:any|the|all|my)\s+)?(?:(?:pages?|docs?|notes?|rows?|records?|entries)\s+(?:about|on|called|named|for|mentioning|with)\s+)?(.+?)" + tail, t, re.I) \
        or re.search(rf"\b(?:find|search|look ?up|pull|get|fetch|grab|read|open|summari[sz]e|recap|show(?:\s+me)?|see)\s+(?:me\s+)?(.+?)\s+(?:in|from|inside)\s+(?:(?:my|our|the)\s+)?(?:connected\s+)?(?:{name})\b", t, re.I)
    q = (m.group(1) if m else "").strip(" \"'.?!")
    q = re.sub(rf"\s+(?:in|from|inside)\s+(?:(?:my|our|the)\s+)?(?:connected\s+)?(?:{name})\b.*$", "", q, flags=re.I)
    q = re.sub(r"^(?:the|a|an|my|our|any|all)\s+", "", q, flags=re.I).strip()
    return "" if _GENERIC.match(q) or re.search(rf"\b(?:{name})\b", q, re.I) else q[:120]

# 8 Dec: "pull the launch plan from my Notion" and "summarise my Notion page about X" read the page itself. They used to list titles
# (pull) or fall to a clarifying question (summarise: "plan" and "summarise" read as a writing request).
SUMMARISE = re.compile(r"\b(?:summari[sz]e|summary|sum up|recap|key points|main points|tl;?dr|run me through|walk me through)\b", re.I)
_OPEN = re.compile(r"\b(?:pull|read|open|fetch|grab|get|bring up|what does|what do)\b", re.I)
_LISTING = re.compile(r"\b(?:titles?|list|how many|which pages|what pages|pages about|search)\b", re.I)

_CHANGES = re.compile(r"\b(?:add|create|write|draft|rewrite|append|update|edit|rename|delete|remove|move|archive)\b", re.I)

def b_notion_read(turn, user):
    t = turn.user_text
    return {"query": _find_words(t, "notion"), "mode": "summary" if SUMMARISE.search(t or "") else "full", "limit": 25}

def _notion_reads_a_page(t):
    """The ask is for what one named page SAYS (not for a list of titles), in the member's own Notion."""
    t = t or ""
    if not re.search(_OWN % ("notion", "notion"), t, re.I | re.S) or _CHANGES.search(t): return False
    if not (SUMMARISE.search(t) or (_OPEN.search(t) and not _LISTING.search(t))): return False
    return bool(_find_words(t, "notion"))

def b_notion_search(turn, user):
    return {"query": _find_words(turn.user_text, "notion"), "limit": 25}

def _table_of(t):
    m = re.search(r"\b(?:table|sheet)\s+[\"'“‘]?([\w][\w &'-]{0,60}?)[\"'”’]?(?=\s+(?:in|on|of|at|for|from)\b|[.?!,]|$)", t or "", re.I)
    if not m or re.match(r"(?:in|on|of|at|for|from|is|are)\b", m.group(1), re.I): m = re.search(r"\b(?:the|my|our)\s+[\"'“‘]?([\w][\w &-]{0,40}?)[\"'”’]?\s+(?:table|sheet)\b", t or "", re.I)   # "to the Leads table"
    return m.group(1).strip() if m else ""

def b_airtable_read(turn, user):
    """(op, payload): the bases, the tables of a base, or the rows of a table (optionally only those holding some words). Reads only."""
    t = turn.user_text or ""
    rowsy = re.search(r"\b(?:rows?|records?|entries|leads?|contacts?|clients?|customers?|people)\b", t, re.I)
    table = _table_of(t)
    if table.lower() in ("which", "what", "any", "the", "a", "each", "every"): table = ""
    q = _find_words(re.sub(r"\b(?:the|my|our)\s+[\w &-]{1,40}?\s+(?:table|sheet)\b|\b(?:table|sheet)\s+[\w&'-]+", " ", t, flags=re.I) if table else t, "air ?table")
    if re.search(r"\bbases\b", t, re.I) and not (table or rowsy or q): return "list_bases", {}
    base = resolve(turn, user, "airtable", "list_bases", "bases", "base")
    if not table:
        if not (rowsy or q): return "list_tables", {"base_id": base["id"]}
        table = resolve(turn, user, "airtable", "list_tables", "tables", "table", payload={"base_id": base["id"]})["name"]
    return "list_records", {"base_id": base["id"], "table": table, "search": q, "limit": 25}

def b_airtable_row(turn, user):
    base = resolve(turn, user, "airtable", "list_bases", "bases", "base")
    m = re.search(r"\b(?:table|sheet)\s+[\"'“‘]?([\w][\w &'-]{0,60}?)[\"'”’]?(?=\s+(?:in|on|of|at)\b|[.?!,]|$)", turn.user_text or "", re.I)
    if not m: m = re.search(r"\b(?:the|my|our)\s+[\"'“‘]?([\w][\w &-]{0,40}?)[\"'”’]?\s+(?:table|sheet)\b", turn.user_text or "", re.I)   # "to the Leads table"
    if not m: raise Ask(f"Which table in {base['name']}? Say 'add … to table Leads'.", slot="table")
    return {"base_id": base["id"], "table": m.group(1).strip(), "fields": {"Name": _title(turn, "row")}}

def b_asana_task(turn, user):
    ws = resolve(turn, user, "asana", "list_workspaces", "workspaces", "workspace", idk="gid")
    return {"workspace_id": ws["gid"], "name": _title(turn, "task")}

def b_clickup_task(turn, user):
    m = re.search(r"/li/(\d+)|/l/(?:li/)?(\d+)|\blist(?: id)?\s+(\d{4,})", turn.user_text or "", re.I)
    if m: return {"list_id": next(g for g in m.groups() if g), "name": _title(turn, "task")}
    lst = resolve(turn, user, "clickup", "list_lists", "lists", "list")   # t1035u: the list by name (or the only one), never a pasted link
    return {"list_id": lst["id"], "name": _title(turn, "task")}

def b_monday_item(turn, user):
    b = resolve(turn, user, "monday", "list_boards", "boards", "board")
    return {"board_id": b["id"], "name": _title(turn, "item")}

def b_mailchimp_member(turn, user):
    au = resolve(turn, user, "mailchimp", "list_audiences", "audiences", "audience")
    return {"email": _email(turn), "list_id": au["id"], "consent": bool(re.search(r"\b(?:opted in|signed up|consented|gave consent)\b", turn.user_text, re.I))}

def b_klaviyo(turn, user):
    if re.search(r"\b(?:opted in|signed up|consented|gave consent)\b", turn.user_text, re.I):
        li = resolve(turn, user, "klaviyo", "list_lists", "lists", "list")
        return ("subscribe", {"email": _email(turn), "list_id": li["id"], "consent": True})
    return ("upsert_profile", {"email": _email(turn)})

def b_kit(turn, user):
    nm = re.search(r"\b(?:first name|name)\s+(?:is\s+)?([A-Z][a-z]+)", turn.user_text or "")
    return {"email": _email(turn), **({"first_name": nm.group(1)} if nm else {})}

def b_typeform_responses(turn, user):
    f = resolve(turn, user, "typeform", "list_forms", "forms", "form", namek="title")
    return {"form_id": f["id"], "limit": 25}

def b_close_lead(turn, user): return {"name": _title(turn, "lead")}
def b_close_find(turn, user): return {"query": quoted(turn.user_text) or ""}

def b_sf_query(turn, user):
    t = turn.user_text or ""
    obj = next((o for o, w in (("Opportunity", r"opportunit|deals?"), ("Contact", r"contacts?"), ("Account", r"accounts?"), ("Lead", r"leads?"))
                if re.search(rf"\b(?:{w})", t, re.I)), "Lead")
    fields = {"Opportunity": "Id, Name, StageName, Amount", "Contact": "Id, Name, Email", "Account": "Id, Name", "Lead": "Id, Name, Company, Status"}[obj]
    return {"soql": f"SELECT {fields} FROM {obj} ORDER BY LastModifiedDate DESC LIMIT 20"}

def b_sf_lead(turn, user):
    name = _title(turn, "lead"); parts = name.split()
    f = {"LastName": parts[-1], "Company": quoted(re.sub(re.escape(name), "", turn.user_text or "", count=1)) or name}
    if len(parts) > 1: f["FirstName"] = " ".join(parts[:-1])
    m = EMAIL.search(turn.user_text or "")
    if m: f["Email"] = m.group(0)
    return {"object": "Lead", "fields": f}

def b_pd_create(turn, user):
    t = turn.user_text or ""
    if re.search(r"\b(?:person|contact)\b", t, re.I):
        p = {"kind": "person", "name": _title(turn, "person")}
        m = EMAIL.search(t)
        if m: p["email"] = m.group(0)
        return p
    if re.search(r"\b(?:organi[sz]ation|company|org)\b", t, re.I): return {"kind": "organization", "name": _title(turn, "organisation")}
    p = {"kind": "deal", "title": _title(turn, "deal")}
    v, cur = money(t)
    if v is not None: p.update(value=v, currency=cur)
    return p

def b_pd_find(turn, user):
    term = quoted(turn.user_text) or (EMAIL.search(turn.user_text or "") or [None])[0]
    if not term: raise Ask("What should I search Pipedrive for? Put a name in quotes.")
    return {"term": term}

def b_email_only(turn, user): return {"email": _email(turn)}

def b_discord_post(turn, user):
    text = after_colon(turn.user_text) or quoted(turn.user_text)
    if not text: raise Ask("What should the Discord message say? Put it after a colon, e.g. 'post to #general on Discord: Live Q&A at 6pm'.")
    ch = resolve(turn, user, "community_discord", "list_channels", "channels", "channel")
    return {"channel_id": ch["id"], "content": text}

def b_board(turn, user): return {"name": _title(turn, "board")}

def b_campaign_pause(aid, rows_key):
    def b(turn, user):
        c = resolve(turn, user, aid, "list_campaigns", rows_key, "campaign")
        return {"campaign_id": c["id"]}
    return b

def b_linkedin_post(turn, user):
    text = after_colon(turn.user_text) or quoted(turn.user_text)
    if not text: raise Ask("What should the LinkedIn post say? Put the text after a colon, e.g. 'post this to my LinkedIn: …'. If you want me to write it first, say 'write a LinkedIn post about …'.")
    return {"text": text}

def b_pay_link(currency_default):
    def b(turn, user):
        v, cur = money(turn.user_text)
        if v is None: raise Ask("For how much? Say the amount, e.g. '£50'.")
        return {"amount": v, "currency": cur or currency_default, "name": quoted(turn.user_text) or "Payment", "description": quoted(turn.user_text) or ""}
    return b

def b_named_contact(turn, user):
    p = {"name": _title(turn, "customer")}
    m = EMAIL.search(turn.user_text or "")
    if m: p["email"] = m.group(0)
    return p

def b_canva_design(turn, user): return {"title": _title(turn, "design"), "type": "presentation" if re.search(r"\b(?:presentation|slides?|deck)\b", turn.user_text, re.I) else "doc"}

def b_figma(turn, user):
    m = re.search(r"figma\.com/(?:file|design|proto)/([A-Za-z0-9]{10,})", turn.user_text or "")
    if not m: raise Ask("Which Figma file? Paste its link.")
    return {"file_key": m.group(1)}

def b_dropbox_share(turn, user):
    m = re.search(r"(/[\w ./-]+\.\w{1,6})", turn.user_text or "")
    if not m: raise Ask("Which Dropbox file? Give its path, e.g. /Clients/proposal.pdf.")
    return {"path": m.group(1).strip()}

def b_ms_draft(turn, user):
    to = EMAIL.findall(turn.user_text or "")
    if not to: raise Ask("Who is the Outlook email to? Include their email address.")
    m = re.search(r"\babout\s+(.+?)(?:[.?!]|$)", turn.user_text or "", re.I)
    subj = quoted(turn.user_text) or (m.group(1).strip() if m else "")
    if not subj: raise Ask("What's the subject? Say 'about …' or put it in quotes.")
    return {"to": to, "subject": subj[:200], "body": after_colon(turn.user_text)}

def b_teams_post(turn, user):
    t = turn.user_text or ""
    m = re.search(r"teams\.microsoft\.com/l/channel/([^/\s]+)/[^?\s]*\?[^\s]*groupId=([0-9a-f-]{36})", t, re.I)
    if not m: raise Ask("Which Teams channel? Paste the channel's link (in Teams: … next to the channel → Get link to channel).")
    import urllib.parse
    text = after_colon(re.sub(r"https?://\S+", "", t)) or quoted(t)
    if not text: raise Ask("What should the Teams message say? Put it after a colon.")
    return {"team_id": m.group(2), "channel_id": urllib.parse.unquote(m.group(1)), "text": text}

def b_onedrive_upload(turn, user):
    body = after_colon(turn.user_text)
    if not body: raise Ask("What should the file contain? Put the text after a colon, e.g. 'save to my OneDrive as notes.txt: …'.")
    m = re.search(r"\bas\s+([\w -]{1,60}\.(?:txt|md|csv))\b", turn.user_text or "", re.I)
    return {"path": f"MBang AI/{(m.group(1) if m else 'note.txt').strip()}", "content": body}

def b_none(turn, user): return {}

# t945 (c): campaign budgets (spend: always a tap), Typeform forms, Whop products and membership cancels
def b_ads_budget(aid, key, was_key, with_currency=False):
    def b(turn, user):
        v, cur = money(turn.user_text)
        if v is None:
            m = re.search(r"\b(?:to|at|of)\s+(\d{1,6}(?:\.\d{1,2})?)\b", turn.user_text or "")
            v = float(m.group(1)) if m else None
        if v is None: raise Ask("What should the new daily budget be? Say the amount, e.g. '£20 a day'.")
        c = resolve(turn, user, aid, "list_campaigns", "campaigns", "campaign")
        return {"campaign_id": c["id"], key: v, **({"was": c.get(was_key)} if c.get(was_key) not in (None, "") else {}), **({"currency": cur} if with_currency and cur else {})}
    return b

def b_typeform_form(turn, user):
    from .areas import typeform as _tf
    title = _title(turn, "form"); rest = after_colon(turn.user_text)
    names = [x.strip() for x in re.split(r",|\band\b", rest) if x.strip()][:20] if rest else []
    if not names: raise Ask("Which questions should it have? List them after a colon, e.g. 'create a Typeform called \"Apply\": name, email, phone'.")
    def kind(n):
        n = n.lower()
        if "email" in n and "email" in _tf.TYPES: return "email"
        if re.search(r"phone|mobile", n) and "phone_number" in _tf.TYPES: return "phone_number"
        if re.search(r"website|url|link", n) and "website" in _tf.TYPES: return "website"
        return "short_text"
    return {"title": title, "fields": [{"title": n[:200], "type": kind(n)} for n in names]}

def b_kit_sequence(turn, user):
    em = _email(turn)
    s = resolve(turn, user, "kit", "list_sequences", "sequences", "sequence")
    return {"sequence_id": s["id"], "email": em}

def b_whop_product(turn, user):
    out = {"title": _title(turn, "product")}
    desc = after_colon(turn.user_text)
    if desc: out["description"] = desc
    txt = turn.user_text or ""
    if re.search(r"\b(?:visible|public|published|listed)\b", txt, re.I) and not re.search(
            r"\b(?:hidden|unlisted|private|draft|not\s+(?:visible|published|listed)|unpublished)\b", txt, re.I):
        out["visibility"] = "visible"
    else:
        out["visibility"] = "hidden"   # t967u: new products stay off the store unless the member asked for visible
    return out

def b_whop_cancel(turn, user):
    em = _email(turn).lower()
    a = hub.propose("whop", "list_memberships", {}, user, turn.tid)
    if a["status"] != "done": raise Ask((a.get("error") or {}).get("message") or "I couldn't read your Whop memberships just now.")
    hit = [m for m in a["result"].get("memberships") or [] if str(m.get("email") or "").lower() == em and m.get("status") in ("active", "trialing", "past_due")]
    if not hit: raise Ask(f"I can't find an active Whop membership for {em}.")
    if len(hit) > 1: raise Ask(f"{em} has {len(hit)} active memberships. Which product?", rows=[{"name": m.get("product"), "id": m.get("id")} for m in hit], cols=[["name", "Product"], ["id", "Id"]], title="Their memberships")
    now = bool(re.search(r"\b(?:now|immediately|right away|today)\b", turn.user_text or "", re.I))
    return {"membership_id": hit[0]["id"], "at_period_end": not now}

ADD = r"\b(?:add|create|make|new|put|start|set up|log|save|open)\b"
INTENTS = {
    "notion": [(_notion_reads_a_page, "read_page", b_notion_read),   # first: "pull the new pricing doc from my Notion" is a read, not "new ... doc"
               (ADD + r".{0,60}\b(?:page|note|doc|row|entry)\b", "create_page", b_notion_page),
               (READ.pattern + r".{0,40}\b(?:database|rows|table)\b", "query_database", b_notion_query),
               (READ.pattern + _OWN % ("notion", "notion"), "search", b_notion_search)],
    "airtable": [(ADD + r".{0,60}\b(?:row|record|entry|line)\b", "create_records", b_airtable_row),
                 (READ.pattern + _OWN % ("air ?table", "air ?table"), None, b_airtable_read),
                 (READ.pattern + r".{0,40}\b(?:bases?|tables?)\b", "list_bases", b_none)],
    "asana": [(ADD + r".{0,60}\btasks?\b", "create_task", b_asana_task), (READ.pattern + r".{0,40}\bworkspaces?\b", "list_workspaces", b_none)],
    "clickup": [(ADD + r".{0,60}\btasks?\b", "create_task", b_clickup_task), (READ.pattern + r".{0,40}\blists\b", "list_lists", b_none),
                (READ.pattern + r".{0,40}\b(?:workspaces?|spaces?)\b", "list_workspaces", b_none)],
    "monday": [(ADD + r".{0,60}\b(?:item|task|row|pulse)\b", "create_item", b_monday_item), (READ.pattern + r".{0,40}\bboards?\b", "list_boards", b_none)],
    "dropbox": [(r"\b(?:share|link)\b", "share_link", b_dropbox_share), (READ.pattern + r".{0,40}\b(?:files?|folders?)\b", "list_folder", b_none)],
    "mailchimp": [(r"\b(?:add|subscribe|put|sign up|import)\b[^?]{0,80}@", "upsert_member", b_mailchimp_member),
                  (READ.pattern + r".{0,40}\b(?:audiences?|lists?|subscribers?|contacts?)\b", "list_audiences", b_none)],
    "klaviyo": [(r"\b(?:add|subscribe|put|sign up|import)\b[^?]{0,80}@", None, b_klaviyo),
                (READ.pattern + r".{0,40}\blists?\b", "list_lists", b_none)],
    "kit": [(r"@[^?]{0,80}\bsequences?\b|\bsequences?\b[^?]{0,80}@", "add_to_sequence", b_kit_sequence),   # t945: before the plain add
            (r"\b(?:add|subscribe|put|sign up|import)\b[^?]{0,80}@", "upsert_subscriber", b_kit), (READ.pattern + r".{0,40}\btags?\b", "list_tags", b_none)],
    "typeform": [(ADD + r".{0,40}\b(?:typeform|form)\b[^?]{0,80}:", "create_form", b_typeform_form),
                 (READ.pattern + r".{0,40}\b(?:responses?|submissions?|answers?|entries)\b", "read_responses", b_typeform_responses),
                 (READ.pattern + r".{0,40}\bforms?\b", "list_forms", b_none)],
    "close": [(ADD + r".{0,60}\bleads?\b", "create_lead", b_close_lead), (READ.pattern + r".{0,40}\bleads?\b", "find_leads", b_close_find)],
    "salesforce": [(ADD + r".{0,60}\bleads?\b", "create_record", b_sf_lead), (READ.pattern + r".{0,40}\b(?:leads?|opportunit\w+|deals?|contacts?|accounts?)\b", "query", b_sf_query)],
    "pipedrive": [(ADD + r".{0,60}\b(?:deal|person|contact|organi[sz]ation|company|org)\b", "create", b_pd_create),
                  (READ.pattern + r".{0,30}\b(?:open |my |the )?deals\b(?![^?]{0,20}[\"“'])", "deals", b_none),
                  (READ.pattern + r".{0,60}", "find", b_pd_find)],
    "keap": [(r"\b(?:add|create|put|import|save)\b[^?]{0,80}@", "upsert_contact", b_email_only), (READ.pattern + r"[^?]{0,80}@", "find_contacts", b_email_only)],
    "activecampaign": [(r"\b(?:add|create|put|import|save|sync)\b[^?]{0,80}@", "upsert_contact", b_email_only), (READ.pattern + r"[^?]{0,80}@", "find_contact", b_email_only)],
    "clickfunnels": [(r"\b(?:add|create|put|import|save)\b[^?]{0,80}@", "upsert_contact", b_email_only), (READ.pattern + r".{0,40}\bcontacts?\b", "list_contacts", b_none)],
    "community_discord": [(r"\b(?:post|send|announce|share)\b", "post_message", b_discord_post), (READ.pattern + r".{0,40}\bchannels?\b", "list_channels", b_none)],
    "pinterest": [(ADD + r".{0,60}\bboard\b", "create_board", b_board), (READ.pattern + r".{0,40}\bboards?\b", "list_boards", b_none)],
    "pinterest_ads": [(r"\b(?:budget|daily cap|spend cap|spending cap)\b", "set_daily_cap", b_ads_budget("pinterest_ads", "daily_cap", "daily_cap")),
                      (r"\b(?:pause|stop|turn off)\b", "pause_campaign", b_campaign_pause("pinterest_ads", "campaigns")), (READ.pattern, "list_campaigns", b_none)],
    "linkedin_ads": [(r"\b(?:budget|daily cap|spend cap)\b", "set_daily_budget", b_ads_budget("linkedin_ads", "daily_budget", "daily_budget", True)),
                     (r"\b(?:pause|stop|turn off)\b", "pause_campaign", b_campaign_pause("linkedin_ads", "campaigns")), (READ.pattern, "list_campaigns", b_none)],
    "linkedin": [(r"\b(?:post|publish|share|put)\b[^?]{0,40}\b(?:to|on)\s+(?:my\s+)?linked ?in\b", "post", b_linkedin_post)],
    "paypal_pay": [(r"\b(?:payment|checkout|pay)\s*links?\b|\b(?:charge|bill|request)\b|\border\b", "create_order", b_pay_link("USD"))],
    "square_pay": [(r"\b(?:payment|checkout|pay)\s*links?\b|\b(?:charge|bill)\b", "create_payment_link", b_pay_link("USD")),
                   (READ.pattern + r".{0,40}\b(?:payments?|takings|sales|revenue)\b", "payments", lambda turn, user: {"since": _since()})],
    "quickbooks": [(ADD + r".{0,60}\bcustomer\b", "create_customer", b_named_contact)],
    "xero": [(ADD + r".{0,60}\b(?:contact|customer|client)\b", "create_contact", b_named_contact)],
    # t947u: "list my products" / "payments" are reads, never a create or a cancel. A strong write word (add, create, make, charge, link...) keeps
    # the old routes; the reads sit before the memberships one so "show my payments from customers" isn't a memberships list.
    "whop": [(r"\bcancel\b[^?]{0,80}@|@[^?]{0,80}\bcancel\b", "cancel_membership", b_whop_cancel),
             (r"^(?!.*\b(?:add|create|make|put|start|set up|save|delete|remove|rename|link)\b)(?=.*\b(?:payments?|payouts?|sales|revenue|earnings|takings|income|transactions?)\b)", "payments", b_none),
             (r"^(?!.*\b(?:add|create|make|put|start|set up|save|delete|remove|rename)\b)(?=.*(?:" + READ.pattern + r"|\bmy\b)[^?]{0,40}\bproducts?\b)", "list_products", b_none),
             (r"\b(?:which|what|list|show)\b[^?]{0,40}\b(?:businesses|companies|accounts)\b", "list_businesses", b_none),
             (ADD + r".{0,40}\bproducts?\b", "create_product", b_whop_product),
             (READ.pattern + r".{0,40}\b(?:members?|memberships?|subscribers?|customers?)\b", "list_memberships", b_none)],
    "canva": [(r"\b(?:create|make|new|start)\b.{0,40}\b(?:design|presentation|deck|doc)\b.{0,30}\bcanva\b|\bcanva\b.{0,30}\b(?:create|make|new)\b.{0,30}\b(?:design|presentation|deck|doc)\b", "create_design", b_canva_design),
              (READ.pattern + r".{0,40}\btemplates?\b", "list_brand_templates", b_none)],
    "vimeo": [(READ.pattern + r".{0,40}\bvideos?\b", "list_videos", b_none)],
    "tiktok_content": [(READ.pattern + r".{0,40}\b(?:videos?|posts?)\b", "list_videos", b_none)],
    "figma": [(READ.pattern + r"|\b(?:open|pull|summari[sz]e)\b", "get_file", b_figma)],
    "microsoft_calendar": [(READ.pattern + r"|\bwhat(?:'s| is)\b|\bmeetings?\b", "events", None)],
    "microsoft_mail": [(r"\b(?:draft|write|prepare)\b.{0,40}\b(?:email|mail|message)\b", "draft", b_ms_draft)],
    "microsoft_teams": [(r"\b(?:post|send|share|announce)\b", "post_channel", b_teams_post)],
    "microsoft_files": [(r"\b(?:save|upload|put|store)\b", "upload", b_onedrive_upload)],
}
class _Fn:
    """An intent decided by a function, with the one method the regex rows are used through."""
    def __init__(self, f): self.f = f
    def search(self, t): return self.f(t)

_INTENTS = {k: [(_Fn(r) if callable(r) else re.compile(r, re.I | re.S), op, b) for r, op, b in v] for k, v in INTENTS.items()}

def intent(aid, t):
    for rx, op, b in _INTENTS.get(aid, []):
        if rx.search(t or ""): return op, b
    return None

def can_do(aid):
    """Plain list of what chat can do in this area (the fallback sentence)."""
    a = hub.AREAS[aid]
    seen, out = set(), []
    for _rx, op, _b in _INTENTS.get(aid, []):
        for o in ([op] if op else [k for k in a["ops"] if k in ("subscribe", "upsert_profile")]):
            if o in a["ops"] and o not in seen:
                seen.add(o)
                try: out.append(re.sub(r"\s*(?:\"(?:none|null)?\"|'(?:none|null)'|\b(?:none|null)\b)", "", a["ops"][o]["describe"]({}).split(" '")[0].split(" for ")[0], flags=re.I).strip())
                except Exception: out.append(o.replace("_", " "))
    return out

# ------------------------------------------------------------------ the chat tool
def _rows_of(res):
    for v in (res or {}).values():
        if isinstance(v, list) and (not v or isinstance(v[0], dict)): return v
    return None

def _cols(rows):
    ks = []
    for r in rows[:5]:
        for k, v in r.items():
            if k not in ks and not isinstance(v, (dict, list)) and k not in ("uri",): ks.append(k)
    pref = [k for k in ("name", "title", "when", "status", "email", "link", "url", "id") if k in ks]
    ks = pref + [k for k in ks if k not in pref]
    return [[k, k.replace("_", " ").capitalize()] for k in ks[:5]]

# ------------------------------------------------------------------ the reply to this tool's own question
# Live b03ed11a: "add a row to my Airtable" asked "Which table in CRM? Say 'add … to table Leads'", and the reply was routed as a
# brand-new message: with no tool named in it, it went to the in-app pipeline or started an outreach build. The question (and the
# "In Airtable I can: …" menu) is now remembered for the very next message of that chat, which comes back here with the first ask.
ASK_TTL_S = 15 * 60
_CANCEL = re.compile(r"^\s*(?:no\b|nope\b|never\s*mind|cancel\b|stop\b|forget\s+(?:it|that)|leave\s+it|skip\b)", re.I)
_CHAT = re.compile(r"^\s*(?:(?:ok(?:ay)?|thanks|thank\s+you|cheers|cool|great|nice|perfect|got\s+it|yes|yeah|yep|sure|hi|hello|hey)\b[\s,.!]*)+$", re.I)

def _ask_key(tid): return f"area_ask:{tid}"

def ask_set(tid, aid, text, slot=""):
    if not tid: return
    try:
        from . import settings, member_context
        settings.put(_ask_key(tid), json.dumps({"client": member_context.FOR_CLIENT.get(), "generation": _area_gen(aid), "area": aid, "text": (text or "")[:1500], "slot": slot or "", "at": time.time()}), by="agent")
    except Exception: pass

def ask_get(tid):
    if not tid: return None
    try:
        from . import settings
        raw = settings.get(_ask_key(tid))
        p = json.loads(raw) if isinstance(raw, str) and raw else None
    except Exception: return None
    if not isinstance(p, dict) or not p.get("area") or time.time() - float(p.get("at") or 0) > ASK_TTL_S: return None
    return p

def ask_clear(tid):
    try:
        from . import settings
        if tid and settings.get(_ask_key(tid)): settings.put(_ask_key(tid), "", by="agent")
    except Exception: pass

def followup(t, tid, user):
    """The message right after this tool's question (or its 'what I can do' menu) in the same chat is the answer to it. Only the very
    next message: the kept question is dropped whatever this returns. A cancel, a new question, a writing ask, an attachment or a
    message that names a tool itself is not an answer and is routed the usual way."""
    p = ask_get(tid)
    if not p: return None
    ask_clear(tid)
    t = (t or "").strip()
    if not t or len(t) > 300 or "[Attached " in t or (user or {}).get("role") not in ("owner", "coach"): return None
    hub.load_areas()
    if p["area"] not in hub.AREAS or _CANCEL.match(t) or named_area(t): return None
    from . import member_context
    if (p.get("client") != member_context.FOR_CLIENT.get() or not p.get("generation")
            or p["generation"] != _area_gen(p["area"])):
        return None
    if _CHAT.match(t) or (not p.get("text") and not (ACTION.search(t) or READ.search(t))): return None   # after the menu, only a request
    if t.endswith("?") or (p.get("slot") != "title" and WRITING.search(t) and not _Q.search(t)): return None
    return {"action": "tools", "say": "", "calls": [{"tool": "area_do", "area": p["area"], "carry": p.get("text") or "", "slot": p.get("slot") or ""}]}, "fast"

def _carried(carry, slot, reply):
    """The first ask plus the answer, as one request. A bare answer is put in the words the builders read: Leads -> table Leads."""
    r = (reply or "").strip()
    if slot == "table" and len(r.split()) <= 4 and not re.search(r"\b(?:table|sheet)\b", r, re.I):
        r = "table " + re.sub(r"^(?:(?:it'?s|in|to|use|the)\s+)+", "", r, flags=re.I).strip(" \"'.“”‘’")
    elif slot == "title" and not _Q.search(r) and not _CALLED.search(r) and len(r.split()) <= 12:
        r = '"' + r.strip(" \"'.") + '"'
    return (carry.rstrip(" .\n") + ". " + r).strip() if carry else r

def t_area_do(turn, sid, c, user):
    """area_do, with the answer to its own last question joined to the ask it belongs to, and its next question remembered."""
    orig = turn.user_text
    if "carry" in c: turn.user_text = _carried(c.get("carry") or "", c.get("slot") or "", orig)
    try:
        tool = _area_do(turn, sid, c, user)
        tid = getattr(turn, "tid", None)
        if tool.get("status") == "ask": ask_set(tid, tool.get("area"), turn.user_text, tool.pop("slot", ""))
        elif tool.get("status") == "menu": ask_set(tid, tool.get("area"), "")
        else: tool.pop("slot", None)
        return tool
    finally:
        turn.user_text = orig

def _area_do(turn, sid, c, user):
    from . import agent_exec as X
    aid = c.get("area") or named_area(turn.user_text)
    tool = {"tool": "area_do", "area": aid, "final": True}
    if not aid or aid not in hub.AREAS: turn.say("Which tool do you mean? Name it (for example Notion or Mailchimp) and say what to do."); return tool
    if not X._owner_or_coach(turn, sid, user, hub.AREAS[aid]["label"]): return tool
    st = hub.area_status(aid); label = st["label"]
    hit = intent(aid, turn.user_text)
    if st["mode"] == "setup" and st.get("setup_note"):   # t947u: signed in, one step left (Whop: which business): say exactly that
        X.connect_card(turn, aid, user, note=st["setup_note"])
        turn.step(sid, label=f"{label} needs one more step", status="blocked")
        turn.say(f"{label} is signed in but not finished, so nothing ran. {st['setup_note']} Then ask again.")
        tool["status"] = "setup"; return tool
    if st["mode"] == "setup":   # nothing can run: the card for exactly this area, and what will happen once it's connected
        X.connect_card(turn, aid, user, note=f"Connect {label} and ask again.")
        turn.step(sid, label=f"{label} isn't connected", status="blocked")
        what = ("I'll " + re.sub(r"\s*(?:\"none\"|'none'|\bnone\b)", "", hub.AREAS[aid]["ops"][hit[0]]["describe"]({}).split(" '")[0].split(":")[0], flags=re.I).lower().rstrip(". ") + " for you") if hit and hit[0] in hub.AREAS[aid]["ops"] else \
               ("I'll do that for you" if ACTION.search(turn.user_text or "") and not READ.search(turn.user_text or "") else   # t945: the general path covers every op, not only the listed ones
                ("I can " + "; ".join(x.lower() for x in can_do(aid)[:4])) if can_do(aid) else "I'll take it from there")
        turn.say(f"{label} isn't {'switched on' if st['connected'] else 'connected yet'}, so nothing ran. Tap **Connect** on the {label} card, then ask again and {what}. "
                 "Setting things up in your own account runs straight away; anything sent to other people, spent or published waits for your tap first.")
        tool["status"] = "setup"; return tool
    if not hit:   # t941u: the general path: plain words -> one existing op (+ one read to find an id), through the same gate
        r = _planned(turn, sid, user, aid, label, X, tool)
        if isinstance(r, tuple): hit = r
        elif r is not None: return r
    if not hit:   # named, connected, but no intent matched: the area's card and what it can do here (never "I can't")
        X.connect_card(turn, aid, user)
        turn.step(sid, label=f"{label}: what I can do", status="done")
        turn.say(f"In {label} I can: " + "; ".join(can_do(aid) or ["read and update what you connected"]) + ". Tell me which one (with the name or email), and "
                 "setting things up runs straight away; anything sent to other people, spent or published waits for your tap first.")
        tool["status"] = "menu"; return tool
    op, build = hit
    if aid == "microsoft_calendar" and op == "events": return _ms_events(turn, sid, user, X, tool)
    try:
        payload = build(turn, user) if build else {}
        if op is None: op, payload = payload
    except Ask as q:
        if q.rows: X.table_card(turn, aid, q.title or label, q.cols, q.rows, X.mode_line(aid))
        else: X.connect_card(turn, aid, user, note=str(q))   # the card is this area's, so the owner sees where it will go
        turn.step(sid, label=f"{label}: one thing to check", status="done"); turn.question(str(q), [])
        tool["status"] = "ask"; tool["slot"] = getattr(q, "slot", ""); return tool
    except hub.ExError as e:
        turn.step(sid, label=f"{label}: stopped", status="failed"); turn.say(f"{e} {e.fix}".strip()); tool["status"] = "error"; return tool
    tool["op"] = op
    if not hub.AREAS[aid]["ops"][op].get("gate"):   # a read: run it and show the rows
        a = hub.propose(aid, op, payload, user, turn.tid)
        if a["status"] != "done":
            X.action_card(turn, a, user); turn.step(sid, label=f"{label}: couldn't read", status="failed")
            turn.say((a.get("error") or {}).get("message") or f"I couldn't read {label} just now. Nothing was changed."); tool["status"] = "error"; return tool
        rows = _rows_of(a["result"])
        if rows is not None:
            X.table_card(turn, aid, f"{label}: {a['summary']['text']}", _cols(rows) or [["id", "Id"]], rows[:50], X.mode_line(aid))
            turn.step(sid, label=f"{label}: {len(rows)} found", status="done")
            names = [str(r.get("name") or r.get("title") or r.get("email") or r.get("id")) for r in rows[:8]]
            said = (a["result"] or {}).get("say") if isinstance(a.get("result"), dict) else None   # t947u: an op that words its own answer (counts, totals)
            turn.say((said if isinstance(said, str) and said else (f"{len(rows)} in {label}: " + ", ".join(names) + ("…" if len(rows) > 8 else "") + "." if rows else f"Nothing found in {label}."))
                     + f" {X.mode_line(aid)} Nothing was changed.")
        else:
            X.action_card(turn, a, user); turn.step(sid, label=f"{label}: read", status="done")
            said = (a["result"] or {}).get("say") if isinstance(a.get("result"), dict) else None
            turn.say((said if isinstance(said, str) and said else f"{a['summary']['text']}: done.") + f" {X.mode_line(aid)} Nothing was changed.")
        tool["status"] = "done"; return tool
    def _done(a):
        from . import op_planner as OP
        u = OP.link_of(a.get("result"))
        turn.say(f"{a['summary']['text']}: done." + (f" [Open it]({u})" if u else "") + f" {X.mode_line(aid)}")
    a = X.propose_and_report(turn, sid, user, aid, op, payload, label, done_say=_done)
    tool["status"] = a["status"]; tool["action_id"] = a.get("id"); return tool

def _planned(turn, sid, user, aid, label, X, tool):
    """t941u: (op, builder) for the caller's normal path, a finished tool dict (asked a question), or None (no model / no plan)."""
    from . import op_planner as OP
    pl = OP.plan(aid, turn.user_text)
    if not pl: return None
    if not pl["op"]:
        if pl.get("question"):
            X.connect_card(turn, aid, user); turn.step(sid, label=f"{label}: one thing to check", status="done")
            turn.question(pl["question"], []); tool["status"] = "ask"; return tool
        return None
    payload = dict(pl["payload"])
    lk = pl.get("lookup")
    if lk:
        a = hub.propose(aid, lk["op"], lk["payload"], user, turn.tid)
        rows = OP.rows_of(a.get("result")) if a.get("status") == "done" else None
        row = OP.pick(rows, lk["match"]) if rows is not None else None
        if not row:
            if rows: X.table_card(turn, aid, f"{label}: which one?", _cols(rows) or [["id", "Id"]], rows[:25], X.mode_line(aid))
            turn.step(sid, label=f"{label}: one thing to check", status="done")
            turn.question(f"I couldn't find exactly one match for '{lk['match']}' in {label}. Which one do you mean (name or id)?"
                          if rows is not None else ((a.get("error") or {}).get("message") or f"I couldn't look that up in {label} just now."), [])
            tool["status"] = "ask"; return tool
        payload[lk["field"]] = row.get("id")
    return (pl["op"], lambda turn, user, _p=payload: dict(_p))

def _ms_events(turn, sid, user, X, tool):
    """K-9 for Microsoft 365: the same read as Google Calendar, from the connected Outlook calendar (times and titles only)."""
    from .areas import booking as BK
    start, end, label = BK.calendar_range(turn.user_text)
    a = hub.propose("microsoft_calendar", "events", {"start": start.isoformat(), "end": end.isoformat(), "label": label}, user, turn.tid)
    if a["status"] != "done":
        X.action_card(turn, a, user); turn.step(sid, label="Couldn't read the Outlook calendar", status="failed")
        turn.say((a.get("error") or {}).get("message") or "I couldn't read your Outlook calendar just now. Nothing was changed."); tool["status"] = "error"; return tool
    rows = a["result"]["rows"]
    X.table_card(turn, "microsoft_calendar", f"Your Outlook calendar {label}", [["when", "When"], ["title", "What"]], rows, X.mode_line("microsoft_calendar"))
    turn.step(sid, label=f"Read {len(rows)} event{'s' if len(rows) != 1 else ''} {label}", status="done")
    if not rows: turn.say(f"Nothing on your Outlook calendar {label}. Nothing was changed.")
    else: turn.say(f"You have {len(rows)} thing{'s' if len(rows) != 1 else ''} on your Outlook calendar {label}:\n" + "\n".join(f"- {r['when']}: {r['title']}" for r in rows[:10]) + "\n\nNothing was changed.")
    tool["status"] = "done"; return tool

# ------------------------------------------------------------------ weekly report: one line per connected integration
def _since(days=7):
    import datetime as dt
    return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")

def _sum_by_cur(rows, amt="amount", cur="currency"):
    tot = {}
    for r in rows:
        try: tot[str(r.get(cur) or "").upper()] = tot.get(str(r.get(cur) or "").upper(), 0) + float(r.get(amt) or 0)
        except (TypeError, ValueError): pass
    return ", ".join(f"{c} {v:,.2f}".strip() for c, v in tot.items() if v) or "0"

def _n(x, word): return f"{x} {word}{'' if x == 1 else 's'}"

DIGEST = {   # area -> (read op, payload(), line(result)) ; reads only, never a write
    "stripe_pay": ("payments", dict, lambda r: f"{_n(sum(1 for x in r.get('rows') or [] if x.get('status') == 'succeeded'), 'paid charge')} in the last {len(r.get('rows') or [])} read"),
    "square_pay": ("payments", lambda: {"since": _since()}, lambda r: (lambda ok: f"{_n(len(ok), 'payment')} this week ({_sum_by_cur(ok)})")(
                   [x for x in r.get("payments") or [] if x.get("status") == "COMPLETED"])),
    "mailchimp": ("list_audiences", dict, lambda r: f"{sum(int(a.get('members') or 0) for a in r.get('audiences') or []):,} subscribers across {_n(len(r.get('audiences') or []), 'audience')}"),
    "klaviyo": ("list_lists", dict, lambda r: _n(len(r.get("lists") or []), "list")),
    "pipedrive": ("deals", dict, lambda r: f"{_n(len(r.get('deals') or []), 'open deal')} ({_sum_by_cur(r.get('deals') or [], 'value')})"),
    "close": ("find_leads", lambda: {"query": ""}, lambda r: _n(len(r.get("leads") or []), "lead") + ("+" if len(r.get("leads") or []) >= 25 else "")),
    "salesforce": ("query", lambda: {"soql": "SELECT Id, Amount FROM Opportunity WHERE IsClosed = false LIMIT 200"},
                   lambda r: f"{_n(int(r.get('total') or len(r.get('records') or [])), 'open opportunity')}".replace("opportunitys", "opportunities")),
    "kit": ("list_tags", dict, lambda r: _n(len(r.get("tags") or []), "tag")),
    "typeform": ("list_forms", dict, lambda r: _n(len(r.get("forms") or []), "form")),
    "whop": ("list_memberships", dict, lambda r: _n(sum(1 for m in r.get("memberships") or [] if m.get("status") in ("active", "trialing")), "active membership")),
}

WEEKLY_KEY = "weekly_tool_lines"
WEEKLY_REUSE_S = 15 * 60

def _weekly_key():
    from . import member_context
    client = member_context.FOR_CLIENT.get()
    return f"{WEEKLY_KEY}:{client}" if client else WEEKLY_KEY


def weekly_cached():
    """The lines from the last real read of the connected tools in this workspace: {"at": ts, "lines": [...]} or None."""
    try:
        from . import settings as _st
        c = _st.get(_weekly_key())
        return c if isinstance(c, dict) and isinstance(c.get("lines"), list) else None
    except Exception: return None

WEEKLY_STALE_S = 24 * 3600


def _area_gen(aid):
    """The connection generation of one area (changes when its credentials are saved or cleared), or None when unknown."""
    try:
        hub.load_areas()
        if aid not in hub.AREAS: return None
        conn = hub.AREAS[aid].get("conn")
        if not conn: return "app"
        from . import connections
        conn = connections.canon(conn)
        if connections._flag(conn) == "revoked": return None
        # The integer changes even when only the token changed. Scheduled
        # rotations keep it, so a routine refresh does not lose the report.
        stamp = hub.conn_stamp(conn)
        if stamp.get("gen") is None: return None
        return f"{stamp['gen']}:{stamp.get('account') or '-'}"
    except Exception: return None


def _weekly_store(lines, gens=None):
    """Keep the lines of a real read, each with the generation of its tool's connection, so a tool that is disconnected or reconnected
    later drops out of the kept lines."""
    try:
        from . import settings as _st, db as _db
        if gens is None: gens = {x.get("area"): _area_gen(x.get("area")) for x in lines if isinstance(x, dict) and x.get("area")}
        _st._init(); _db.x("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)", (_weekly_key(), json.dumps({"at": time.time(), "lines": lines, "gens": gens})))
    except Exception: pass


def _weekly_kept(c):
    """The kept lines still valid now: a line whose tool's connection changed since the read (disconnected, reconnected, new key) is
    dropped. Lines older than a day carry their age: 'Whop: 7 active memberships (read 3 days ago)'."""
    out = []
    gens = c.get("gens") if isinstance(c.get("gens"), dict) else {}
    age = max(0.0, time.time() - float(c.get("at") or 0))
    for x in c.get("lines") or []:
        if not isinstance(x, dict): continue
        aid = x.get("area")
        if aid and (not gens.get(aid) or gens[aid] != _area_gen(aid)): continue
        line = str(x.get("line") or "")
        if age >= WEEKLY_STALE_S and line:
            days = int(age // 86400)
            age_txt = f"read {days} day{'s' if days != 1 else ''} ago"
            body = line.rstrip()
            if body.endswith(")."): line = body[:-2] + f"; {age_txt})."
            elif body.endswith(")"): line = body[:-1] + f"; {age_txt})"
            else: line = body.rstrip(".") + f" ({age_txt})."
        out.append({**x, "line": line})
    return out


def weekly_lines(user=None, fresh=True):
    """K-8: for each integration that is connected and live here, one plain line from a read of it, or 'connected, nothing to report'.
    A read that fails says so instead of guessing.
    addendum-1 item 9: fresh=False (a page load) never calls a third party or refreshes a token: it returns the lines kept in this
    workspace's own settings from the last real read (the scheduled weekly run, or the member asking for their numbers), or nothing
    when there has been none. The kept lines are a local copy only: a line whose tool was disconnected or reconnected since is dropped,
    and lines older than a day say how old they are. A fresh read made in the last 15 minutes is reused."""
    c = weekly_cached()
    if not fresh: return _weekly_kept(c) if c else []
    hub.load_areas(); user = user or {"role": "owner", "username": "weekly-report"}
    current = {aid: _area_gen(aid) for aid in sorted(set(chat_areas()) | {"stripe_pay"})
               if aid in hub.AREAS and not hub.AREAS[aid].get("hidden") and hub.mode(aid) == "live"}
    if c and c.get("gens") == current and time.time() - float(c.get("at") or 0) < WEEKLY_REUSE_S:
        return _weekly_kept(c)
    out = []
    for aid, gen in current.items():
        if gen is None: continue
        label = hub.AREAS[aid]["label"]; d = DIGEST.get(aid)
        if not d or d[0] not in hub.AREAS[aid]["ops"]: out.append({"area": aid, "line": f"{label}: connected, nothing to report."}); continue
        try:
            a = hub.propose(aid, d[0], d[1](), user, None)
            line = f"{label}: {d[2](a['result'])}." if a["status"] == "done" else f"{label}: connected, but I couldn't read it this week ({(a.get('error') or {}).get('message') or 'no answer'})."
        except Exception:
            line = f"{label}: I couldn't read this report. Test the connection and try again."
        out.append({"area": aid, "line": line})
    # A grant may have been changed during a provider read. Never associate
    # those figures with the replacement account, even for the first viewer.
    out = [x for x in out if current[x["area"]] == _area_gen(x["area"])]
    _weekly_store(out, {x["area"]: current[x["area"]] for x in out})
    return out

# ------------------------------------------------------------------ router
def fast(t, tid, user):
    """Only explicit asks about an integration that has a card. Writing requests that mention a platform are not ours."""
    if not t or len(t) > 600 or "[Attached " in t or (user or {}).get("role") not in ("owner", "coach"): return None
    aid = named_area(t)
    if not aid: return None
    if aid == "ghl_full" and not re.search(r"\b(?:tasks?|notes?|remind\w*|move|stage|deal|opportunit\w+)\b", t, re.I): return None   # ghl_add/ghl_enroll/ghl_pipeline own the rest
    if aid == "ghl_full" and re.search(r"\b(?:show|list|what|which|how many)\b[^?]{0,40}\b(?:pipeline|deals|opportunities)\b", t, re.I): return None
    if re.search(r"\b(?:connect|hook up|link up|disconnect|reconnect)\b", t, re.I) and not intent(aid, t): return None   # agent_exec's connect card
    hit = intent(aid, t)
    if hit:
        if WRITING.search(t) and not (aid == "microsoft_mail" and hit[0] == "draft"):
            fetch = aid in ("notion", "airtable") and re.search(   # "pull the launch plan from my Notion": the plan is what to find, not what to write
                rf"\b(?:find|search|look ?up|pull|get|fetch|show(?:\s+me)?)\b.{{0,80}}\b(?:in|from|inside)\s+(?:my|our)\s+(?:connected\s+)?(?:{dict(NAMES)[aid]})\b", t, re.I)
            fetch = fetch or (aid == "notion" and hit[0] == "read_page")   # 8 Dec: "summarise my Notion page about the launch plan" names the member's own tool: a read
            if not fetch and not re.search(r"\b(?:add|create|post|publish|send|subscribe|pause|charge|bill|upload|save)\b", t, re.I): return None   # "write a LinkedIn post about…"
        return {"action": "tools", "say": "", "calls": [{"tool": "area_do", "area": aid}]}, "fast"
    # live b03ed11a: "list the titles of the pages in my connected Notion", "what's in my Notion workspace?", "can you see my Notion?"
    # and "what's in my Airtable?" fell through to a model answer ("I can't access your connected Notion workspace", 20 credits).
    # A question about the member's OWN tool ("my …") is this tool's; a bare "the/in/on <tool>" still needs an action word.
    act = ACTION.search(t)
    if WRITING.search(t) or not (act or READ.search(t)): return None
    name = dict(NAMES)[aid]
    own = re.search(rf"\b(?:my|our)\s+(?:[\w-]+\s+){{0,2}}?(?:{name})", t, re.I)
    if not own and not (act and re.search(rf"\b(?:the|in|into|to|on|from|with|via|using)\s+(?:my\s+)?(?:{name})", t, re.I)): return None
    return {"action": "tools", "say": "", "calls": [{"tool": "area_do", "area": aid}]}, "fast"

def chat_areas():
    """Every visible area chat can reach (its own chat tool or this router): used by the K-8 coverage test and the Connections page."""
    hub.load_areas()
    return sorted(k for k in INTENTS if k in hub.AREAS)

def register(X):
    X.TOOLS["area_do"] = t_area_do; X.LABELS["area_do"] = "Connections"
    doc = ("- area_do: do one thing in a connected outside tool the owner named (Notion, Airtable, ClickUp, Asana, monday, Dropbox, Mailchimp, Klaviyo, Kit, "
           "Typeform, Close, Salesforce, Pipedrive, Keap, ActiveCampaign, ClickFunnels, Discord, Pinterest, LinkedIn, PayPal, Square, QuickBooks, Xero, Whop, "
           "Canva, Vimeo, TikTok, Figma, Outlook mail/calendar, OneDrive, Teams): reads run, writes/sends wait for approval; not connected shows its Connect card. args: {\"area\": \"notion\"}")
    if doc not in X.TOOL_DOC: X.TOOL_DOC += "\n" + doc
