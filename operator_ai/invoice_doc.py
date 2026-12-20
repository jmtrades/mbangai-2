"""t978u (live, 6 Dec): "make me an invoice for a client who paid 3000" came back as chat text with an invented street address,
email and phone ("123 Business Street", "(555) 123-4567") and the wrong date. An invoice ask is now a real file: Word + PDF + a
private preview, with today's date, the amount from the ask, the business name from the profile, and clearly marked [fill-in]
fields for anything the member never gave (never an invented address, email, phone or tax number). Nothing is sent. No model call."""
import datetime as dt
import html
import re
import secrets
from zoneinfo import ZoneInfo

ASK = re.compile(r"\b(?:make|create|build|generate|draft|write|do|prepare|produce|send|need|want|give)\b(?:\s+(?:me|us))?[^.?!\n]{0,30}?\b(?:invoice|receipt|bill)\b"
                 r"|^\s*(?:an?\s+)?(?:invoice|receipt)\s+(?:for|to)\b", re.I)
NOT = re.compile(r"\b(?:stripe|whop|paypal|quickbooks|xero|my invoices|invoices? (?:page|list|history)|unpaid invoices|connect|how (?:do|to|can)|what is|"
                 r"chase|follow up|remind|reminder)\b", re.I)
AMOUNT = re.compile(r"(?P<cur>[£$€])\s?(?P<n>\d[\d,]*(?:\.\d{1,2})?)\s*(?P<k>k\b)?|(?P<n2>\d[\d,]*(?:\.\d{1,2})?)\s*(?P<k2>k\b)?\s*(?P<word>pounds?|gbp|dollars?|usd|euros?|eur)?", re.I)
CUR_WORD = {"pound": "£", "gbp": "£", "dollar": "$", "usd": "$", "euro": "€", "eur": "€"}
Z = ZoneInfo("Europe/London")


def wants(text):
    t = (text or "").strip()
    return bool(t) and len(t) < 600 and "[Attached " not in t and bool(ASK.search(t)) and not NOT.search(t)


def _amount(t, prof):
    for m in AMOUNT.finditer(t or ""):
        n = m.group("n") or m.group("n2")
        if not n: continue
        val = float(n.replace(",", ""))
        if not m.group("cur") and re.match(r"\s*-?\s*(?:weeks?|days?|months?|sessions?|hours?|hrs?|calls?|clients?|people|x\b|%)", t[m.end():], re.I): continue
        if (m.group("k") or m.group("k2")): val *= 1000
        if not (m.group("cur") or m.group("word")) and (val < 10 or (1900 <= val <= 2100 and not re.search(r"(?:paid|pay|for|of|amount|total)\s+" + re.escape(n), t, re.I))): continue
        cur = m.group("cur") or CUR_WORD.get(re.sub(r"s$", "", (m.group("word") or "").lower()), "")
        if not cur:
            pc = str((prof or {}).get("currency") or "")
            cur = {"GBP": "£", "USD": "$", "EUR": "€"}.get(pc.upper(), "£" if not re.search(r"\$", str((prof or {}).get("price") or "")) else "$")
        return cur, val
    return None, None


_TOK = r"[A-Z](?:[\w'&-]|\.(?=\w))*"
_NAME = "(" + _TOK + r"(?:\s+(?:" + _TOK + r"|&|and|of|the)(?=\s+[A-Z]))*(?:\s+" + _TOK + r"){0,4})"
# PR2 review (item 6): lowercase names ('acme gym ltd') and quoted names ('"Bright Smiles Dental"'). A lowercase name is read only
# straight after client / customer / company / business, and stops at a joining word (for, who, that, on...).
_LTOK = r"[A-Za-z](?:[\w'&.-])*"
_LSTOP = r"(?!(?:for|who|whom|that|which|and|to|on|in|at|by|with|from|of|is|was|paid|owes|about|called|named|the|a|an|my|our|their)\b)"
_LNAME = "(" + _LSTOP + _LTOK + r"(?:\s+" + _LSTOP + _LTOK + r"){0,4})"
_QC = "\"'\u201c\u201d\u2018\u2019"
_QO = "[" + _QC + "]"
_NAMED = re.compile(r"(?i:\b(?:clients?|customers?|compan(?:y|ies)|business)\b[,:]?\s+(?:is\s+)?(?:called\s+|named\s+)?)" + _NAME
                    + r"|(?i:\b(?:invoice|bill|billing|receipt for|made out to|addressed to)\s+)" + _NAME)
_QUOTED = re.compile(r"(?i:\b(?:clients?|customers?|compan(?:y|ies)|business|invoice|bill|receipt)\b[^" + _QC + r"\n]{0,30}?)" + _QO + r"\s*([^" + _QC + r"\n]{2,80}?)\s*" + _QO)
_LOWER = re.compile(r"(?i:\b(?:clients?|customers?|compan(?:y|ies)|business)\b[,:]?\s+(?:is\s+)?(?:called\s+|named\s+)?)" + _LNAME)
_SUFFIX = re.compile(r"\b(?:ltd|limited|llc|inc|plc|co|company|corp|studio|studios|agency|gym|fitness|clinic|dental|yoga|coaching|group|partners|consulting)\b\.?$", re.I)


_NOT_NAME = re.compile(r"^(?:I|We|My|Our|The|A|An|For|To|Who|That|Paid|Invoice|Receipt|PDF|Stripe|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|"
                       r"January|February|March|April|May|June|July|August|September|October|November|December|Today|Tomorrow|Yesterday|Next|Last|This)$", re.I)


def _trim_name(n):
    n = re.sub(r"\s+", " ", str(n or "")).strip(" .,;:")
    return None if (not n or _NOT_NAME.match(n.split()[0])) else n[:80]


def _client(t):
    # addendum-1 item 6: "for my client Acme Gym Ltd" named the client and the file still said [Client name]. A name that follows
    # "client / customer / company (called)" or "invoice / bill / made out to" is the client.
    t = t or ""
    for m in _QUOTED.finditer(t):
        n = _trim_name(m.group(1))
        if n: return n
    for m in _NAMED.finditer(t):
        n = _trim_name(m.group(1) or m.group(2))
        if n: return n
    for m in _LOWER.finditer(t):
        n = _trim_name(m.group(1))
        if n and (_SUFFIX.search(n) or len(n.split()) >= 2): return n   # a lone lowercase word is not taken as a name
    # PR2 review: only right after an invoice / bill / receipt word, and never a day or a month ('make an invoice for Monday').
    m = re.search(r"\b(?i:invoice|bill|receipt)\s+(?:for|to)\s+(?!a\b|an\b|the\b|my\b|our\b|client\b|customer\b|someone\b)([A-Z][\w'&.-]+(?:\s+[A-Z][\w'&.-]+){0,3})", t)
    return _trim_name(m.group(1)) if m else None


def _what(t, prof):
    # Last "for <up to 3 words> coaching/programme/..." wins, so "for a client who paid 3000 for my group coaching" gives "group coaching".
    rx = r"\bfor\s+(?:my\s+|the\s+|their\s+|a\s+|an\s+)?((?:\d+[- ](?:week|month|day)\s+)?(?:[a-z][a-z-]*\s){0,3}?(?:programme|program|coaching|course|package|sessions?|plan|service|retainer|consult\w*|membership))\b"
    ms = [m for m in re.finditer(rx, t or "", re.I) if not re.search(r"\b(?:client|who|paid)\b", m.group(1), re.I)]
    if ms: return ms[-1].group(1).strip()
    m = re.search(r"\b(\d+\s+(?:coaching\s+)?sessions?)\b", t or "", re.I)
    if m: return m.group(1)
    return str((prof or {}).get("offer") or "").strip()[:80] or "[Describe the work or programme]"


def _day(d):
    """7 December 2026 ('%-d' is not a valid strftime code on every platform)."""
    return f"{d.day} {d:%B %Y}"


def spec(user, text, now=None):
    try:
        from . import member_context as MC
        prof = MC.profile(user["username"]) or {}
    except Exception:
        prof = {}
    now = (now or dt.datetime.now(Z)).astimezone(Z)
    cur, amt = _amount(text, prof)
    paid = bool(re.search(r"\b(?:paid|has paid|already paid|received|paid in full|receipt)\b", text or "", re.I))
    num = f"INV-{now:%Y%m%d}-{secrets.token_hex(2).upper()}"
    biz = str(prof.get("business_name") or "").strip() or "[Your business name]"
    who = _client(text) or "[Client name]"
    money = (f"{cur}{amt:,.2f}" if amt is not None else "[Amount]")
    rows = {"title": f"{'Receipt' if re.search(r'receipt', text or '', re.I) else 'Invoice'} {num}", "number": num, "date": _day(now),
            "due": ("Paid in full, " + _day(now)) if paid else _day(now + dt.timedelta(days=14)),
            "from": biz, "to": who, "item": _what(text, prof), "amount": money, "paid": paid}
    return rows


def blocks(s):
    B = [("h1", s["title"]),
         ("p", f"From: {s['from']}"), ("p", "[Your address]  ·  [Your email]"),
         ("p", f"Bill to: {s['to']}"), ("p", "[Client address or email]"),
         ("h2", "Details"),
         ("li", f"Invoice number: {s['number']}"), ("li", f"Date: {s['date']}"),
         ("li", ("Status: " if s["paid"] else "Due: ") + s["due"]),
         ("h2", "Items"), ("li", f"{s['item']}: {s['amount']}"),
         ("h2", f"Total: {s['amount']}" + (" (paid)" if s["paid"] else "")),
         ("p", "[Payment details: bank or payment link]" if not s["paid"] else "Thank you for your payment."),
         ("note", "Fill in anything in [square brackets] before you send it. Add VAT or tax only if you are registered for it.")]
    return B


def build(user, text):
    """-> {status, title, files, text, build} like system_builder.build."""
    from . import build_kit, system_builder as SB
    s = spec(user, text)
    B = blocks(s)
    fn = SB._slug(s["title"])
    files = {f"{fn}.docx": build_kit.docx_bytes(B, s["title"]), f"{fn}.pdf": build_kit.pdf_bytes(B, s["title"], cta=False), f"{fn}.html": SB.preview_html({"title": s["title"]}, B)}
    m = SB.save(user, "docx", s["title"], files, {"ai": False, "invoice": True})
    fills = [x for x in ("[Amount]" if s["amount"] == "[Amount]" else "", "[Client name]" if s["to"] == "[Client name]" else "", "[Your business name]" if s["from"] == "[Your business name]" else "") if x]
    txt = (f"Here's your {'receipt' if s['title'].startswith('Receipt') else 'invoice'}: **{html.unescape(s['title'])}** for {s['amount']}, dated {s['date']}"
           + (", marked paid" if s["paid"] else f", due {s['due']}") + ". Word, PDF and a preview are on the card. "
           + "Your address, email and payment details are marked [fill-in] so nothing is made up" + (f"; also fill in {', '.join(fills)}" if fills else "") + ". Nothing was sent.")
    return {"status": "done", "title": s["title"], "build": m["id"], "text": txt,
            "files": [{"fmt": "DOCX", "url": SB.url(m["id"], f"{fn}.docx"), "name": f"{fn}.docx"},
                      {"fmt": "PDF", "url": SB.url(m["id"], f"{fn}.pdf"), "name": f"{fn}.pdf"},
                      {"fmt": "Preview", "url": SB.url(m["id"], f"{fn}.html", view=True), "name": "preview"}]}


def t_invoice(turn, sid, c, user):
    res = build(user, turn.user_text or "")
    turn.step(sid, label=f"Built {res['title']}", status="done", detail="Word, PDF and a preview")
    turn.emit({"t": "card", "kind": "files", "title": res["title"], "files": [{"fmt": f["fmt"], "url": f["url"]} for f in res["files"]]})
    turn.say(res["text"])
    return {"tool": "invoice_doc", "final": True, "build": res["build"]}


def router(t, tid, user):
    if not wants(t): return None
    return {"action": "tools", "say": "", "calls": [{"tool": "invoice_doc"}]}, "fast"


def chat(X):
    X.add_area_chat({"invoice_doc": t_invoice}, "Invoice", router,
                    "- invoice_doc: an invoice or receipt as Word + PDF files (amount, client, date; fill-ins for anything not given). \"make me an invoice for £3,000\". args: none")
    if router in X.EXTRA_FAST:
        X.EXTRA_FAST.remove(router); X.EXTRA_FAST.insert(0, router)
