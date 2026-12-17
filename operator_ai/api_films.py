"""Private storyboard, render and download endpoints."""

from contextlib import asynccontextmanager, contextmanager
import os
import anyio
import secrets
import io

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from starlette.concurrency import run_in_threadpool

from . import auth, film_studio as studio, member_context, tenancy

router = APIRouter(prefix="/api/mbang/agent/films")
member = Depends(auth.require("mbang"))


@contextmanager
def access(user, client):
    if user["role"] != "owner" and (tenancy.is_client() or user["role"] != "coach"):
        raise HTTPException(403, "Only the workspace owner can order this film.")
    try:
        with member_context.for_saved_client(user, client or None):
            yield
    except LookupError as exc:
        raise HTTPException(404, "Film or client unavailable.") from exc
    except studio.Conflict as exc:
        raise HTTPException(409, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("")
def library(client: str = "", user=member):
    with access(user, client):
        return studio.library(user)


@router.post("")
def create(body: dict, client: str = "", user=member):
    with access(user, client):
        return studio.public(studio.create(user, body))


@router.get("/{fid}")
def film(fid: str, client: str = "", user=member):
    with access(user, client):
        return studio.public(studio.get(user, fid))


@router.post("/{fid}")
def edit(fid: str, body: dict, client: str = "", user=member):
    with access(user, client):
        f = studio.get(user, fid, body.get("revision", -1) or -1)
        if body.get("action") == "review":
            return studio.quote(f, body.get("one") is True)
        if body.get("action") == "render":
            return studio.public(studio.render(user, f, body.get("approved")))
        if body.get("action") == "remove":
            return studio.public(studio.attach(user, f, str(body.get("slot")), None))
        return studio.public(studio.revise(user, f, body))


@router.post("/{fid}/attach/{slot}")
async def attach(
    request: Request,
    fid: str,
    slot: str,
    revision: int,
    rights: bool = False,
    client: str = "",
    user=member,
):
    with access(user, client):
        if not rights:
            raise HTTPException(422, "Confirm you have rights to use the media.")
        f = await run_in_threadpool(studio.get, user, fid, revision)
        folder = studio.folder(f)
        folder.mkdir(exist_ok=True)
        path = folder / (
            secrets.token_hex(16) + (".audio" if slot == "music" else ".mp4")
        )
        keep = False
        try:
            with path.open("xb") as output:
                async for chunk in request.stream():
                    if output.tell() + len(chunk) > 40 * 1024 * 1024:
                        raise HTTPException(413, "Use a file smaller than 40 MB.")
                    output.write(chunk)
            result = await run_in_threadpool(studio.attach, user, f, slot, path)
            keep = True
            return studio.public(result)
        finally:
            if not keep:
                path.unlink(missing_ok=True)


class FilmResponse(FileResponse):
    """Keep the selected clip open while Starlette streams byte ranges.

    A concurrent edit can retire the upload between stat and the first read.
    Always serve the descriptor we opened, even if the name is reused.
    """

    def __init__(self, stream, media_type="video/mp4"):
        self.stream = anyio.wrap_file(stream)
        super().__init__(
            stream.name,
            stat_result=os.fstat(stream.fileno()),
            media_type=media_type,
            headers={"Cache-Control": "private, no-store"},
        )

    @asynccontextmanager
    async def _open_file(self):
        yield self.stream

    async def __call__(self, scope, receive, send):
        try:
            extensions = dict(scope.get("extensions", {}))
            extensions.pop("http.response.pathsend", None)
            await super().__call__({**scope, "extensions": extensions}, receive, send)
        finally:
            with anyio.CancelScope(shield=True):
                await self.stream.aclose()


@router.get("/{fid}/file/{slot}")
def media(fid: str, slot: str, client: str = "", v: int | None = None, user=member):
    with access(user, client):
        f = studio.get(user, fid)
        # Browsers can still request ranges from a retired preview. Never
        # serve a replacement client asset under a stale timeline revision.
        if v is not None and v < f["revision"]:
            return Response(
                status_code=204, headers={"Cache-Control": "private, no-store"}
            )
        if slot.startswith("titles-") and slot[7:].isdecimal() and len(slot) <= 9:
            i = int(slot[7:])
            shots = f["plan"]["shots"]
            if i >= len(shots):
                raise HTTPException(404, "This scene is unavailable.")
            buf = io.BytesIO()
            studio.film_edit.slate(f["plan"], shots[i], i == len(shots) - 1).save(
                buf, format="PNG"
            )
            return Response(
                buf.getvalue(),
                media_type="image/png",
                headers={"Cache-Control": "private, no-store"},
            )
        media_type = "video/mp4"
        if slot.startswith("line-") and slot[5:].isdecimal() and len(slot) <= 7:
            path = studio.saved_lines(f).get(int(slot[5:]))
            media_type = "audio/mpeg"
        elif slot == "final" and f["status"] == "done":
            path = studio.folder(f) / "final.mp4"
        elif (
            slot.isdecimal() and len(slot) <= 2 and int(slot) < len(f["plan"]["shots"])
        ):
            path = studio.take(f, f["plan"]["shots"][int(slot)])
        else:
            path = None
        if path:
            try:
                return FilmResponse(path.open("rb"), media_type)
            except FileNotFoundError:
                if v is not None and v < studio.get(user, fid)["revision"]:
                    return Response(
                        status_code=204, headers={"Cache-Control": "private, no-store"}
                    )
        raise HTTPException(404, "This scene is unavailable.")
