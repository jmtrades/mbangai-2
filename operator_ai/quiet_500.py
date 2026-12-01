"""Audit 596 item 35: "a connection reset follows the fuzz 500s".

Why it happened. An error no handler knows is answered by app.py's `@app.exception_handler(Exception)` (_unhandled): a JSON 500
with a ref. Starlette's ServerErrorMiddleware sends that answer and then RAISES THE SAME ERROR AGAIN, on purpose, so the server can
log it. uvicorn logs it and, because an answer has already gone out, closes the socket (uvicorn h11_impl / httptools_impl run_asgi:
`else: self.transport.close()`). The client got its 500, but the keep-alive connection is dead: the next request on it (a browser,
the Render proxy, a fuzz run) meets a reset.

What this does. One small ASGI layer OUTSIDE everything else in the app (install() wraps the built middleware stack). It is a
fallback only: it adds no handling of its own for any error a handler in app.py answers.
  * the answer was sent in full, then the error came up again  -> log it here (same traceback uvicorn would have printed) and stop;
    the server sees a normal return and keeps the connection.
  * nothing was sent at all                                    -> send one clean JSON 500 (no internals) and stop.
  * the error came in the MIDDLE of a body (a stream that died) -> raise, as before: the client must not mistake half a body for a
    whole one, and closing the connection is how HTTP/1.1 says that.
  * the in-process test client (scope client "testclient")      -> raise, as before, so a test that hits an unhandled error still
    fails with the real traceback instead of a bare 500."""
import json
import logging

_LOG = logging.getLogger("uvicorn.error")
_BODY = json.dumps({"detail": "Something went wrong on our side. Please try again."}).encode()


class Quiet500:
    def __init__(self, app): self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http": return await self.app(scope, receive, send)
        st = {"started": False, "done": False}

        async def _send(message):
            if message.get("type") == "http.response.start": st["started"] = True
            elif message.get("type") == "http.response.body" and not message.get("more_body"): st["done"] = True
            await send(message)

        try:
            await self.app(scope, receive, _send)
        except Exception as exc:
            in_process_test = ((scope.get("client") or ("",))[0] == "testclient")
            if in_process_test or (st["started"] and not st["done"]): raise
            _LOG.error("Unhandled error on %s %s (answered 500, connection kept)", scope.get("method"), scope.get("path"), exc_info=exc)
            if not st["started"]:
                await send({"type": "http.response.start", "status": 500,
                            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(_BODY)).encode())]})
                await send({"type": "http.response.body", "body": _BODY})


def install(app):
    """Make Quiet500 the outermost layer of `app` (outside Starlette's own ServerErrorMiddleware). Idempotent."""
    build = app.build_middleware_stack
    if getattr(build, "_quiet_500", False): return app
    def build_quiet(): return Quiet500(build())
    build_quiet._quiet_500 = True
    app.build_middleware_stack = build_quiet
    return app
