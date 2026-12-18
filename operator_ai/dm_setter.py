"""Owner-enabled Instagram/Messenger triage. Live writes stay in exec_hub."""

from __future__ import annotations
import hashlib
import re
import time

from fastapi import HTTPException

from . import action_safety, autonomy, db, exec_hub as hub, settings

KEY = "inbound_dm_setter"
AREA = "social_meta"
HUMAN = re.compile(
    r"\b(?:human|real (?:person|agent)|speak to (?:someone|a person)|manager|complaint|refund|lawyer|dispute|urgent|call me|representative|persona real|humano|personne réelle)\b",
    re.I,
)
STOP = re.compile(
    r"\b(?:stop|unsubscribe|remove me|leave me alone|not interested|do not (?:contact|message)|don['’]t (?:contact|message)|no me escribas|darse de baja|désabonner)\b",
    re.I,
)
BOOK = re.compile(
    r"\b(?:book|appointment|schedule|available times?|availability|consultation|demo|slots?)\b",
    re.I,
)


def _init():
    db.x("""CREATE TABLE IF NOT EXISTS setter_threads(
          ref TEXT PRIMARY KEY, network TEXT, name TEXT, state TEXT, updated REAL, last_event TEXT)""")


def _key(row, ctx):
    account = ctx["conn"].get("page_id", "")
    return hashlib.sha256(
        f"{account}|{row['platform']}|{row['recipient_id']}".encode()
    ).hexdigest()


def event(row):
    return hashlib.sha256(
        str(
            (row.get("message_id"), row.get("last_user_at"), row.get("last_message"))
        ).encode()
    ).hexdigest()


def _state(key):
    _init()
    return db.q("SELECT * FROM setter_threads WHERE ref=?", (key,), one=True) or {}


def classify(text):
    from .agents import sales

    intent = sales.classify_reply(text)["intent"]
    if intent == "opt_out" or STOP.search(text):
        return "suppressed"
    if (
        HUMAN.search(text)
        or intent in ("reaction", "negative", "unanswered")
        or len(text) >= 300
    ):
        return "human"
    return "book" if BOOK.search(text) else "qualify"


def _owner(user):
    if user.get("role") != "owner":
        raise HTTPException(403, "Only a workspace owner can manage the DM setter.")


def status(user):
    _owner(user)
    _init()
    cfg = settings.get(KEY) or {}
    mode = hub.mode(AREA)
    return {
        "enabled": bool(cfg.get("enabled")),
        "mode": mode,
        "last": cfg.get("last"),
        "notice": cfg.get("notice", ""),
        "threads": db.q(
            "SELECT ref,network,name,state FROM setter_threads WHERE state!='suppressed' ORDER BY updated DESC LIMIT 30"
        ),
    }


def configure(user, body):
    _owner(user)
    _init()
    if "ref" in body:
        if not isinstance(body.get("human"), bool) or not isinstance(
            body.get("ref"), str
        ):
            raise HTTPException(400, "Choose a conversation and its handler.")
        if not db.xn(
            "UPDATE setter_threads SET state=? WHERE ref=? AND state!='suppressed'",
            ("human" if body["human"] else "monitor", body["ref"]),
        ):
            raise HTTPException(409, "This conversation is unavailable.")
        db.audit(
            user["username"],
            "setter_handoff",
            body["ref"][:10],
            "human" if body["human"] else "monitor",
        )
    else:
        enabled = body.get("enabled")
        if not isinstance(enabled, bool):
            raise HTTPException(400, "Choose on or off.")
        if enabled and (db.is_demo_db() or hub.mode(AREA) != "live"):
            raise HTTPException(
                409, "Connect and test your live Instagram and Facebook Page first."
            )
        settings.put(
            KEY,
            {
                "enabled": enabled,
                "owner": user["username"],
                "stamp": hub.conn_stamp(AREA),
                "started": time.time(),
            },
            user["username"],
        )
        db.audit(user["username"], "dm_setter", AREA, "on" if enabled else "off")
    return status(user)


def can_reply(before, current, ctx):
    if (
        not current
        or not current["can_reply"]
        or classify(current.get("last_message") or "") in ("suppressed", "human")
    ):
        return False
    if before.get("message_id") and before["message_id"] != current.get("message_id"):
        return False
    if before.get("last_user_at") != current.get("last_user_at"):
        return False
    state = _state(_key(current, ctx))
    if state.get("state") in ("human", "suppressed"):
        return False
    if before.get("setter_event"):
        cfg = settings.get(KEY) or {}
        return (
            cfg.get("enabled")
            and not autonomy.paused()
            and cfg.get("started") == before.get("started")
            and state.get("last_event") == event(current) == before["setter_event"]
        )
    return True


def _reply(user, row, kind):
    from . import member_booking, member_context

    with member_context.for_saved_client(user["username"], None):
        if kind == "book":
            link = member_booking.booking_link(user)
            if link and link.startswith("https://"):
                return f"You can choose a time here: {link} What would you like us to cover on the call?"
            return "Which day and time zone work best for a call? I'll check availability with the team."
        profile = member_context.profile(user) or {}
        offer = " ".join(str(profile.get("offer") or "").split())
        if re.search(r"\b(price|cost|how much|pricing)\b", row["last_message"], re.I):
            return "Are you looking for help for yourself or your team? That will help me point you to the right pricing."
        if offer and len(offer) <= 80 and "http" not in offer.lower():
            return f"What would you most like to achieve with {offer}? Is there a date you're working toward?"
        return "What would you like help with first, and what have you already tried?"


def process(row, user, ctx, cfg, now):
    key = _key(row, ctx)
    state = _state(key)
    eid = event(row)
    if state.get("state") == "suppressed" or state.get("last_event") == eid:
        return 0
    kind = classify(row["last_message"])
    if kind != "suppressed" and (
        not row["can_reply"]
        or row["last_user_at"] < cfg["started"]
        or state.get("state") == "human"
    ):
        return 0
    if not action_safety.once("dmsetter:" + key + ":" + eid, "dm_setter"):
        return 0
    db.x(
        """INSERT INTO setter_threads VALUES(?,?,?,?,?,?) ON CONFLICT(ref) DO UPDATE SET
           state=CASE WHEN setter_threads.state='suppressed' OR excluded.state='suppressed' THEN 'suppressed'
                      WHEN setter_threads.state='human' THEN 'human' ELSE excluded.state END,
           updated=excluded.updated,last_event=excluded.last_event""",
        (key, row["platform"], row["name"][:90], kind, now, eid),
    )
    if kind == "suppressed":
        return 0
    if kind == "human":
        from . import notifications

        notifications.add(
            user["username"],
            f"{row['name'][:70]} needs a person in {row['platform'].title()}. Reply in the connected inbox.",
            href="/autopilot",
            kind="alert",
        )
        return 1
    if not can_reply(row, row, ctx):
        return 0
    fields = {
        k: row[k]
        for k in ("name", "platform", "last_user_at", "recipient_id", "message_id")
    }
    fields.update(
        text=_reply(user, row, kind), setter_event=eid, started=cfg["started"]
    )
    action = hub.propose(AREA, "reply", {"replies": [fields]}, user)
    if action.get("status") != "awaiting":
        raise RuntimeError("No draft created")
    return 1


def tick(now=None):
    cfg = settings.get(KEY) or {}
    now = now or time.time()
    if (
        not cfg.get("enabled")
        or now - cfg.get("last", 0) < 90
        or db.is_demo_db()
        or autonomy.paused()
    ):
        return 0
    from . import office
    from .areas import social_meta as social

    if not action_safety.once("setter-scan:" + str(int(now // 90)), "dm_setter"):
        return 0
    n = 0
    try:
        if not db.q(
            "SELECT 1 FROM users WHERE username=? AND role='owner'",
            (cfg["owner"],),
            one=True,
        ):
            raise ValueError()
        if hub.mode(AREA) != "live" or office.rule(AREA) == "block" or not cfg["stamp"]:
            raise ValueError()
        ctx = hub.ctx_for(AREA, "live", cfg["stamp"])
        user = {"username": cfg["owner"], "role": "owner"}
        rows = social.run_inbox(hub.Http(AREA, "live"), {}, ctx)["unanswered"]
        for row in rows:
            if (
                n >= 10
                or autonomy.paused()
                or (settings.get(KEY) or {}).get("started") != cfg["started"]
            ):
                break
            n += process(row, user, ctx, cfg, now)
        cfg["notice"] = (
            f"Checked {len(rows)} unanswered conversations. {n} new drafts or handoffs."
        )
    except Exception as exc:
        cfg.update(
            enabled=False,
            notice="Paused. Review Page access, permissions and any platform restrictions before restarting.",
        )
        db.audit("system", "dm_setter_held", AREA, type(exc).__name__)
    if (settings.get(KEY) or {}).get("started") == cfg["started"]:
        settings.put(KEY, {**cfg, "last": now}, "system")
    return n
