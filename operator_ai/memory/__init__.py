"""Presentation data for the current workspace. No reading or editing neighbouring workspace databases."""

import json
import re
import time
from .. import verifier as V

CONTEXT = re.compile(
    r"\b(?:(?:my|our|a|this|the) (?:client|prospect|customer)(?:['’]s)? (?:is|has|wants|needs|runs|sells|does|earns|charges|owns|says|said)|for (?:my|our|a) (?:client|prospect)|hypothetical(?:ly)?|example|suppose|imagine|test scenario|roleplay)\b",
    re.I,
)
CLIENT = re.compile(
    r"^(?:my|our) client (?:is|has|wants|needs|runs|sells|does|earns|charges|owns)\b",
    re.I,
)
REF = re.compile(r"(?:dl:|/deliverables/|deliverable #)(\d+)")


def reference(row):
    if row.get("kind") != "deliverable":
        return {}
    ref = REF.search(str(row.get("key") or "")) or REF.search(row.get("text") or "")
    if not ref:
        return {}
    n = int(ref[1])
    return {"deliverable_id": n, "route": f"#/deliverables?id={n}"}


def visible(text):
    return V.INTERNAL.sub("", V.WRAPPER.split(str(text), 1)[0]).strip()


def presentation(row):
    title = str(row.get("title") or "")
    ask = str(row.get("request") or "")
    if V.WRAPPER.search(title) or V.INTERNAL.search(title):
        title = V.display(
            title,
            str(row.get("skill") or "Saved work").replace("_", " ").title()
            + " for your business",
            110,
        )
    if V.WRAPPER.search(ask) or V.INTERNAL.search(ask):
        ask = V.display(ask, title, 450)
    return {"title": title, "request": ask}


def save_client_note(username, text):
    from .. import member_context, client_memory

    cid = member_context.FOR_CLIENT.get()
    if (
        not cid
        or not CLIENT.match(text.strip())
        or "?" in text
        or len(text) > 450
        or re.search("example|hypothetical", text, re.I)
    ):
        return
    profile = (client_memory.get(username, cid) or {}).get("profile") or {}
    if not any(
        V.normalized(x.get("text", "")) == V.normalized(text)
        for x in profile.get("notes") or []
        if isinstance(x, dict)
    ):
        client_memory.add_note(username, cid, text.strip())


def migrate(conn, apply=False):
    """Idempotent. Keep historical records, archive duplicate heads. Run inside one database transaction."""
    stats = {"cleaned": 0, "archived": 0, "titles": 0}

    def table(name):
        return conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone()

    if table("deliverables"):
        for r in conn.execute("""SELECT id,skill,title,request FROM deliverables WHERE lower(title || ' ' || request) LIKE '%earlier in this chat%'
           OR lower(title || ' ' || request) LIKE '%locked names from the offer%' OR lower(title || ' ' || request) LIKE '%/api/mbang/deliverables/%'"""):
            x = presentation(dict(r))
            if x["title"] == r["title"] and x["request"] == r["request"]:
                continue
            stats["titles"] += 1
            if apply:
                conn.execute(
                    "UPDATE deliverables SET title=?,request=? WHERE id=?",
                    (x["title"], x["request"], r["id"]),
                )
    if not table("member_memory"):
        return stats
    seen = set()
    for r in conn.execute("SELECT * FROM member_memory ORDER BY updated DESC,id DESC"):
        row = dict(r)
        try:
            meta = json.loads(r["prov"] or "{}")
        except ValueError:
            meta = {}
        if not isinstance(meta, dict):
            meta = {}
        ref = reference(row)
        clean = visible(r["text"]) or "Saved work"
        if clean != r["text"] or any(meta.get(k) != v for k, v in ref.items()):
            stats["cleaned"] += 1
            if apply:
                conn.execute(
                    "UPDATE member_memory SET text=?,prov=? WHERE id=?",
                    (clean, json.dumps({**meta, **ref}), r["id"]),
                )
        if r["superseded_by"] or r["archived"]:
            continue
        key = (
            r["username"],
            r["kind"],
            ref.get("deliverable_id") or V.normalized(clean),
        )
        if (
            r["kind"] == "fact" and r["source"] == "auto" and CONTEXT.search(clean)
        ) or (
            key in seen
            and r["kind"] in ("deliverable", "fact", "preference", "coaching")
        ):
            stats["archived"] += 1
            if apply:
                conn.execute(
                    "UPDATE member_memory SET archived=?,archived_why='presentation_v1' WHERE id=?",
                    (time.time(), r["id"]),
                )
        else:
            seen.add(key)
    return stats
