"""Shared by the headless UI tests: run the app on a spare port with a temp data dir and AI disabled, and sign roles in.
POST /api/auth/demo is deleted from the product (launch v2 CP-01), so a session for a seeded DEMO user is minted in a child
process bound to the SAME data dir (exactly what tests/conftest.py's TestClient shim does in-process); the browser gets it as
the normal session cookie. Nothing here exists in the product."""
import os, shutil, socket, subprocess, sys, tempfile, time
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parent.parent
MINT = ("import sys\nfrom operator_ai import auth, db\nwith db.use(db.DEMO_DB if db.split() else db.DB):\n    db.init()\n"
        "    u = db.q('SELECT * FROM users WHERE role=? AND demo=1 ORDER BY id LIMIT 1', (sys.argv[1],), one=True)\n"
        "    print(auth._session(u) if u else '')\n")


class Server:
    def __init__(self, prefix="opai_ui_"):
        s = socket.socket(); s.bind(("127.0.0.1", 0)); self.port = s.getsockname()[1]; s.close()
        self.dir = tempfile.mkdtemp(prefix=prefix)
        self.env = {**os.environ, "OPERATOR_DATA_DIR": self.dir, "OPERATOR_DISABLE_LLM": "1", "OPERATOR_PORT": str(self.port)}
        self.env.pop("OPERATOR_DEMO_DB", None)
        self.base = f"http://127.0.0.1:{self.port}"
        self.p = subprocess.Popen([sys.executable, "-m", "uvicorn", "operator_ai.app:app", "--host", "127.0.0.1", "--port", str(self.port)],
                                  cwd=ROOT, env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(240):
            try:
                # UI tests use an empty knowledge base. /ready can legitimately
                # stay 503 for that whole run, even when the web app is serving.
                if httpx.get(self.base + "/healthz", timeout=2).status_code == 200: break
            except Exception: pass
            time.sleep(0.5)

    def session(self, role):
        r = subprocess.run([sys.executable, "-c", MINT, role], cwd=ROOT, env=self.env, capture_output=True, text=True, timeout=120)
        tok = (r.stdout.strip().splitlines() or [""])[-1]
        assert tok, f"no seeded DEMO user for {role}: {r.stderr[-400:]}"
        return tok

    def write_headers(self, ctx):
        """Headers a signed-in write from a test's own request needs, exactly as the web app sends them: the opai_csrf cookie the app
        handed this browser context (on its first signed-in page load) echoed in X-CSRF-Token, and the app's own Origin. The guard
        itself is untouched: a write without them is still refused 403."""
        tok = next((c["value"] for c in ctx.cookies(self.base) if c["name"] == "opai_csrf"), "")
        assert tok, "the app handed out no opai_csrf cookie: load a page with the session cookie first"
        return {"X-CSRF-Token": tok, "Origin": self.base}

    def close(self):
        self.p.terminate()
        try: self.p.wait(10)
        except Exception: self.p.kill()
        shutil.rmtree(self.dir, ignore_errors=True)
