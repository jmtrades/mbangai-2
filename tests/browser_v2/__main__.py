"""Run after the web build with Chromium installed. No hosted services or customer credentials."""

import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path


def check(state):
    root = Path(__file__).resolve().parents[2]
    output = tempfile.mkdtemp(prefix="mbang-audit-")
    env = dict(
        {
            k: v
            for k, v in os.environ.items()
            if k
            in {
                "HOME",
                "PATH",
                "PYTHONPATH",
                "LANG",
                "LC_ALL",
                "VIRTUAL_ENV",
                "TMPDIR",
                "PLAYWRIGHT_BROWSERS_PATH",
                "PYTHONDONTWRITEBYTECODE",
            }
        },
        DEMO_QA_OUTPUT=output,
        OPERATOR_DATA_DIR=state,
        OPERATOR_DISABLE_LLM="1",
    )
    print("Screenshots and JSON in", output, flush=True)

    def run(name):
        subprocess.run(
            [sys.executable, "-m", "tests.browser_v2." + name],
            env=env,
            cwd=root,
            check=True,
            timeout=300,
        )

    run("public")
    run("member")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    env["DEMO_ORIGIN"] = f"http://127.0.0.1:{port}"
    server = subprocess.Popen(
        [
            "node_modules/.bin/vite",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--strictPort",
        ],
        cwd=root / "web",
        env=env,
        stdout=subprocess.DEVNULL,
    )
    try:
        for _ in range(100):
            if server.poll() is not None:
                raise RuntimeError("Local server failed to start")
            try:
                with urllib.request.urlopen(
                    env["DEMO_ORIGIN"] + "/preview/index.html", timeout=1
                ) as r:
                    if r.status == 200:
                        break
            except OSError:
                time.sleep(0.15)
        else:
            raise RuntimeError("Local server unavailable")
        run("components")
    finally:
        server.terminate()
        server.wait(timeout=10)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="mbang-fixtures-") as state:
        check(state)
