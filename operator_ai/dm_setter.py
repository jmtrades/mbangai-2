"""Owner-enabled Instagram/Messenger triage. Live writes stay in exec_hub."""

from __future__ import annotations
import hashlib
import re
import time

from fastapi import HTTPException

from . import (
    action_safety,
    autonomy,
    db,
    connections,
    exec_hub as hub,
    settings,
    setter_policy as policy,
    setter_draft,
)

KEY = "inbound_dm_setter"
AREA = "social_meta"
HUMAN = re.compile(
    r"\b(?:human|real (?:person|agent)|live agent|talk to (?:someone|a person)|hablar con (?:alguien|una persona)|parler à un conseiller|speak to (?:someone|a person)|manager|complaint|refund|lawyer|dispute|urgent|call me|representative|persona real|humano|personne réelle)\b",
    re.I,
)
STOP = re.compile(
    r"\b(?:stop|unsubscribe|remove me|leave me alone|not interested|do not (?:contact|message)|don['’]t (?:contact|message)|no me escribas|darse de baja|désabonner|do not (?:dm|text|email|call)|don[’']t (?:dm|text|email|call)|opt[ -]?out|no more (?:messages|calls|texts|dms)|don[’']?t (?:write|reply|reach out|contact|message|text|call|dm)|do not (?:reply|reach out)|stop contacting|no me llames|no quiero más mensajes|no more messages|no me contactes|nicht mehr schreiben|não me envie|ne me contactez plus)\b",
    re.I,
)
BOOK = re.compile(
    r"\b(?:book|appointment|schedule|available times?|availability|consultation|demo|slots?)\b",
    re.I,
)


def _init():
    db.x("""CREATE TABLE IF NOT EXISTS setter_threads(
          ref TEXT PRIMARY KEY, network TEXT, name TEXT, state TEXT, updated REAL, last_event TEXT)""")

    hub.add_columns("setter_threads", ("account TEXT", "resumed REAL DEFAULT 0"))


def _account(ctx=None):
    cid = ctx["conn"].get("page_id") if ctx else connections.get(AREA, "page_id")
    return hashlib.sha256(str(cid).encode()).hexdigest() if cid else ""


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


def _mode():
    mode = hub.mode(AREA)
    if mode == "live" and not hub._test_passed(AREA):
        return "setup"
    return mode


def status(user):
    _owner(user)
    _init()
    cfg = settings.get(KEY) or {}
    mode = _mode()
    account = _account()
    paused = autonomy.paused()
    reason = ""
    if cfg.get("enabled"):
        if mode != "live" or cfg.get("stamp") != hub.conn_stamp(AREA):
            reason = "Your Page connection changed. Pause and check the Page before restarting."
        elif paused:
            reason = "Automation is paused for this workspace."
        elif not policy.current(time.time()):
            reason = "Waiting for a current messaging policy check."
    return {
        "hold": reason,
        "instagram": bool(connections.get(AREA, "ig_user_id")),
        "handoffs": db.q(
            "SELECT count(*) AS n FROM setter_threads WHERE account=? AND state='human'",
            (account,),
            one=True,
        )["n"],
        "enabled": bool(cfg.get("enabled")),
        "ai": bool(cfg.get("ai")),
        "cost": setter_draft.price() if mode == "live" else None,
        "daily": setter_draft.DAILY,
        "policy": policy.status(),
        "mode": mode,
        "last": cfg.get("last"),
        "notice": cfg.get("notice", ""),
        "threads": db.q(
            """SELECT ref,network,name,state FROM setter_threads WHERE account=? AND state!='suppressed'
               ORDER BY (state='human') DESC,updated DESC LIMIT 30""",
            (account,),
        ),
    }


def configure(user, body):
    _owner(user)
    _init()
    if body.get("check_inbox") is True:
        if _mode() != "live" or db.is_demo_db():
            raise HTTPException(409, "Connect and test a live Page first.")
        from .areas import social_meta

        stamp = hub.conn_stamp(AREA)
        ctx = hub.ctx_for(AREA, "live", stamp)
        try:
            result = social_meta.check_inbox(
                hub.Http(AREA, "live", read_only=True, bound=stamp), ctx
            )
        except Exception:
            raise HTTPException(
                409, "Check the Page link and inbox permissions in Connections."
            ) from None
        return {**status(user), "inbox": result}
    if body.get("check_policy") is True:
        if _mode() != "live" or db.is_demo_db():
            raise HTTPException(409, "Connect a live Page first.")
        policy.check(time.time())
    elif "review" in body:
        if not policy.accept(body.get("review"), user["username"], time.time()):
            raise HTTPException(409, "Check the latest policy and review it again.")
        db.audit(user["username"], "dm_policy_review", AREA, body["review"][:12])
    elif "ref" in body:
        if not isinstance(body.get("human"), bool) or not isinstance(
            body.get("ref"), str
        ):
            raise HTTPException(400, "Choose a conversation and its handler.")
        now = time.time()
        if not db.xn(
            """UPDATE setter_threads SET state=?,updated=?,resumed=? WHERE ref=? AND account=?
               AND state!='suppressed' AND (state='human')=?""",
            (
                "human" if body["human"] else "monitor",
                now,
                now,
                body["ref"],
                _account(),
                int(not body["human"]),
            ),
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
        if enabled and (db.is_demo_db() or _mode() != "live"):
            raise HTTPException(
                409, "Connect and test your live Instagram and Facebook Page first."
            )
        ai = enabled and body.get("ai") is True
        cost = setter_draft.price() if ai else None
        if ai and (
            cost is None
            or cost != body.get("cost")
            or type(body.get("cost")) not in (int, float)
        ):
            raise HTTPException(409, "Check the latest AI draft price before starting.")
        if enabled and not policy.check(time.time()):
            raise HTTPException(
                409, "Check and review Meta’s current messaging policy first."
            )
        settings.put(
            KEY,
            {
                "enabled": enabled,
                "ai": ai,
                "cost": cost,
                "owner": user["username"],
                "stamp": hub.conn_stamp(AREA),
                "started": time.time(),
            },
            user["username"],
        )
        db.audit(user["username"], "dm_setter", AREA, "on" if enabled else "off")
    return status(user)


def _intent(row, state=None):
    if row.get("_opted_out"):
        return "suppressed"
    # An opt-out in a burst of messages still counts if the last message says something else.
    for h in row.get("_context") or []:
        if h["speaker"] == "visitor" and classify(h["message"]) == "suppressed":
            return "suppressed"
    if row.get("_handoff_at", 0) > (state or {}).get("resumed", 0):
        return "human"
    return classify(row.get("last_message") or "")


def can_reply(before, current, ctx):
    if not current or not current["can_reply"]:
        return False
    state = _state(_key(current, ctx))
    if _intent(current, state) in ("suppressed", "human"):
        return False
    if before.get("message_id") != current.get("message_id"):
        return False
    if not current.get("message_id") and before.get("last_message") != current.get(
        "last_message"
    ):
        return False
    if before.get("last_user_at") != current.get("last_user_at"):
        return False
    if state.get("state") in ("human", "suppressed", "monitor"):
        return False
    if before.get("setter_event"):
        cfg = settings.get(KEY) or {}
        return (
            cfg.get("enabled")
            and policy.current(time.time())
            and _mode() == "live"
            and cfg.get("stamp") == hub.conn_stamp(AREA)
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
    kind = _intent(row, state)
    if kind != "suppressed" and (
        not row["can_reply"]
        or row["last_user_at"] < cfg["started"]
        or state.get("state") == "human"
        or (state.get("state") == "monitor" and row["last_user_at"] <= state["updated"])
    ):
        return 0
    if not action_safety.once("dmsetter:" + key + ":" + eid, "dm_setter"):
        return 0
    db.x(
        """INSERT INTO setter_threads(ref,network,name,state,updated,last_event,account)
           VALUES(?,?,?,?,?,?,?) ON CONFLICT(ref) DO UPDATE SET
           state=CASE WHEN setter_threads.state='suppressed' OR excluded.state='suppressed' THEN 'suppressed'
                      WHEN setter_threads.state='human' THEN 'human' ELSE excluded.state END,
           account=excluded.account,updated=excluded.updated,last_event=excluded.last_event
           WHERE excluded.state='suppressed' OR
           (setter_threads.state NOT IN ('human','suppressed') AND setter_threads.updated<=excluded.updated)""",
        (key, row["platform"], row["name"][:90], kind, now, eid, _account(ctx)),
    )
    if kind == "suppressed" or _state(key).get("last_event") != eid:
        return 0

    def handoff():
        from . import notifications

        notifications.add(
            user["username"],
            f"{row['name'][:70]} needs a person in {row['platform'].title()}. Reply in the connected inbox.",
            href="/autopilot",
            kind="alert",
        )
        return 1

    if kind == "human":
        return handoff()
    if not can_reply(row, row, ctx):
        return 0
    fields = {
        k: row[k]
        for k in ("name", "platform", "last_user_at", "recipient_id", "message_id")
    }

    def submit(text):
        latest = settings.get(KEY) or {}
        if (
            not latest.get("enabled")
            or latest.get("started") != cfg["started"]
            or latest.get("stamp") != hub.conn_stamp(AREA)
            or autonomy.paused()
            or _state(key).get("last_event") != eid
            or not can_reply(row, row, ctx)
        ):
            raise RuntimeError("Setter paused or conversation changed")
        if not fields["message_id"]:
            raise RuntimeError("Missing message identity")
        fields.update(text=text, setter_event=eid, started=cfg["started"])
        action = hub.propose(AREA, "reply", {"replies": [fields]}, user)
        if action.get("status") != "awaiting" or not db.q(
            """SELECT 1 FROM ex_actions a JOIN queue q ON q.id=a.qid
               WHERE a.id=? AND a.status='awaiting' AND q.status='pending'""",
            (action["id"],),
            one=True,
        ):
            raise RuntimeError("No draft created")

    try:
        if cfg.get("ai"):
            if setter_draft.propose(user, row, kind, cfg, submit):
                return 1
        else:
            submit(_reply(user, row, kind))
            return 1
    except Exception as exc:
        db.audit("system", "dm_draft_held", AREA, type(exc).__name__)
    # A consumed event cannot be rescanned. Surface the failed conversation without
    # overwriting a newer message, a manual takeover or an opt-out.
    if db.xn(
        "UPDATE setter_threads SET state='human' WHERE ref=? AND state IN ('book','qualify') AND last_event=?",
        (key, eid),
    ):
        return handoff()
    return 0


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
        if _mode() != "live" or office.rule(AREA) == "block" or not cfg["stamp"]:
            raise ValueError()
        ctx = hub.ctx_for(AREA, "live", cfg["stamp"])
        user = {"username": cfg["owner"], "role": "owner"}
        if not policy.check(now):
            from . import notifications

            notice = "Setter paused. Check and review Meta’s latest messaging policy in Autopilot."
            if (settings.get(KEY) or {}).get("started") == cfg["started"]:
                settings.put(
                    KEY,
                    {**cfg, "enabled": False, "last": now, "notice": notice},
                    "system",
                )
                notifications.add(
                    user["username"], notice, href="/autopilot", kind="alert"
                )
            return 0
        rows = social.run_inbox(
            hub.Http(AREA, "live", read_only=True, bound=cfg["stamp"]),
            {},
            ctx,
            context=True,
        )["unanswered"]
        for row in rows:
            if (
                autonomy.paused()
                or (settings.get(KEY) or {}).get("started") != cfg["started"]
            ):
                break
            # A busy inbox must never hide an opt-out behind the draft limit.
            if n < 10 or _intent(row) in ("human", "suppressed"):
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
