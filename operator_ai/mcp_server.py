"""Local MCP server (SPEC_MBANG_v2.md §12 row 19): lets Claude, Cursor or another MCP client query the coach. READ-ONLY, auth required.
Transport: MCP "streamable HTTP" JSON-RPC 2.0 at POST /mcp (single JSON responses; no server push). Auth: `Authorization: Bearer <token>`.
Tokens are minted by the owner in the console (shown once, stored hashed), each tied to an app user, so every call runs with that
user's role and the scrub rules. No tool writes, sends, enqueues or changes anything. Zero AI while ai_token_budget is 0."""
import hashlib, json, secrets, time
from . import db, workers, guardrails
from .runtime import scrub

PROTOCOL = "2025-06-18"
def init(): db.x("CREATE TABLE IF NOT EXISTS mcp_tokens(id INTEGER PRIMARY KEY, token_hash TEXT UNIQUE, username TEXT, label TEXT, created REAL, last_used REAL, revoked INTEGER DEFAULT 0)")
def _h(t): return hashlib.sha256(t.encode()).hexdigest()

def mint(username, label, by):
    t = "mcp_" + secrets.token_urlsafe(24)
    db.x("INSERT INTO mcp_tokens(token_hash,username,label,created) VALUES(?,?,?,?)", (_h(t), username, scrub(label or "MCP client")[:60], time.time()))
    db.audit(by, "mcp_token_minted", f"user:{username}", label); return t
def tokens(): return db.q("SELECT id, username, label, created, last_used, revoked FROM mcp_tokens ORDER BY id DESC")
def revoke(tid, by): db.x("UPDATE mcp_tokens SET revoked=1 WHERE id=?", (tid,)); db.audit(by, "mcp_token_revoked", f"mcp:{tid}")
def user_for(auth_header):
    if not auth_header or not auth_header.lower().startswith("bearer "): return None
    r = db.q("SELECT * FROM mcp_tokens WHERE token_hash=? AND revoked=0", (_h(auth_header.split(None, 1)[1].strip()),), one=True)
    if not r: return None
    db.x("UPDATE mcp_tokens SET last_used=? WHERE id=?", (time.time(), r["id"]))
    u = db.q("SELECT username, role, display, student_id FROM users WHERE username=?", (r["username"],), one=True)
    return dict(u) if u else None

READ_SKILLS = [k for k in workers.SKILLS if k not in ("lead_rescue", "sales_call_review")]   # these queue drafts / store consented calls -> not exposed (read-only server)
TOOLS = [
    {"name": "ask_coach", "description": "Ask the programme's coach a question. Answers only from the course material, with citations; flags thin coverage to the owner as provenance metadata.",
     "inputSchema": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]}, "annotations": {"readOnlyHint": True}},
    {"name": "search_library", "description": "Search the course library and return cited passages (lesson/SOP title, line, short quote).",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "k": {"type": "integer", "minimum": 1, "maximum": 8}}, "required": ["query"]}, "annotations": {"readOnlyHint": True}},
    {"name": "list_skills", "description": "List the diagnostic and review skills this user may run.", "inputSchema": {"type": "object", "properties": {}}, "annotations": {"readOnlyHint": True}},
    {"name": "run_skill", "description": "Run one read-only skill (bottleneck, webinar funnel, ad creative, VSL, setter audit, offer check, objections, coaching review, cohort report) on the input you give. Uses the user's business profile.",
     "inputSchema": {"type": "object", "properties": {"skill": {"type": "string", "enum": READ_SKILLS}, "input": {"type": "object"}}, "required": ["skill"]}, "annotations": {"readOnlyHint": True}},
    {"name": "get_business_profile", "description": "Read this user's business profile.", "inputSchema": {"type": "object", "properties": {}}, "annotations": {"readOnlyHint": True}},
]

def _text(obj): return {"content": [{"type": "text", "text": scrub(json.dumps(obj, default=str, indent=1))[:60000]}], "structuredContent": json.loads(scrub(json.dumps(obj, default=str)))}

def call(name, args, user):
    if name == "ask_coach":
        from .channels import ask_coach
        out, label = ask_coach(str(args.get("question", ""))[:2000], user["username"])
        return _text({"answer": out.get("answer"), "covered": out.get("covered"), "citations": out.get("citations"), "label": label or None})
    if name == "search_library":
        ev = workers.evidence(str(args.get("query", ""))[:500], k=max(1, min(8, int(args.get("k") or 5))))
        return _text([{k: e.get(k) for k in ("ref", "title", "line", "quote", "method", "licence")} for e in ev])
    if name == "list_skills": return _text([s for s in workers.catalogue(user["role"]) if s["allowed"] and s["id"] in READ_SKILLS])
    if name == "get_business_profile": return _text(workers.get_profile(user["username"]))
    if name == "run_skill":
        sk = workers.SKILLS.get(args.get("skill"))
        if not sk or args.get("skill") not in READ_SKILLS: raise ValueError("unknown or non-read-only skill")
        if user["role"] not in sk["roles"]: raise PermissionError("this user's role can't run that skill")
        out = sk["fn"](args.get("input") or {}, workers.get_profile(user["username"])["data"]); out.pop("facts", None)
        return _text(out)
    raise KeyError(name)

def handle(msg, user):
    """One JSON-RPC message -> response dict (None for notifications)."""
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    def ok(res): return {"jsonrpc": "2.0", "id": mid, "result": res}
    def err(code, m): return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": m}}
    if mid is None: return None
    if method == "initialize":
        return ok({"protocolVersion": params.get("protocolVersion") or PROTOCOL, "capabilities": {"tools": {"listChanged": False}},
                   "serverInfo": {"name": "mbang-coach", "version": "0.1.0"}, "instructions": "Read-only. Answers cite the course; nothing is sent or changed."})
    if method == "ping": return ok({})
    if method == "tools/list": return ok({"tools": TOOLS})
    if method == "tools/call":
        try:
            res = call(params.get("name"), params.get("arguments") or {}, user)
            db.audit(user["username"], "mcp_tool_call", f"mcp:{params.get('name')}", "read-only"); return ok(res)
        except KeyError: return err(-32602, f"unknown tool {params.get('name')}")
        except (ValueError, PermissionError) as e: return ok({"content": [{"type": "text", "text": str(e)}], "isError": True})
    return err(-32601, f"method not found: {method}")
