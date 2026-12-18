"""ASGI bootstrap for the disk-backed container.

Only liveness is served while the supervised hydration subprocess runs. The
application lifespan (including scheduled work) cannot start on a partial store.
"""

import asyncio
import os
import sys
from contextlib import asynccontextmanager

from starlette.responses import JSONResponse

from .app import app as service, health

ROOT = os.path.dirname(os.path.dirname(__file__))


async def hydrate():
    proc = await asyncio.create_subprocess_exec(
        "sh",
        os.path.join(ROOT, "deploy", "entrypoint.sh"),
        "--hydrate",
        sys.executable,
        os.path.join(ROOT, "scripts", "ks_hydration_check.py"),
        start_new_session=True,
    )
    try:
        return await asyncio.wait_for(proc.wait(), timeout=540) == 0
    finally:
        if proc.returncode is None:
            import signal

            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(proc.wait(), timeout=4)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()


class Bootstrap:
    def __init__(self, inner):
        self.inner = inner
        self.state = "loading"

    async def prepare(self, stop):
        try:
            if not await hydrate():
                self.state = "failed"
                return
            async with self.inner.router.lifespan_context(self.inner):
                self.state = "ready"
                await stop.wait()
                self.state = "stopping"
        except Exception as exc:
            self.state = "failed"
            print("Workspace bootstrap failed", type(exc).__name__, flush=True)

    @asynccontextmanager
    async def lifespan(self):
        stop = asyncio.Event()
        task = asyncio.create_task(self.prepare(stop))
        try:
            yield
        finally:
            stop.set()
            if self.state == "loading":
                task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            await receive()
            async with self.lifespan():
                await send({"type": "lifespan.startup.complete"})
                await receive()
            await send({"type": "lifespan.shutdown.complete"})
        elif self.state == "ready":
            await self.inner(scope, receive, send)
        elif scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1013})
        else:
            live = scope["path"] in ("/health", "/healthz") and self.state == "loading"
            body = await health() if live else {"ready": False, "status": self.state}
            res = JSONResponse(
                body,
                status_code=200 if live else 503,
                headers={"Cache-Control": "no-store", "Retry-After": "3"},
            )
            await res(scope, receive, send)


app = Bootstrap(service)
