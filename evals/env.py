"""In-process eval environment: refuses to run against the live data dir, blocks network egress (loopback only),
and lets each thread pick its own tenant kind (programme member / buyer) through a contextvar."""
import os, socket, contextvars, sys
LIVE = "/workspace/operator-ai/data"
def require_staging():
    d = os.environ.get("OPERATOR_DATA_DIR", "")
    if not d or os.path.realpath(d) == os.path.realpath(LIVE): sys.exit("evals: set OPERATOR_DATA_DIR to a STAGING copy (never live)")
    os.environ.pop("OPERATOR_META_SYSTEM_TOKEN", None); os.environ.pop("OPERATOR_META_ACCESS_TOKEN", None)
    os.environ["OPERATOR_AGENT_SCHEDULES"] = "0"

EGRESS = {"blocked": 0}
_real_connect = socket.socket.connect
def _guard_connect(self, addr):
    if self.family == socket.AF_UNIX or (isinstance(addr, tuple) and str(addr[0]) in ("127.0.0.1", "::1", "localhost")):
        return _real_connect(self, addr)
    EGRESS["blocked"] += 1
    raise ConnectionRefusedError("evals tier A: network egress blocked")
def block_egress(): socket.socket.connect = _guard_connect

TENANT = contextvars.ContextVar("eval_tenant", default="programme")
def patch_tenancy():
    from operator_ai import tenancy
    tenancy.is_client = lambda: TENANT.get() in ("programme", "buyer")
    tenancy.is_programme = lambda: TENANT.get() == "programme"

def require_index():
    """Never let an eval process rebuild the owner index (minutes of CPU + GBs on a tight box). The staging copy reads the live KB
    view read-only, so its index signature equals live's: reuse live's current index file (copied, never linked); exit if live has none."""
    import shutil
    from operator_ai import index, config
    tok = TENANT.set("owner")   # the owner index signature (patch_tenancy may already route this thread to a member tenant)
    try: sig = index.signature()
    finally: TENANT.reset(tok)
    if sig is None: return
    name = f"index_{sig}.c1.pkl"; dst = config.DATA_DIR / name; src = os.path.join(LIVE, name)
    if dst.exists(): return
    if os.path.exists(src):
        tmp = str(dst) + ".tmp"; shutil.copyfile(src, tmp); os.replace(tmp, dst); return
    sys.exit(f"evals: live has no index for signature {sig} yet (a KB rebuild is in progress?) -- retry when live has rebuilt")
