"""monday.com through OAuth (oauth_connect PROV["monday"]). One GraphQL endpoint; the header is the raw token. Tokens don't expire.
  list_boards  boards this grant can see (read)
  create_item  add an item to a board (write gate)
  change_columns  change column values on an item (write gate)
  add_update   post an update on an item (write gate)
Practice never calls monday.com."""
import json
from .. import connections, exec_hub as hub

F = connections.F
API = "https://api.monday.com/v2"

# monday.com wants an API-Version header on every call; a call without one still runs today but will be refused with
# API_VERSION_REQUIRED (HTTP 400) at a date still to be announced (developer.monday.com/api-reference/docs/api-versioning).
VERSION_DEFAULT = "2026-10"
def version():
    from .. import oauth_connect
    return oauth_connect.env("OPERATOR_MONDAY_VERSION") or VERSION_DEFAULT

def _H(ctx): return {"Authorization": str(ctx["conn"].get("token") or ""), "API-Version": version()} if ctx["mode"] == "live" else {}

def _gql(h, ctx, query, variables=None):
    j = h.req("POST", API, headers=_H(ctx), json_body={"query": query, "variables": variables or {}}) or {}
    if j.get("errors") or j.get("error_message"):                               # GraphQL reports errors with HTTP 200
        msg = j.get("error_message") or "; ".join(str(e.get("message")) for e in j.get("errors") or [])
        raise hub.ExError(f"monday.com refused that ({msg[:160]}).", "Check the board/item id and that MBang AI can use that board.", "provider")
    return j.get("data") or {}

def _t(c):
    me = ((hub.Http("monday", "live").req("POST", API, headers={"Authorization": c["token"], "API-Version": version()}, json_body={"query": "query { me { id email } }"}) or {}).get("data") or {}).get("me") or {}
    return (True, f"monday.com account {me.get('email')} connected") if me.get("id") else (False, "monday.com didn't return your account")

connections.CONN.setdefault("monday", dict(label="monday.com", rows=[], login="Your monday.com account",
    how="Press Connect and allow MBang AI to use your boards.", fields=[F("token", "Access token (filled in by Connect)")], test=_t))

def _num(p, k, what):
    v = str(p.get(k) or "").strip()
    if not v.isdigit(): raise hub.ExError(f"Missing or invalid monday.com {what} id.", f"monday.com ids are numbers (from the {what}'s URL).", "invalid")
    return v

def run_boards(h, p, ctx):
    d = _gql(h, ctx, "query { boards (limit: 50) { id name } }")
    return {"boards": [{"id": b.get("id"), "name": b.get("name")} for b in d.get("boards") or []]}

def run_item(h, p, ctx):
    name = str(p.get("name") or "").strip()
    if not name: raise hub.ExError("An item needs a name.", "Give the item a short title.", "invalid")
    cols = p.get("column_values") or {}
    if not isinstance(cols, dict): raise hub.ExError("column_values must be an object of column id to value.", "For example {\"status\": {\"label\": \"Done\"}}.", "invalid")
    q = "mutation ($board: ID!, $name: String!, $cols: JSON) { create_item (board_id: $board, item_name: $name, column_values: $cols) { id } }"
    d = _gql(h, ctx, q, {"board": _num(p, "board_id", "board"), "name": name, "cols": json.dumps(cols)})
    return {"item_id": (d.get("create_item") or {}).get("id")}

def run_columns(h, p, ctx):
    cols = p.get("column_values")
    if not isinstance(cols, dict) or not cols: raise hub.ExError("Say which columns to change.", "For example {\"status\": {\"label\": \"Done\"}}.", "invalid")
    q = "mutation ($board: ID!, $item: ID!, $cols: JSON!) { change_multiple_column_values (board_id: $board, item_id: $item, column_values: $cols) { id } }"
    d = _gql(h, ctx, q, {"board": _num(p, "board_id", "board"), "item": _num(p, "item_id", "item"), "cols": json.dumps(cols)})
    return {"item_id": (d.get("change_multiple_column_values") or {}).get("id")}

def run_update(h, p, ctx):
    body = str(p.get("text") or "").strip()
    if not body: raise hub.ExError("The update is empty.", "Write what to post on the item.", "invalid")
    d = _gql(h, ctx, "mutation ($item: ID!, $body: String!) { create_update (item_id: $item, body: $body) { id } }", {"item": _num(p, "item_id", "item"), "body": body})
    return {"update_id": (d.get("create_update") or {}).get("id")}

def practice(method, url, body):
    q = (body or {}).get("query") or ""
    if "me {" in q: return {"data": {"me": {"id": 1, "email": "practice@example.invalid"}}}
    if "boards" in q: return {"data": {"boards": [{"id": "1000", "name": "Practice board"}]}}
    if "create_update" in q: return {"data": {"create_update": {"id": "3000"}}}
    if "change_multiple_column_values" in q: return {"data": {"change_multiple_column_values": {"id": str(((body or {}).get("variables") or {}).get("item"))}}}
    return {"data": {"create_item": {"id": "2000"}}}

_NO_READ = "monday.com answers every lookup through a POST request, and the read-back check only ever sends GET."
hub.area("monday", "monday.com", "monday", {
    "list_boards": {"gate": None, "run": run_boards, "describe": lambda p: "List the monday.com boards MBang AI can use (read only)"},
    "create_item": {"gate": "write", "run": run_item, "no_verify": _NO_READ, "describe": lambda p: f"Add item '{p.get('name')}' to monday.com board {p.get('board_id')}"},
    "change_columns": {"gate": "write", "run": run_columns, "no_verify": _NO_READ, "describe": lambda p: f"Change column values on monday.com item {p.get('item_id')}"},
    "add_update": {"gate": "write", "run": run_update, "no_verify": _NO_READ, "describe": lambda p: f"Post an update on monday.com item {p.get('item_id')}"},
}, practice, live_note="Creating and updating things in your own account runs straight away; anything sent to other people waits for your approval.", test=_t)
