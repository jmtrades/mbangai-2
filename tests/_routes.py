"""Every route the app actually serves, including routers added with include_router.

FastAPI 0.143 keeps included routers as lazy _IncludedRouter entries in app.routes (no .path), so iterating app.routes
directly sees only the ~70 routes declared on the app itself and silently skips every included router. Security sweeps
(anonymous lockdown, buyer isolation, demo split) must use this helper so they cover all routes."""

def flat(routes):
    for r in routes:
        if hasattr(r, "effective_route_contexts"):          # FastAPI >= 0.13x wraps include_router
            yield from r.effective_route_contexts()
        elif hasattr(r, "path"):
            yield r

def all_routes(app):
    return list(flat(app.routes))
