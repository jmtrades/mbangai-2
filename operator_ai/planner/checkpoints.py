"""Tenant-local queue. Uncertain effects require review after a crash and are never blindly replayed."""

import contextvars
import re
import secrets
import threading
import time
from .. import db, shutdown


def ensure():
    db.x("""CREATE TABLE IF NOT EXISTS chat_queue(
        mid INTEGER PRIMARY KEY, tid INTEGER NOT NULL, username TEXT NOT NULL,
        state TEXT NOT NULL, claim TEXT, updated REAL NOT NULL, started REAL,
        FOREIGN KEY(mid) REFERENCES messages(id) ON DELETE CASCADE)""")
    db.x("""CREATE TABLE IF NOT EXISTS chat_checkpoint(
        mid INTEGER NOT NULL, sid TEXT NOT NULL, tool TEXT, state TEXT NOT NULL, updated REAL NOT NULL,
        PRIMARY KEY(mid,sid), FOREIGN KEY(mid) REFERENCES chat_queue(mid) ON DELETE CASCADE)""")
    db.x("CREATE INDEX IF NOT EXISTS chat_queue_actor ON chat_queue(username,tid,mid)")


def queue(turn):
    ensure()
    db.x(
        "INSERT INTO chat_queue(mid,tid,username,state,updated) VALUES(?,?,?,'queued',?)",
        (turn.mid, turn.tid, turn.user["username"], time.time()),
    )
    turn.queue_claim = secrets.token_hex(16)


def claim(turn):
    now = time.time()
    return (
        db.xn(
            """UPDATE chat_queue SET claim=?,state='running',started=?,updated=?
        WHERE mid=? AND tid=? AND username=? AND state='queued'""",
            (turn.queue_claim, now, now, turn.mid, turn.tid, turn.user["username"]),
        )
        == 1
    )


def heartbeat(turn, done):
    while not done.wait(12) and not shutdown.requested():
        if not db.xn(
            """UPDATE chat_queue SET updated=? WHERE mid=? AND claim=? AND state IN ('running','paused')""",
            (time.time(), turn.mid, turn.queue_claim),
        ):
            if not turn.done:
                turn.halt = True
            return


def worker(turn, run, *args):
    if not claim(turn):
        return
    done = threading.Event()
    threading.Thread(
        target=contextvars.copy_context().run,
        args=(heartbeat, turn, done),
        name="chat-heartbeat",
        daemon=True,
    ).start()
    try:
        return run(*args)
    finally:
        done.set()
        state = (
            "stopped"
            if getattr(turn, "halt", False)
            else "done"
            if turn.done
            else "interrupted"
        )
        db.x(
            "UPDATE chat_queue SET updated=?,state=? WHERE mid=? AND claim=? AND state!='stopped'",
            (time.time(), state, turn.mid, turn.queue_claim),
        )


def checkpoint(turn, sid, fields):
    from ..agent import Stopped

    if not getattr(turn, "queue_claim", None):
        return
    while True:
        row = db.q(
            "SELECT state FROM chat_queue WHERE mid=? AND claim=?",
            (turn.mid, turn.queue_claim),
            one=True,
        )
        if (
            not row
            or row["state"] not in ("running", "paused")
            or shutdown.requested()
            or getattr(turn, "halt", False)
        ):
            raise Stopped()
        if row["state"] == "running":
            break
        turn.last_ev = time.time()
        shutdown.wait(0.4)
    tool = str(fields.get("tool") or "")
    if not re.fullmatch("[a-z0-9_]{1,64}", tool):
        tool = None
    status = fields.get("status", "running")
    if status not in {"running", "done", "error", "blocked", "stopped"}:
        return
    if not re.fullmatch(r"[\w.-]{1,60}", str(sid)):
        return
    db.x(
        """INSERT INTO chat_checkpoint VALUES(?,?,?,?,?) ON CONFLICT(mid,sid) DO UPDATE SET
        tool=coalesce(excluded.tool,chat_checkpoint.tool),state=excluded.state,updated=excluded.updated""",
        (turn.mid, str(sid), tool, status, time.time()),
    )


def inspect(tid, mid, user, action=None):
    from fastapi import HTTPException

    ensure()
    who = (tid, mid, user["username"])
    where = " WHERE tid=? AND mid=? AND username=?"
    now = time.time()
    db.x(
        "UPDATE chat_queue SET state='interrupted',claim=NULL"
        + where
        + " AND updated<? AND state IN ('running','paused','queued')",
        (*who, now - 180),
    )
    if action is not None:
        if action not in ("pause", "resume", "kill"):
            raise HTTPException(422, "Choose pause, resume or kill.")
        state, previous = {
            "pause": ("paused", ("running",)),
            "resume": ("running", ("paused",)),
            "kill": ("stopped", ("queued", "running", "paused", "interrupted")),
        }[action]
        db.x(
            "UPDATE chat_queue SET state=?,updated=?"
            + where
            + " AND state IN ("
            + ",".join("?" * len(previous))
            + ")",
            (state, now, *who, *previous),
        )
    row = db.q("SELECT state,updated FROM chat_queue" + where, who, one=True)
    if not row:
        raise HTTPException(404, "No matching run.")
    rows = db.q(
        "SELECT sid,state,updated FROM chat_checkpoint WHERE mid=? ORDER BY updated",
        (mid,),
    )
    return {**row, "steps": rows, "needs_review": row["state"] == "interrupted"}
