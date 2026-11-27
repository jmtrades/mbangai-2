#!/usr/bin/env python3
"""Build the web UI the way the image does: from a clean context holding ONLY what the Docker web stage copies in.

Why: 27 Nov 2026, Render could not build 15f58089. `npm run build` read operator_ai/brand_rule.json, which every full checkout has
and the web stage of deploy/Dockerfile did not. `npm run build` in the repo can never see that kind of gap. This script can, with
no Docker: it takes the committed files of one revision (git archive, so nothing untracked or ignored leaks in), lays out a folder
exactly as the stage's WORKDIR / COPY lines would, and runs the stage's RUN lines there in order.

    python scripts/web_stage_build_check.py            # HEAD
    python scripts/web_stage_build_check.py <sha>      # any revision
    python scripts/web_stage_build_check.py --plan     # print the layout and commands, run nothing (no network needed)

Exit 0 = every RUN line of the stage exited 0. Needs node, npm, git, and the network for `npm ci`. Run it before every master push
(docs/launch/RESUME_AP.md, deploy steps) and in CI (.github/workflows/tests.yml, job `web`). Not the same as a real image build:
the host's Node version and operating system are used, not node:20 on Linux.
"""
import io
import os
import posixpath
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGE = "web"


def parse_stage(dockerfile_text, stage=STAGE):
    """-> list of steps for the named stage: ("workdir", path) | ("copy", [sources], destination, raw destination) | ("run", command)."""
    lines = dockerfile_text.split("\n"); joined, buf = [], ""
    for l in lines:                                   # join backslash continuations
        if l.rstrip().endswith("\\"): buf += l.rstrip()[:-1] + " "; continue
        joined.append(buf + l); buf = ""
    start = next(i for i, l in enumerate(joined) if re.match(rf"FROM\s+\S+\s+AS\s+{re.escape(stage)}\s*$", l, re.I))
    steps, workdir = [], "/"
    for l in joined[start + 1:]:
        if l.startswith("FROM "): break
        m = re.match(r"WORKDIR\s+(\S+)", l)
        if m: workdir = m.group(1); steps.append(("workdir", workdir)); continue
        m = re.match(r"COPY\s+(.+)", l)
        if m:
            if m.group(1).startswith("--from"): raise SystemExit(f"web stage copies from another stage, which this check cannot follow: {l}")
            *srcs, raw = m.group(1).split()
            dst = raw if raw.startswith("/") else posixpath.normpath(posixpath.join(workdir, raw))
            steps.append(("copy", srcs, dst, raw)); continue
        m = re.match(r"RUN\s+(.+)", l)
        if m: steps.append(("run", m.group(1).strip()))
    return steps


def lay_out(steps, context, image):
    """Apply the stage's COPY lines: files from `context` (a checkout of tracked files) into `image` (the stage's root folder)."""
    for step in steps:
        if step[0] != "copy": continue
        _, srcs, dst, raw = step
        into_dir = len(srcs) > 1 or raw.endswith("/") or raw in (".", "./")
        for s in srcs:
            src = context / s.rstrip("/")
            target = image / dst.lstrip("/")
            if src.is_dir():
                shutil.copytree(src, target, dirs_exist_ok=True)          # COPY dir/ dst -> the directory's contents land in dst
            elif src.is_file():
                target = target / src.name if into_dir else target
                target.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(src, target)
            else:
                raise SystemExit(f"COPY source is not in the committed tree: {s}")


def main(argv):
    plan = "--plan" in argv; rev = next((a for a in argv if not a.startswith("--")), "HEAD")
    if plan:
        steps = parse_stage((ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8"))
        for s in steps: print(*s[:3])
        return 0
    git = shutil.which("git") or "git"
    sha = subprocess.run([git, "-C", str(ROOT), "rev-parse", "--short", rev], capture_output=True, text=True, check=True).stdout.strip()
    tmp = Path(tempfile.mkdtemp(prefix="webstage_")); context, image = tmp / "context", tmp / "image"; context.mkdir(); image.mkdir()
    try:
        steps = parse_stage(subprocess.run([git, "-C", str(ROOT), "show", f"{rev}:deploy/Dockerfile"], capture_output=True, check=True).stdout.decode("utf-8"))
        tops = sorted({s.rstrip("/").split("/")[0] for st in steps if st[0] == "copy" for s in st[1]})
        tar = subprocess.run([git, "-C", str(ROOT), "archive", rev, *tops], capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(tar)) as t: t.extractall(context, filter="data")
        # COPY and RUN lines interleave in the Dockerfile; a RUN sees only what was copied before it. Replay them in order.
        workdir, done = "/", []
        for step in steps:
            if step[0] == "workdir": workdir = step[1]
            elif step[0] == "copy": lay_out([step], context, image)
            else:
                cwd = image / workdir.lstrip("/"); cwd.mkdir(parents=True, exist_ok=True)
                print(f"[{sha}] {workdir}$ {step[1]}", flush=True)
                r = subprocess.run(step[1], shell=True, cwd=cwd, env={**os.environ, "CI": "1"})
                done.append((step[1], r.returncode))
                if r.returncode != 0:
                    print(f"WEB STAGE BUILD FAILED at {sha}: `{step[1]}` exited {r.returncode}"); return 1
        print(f"WEB STAGE BUILD OK at {sha}: " + "; ".join(c for c, _ in done)); return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
