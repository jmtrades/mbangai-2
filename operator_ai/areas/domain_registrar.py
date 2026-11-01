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
                 "money": lambda p: float(p.get("price") or 0),
                 "describe": lambda p: f"Buy {p.get('domain')} at Porkbun for {hub.fmt_money(p.get('price'), p.get('currency') or 'USD')} (first year"
                                       + (f", renews {hub.fmt_money(p.get('renewal'), p.get('currency') or 'USD')}/yr" if p.get("renewal") else "") + ")"},
}, practice, live_note="Buys only after your tap, at the exact price shown. Never automatic.", spend=True, test=_t)
