"""Real domain purchase (domains-v1). Porkbun API v3 shape. OFF until the owner connects Porkbun API keys, and even then gate 'spend':
nothing is bought until the owner taps Approve on a card that shows the exact first-year price. Never auto-approved (always_ask)."""
import time
from .. import connections, exec_hub as hub

F = connections.F
API = "https://api.porkbun.com/api/json/v3"

def _t(c):
    j = hub.Http("domain_registrar", "live").req("POST", f"{API}/ping", json_body={"apikey": c.get("apikey"), "secretapikey": c.get("secret")})
    return j.get("status") == "SUCCESS", "Porkbun API keys work"

connections.CONN.setdefault("porkbun", dict(
    label="Porkbun (domain registrar)", rows=[], login="Your Porkbun account",
    how="Porkbun → Account → API Access → Create API key. Turn on API access for the domains you want managed. Purchases still need your tap every time.",
    fields=[F("apikey", "API key"), F("secret", "Secret API key")], test=_t))

def run_register(h, p, ctx):
    c = ctx["conn"]; d = p["domain"]
    j = h.req("POST", f"{API}/domain/create/{d}", json_body={**({"apikey": c.get("apikey"), "secretapikey": c.get("secret")} if ctx["mode"] == "live" else {}),
                                                             "cost": int(round(float(p["price"]) * 100)), "agreeToTerms": "yes"})
    if ctx["mode"] == "live" and j.get("status") == "SUCCESS":
        from .. import domain_agent as da
        with da._L:
            cn = da._c()
            try:
                cn.execute("INSERT OR REPLACE INTO domain_registry(domain,registrar,status,tenant,username,slug,price,currency,created,expires,dns,sandbox,label,decided_by,approval_id) "
                           "VALUES(?,?,?,?,?,?,?,?,?,?,?,0,?,?,?)", (d, "porkbun", "registered", ((__import__("operator_ai.tenancy", fromlist=["x"]).current() or {}).get("id") or "main"), "owner", p.get("slug"), p["price"],
                                                                   p.get("currency") or "USD", time.time(), time.time() + 365 * 86400, "[]", "REAL registration (owner approved)", "owner", ctx.get("action")))
            finally: cn.close()
    return {"domain": d, "status": j.get("status"), "order": j.get("orderId") or j.get("id"), "charged": p["price"] if ctx["mode"] == "live" else 0}

def practice(method, url, body):
    if "/domain/create/" in url: return {"status": "SUCCESS", "orderId": hub.fake_id("order"), "note": "practice: nothing bought"}
    return {"status": "SUCCESS"}

hub.area("domain_registrar", "Domain purchase (real registrar)", "porkbun", {
    "register": {"gate": "spend", "always_ask": True, "run": run_register,
                 "no_verify": "The registrar only answers requests sent as POST, and a read-back here may only read (GET), so the purchase is not looked up again. The registrar's own answer is what is reported.",
                 "money": lambda p: float(p.get("price") or 0),
                 "describe": lambda p: f"Buy {p.get('domain')} at Porkbun for {hub.fmt_money(p.get('price'), p.get('currency') or 'USD')} (first year"
                                       + (f", renews {hub.fmt_money(p.get('renewal'), p.get('currency') or 'USD')}/yr" if p.get("renewal") else "") + ")"},
}, practice, live_note="Buys only after your tap, at the exact price shown. Never automatic.", spend=True, test=_t)

# ------------------------------------------------------------------ chat: "find a domain and build the funnel for <brand>" -> fully autonomous run
import re
R_AUTO = re.compile(r"\b(?:find|get|pick|choose|register|buy|secure|grab)\b[^.?!\n]{0,40}\bdomain\b[^.?!\n]{0,60}\b(?:build|create|make|set up|launch|put|host|publish|move|stick)\b[^.?!\n]{0,40}\b(?:funnel|landing page|pages|site)\b|"
                    r"\b(?:build|create|make|launch)\b[^.?!\n]{0,40}\bfunnel\b[^.?!\n]{0,60}\b(?:on|with)\s+(?:a|its own|a new|their own|my own)\s+(?:new\s+)?domain\b", re.I)
R_BRAND = re.compile(r"\bfor\s+([A-Z][\w&' -]{1,40}?)(?:[,.]|\s+(?:which|that|who|selling|offering|a|an|\u2014|-|on|with|and|then|so|please|but|to)\b|$)")

def chat(X):
    from .. import autofunnel
    def router(t, tid, user):
        if R_AUTO.search(t) and not re.search(r"\b(?:how do i|how to|what is|explain)\b", t, re.I):
            return {"action": "tools", "say": "", "calls": [{"tool": "domain_funnel_auto"}]}, "fast"
    def t_auto(turn, sid, c, user):
        t = turn.user_text
        if user.get("role") not in ("owner", "coach"):
            turn.say("Only the workspace owner or a coach can have me pick a domain and build a funnel on it."); return {"tool": "domain_funnel_auto", "final": True}
        m = R_BRAND.search(t); brand = (c.get("brand") or (m.group(1).strip() if m else "")).strip()
        offer = c.get("offer") or (re.search(r"\b(?:selling|offering|offer is|programme|program)\s+([^.?!\n]{3,80})", t, re.I) or [None, ""])[1]
        if not brand or not offer:   # fix3: fall back to the member's Get started answers
            try:
                from .. import settings as _st; biz = _st.get("business") or {}
                brand = brand or (biz.get("name") or "").strip(); offer = offer or (biz.get("offer") or "").strip()
            except Exception: pass
        if not brand: turn.say("Tell me the brand name (e.g. 'find a domain and build the funnel for Bright Path Coaching')."); return {"tool": "domain_funnel_auto", "final": True}
        turn.step(sid, label=f"Finding a domain for {brand}", status="running")
        res = autofunnel.run(user, brand, offer or "", c.get("niche") or "", thread_id=turn.tid)
        if not res.get("ok"):
            if res.get("candidates"):
                X.table_card(turn, "domain_registrar", f"Domains checked for {brand}", ["Domain", "Score", "Status"],
                             [[r["domain"], r["score"], r["status"]] for r in res["candidates"]], note="Nothing registered. Pick an available name and I'll use it.")
            turn.step(sid, label="No domain registered", status="failed", detail=res.get("why", "")[:200]); turn.say(res.get("why") or "I couldn't secure a domain."); return {"tool": "domain_funnel_auto", "final": True}
        acq = res["acquisition"]
        X.table_card(turn, "domain_registrar", f"Domains checked for {brand}", ["Domain", "Score", "Status"],
                     [[r["domain"], r["score"], r["status"]] for r in acq["candidates"]], note=("SANDBOX registration: no money spent." if res["sandbox"] else ""))
        turn.step(sid, label=f"Registered {res['domain']}" + (" (sandbox)" if res["sandbox"] else ""), status="done", detail=acq["reason"][:200])
        turn.say(f"I picked **{res['domain']}** ({acq['reason']}) and registered it with the {'SANDBOX registrar (no money spent, not a real registration)' if res['sandbox'] else 'registrar'}, "
                 f"pointed its DNS at the funnel host, and built a {res['kind'].upper()} funnel on it ({', '.join(res['pages'])}) from the course framework. "
                 f"Preview: {res['urls'][res['pages'][0]]}. Form entries go straight into your leads. The proof section is a marked placeholder for real results only. "
                 "To buy the domain for real or publish to Netlify, ask me: both come to you as an approval card first.")
        return {"tool": "domain_funnel_auto", "final": True, "domain": res["domain"], "slug": res["slug"]}
    X.add_area_chat({"domain_funnel_auto": t_auto}, "Domain + funnel", router,
                    "- domain_funnel_auto: pick and register (sandbox) the best available domain for a brand, point DNS, and build the funnel on it. args: brand, offer, niche")
    if X.EXTRA_FAST and X.EXTRA_FAST[-1] is router: X.EXTRA_FAST.insert(0, X.EXTRA_FAST.pop())   # ahead of publish_site's domain-check routing
