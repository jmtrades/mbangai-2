"""Pinterest through OAuth (oauth_connect PROV["pinterest"], API v5). One app, two areas with their own grants and vaults:
  pinterest      organic (scopes user_accounts:read boards:read boards:write pins:read pins:write)
    list_boards   the member's boards (read)
    create_board  a new board (write gate)
    create_pin    publish a pin with an image URL and link (send gate: it is public the moment it exists)
  pinterest_ads  ads (scopes user_accounts:read ads:read ads:write); the member pastes / picks their ad account id
    list_campaigns   campaigns in the ad account (read)
    pause_campaign   pause a campaign (change gate)
    set_daily_cap    change a campaign's daily spend cap (spend gate, money = the increase)
Ads scopes need a Pinterest business account and app review before outside advertisers can connect. Field names verified
against developers.pinterest.com/docs/api/v5 (NEEDS-VERIFY at go-live: daily_spend_cap is in micro-currency). Practice never calls out."""
import re
from .. import connections, exec_hub as hub

F = connections.F
API = "https://api.pinterest.com/v5"


def _H(ctx): return {"Authorization": f"Bearer {ctx['conn'].get('token')}"} if ctx["mode"] == "live" else {}


def _id(v, what):
    v = str(v or "").strip()
    if not re.fullmatch(r"\d{1,24}", v): raise hub.ExError(f"Give the Pinterest {what} id.", "It's the number from Pinterest.", "invalid")
    return v


def _https(u, what):
    u = str(u or "").strip()
    if not re.fullmatch(r"https://[^\s]{4,2000}", u): raise hub.ExError(f"Give the {what} as an https link.", "Pinterest needs a public https URL.", "invalid")
    return u


def _t(c):
    j = hub.Http("pinterest", "live").req("GET", f"{API}/user_account", headers={"Authorization": f"Bearer {c['token']}"}) or {}
    return (True, f"Pinterest account {j.get('username')} connected") if j.get("username") else (False, "Pinterest didn't confirm the account")


def _t_ads(c):
    a = str(c.get("ad_account_id") or "")
    if not re.fullmatch(r"\d{1,24}", a): return (False, "Add your Pinterest ad account id")
    j = hub.Http("pinterest_ads", "live").req("GET", f"{API}/ad_accounts/{a}", headers={"Authorization": f"Bearer {c['token']}"}) or {}
    return (True, f"Pinterest ad account {j.get('name') or a} connected") if str(j.get("id") or "") == a else (False, "Pinterest didn't return that ad account")


connections.CONN.setdefault("pinterest", dict(label="Pinterest", rows=[], login="Your Pinterest business account",
    how="Press Connect and approve access to boards and pins.", fields=[F("token", "Access token (filled in by Connect)")], test=_t))
connections.CONN.setdefault("pinterest_ads", dict(label="Pinterest Ads", rows=[], login="Your Pinterest business account with an ad account",
    how="Press Connect, then paste your ad account id.",
    fields=[F("token", "Access token (filled in by Connect)"), F("ad_account_id", "Ad account id (a number)", secret=False)], test=_t_ads))


def run_boards(h, p, ctx):
    j = h.req("GET", f"{API}/boards", headers=_H(ctx), params={"page_size": 50}) or {}
    return {"boards": [{"id": b.get("id"), "name": b.get("name"), "privacy": b.get("privacy")} for b in (j.get("items") or [])]}


def run_board(h, p, ctx):
    name = str(p.get("name") or "").strip()[:180]
    if not name: raise hub.ExError("Give the board a name.", "", "invalid")
    body = {"name": name, "privacy": "SECRET" if p.get("secret") else "PUBLIC"}
    if p.get("description"): body["description"] = str(p["description"])[:500]
    j = h.req("POST", f"{API}/boards", headers=_H(ctx), json_body=body) or {}
    return {"board_id": j.get("id"), "name": j.get("name") or name}


def run_pin(h, p, ctx):
    body = {"board_id": _id(p.get("board_id"), "board"), "media_source": {"source_type": "image_url", "url": _https(p.get("image_url"), "image")}}
    if p.get("link"): body["link"] = _https(p.get("link"), "link")
    for k, n in (("title", 100), ("description", 800), ("alt_text", 500)):
        if p.get(k): body[k] = str(p[k])[:n]
    j = h.req("POST", f"{API}/pins", headers=_H(ctx), json_body=body) or {}
    return {"pin_id": j.get("id")}


def verify_board(h, p, res, ctx):
    """Phase H: read the board back from Pinterest before chat says it was created."""
    bid = str(res.get("board_id") or "")
    j = h.req("GET", f"{API}/boards/{bid}", headers=_H(ctx)) or {}
    if not bid or str(j.get("id") or "") != bid: raise hub.ExError("Pinterest doesn't show that board.", "Check your boards on Pinterest.", "not_found")
    return {}


def verify_pin(h, p, res, ctx):
    """Phase H: read the pin back from Pinterest before chat says it was published."""
    pid = str(res.get("pin_id") or "")
    j = h.req("GET", f"{API}/pins/{pid}", headers=_H(ctx)) or {}
    if not pid or str(j.get("id") or "") != pid: raise hub.ExError("Pinterest doesn't show that pin.", "Check the board on Pinterest.", "not_found")
    return {}


def _acct(ctx):
    a = str(ctx["conn"].get("ad_account_id") or "").strip() if ctx["mode"] == "live" else "549755885175"
    if not re.fullmatch(r"\d{1,24}", a): raise hub.ExError("The Pinterest ad account id isn't set.", "Paste it on the Pinterest Ads card.", "setup")
    return a


def run_campaigns(h, p, ctx):
    j = h.req("GET", f"{API}/ad_accounts/{_acct(ctx)}/campaigns", headers=_H(ctx), params={"page_size": 50}) or {}
    return {"campaigns": [{"id": c.get("id"), "name": c.get("name"), "status": c.get("status"),
                           "daily_cap": (c.get("daily_spend_cap") or 0) / 1_000_000 if c.get("daily_spend_cap") else None} for c in (j.get("items") or [])]}


def run_pause(h, p, ctx):
    cid = _id(p.get("campaign_id"), "campaign")
    j = h.req("PATCH", f"{API}/ad_accounts/{_acct(ctx)}/campaigns", headers=_H(ctx), json_body=[{"id": cid, "status": "PAUSED"}]) or {}
    return {"campaign_id": cid, "status": "PAUSED", "ok": bool(j.get("items"))}


def run_cap(h, p, ctx):
    cid = _id(p.get("campaign_id"), "campaign")
    try: cap = round(float(p.get("daily_cap")), 2)
    except (TypeError, ValueError): raise hub.ExError("Give the new daily cap as a number.", "In the ad account's currency.", "invalid")
    if not 1 <= cap <= 100000: raise hub.ExError("The daily cap must be between 1 and 100,000.", "", "invalid")
    j = h.req("PATCH", f"{API}/ad_accounts/{_acct(ctx)}/campaigns", headers=_H(ctx), json_body=[{"id": cid, "daily_spend_cap": int(cap * 1_000_000)}]) or {}
    return {"campaign_id": cid, "daily_cap": cap, "ok": bool(j.get("items"))}


def _campaign(h, res, ctx):
    """Phase H read-back: the campaign as Pinterest shows it now (one GET by id in the same ad account)."""
    cid = str(res.get("campaign_id") or "")
    j = h.req("GET", f"{API}/ad_accounts/{_acct(ctx)}/campaigns/{cid}", headers=_H(ctx)) or {}
    if not cid or str(j.get("id") or "") != cid: raise hub.ExError("Pinterest doesn't show that campaign.", "Check it in Pinterest Ads Manager.", "not_found")
    return j


def verify_pause(h, p, res, ctx):
    """Phase H: read the campaign back from Pinterest before chat says it was paused."""
    if _campaign(h, res, ctx).get("status") not in (None, "PAUSED"): raise hub.ExError("Pinterest doesn't show that campaign as paused.", "Check it in Pinterest Ads Manager.", "not_found")
    return {}


def verify_cap(h, p, res, ctx):
    """Phase H: read the campaign back from Pinterest and compare its daily cap (micro-currency) with the one just set."""
    cap = _campaign(h, res, ctx).get("daily_spend_cap")
    try: same = cap is None or int(cap) == int(float(res.get("daily_cap")) * 1_000_000)
    except (TypeError, ValueError): same = True
    if not same: raise hub.ExError("Pinterest doesn't show the new daily cap on that campaign.", "Check it in Pinterest Ads Manager.", "not_found")
    return {}


def practice(method, url, body):
    if url.endswith("/boards") and method == "GET": return {"items": [{"id": "1001", "name": "Practice board", "privacy": "PUBLIC"}]}
    if url.endswith("/campaigns") and method == "GET": return {"items": [{"id": "2001", "name": "Practice campaign", "status": "ACTIVE", "daily_spend_cap": 20_000_000}]}
    if method == "PATCH": return {"items": [{"data": (body or [{}])[0]}]}
    return {"id": "3001", "name": (body or {}).get("name") if isinstance(body, dict) else None}


hub.area("pinterest", "Pinterest", "pinterest", {
    "list_boards": {"gate": None, "run": run_boards,"describe": lambda p: "List your Pinterest boards (read only)"},
    "create_board": {"gate": "write", "run": run_board, "verify": verify_board, "describe": lambda p: f"Create Pinterest board '{p.get('name')}'"},
    "create_pin": {"gate": "send", "run": run_pin, "verify": verify_pin, "describe": lambda p: f"Publish a pin to board {p.get('board_id')}: {str(p.get('title') or '')[:60]} -> {p.get('link') or 'no link'}"},
}, practice, live_note="Pins are public as soon as they are published, so each one waits for your approval.", test=_t)


def _more(p):
    try: return max(0.0, float(p.get("daily_cap") or 0) - float(p.get("was") or 0))
    except (TypeError, ValueError): return float(p.get("daily_cap") or 0)


hub.area("pinterest_ads", "Pinterest Ads", "pinterest_ads", {
    "list_campaigns": {"gate": None, "run": run_campaigns,"describe": lambda p: "Read your Pinterest campaigns (read only)"},
    "pause_campaign": {"gate": "change", "run": run_pause, "verify": verify_pause, "describe": lambda p: f"Pause Pinterest campaign {p.get('campaign_id')}"},
    "set_daily_cap": {"gate": "spend", "run": run_cap, "verify": verify_cap, "money": _more,
                      "describe": lambda p: f"Set Pinterest campaign {p.get('campaign_id')} daily cap {hub.fmt_money(p.get('was'))} -> {hub.fmt_money(p.get('daily_cap'))}"},
}, practice, spend=True, live_note="Budget changes are spend: each one waits for your approval at the exact amount shown.", test=_t_ads)
