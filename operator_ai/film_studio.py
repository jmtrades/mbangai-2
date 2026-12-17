"""Saved, revision-checked film orders. Keep checked takes across revisions and partial orders."""

from contextlib import closing, contextmanager
import contextvars
import hashlib
import json
import secrets
import sqlite3
import threading
import time
from pathlib import Path

from . import (
    config,
    creative_cut,
    creative_jobs as jobs,
    creatives,
    credits,
    film_edit,
    film_plan,
)
from . import media_approval, member_context, studio_video, tenancy, voice

ACTIVE = ("queued", "generating", "checking", "paused_for_credits")


class Conflict(Exception):
    pass


def root():
    return Path(config.DATA_DIR) / "film-studio"


@contextmanager
def store():
    root().mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(root() / "orders.db", timeout=10)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS films (
            id TEXT PRIMARY KEY, workspace TEXT, username TEXT, client TEXT,
            revision INTEGER, updated REAL, data TEXT)""")
        db.execute(
            "CREATE INDEX IF NOT EXISTS library ON films(workspace,username,client,updated)"
        )
        yield db


def identity(user):
    return (
        creative_cut._scope(),
        user["username"],
        member_context.FOR_CLIENT.get() or "",
    )


def library(user):
    with store() as db:
        return [
            dict(id=i, title=t, status=s)
            for i, t, s in db.execute(
                """SELECT id,json_extract(data,'$.plan.title'),json_extract(data,'$.status') FROM films
            WHERE workspace=? AND username=? AND client=? ORDER BY updated DESC LIMIT 100""",
                identity(user),
            )
        ]


def save(user, f):
    rev = f["revision"]
    updated = {**f, "revision": rev + 1, "updated": time.time()}
    with store() as db:
        if rev:
            result = db.execute(
                """UPDATE films SET revision=?,updated=?,data=?
                WHERE id=? AND workspace=? AND username=? AND client=? AND revision=?""",
                (
                    rev + 1,
                    updated["updated"],
                    json.dumps(updated),
                    f["id"],
                    *identity(user),
                    rev,
                ),
            )
            if not result.rowcount:
                raise Conflict(
                    "This edit has changed. Reopen the saved film before continuing."
                )
        else:
            db.execute(
                "INSERT INTO films VALUES(?,?,?,?,?,?,?)",
                (f["id"], *identity(user), 1, updated["updated"], json.dumps(updated)),
            )
    f.update(updated)
    return f


def get(user, fid, rev=None):
    with store() as db:
        row = db.execute(
            "SELECT data FROM films WHERE id=? AND workspace=? AND username=? AND client=?",
            (fid, *identity(user)),
        ).fetchone()
    if not row:
        raise LookupError("Film not found for this client.")
    f = json.loads(row[0])
    if f["status"] == "rendering" and time.time() - f["updated"] > 2400:
        save(
            user,
            dict(
                f,
                status="paused",
                message="The editor was interrupted. Review saved scenes before resuming.",
            ),
        )
        return get(user, fid, rev)
    if rev is not None and (f["revision"] != rev or f["status"] == "rendering"):
        raise Conflict(
            "The film is rendering or has changed. Reopen the saved version."
        )
    return f


def create(user, body):
    if not body.get("script"):
        credits.require("image")
    if not body.get("script") and not body.get("avoid"):
        with store() as db:
            past = db.execute(
                """SELECT json_extract(data,'$.plan.shots[0].prompt') FROM films
                WHERE workspace=? AND username=? AND client=? ORDER BY updated DESC LIMIT 4""",
                identity(user),
            )
            body = dict(body, avoid=" | ".join(row[0][:220] for row in past))
    with store() as db:
        # Only type IDs participate in cross-client collision avoidance.
        # No private notes, prompts, images or contact details are shared.
        recent = db.execute(
            """SELECT json_extract(data,'$.plan.titles') FROM films
            WHERE workspace=? AND username=? AND client=?
            ORDER BY updated DESC LIMIT 1""",
            identity(user),
        ).fetchone()
        used = {
            row[0]
            for row in db.execute(
                """SELECT DISTINCT json_extract(data,'$.plan.titles.head')
            FROM films WHERE workspace=? AND username=? AND client<>?""",
                identity(user),
            )
        }
    p, mode = film_plan.draft(
        user,
        body,
        saved=json.loads(recent[0]) if recent and recent[0] else None,
        used=used,
    )
    return save(
        user,
        dict(
            id=secrets.token_hex(16),
            revision=0,
            status="draft",
            message="",
            plan=p,
            mode=mode,
            brief=body["brief"],
            jobs={},
            uploads=[],
            music="",
            voice=False,
        ),
    )


def folder(f):
    return root() / f["id"]


def digest(data):
    return hashlib.sha256(data.encode()).hexdigest()


def key(p, s):
    return digest(p["aspect"] + film_plan.prompt(p, s))


def take(f, s):
    if s.get("upload"):
        return folder(f) / s["upload"]
    jid = f["jobs"].get(key(f["plan"], s))
    if not jid:
        return None
    job = jobs.get(jid)
    if not job or job.get("status") in ACTIVE:
        raise Conflict(
            "A previous scene is still pending. Check Your ads before retrying."
        )
    if job.get("status") != "done":
        return None
    if job.get("source") not in (None, "pro", "higgsfield") or not job.get("file"):
        raise Conflict("This scene needs review. Supply footage or change the shot.")
    return creatives.FILES / Path(job["file"]).name


def _save_edit(user, f, updated):
    """Retire only superseded local uploads, after a successful revision check."""
    old = set(f["uploads"]) | {f["music"]}
    updated["uploads"] = [
        s["upload"] for s in updated["plan"]["shots"] if s.get("upload")
    ]
    save(user, updated)
    for name in old - set(updated["uploads"]) - {"", updated["music"]}:
        try:
            (folder(f) / name).unlink(missing_ok=True)
        except OSError as exc:
            from . import swallowed

            swallowed.note("film_studio.retire", exc)
    return updated


def revise(user, f, body):
    p = film_plan.validate(body.get("plan"))
    for number, (orig, s) in enumerate(zip(body["plan"]["shots"], p["shots"]), 1):
        if orig.get("upload"):
            if orig["upload"] not in f["uploads"]:
                raise ValueError("Choose a clip from this film.")
            s["upload"] = orig["upload"]
            start = orig.get("start", 0)
            focus = orig.get("focus", "center")
            if (
                type(start) not in (float, int)
                or not 0 <= start < 3600
                or focus not in ("left", "center", "right", "top", "bottom")
            ):
                raise ValueError("Check your trim time and crop position.")
            s.update(start=round(start, 2), focus=focus)
            path = folder(f) / s["upload"]
            film_edit.check(path, s["seconds"] + s["start"])
            if orig.get("sound", "mute") != "mute":
                s["sound"] = orig["sound"]
                film_edit.check_clip_sound(path, s, number)
    if body.get("voice") and not p["narration"]:
        raise ValueError("Write the narration first.")
    return _save_edit(
        user,
        f,
        dict(f, plan=p, voice=bool(body.get("voice")), status="draft", message=""),
    )


def attach(user, f, slot, path):
    updated = dict(f, status="draft", message="")
    if slot == "music":
        if path:
            film_edit.check(path, sum(s["seconds"] for s in f["plan"]["shots"]), True)
        updated["music"] = path.name if path else ""
    else:
        if not slot.isdigit() or not 0 <= int(slot) < len(f["plan"]["shots"]):
            raise ValueError("Choose a scene.")
        s = f["plan"]["shots"][int(slot)]
        s.pop("start", None)
        s.pop("focus", None)
        s.pop("sound", None)
        if path:
            film_edit.check(path, s["seconds"])
            s["upload"] = path.name
        else:
            s.pop("upload", None)
    return _save_edit(user, f, updated)


def estimate(n):
    tid = jobs._tenant_id()
    slots = n
    price = 0
    studio = False
    note = ""
    if n:
        if tenancy.is_client() and not tid:
            raise Conflict("Workspace video allowance unavailable.")
        if tid:
            usage = media_approval.usage(tid)
            slots = (
                min(slots, usage["left"], usage["global_left"]) if usage["on"] else 0
            )
            studio = studio_video.is_paid(tid)
            if studio:
                slots = min(slots, studio_video.balance(tid)["total"])
            wallet = credits.balance()
            if wallet.get("charged"):
                price = credits.cost("media_render", 1)
                if price > 0:
                    slots = min(slots, int(wallet["available"] // price))
            if slots < n:
                note = "The video allowance or credit balance limits this batch. Finished scenes are saved."
        else:
            price = creatives.HIGGSFIELD_QUALITY["video"]["credits"]
        if not jobs.M.configured():
            slots = 0
            note = "AI video is unavailable. Attach your own video for each remaining scene."
    return dict(
        missing=n,
        batch=slots,
        credits=round(price * slots, 2),
        unit="workspace credits" if tid else "estimated provider credits per attempt",
        studio=studio,
        note=note,
        per_scene=price,
    )


def speech(f):
    return folder(f) / (digest(f["plan"]["narration"]) + ".mp3")


def quote(f, one=False):
    if not film_edit.available():
        raise ValueError("The video editor is unavailable on this server.")
    p = f["plan"]
    duration = sum(s["seconds"] for s in p["shots"])
    if f["music"]:
        film_edit.check(folder(f) / f["music"], duration, True)
    tts_chars = 0
    tts_usd = 0
    if f["voice"] and not speech(f).exists():
        if not voice.available():
            raise ValueError(
                "Voice is offline. Turn off narration or supply your own audio."
            )
        from . import ai_ledger

        tts_chars = len(voice.speakable(p["narration"]))
        tts_usd = ai_ledger.estimate_units(voice.TTS_MODEL, tts_chars / 1000)
        if not tts_chars or tts_usd is None or voice.status()["tts_left"] < tts_chars:
            raise ValueError(
                "Voice allowance or pricing unavailable. Turn off narration or use a soundtrack."
            )
        if len(p["narration"].split()) > duration * 2.5:
            raise ValueError("Shorten the narration to fit the film.")
    missing = []
    seen = {}
    framing = []
    for i, s in enumerate(p["shots"]):
        path = take(f, s)
        if not path:
            missing.append(i)
        else:
            start = s.get("start", 0)
            end = start + s["seconds"]
            stream = film_edit.check(path, end)
            film_edit.check_clip_sound(path, s, i + 1)
            if s.get("upload") and stream:
                w, h = film_edit.SIZE[p["aspect"]]
                if min(stream["width"] / w, stream["height"] / h) < 0.98:
                    framing.append(i + 1)
            with path.open("rb") as stream:
                fingerprint = hashlib.file_digest(stream, "sha256").hexdigest()
            if any(
                start < prev_end and end > prev_start
                for prev_start, prev_end in seen.get(fingerprint, [])
            ):
                raise ValueError(
                    "Two scenes use identical footage. Change one before exporting."
                )
            seen.setdefault(fingerprint, []).append((start, end))
    costs = estimate(len(missing))
    if one and costs["batch"] > 1:
        costs.update(batch=1, credits=costs["per_scene"])
    return dict(
        costs,
        one=one,
        voice_estimate=tts_usd,
        revision=f["revision"],
        scenes=missing,
        upscale=framing,
        narration=tts_chars,
    )


def _worker(user, cid, f, batch):
    try:
        folder(f).mkdir(exist_ok=True)
        p = f["plan"]
        with member_context.for_saved_client(user, cid):
            audio = speech(f) if f["voice"] else None
            if audio:
                if not audio.exists():
                    data, _ = voice.tts(p["narration"])
                    tmp = audio.with_suffix(".tmp")
                    tmp.write_bytes(data)
                    film_edit.inspect(tmp, True)
                    tmp.replace(audio)
                if (
                    film_edit.inspect(audio, True)[1]
                    > sum(s["seconds"] for s in p["shots"]) - 0.15
                ):
                    raise film_edit.EditError(
                        "Shorten the narration to fit. No new scenes were ordered."
                    )
            for i, s in enumerate(p["shots"]):
                if take(f, s):
                    continue
                if batch <= 0:
                    f.update(
                        status="paused",
                        message="Batch saved. Review the remaining scenes to continue.",
                    )
                    save(user, f)
                    return
                with member_context.for_saved_client(user, cid):
                    f["message"] = f"Generating scene {i+1} of {len(p['shots'])}"
                    save(user, f)
                    j = jobs.start(
                        "video",
                        p["aspect"],
                        film_plan.prompt(p, s),
                        user=user["username"],
                        pro=tenancy.is_client(),
                        quality="1080p",
                        film_take={"id": f["id"], "seconds": s["seconds"]},
                        fallback=False,
                    )
                f["jobs"][key(p, s)] = j["id"]
                save(user, f)
                if j["status"] in ACTIVE:
                    j = creative_cut._wait_job(j)
                if j.get("status") != "done":
                    raise film_edit.EditError(
                        f"Scene {i+1} stopped. "
                        + (j.get("message") or "Check Your ads for progress.")
                    )
                film_edit.check(take(f, s), s["seconds"])
                batch -= 1
            f["message"] = "Finishing picture and sound"
            save(user, f)
            quote(f)
            film_edit.assemble(
                p,
                [take(f, s) for s in p["shots"]],
                folder(f) / "final.mp4",
                audio,
                folder(f) / f["music"] if f["music"] else None,
            )
            f.update(status="done", message="Export ready")
    except Exception as exc:
        from . import swallowed

        swallowed.note("film_studio.render", exc)
        f.update(
            status="paused",
            message=str(exc)
            if isinstance(exc, (film_edit.EditError, Conflict))
            else "The edit stopped. Check your audio, footage and video allowance. Completed scenes are saved.",
        )
    try:
        save(user, f)
    except Conflict:
        pass


def render(user, f, approved):
    q = quote(f, isinstance(approved, dict) and approved.get("one") is True)
    if q != approved or (q["missing"] and not q["batch"]):
        raise Conflict("Review the current render cost and availability.")
    if q["batch"] or q["narration"]:
        credits.require("image")
    f.update(status="rendering", message="Preparing the edit")
    save(user, f)
    ctx = contextvars.copy_context()
    thread = threading.Thread(
        target=ctx.run,
        args=(
            _worker,
            user,
            member_context.FOR_CLIENT.get(),
            json.loads(json.dumps(f)),
            q["batch"],
        ),
        daemon=True,
        name="film-" + f["id"],
    )
    try:
        thread.start()
    except RuntimeError:
        save(
            user,
            dict(
                f, status="paused", message="Could not start the editor. Please retry."
            ),
        )
        raise Conflict("Could not start the editor. Please retry.")
    return f


def public(f):
    out = {
        k: f[k]
        for k in (
            "id",
            "revision",
            "status",
            "plan",
            "brief",
            "mode",
            "voice",
            "message",
        )
    }
    out["music"] = bool(f["music"])
    available = []
    for i, s in enumerate(f["plan"]["shots"]):
        try:
            path = take(f, s)
            if path and path.is_file():
                available.append(i)
        except Conflict:
            pass
    return dict(out, ready=available, title_options=film_plan.film_direction.OPTIONS)
