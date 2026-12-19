"""Agent workspace: the operator gives a multi-step goal; the agent plans it, runs each step with a small set of tools
(course KB search, read a doc, analyse a CSV/sheet, read a web page, write a sheet, draft a message) and shows every step.
Nothing leaves the box from here: a drafted message is an approval-queue item, a written sheet is a file in the workspace,
and a live web read needs the tenant switch live_web_read_enabled (OFF by default) plus an SSRF-guarded fetch.
Rules-only (AI off) is a deterministic planner; with AI budget the model may propose the plan, which is validated against
the same tool list and limits before anything runs."""
from . import mbang_method as _mm
import csv, html, http.client, io, ipaddress, json, re, socket, ssl, statistics, time, urllib.parse, urllib.request
from pathlib import Path
from . import db, settings, guardrails
from . import demo_ai as demo_ai_mod
from .verifier import member_exports

FIX = Path(__file__).parent / "fixtures" / "workspace"
DEMO_HOST = "demo.operator.local"   # resolves to a fixture, never the network
MAX_FILE = 2_000_000; MAX_ROWS = 5000; MAX_STEPS = 8; MAX_WEB = 1_000_000
TOOLS = {"kb_search": "Find relevant guidance for this task",
         "read_doc": "Read a document and pull out its structure and checklist items",
         "analyse_table": "Analyse a CSV / sheet: columns, totals, filters, top rows",
         "web_read": "Read one public web page (safety-checked; live reads must be switched on)",
         "write_sheet": "Write a CSV sheet into the workspace (stays in your workspace)",
         "draft_message": "Draft an email / Slack / SMS / WhatsApp / Telegram message into the approval queue"}

def init():
    db.x("""CREATE TABLE IF NOT EXISTS ws_files(id INTEGER PRIMARY KEY, owner TEXT, name TEXT, kind TEXT, text TEXT, created REAL,
            demo INTEGER DEFAULT 0, run_id INTEGER)""")
    db.x("""CREATE TABLE IF NOT EXISTS ws_runs(id INTEGER PRIMARY KEY, owner TEXT, goal TEXT, planner TEXT, plan TEXT, steps TEXT,
            answer TEXT, status TEXT, created REAL, ms INTEGER)""")
    from . import live_ops
    if live_ops.no_fakes(): return   # real databases start with no sample files; demo rows already there are hidden by files()
    if not db.q("SELECT id FROM ws_files WHERE owner='*' AND demo=1", one=True):
        for f, kind in (("demo_leads.csv", "table"), ("demo_onboarding.md", "doc")):
            db.x("INSERT INTO ws_files(owner,name,kind,text,created,demo) VALUES('*',?,?,?,?,1)", (f"DEMO {f}", kind, (FIX / f).read_text(), time.time()))

# ------------------------------------------------------------------ files
def _hide_demo():
    from . import live_ops
    return " AND coalesce(demo,0)=0" if live_ops.no_fakes() else ""
def files(user):
    init()
    return [dict(r) for r in db.q("SELECT id,owner,name,kind,length(text) AS size,created,demo,run_id FROM ws_files WHERE owner IN ('*',?)" + _hide_demo() + " ORDER BY id DESC LIMIT 100",
                                  (user["username"],))]
def get_file(user, fid):
    init(); r = db.q("SELECT * FROM ws_files WHERE id=? AND owner IN ('*',?)" + _hide_demo(), (fid, user["username"]), one=True)
    if not r: raise KeyError(fid)
    return dict(r)
def upload(user, name, text):
    init()
    name = re.sub(r"[^\w .()-]", "_", (name or "file.txt"))[:120]
    if not text or len(text) > MAX_FILE: raise ValueError("file is empty or over 2 MB")
    from . import upload_guard
    upload_guard.check(text)   # a listed malware signature: ValueError -> 400, nothing stored
    kind = "table" if name.lower().endswith((".csv", ".tsv")) else "doc"
    return db.x("INSERT INTO ws_files(owner,name,kind,text,created) VALUES(?,?,?,?,?)", (user["username"], name, kind, text, time.time()))

# ------------------------------------------------------------------ tools
def t_kb_search(query, **_):
    from . import tools, guardrails
    res = tools.search([query], k=6); res, _ = guardrails.screen_results(res)
    ev = tools.evidence_from(res[:4], query=[query])
    picks = tools.extractive(query, ev, n=3)
    return {"query": query, "passages": [{"ref": e["ref"], "title": e["title"], "lines": e["lines"], "quote": e["quote"][:400],
                                          "method": e.get("method")} for e in ev],
            "key_points": [re.sub(r"[*_`]+", "", p.lstrip("- ")) for p in picks], "summary": f"{len(ev)} matching passages" if ev else "nothing in the course covers this"}

def _num(v):
    try: return float(str(v).replace(",", "").replace("£", "").replace("$", "").strip())
    except Exception: return None

def t_analyse_table(text, goal="", name="", **_):
    sample = text[:4096]
    try: dialect = csv.Sniffer().sniff(sample, delimiters=",\t;")
    except Exception: dialect = csv.excel
    rows = list(csv.DictReader(io.StringIO(text), dialect=dialect))[:MAX_ROWS]
    if not rows: raise ValueError("no rows in the table")
    cols = list(rows[0].keys())
    numeric = [c for c in cols if sum(_num(r.get(c)) is not None for r in rows) >= 0.8 * len(rows)]
    cats = {c: {} for c in cols if c not in numeric and len({r.get(c) for r in rows}) <= max(8, len(rows) // 3)}
    for c in cats:
        for r in rows: cats[c][r.get(c)] = cats[c].get(r.get(c), 0) + 1
    g = (goal or "").lower(); filt = None
    for c, vals in cats.items():
        for v in vals:
            if v and re.search(rf"\b{re.escape(str(v).lower())}\b", g): filt = (c, v); break
        if filt: break
    view = [r for r in rows if not filt or r.get(filt[0]) == filt[1]]
    n_top = int(m.group(1)) if (m := re.search(r"\btop\s+(\d{1,3})\b", g)) else 5
    def colscore(c): return sum(w in g for w in re.split(r"[_\s]+", c.lower()) if len(w) > 2)
    by = max(numeric, key=lambda c: (colscore(c), -numeric.index(c))) if numeric else None
    asc = bool(re.search(r"\b(lowest|least|smallest|oldest)\b", g)) or (by and "days" in by and re.search(r"\b(recent|freshest)\b", g))
    top = sorted(view, key=lambda r: (_num(r.get(by)) or 0) * (1 if asc else -1))[:n_top] if by else view[:n_top]
    stats = {c: {"sum": round(sum(_num(r[c]) or 0 for r in view), 2), "mean": round(statistics.mean([_num(r[c]) or 0 for r in view]), 2),
                 "max": max(_num(r[c]) or 0 for r in view)} for c in numeric} if view else {}
    return {"file": name, "rows": len(rows), "columns": cols, "filter": {"column": filt[0], "value": filt[1]} if filt else None,
            "matching_rows": len(view), "sorted_by": by, "order": "ascending" if asc else "descending", "top": top, "stats": stats,
            "breakdown": {c: v for c, v in list(cats.items())[:3]},
            "summary": f"{len(rows)} rows; {len(view)} match{' ' + filt[0] + '=' + str(filt[1]) if filt else ''}; top {len(top)} by {by or 'file order'}"}

def t_read_doc(text, name="", **_):
    lines = [l.rstrip() for l in text.splitlines()]
    heads = [l.lstrip("# ").strip() for l in lines if re.match(r"^#{1,4}\s", l)]
    items, sec = [], ""
    for l in lines:
        if re.match(r"^#{1,4}\s", l): sec = l.lstrip("# ").strip(); continue
        if m := re.match(r"^\s*(?:[-*•]|\d+[.)])\s+(.*)", l): items.append({"section": sec, "item": m.group(1).strip()})
    words = len(re.findall(r"\w+", text))
    return {"file": name, "words": words, "headings": heads[:30], "items": items[:200],
            "summary": f"{words} words, {len(heads)} headings, {len(items)} action items"}

def _private(host):
    try: infos = socket.getaddrinfo(host, None)
    except Exception: raise ValueError("host does not resolve")
    for i in infos:
        ip = ipaddress.ip_address(i[4][0].split("%")[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved: return True
    return False

def _raw_address(host):
    """True for a literal or disguised address (decimal, hex, octal, IPv4-mapped IPv6), not a hostname."""
    h = (host or "").strip().strip("[]").rstrip(".").lower()
    if not h: return False
    try:
        ipaddress.ip_address(h)
        return True
    except ValueError:
        pass
    if re.fullmatch(r"0x[0-9a-f]+", h): return True
    parts = h.split(".")
    return 1 <= len(parts) <= 4 and all(re.fullmatch(r"0x[0-9a-f]+|\d+", p) for p in parts)


def _syntax_check(url):
    u = urllib.parse.urlsplit((url or "").strip())
    if u.scheme not in ("http", "https") or not u.hostname: raise ValueError("only http(s) URLs")
    if u.username or u.password: raise ValueError("URLs with credentials are refused")
    if u.port not in (None, 80, 443): raise ValueError("only ports 80/443")
    if u.hostname == DEMO_HOST: return u
    host = u.hostname.rstrip(".").lower()
    if (_raw_address(host) or re.fullmatch(r"[\d.]+|\[?[0-9a-f:]+\]?", host, re.I) or host == "localhost"
            or host.startswith("localhost.") or host.endswith((".local", ".internal", ".localhost", ".localdomain"))):
        raise ValueError("raw IPs and internal hostnames are refused")
    return u

def check_url(url, resolve=True):
    u = _syntax_check(url)
    if u.hostname == DEMO_HOST: return u
    if resolve and _private(u.hostname): raise ValueError("host resolves to a non-public address, so the read is refused")
    return u

# audit 596beae5 item 27 (DNS rebinding): check_url() resolved the host, then urllib resolved it AGAIN to connect, so a name that
# answered with a public address for the check and 127.0.0.1 / 169.254.169.254 for the connect got through. A live read now
# resolves ONCE (check_pinned), refuses unless EVERY answer is public, and connects to exactly that checked address: the host name
# is never looked up a second time. The Host header and, for https, TLS SNI + certificate verification still use the host name.
# Every redirect hop goes through the same check-then-pin.
def pinned_ips(url):
    """-> (parsed url, every public address, IPv4 first then IPv6). One DNS lookup.

    A single private, loopback, link-local or metadata answer refuses the name (DNS rebinding). Callers try the next
    public address only when the previous one fails to connect."""
    u = _syntax_check(url)
    if u.hostname == DEMO_HOST: raise ValueError("the sample page is a fixture, not a live read")
    try: infos = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except Exception: raise ValueError("host does not resolve") from None
    v4, v6 = [], []
    for i in infos:
        ip = ipaddress.ip_address(i[4][0].split("%")[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved: raise ValueError("host resolves to a non-public address, so the read is refused")
        bucket = v4 if ip.version == 4 else v6
        s = str(ip)
        if s not in bucket: bucket.append(s)
    ips = v4 + v6
    if not ips: raise ValueError("host does not resolve")
    return u, ips

def check_pinned(url):
    """-> (parsed url, the first checked public IP, IPv4 before IPv6). One DNS lookup; raises ValueError like check_url."""
    u, ips = pinned_ips(url)
    return u, ips[0]

class _PinnedHTTPConnection(http.client.HTTPConnection):
    """Connects to the already-checked IP; self.host stays the host name, so the Host header is unchanged."""
    def __init__(self, host, pin_ip, **kw):
        super().__init__(host, **kw); self._pin_ip = pin_ip
    def connect(self):
        self.sock = socket.create_connection((self._pin_ip, self.port), self.timeout)

class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Same pin for https: TCP goes to the checked IP, the TLS handshake (SNI + certificate check) is for the host name."""
    def __init__(self, host, pin_ip, **kw):
        super().__init__(host, **kw); self._pin_ip = pin_ip
    def connect(self):
        sock = socket.create_connection((self._pin_ip, self.port), self.timeout)
        try: self.sock = self._context.wrap_socket(sock, server_hostname=self.host)
        except BaseException:
            sock.close(); raise

MAX_HOPS = 5
def _open_pinned(u, ips, timeout):
    """Connect to the first public address that accepts a socket. Every address was already refused if it was private."""
    last = None
    for ip in ips:
        conn = None
        try:
            if u.scheme == "https":
                ctx = ssl.create_default_context()   # verifies the certificate against the host name
                conn = _PinnedHTTPSConnection(u.hostname, ip, port=u.port or 443, timeout=timeout, context=ctx)
            else:
                conn = _PinnedHTTPConnection(u.hostname, ip, port=u.port or 80, timeout=timeout)
            conn.connect()
            return conn
        except ssl.SSLError:
            raise
        except OSError as e:
            last = e
            try:
                if conn: conn.close()
            except Exception: pass
    raise OSError("couldn't reach that site") from last

def _fetch_pinned(url, timeout=8):
    """GET with every hop checked and pinned. -> (final url, content type, body bytes capped at MAX_WEB)."""
    for _ in range(MAX_HOPS + 1):
        u, ips = pinned_ips(url)   # the first URL and every redirect target: resolved once, validated, pinned
        try: conn = _open_pinned(u, ips, timeout)
        except ssl.SSLError:
            raise
        except OSError: raise ValueError("couldn't reach that site") from None
        try:
            conn.request("GET", (u.path or "/") + (("?" + u.query) if u.query else ""),
                         headers={"User-Agent": "OperatorAI-workspace/1.0 (read-only)", "Accept-Encoding": "identity", "Connection": "close"})
            r = conn.getresponse()
            if r.status in (301, 302, 303, 307, 308):
                loc = r.getheader("Location")
                if not loc: raise ValueError("redirect without a target")
                url = urllib.parse.urljoin(u.geturl(), loc); continue
            if r.status >= 400: raise ValueError(f"the page answered HTTP {r.status}")
            return u.geturl(), (r.getheader("Content-Type") or ""), r.read(MAX_WEB)
        finally:
            conn.close()
    raise ValueError("too many redirects")

def _text(htm):
    t = re.search(r"<title[^>]*>(.*?)</title>", htm, re.S | re.I)
    body = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", htm)
    body = re.sub(r"(?i)<(br|/p|/h\d|/li|/div)[^>]*>", "\n", body); body = re.sub(r"<[^>]+>", " ", body)
    body = re.sub(r"[ \t]+", " ", html.unescape(body)); body = re.sub(r"\n\s*\n+", "\n", body).strip()
    return (html.unescape(t.group(1)).strip() if t else ""), body

def t_web_read(url, full=False, **_):
    u = check_url(url, resolve=False)   # syntax/port/host checks first; DNS only once the switch allows a live read
    if u.hostname == DEMO_HOST:
        title, body = _text((FIX / "demo_web_page.html").read_text()); mode = "DEMO fixture (no network)"
    else:
        if settings.get("live_web_read_enabled", False) is not True:
            raise PermissionError("Reading live web pages is not switched on for this workspace yet. The sample page works.")
        _final, ctype, raw = _fetch_pinned(url)   # one lookup per hop, connection pinned to the checked address
        if "html" not in ctype and "text" not in ctype: raise ValueError("not a text/html page")
        title, body = _text(raw.decode("utf-8", "replace")); mode = "live read (switch ON)"
    prices = re.findall(r"[£$€]\s?\d[\d,]*(?:\.\d\d)?", body)
    claims = [s.strip() for s in re.split(r"(?<=[.!?\n])\s+", body) if re.search(r"\b(guarantee|promise|in \d+ days|first client|income|\d+k)\b", s, re.I)]
    return {"url": u.geturl(), "mode": mode, "title": title[:200], "text": body if full else body[:4000], "prices": prices[:10], "claims_to_check": claims[:5],
            "summary": f"{len(body.split())} words read; {len(prices)} prices; {len(claims)} claims flagged to check"}

def t_write_sheet(user, run_id, name, rows):
    if not rows: raise ValueError("nothing to write")
    cols = list(dict.fromkeys(k for r in rows for k in r))
    buf = io.StringIO(); w = csv.DictWriter(buf, fieldnames=cols); w.writeheader(); [w.writerow(r) for r in rows]
    fid = db.x("INSERT INTO ws_files(owner,name,kind,text,created,demo,run_id) VALUES(?,?,?,?,?,?,?)",
               (user["username"], name, "output", buf.getvalue(), time.time(), int(bool(user.get("demo", 1))), run_id))
    return {"file_id": fid, "name": name, "rows": len(rows), "columns": cols, "summary": f"wrote {name} ({len(rows)} rows) into the workspace"}

CH_RX = [("slack", r"\bslack\b"), ("whatsapp", r"\bwhats ?app\b"), ("telegram", r"\btelegram\b"), ("sms", r"\b(sms|text message)\b"), ("email", r".")]
def t_draft_message(user, run_id, goal, ctx):
    from . import llm, tools
    ch = next(c for c, rx in CH_RX if re.search(rx, goal, re.I))
    lead = (ctx.get("table") or {}).get("top", [None])[0] if (ctx.get("table") or {}).get("top") else None
    team = bool(re.search(r"\b(team|internal|colleague|coach(es)?|staff)\b", goal, re.I)) or ch == "slack"
    to = "#team (DEMO)" if team else (lead.get("email") if lead and lead.get("email") else "DEMO recipient")
    first = re.sub(r"^DEMO\s+", "", (lead or {}).get("name", "")).split(" ")[0] if lead and not team else ""
    kb = ctx.get("kb") or {}; pts = kb.get("key_points") or []
    refs = [p["ref"] for p in kb.get("passages", [])][:2]
    body, how = None, "rules-only template (AI off)"
    use_ai, demo_ai = demo_ai_mod.gate()
    if use_ai:
        try:
            facts = json.dumps({"lead": lead, "doc": (ctx.get("doc") or {}).get("summary"), "web": (ctx.get("web") or {}).get("summary"),
                                "course_points": pts[:3]})[:3000]
            persona = tools.persona("coach" if team else "copy")
            body, _ = demo_ai_mod.call(lambda: llm.chat(persona + "\nDraft a short message (under 120 words) for a person to review before sending. No income claims, "
                               "no guarantees, no invented facts; use only the FACTS. Never mention their budget or internal notes to them. Return ONLY the message body "
                               "(no subject line, no preface, no notes, no word count, no placeholders like [Your Name]); end with 'Best,'.", f"GOAL: {goal}\nCHANNEL: {ch}\nFACTS: {facts}", max_tokens=300, temperature=0.3), demo_ai)
            from . import voice_style
            body = member_exports.guidance(_clean_draft(body))
            if body and team: body = voice_style.depersonalise(body)   # team notes are the assistant talking; prospect drafts are the student's own words
            if body and [f for f in guardrails.scan(body) if f["group"] in ("claims", "identity", "pricing")]: body = None
            how = "AI draft from the step results" + (" (DEMO, on the owner's AI budget)" if demo_ai else "")
        except Exception: body = None
    if not body:
        if team:
            bits = [f"Quick update from the workspace run #{run_id}:"]
            for k in ("table", "doc", "web"):
                if ctx.get(k): bits.append(f"- {k}: {ctx[k]['summary']}")
            for it in (ctx.get("doc") or {}).get("items", [])[:3]: bits.append(f"  • {it['section']}: {it['item']}")
            if ctx.get("sheet"): bits.append(f"- Sheet saved in the workspace: {ctx['sheet']['name']}")
            if pts and (point := member_exports.guidance(pts[0])): bits.append(f"- Suggested next step: {point[:220]}")
            bits.append("Shout if anything looks off before we act on it.")
        else:
            bits = [f"Hi {first or 'there'},", "", "Following up on our last chat. I wanted to check whether you still want to look at this properly.",
                    "Would a 20-minute call this week help to see whether it's a fit? Happy to work around you.", "", "Best,"]
        body = "\n".join(bits)
    subj = "Team update" if team else "Following up"
    qid = db.enqueue(None, "workspace", "workspace-draft", ch, to, subj, body,
                     meta={"workspace_run": run_id, "drafted_by": how, "reviewer_context": (lead or {}).get("notes", "") if not team else "", "course_refs": refs, "prospect_facing": not team,
                           "prior_contact": "existing DEMO lead in the uploaded list" if not team else "internal"}, demo=bool(user.get("demo", 1)))
    st = db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)["status"]
    return {"queue_id": qid, "channel": ch, "to": to, "subject": subj, "body": body, "drafted_by": how, "queue_status": st,
            "summary": f"{ch} draft to {to} is waiting in the approval queue (#{qid}, {st})"}

def _clean_draft(t):
    t = (t or "").strip()
    t = re.sub(r"(?is)^.*?\n-{3,}\s*\n", "", t) if re.match(r"(?i)^(here'?s|here is|sure|below)", t) else t
    t = re.sub(r"(?is)\n-{3,}.*$", "", t)
    t = re.sub(r"(?im)^\s*subject:.*\n+", "", t)
    t = re.sub(r"(?i)\(word count[^)]*\)", "", t)
    t = re.sub(r"\[(your name|name|company)\]", "", t, flags=re.I)
    return t.strip() or None

# ------------------------------------------------------------------ planner
URL_RX = re.compile(r"https?://[^\s<>\"')]+")
KB_RX = re.compile(r"\b(course|programme|program|guidance|advice|framework|playbook|best practice|how (do|to|should)|what does .* say|method|script)\b", re.I)
SHEET_RX = re.compile(r"\b(sheet|spreadsheet|csv|table|checklist|export|tracker)\b", re.I)
DRAFT_RX = re.compile(r"\b(draft|email|message|reply|slack|dm|whats ?app|telegram|sms|follow[- ]?up (email|message|note))\b", re.I)

def _kb_query(goal):
    g = URL_RX.sub(" ", goal)
    parts = [p for p in re.split(r"[.;,]|\band then\b|\bthen\b", g) if KB_RX.search(p)]
    q = (parts[0] if parts else g)
    q = re.sub(r"(?i)\b(check|see|look up|find|search|what|does|do|the|our|course|programme|program|say(s)?|about|guidance|on|for|in)\b", " ", q)
    return re.sub(r"\s+", " ", q).strip() or goal[:200]

def plan_rules(goal, file_rows):
    steps = []
    for f in file_rows: steps.append({"tool": "analyse_table" if f["kind"] == "table" else "read_doc", "file_id": f["id"], "why": f"read {f['name']}"})
    for u in URL_RX.findall(goal)[:2]: steps.append({"tool": "web_read", "url": u.rstrip(".,"), "why": "read the page"})
    if KB_RX.search(goal) or not steps: steps.append({"tool": "kb_search", "query": _kb_query(goal), "why": "check relevant guidance"})
    if SHEET_RX.search(goal) and steps: steps.append({"tool": "write_sheet", "why": "save the result as a sheet"})
    if DRAFT_RX.search(goal): steps.append({"tool": "draft_message", "why": "draft the outward message (approval first)"})
    return steps[:MAX_STEPS]

def plan_ai(goal, file_rows):
    from . import llm
    use_ai, demo_ai = demo_ai_mod.gate()
    if not use_ai: return None
    try:
        web_on = settings.get("live_web_read_enabled", False) is True
        offer = {k: v for k, v in TOOLS.items() if (k != "web_read" or web_on or URL_RX.search(goal)) and (k != "draft_message" or DRAFT_RX.search(goal))}
        out, _ = demo_ai_mod.call(lambda: llm.chat("Plan a multi-step task using ONLY these tools: " + json.dumps(offer) + ". Return JSON {\"steps\":[{\"tool\":...,"
                          "\"file_id\"?:int,\"url\"?:str,\"query\"?:str,\"why\":str}]} with at most 8 steps. Outward messages only via draft_message. "
                          "For advice, plans or how-to goals, search the course first (kb_search); the final written answer is composed for you after the steps.",
                          f"GOAL: {goal}\nFILES: {json.dumps([{'id': f['id'], 'name': f['name'], 'kind': f['kind']} for f in file_rows])}",
                          json_mode=True, max_tokens=400, temperature=0), demo_ai)
        out = out if isinstance(out, dict) else json.loads(out)
        steps = [s for s in out.get("steps", []) if isinstance(s, dict) and s.get("tool") in offer][:MAX_STEPS]
        if not web_on: steps = [s for s in steps if s["tool"] != "web_read" or (s.get("url") or "") in goal or urllib.parse.urlparse(s.get("url") or "").hostname == DEMO_HOST]   # no guessed live reads while the switch is off
        if not any(s["tool"] in ("kb_search", "analyse_table", "read_doc", "web_read") for s in steps): steps = [{"tool": "kb_search", "query": _kb_query(goal), "why": "check relevant guidance"}] + steps
        ok_ids = {f["id"] for f in file_rows}
        steps = [s for s in steps if s["tool"] not in ("analyse_table", "read_doc") or s.get("file_id") in ok_ids]
        steps = [s for s in steps if s["tool"] != "write_sheet" or "file_id" not in s or s.get("file_id") in ok_ids]
        # every attached file and pasted URL is read even if the model skipped it (rules floor under the AI plan)
        have = {s.get("file_id") for s in steps}; urls = {s.get("url") for s in steps}
        must = [x for x in plan_rules(goal, file_rows) if x["tool"] in ("analyse_table", "read_doc", "web_read") and x.get("file_id", x.get("url")) not in (have | urls)]
        steps = (must + steps)[:MAX_STEPS]
        if DRAFT_RX.search(goal) and not any(s["tool"] == "draft_message" for s in steps): steps = steps[:MAX_STEPS - 1] + [{"tool": "draft_message", "why": "draft the outward message (approval first)"}]
        return steps or None
    except Exception:
        return None

@_mm.applies(kind='planning', text='goal')
def run(user, goal, file_ids=()):
    init()
    goal = (goal or "").strip()[:2000]
    if len(goal) < 8: raise ValueError("describe the task in a sentence")
    frows = [get_file(user, int(i)) for i in list(file_ids)[:4]]
    t0 = time.time()
    plan = plan_ai(goal, frows); planner = ("AI planner (validated" + (", DEMO on the owner's AI budget)" if demo_ai_mod.gate()[1] else ")")) if plan else "rules planner (AI off)"
    plan = plan or plan_rules(goal, frows)
    rid = db.x("INSERT INTO ws_runs(owner,goal,planner,plan,steps,status,created) VALUES(?,?,?,?,?,?,?)",
               (user["username"], goal, planner, json.dumps(plan), "[]", "running", time.time()))
    ctx, done = {}, []
    for i, s in enumerate(plan, 1):
        st = time.time(); rec = {"n": i, "tool": s["tool"], "why": s.get("why", ""), "input": {k: v for k, v in s.items() if k not in ("tool", "why")}}
        try:
            if s["tool"] in ("analyse_table", "read_doc"):
                f = next(f for f in frows if f["id"] == s["file_id"])
                out = (t_analyse_table if s["tool"] == "analyse_table" else t_read_doc)(f["text"], goal=goal, name=f["name"])
                ctx["table" if s["tool"] == "analyse_table" else "doc"] = out
            elif s["tool"] == "web_read": out = t_web_read(s.get("url", "")); ctx["web"] = out
            elif s["tool"] == "kb_search": out = t_kb_search(s.get("query") or goal); ctx["kb"] = out
            elif s["tool"] == "write_sheet":
                rows = (ctx.get("table") or {}).get("top") or [{"section": it["section"], "item": it["item"], "owner": "", "done": "no"} for it in (ctx.get("doc") or {}).get("items", [])]
                if not rows and ctx.get("kb"): rows = member_exports.sheet_rows(ctx["kb"], user)
                out = t_write_sheet(user, rid, f"run{rid}_result.csv", rows); ctx["sheet"] = out
            elif s["tool"] == "draft_message": out = t_draft_message(user, rid, goal, ctx); ctx["draft"] = out
            else: raise ValueError("unknown tool")
            rec.update(status="ok", output=out, summary=out.get("summary", ""))
        except PermissionError as e: rec.update(status="blocked", summary=str(e))
        except Exception: rec.update(status="error", summary="This step did not finish. Check the input and any drafts before retrying.")
        rec["ms"] = int((time.time() - st) * 1000); done.append(rec)
        db.x("UPDATE ws_runs SET steps=? WHERE id=?", (json.dumps(done, default=str), rid))
    written = _compose(goal, ctx)
    answer = _answer(goal, done, ctx, composed=bool(written))
    if written: answer = written + "\n\n" + answer
    ms = int((time.time() - t0) * 1000); status = "done" if all(d["status"] == "ok" for d in done) else "done with issues"
    db.x("UPDATE ws_runs SET answer=?, status=?, ms=? WHERE id=?", (answer, status, ms, rid))
    db.audit(user["username"], "workspace_run", f"ws_run:{rid}", f"{len(done)} steps, {status}")
    return get_run(user, rid)

def _answer(goal, done, ctx, composed=False):
    out = []
    if t := ctx.get("table"):
        out.append(f"Table: {t['summary']}.")
        if t["top"]: out.append("Top: " + "; ".join(", ".join(str(v) for k, v in list(r.items())[:1]) + (f" ({t['sorted_by']} {r.get(t['sorted_by'])})" if t["sorted_by"] else "") for r in t["top"][:5]) + ".")
    if d := ctx.get("doc"): out.append(f"Document: {d['summary']}.")
    if w := ctx.get("web"):
        out.append(f"Web page '{w['title']}': {w['summary']}" + (f"; prices {', '.join(w['prices'][:3])}" if w["prices"] else "") + ".")
        if w["claims_to_check"]: out.append(f"Claim on that page to treat with care: \"{w['claims_to_check'][0][:160]}\".")
    if k := ctx.get("kb"):
        out.append(f"Course: {k['summary']}." + (f" Key point: {k['key_points'][0][:260]}" if k["key_points"] and not composed else ""))
    if s := ctx.get("sheet"): out.append(f"Sheet: {s['summary']}.")
    if m := ctx.get("draft"): out.append(f"Draft: {m['summary']}. Nothing is sent until someone approves it.")
    bad = [d for d in done if d["status"] != "ok"]
    if bad: out.append("Not done: " + "; ".join(f"step {d['n']} {d['tool']}: {d['summary']}" for d in bad))
    return "\n".join(out) or "Nothing to report."

def _compose(goal, ctx):
    """The written result the person asked for (a plan, a checklist, an explanation), grounded in what the steps found, with [S#] refs to the course passages.
    Anything not from the course passages is labelled. Returns None when AI is off or there is nothing to ground on."""
    if ctx.get("draft") and not ctx.get("kb"): return None
    src = {"course": [{"ref": p["ref"], "title": p["title"], "quote": p["quote"][:350]} for p in (ctx.get("kb") or {}).get("passages", [])[:4]],
           "table": (ctx.get("table") or {}).get("summary"), "doc": (ctx.get("doc") or {}).get("summary"), "web": (ctx.get("web") or {}).get("summary")}
    if not any(src.values()): return None
    use_ai, demo_ai = demo_ai_mod.gate()
    if not use_ai: return None
    from . import llm, tools, voice_style
    try:
        txt, _ = demo_ai_mod.call(lambda: llm.chat(tools.persona("coach") + "\nWrite the result the GOAL asks for (a plan, list or explanation), under 220 words, short lines, "
                                  "built on the SOURCES. Put the course ref like [S1] at the end of each sentence it supports. If you add anything the course passages don't say, "
                                  "put it under a final line 'Extra plays:'. No income claims, no guarantees, no invented results, no first-person life stories.",
                                  f"GOAL: {goal}\nSOURCES: {json.dumps(src, ensure_ascii=False)[:3500]}", max_tokens=500, temperature=0.3), demo_ai)
        txt = voice_style.lead_cites(voice_style.depersonalise(_clean_draft(txt) or ""))
        if not txt or [f for f in guardrails.scan(txt) if f["group"] in ("claims", "identity")]: return None
        refs = {p["ref"] for p in src["course"]}
        txt = re.sub(r"\[(S\d+)\]", lambda m: m.group(0) if m.group(1) in refs else "", txt)   # only refs that exist
        return txt.strip()
    except Exception:
        return None

def get_run(user, rid):
    init()
    r = db.q("SELECT * FROM ws_runs WHERE id=? AND (owner=? OR ?)", (rid, user["username"], int(user["role"] == "owner")), one=True)
    if not r: raise KeyError(rid)
    d = dict(r); d["plan"] = json.loads(d["plan"] or "[]"); d["steps"] = json.loads(d["steps"] or "[]")
    return member_exports.workspace_run(d, user)

def runs(user):
    init()
    return [dict(r) for r in db.q("SELECT id,goal,planner,status,created,ms FROM ws_runs WHERE owner=? ORDER BY id DESC LIMIT 30", (user["username"],))]
