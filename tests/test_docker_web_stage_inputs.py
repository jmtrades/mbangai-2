"""The Docker web stage must hold every file `npm run build` reads.

27 Nov 2026: Render could not build 15f58089. Stage 1 of deploy/Dockerfile copies only web/ into /web, and the last build step
(web/scripts/door-assets.mjs) reads ../../operator_ai/brand_rule.json, which is outside web/. On a developer machine and in CI the
whole repo is there, so the build passed everywhere except in the image. This test works out, from the Dockerfile alone, which files
the web stage contains and checks that every file a build script reads from outside web/ is one of them, at the path the script
resolves to inside the container.
"""
import json
import posixpath
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = (ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8")


def _web_stage():
    """-> (workdir, [(repo source, container destination)]) for the stage named `web`."""
    lines = DOCKERFILE.split("\n")
    start = next(i for i, l in enumerate(lines) if re.match(r"FROM\s+\S+\s+AS\s+web\s*$", l, re.I))
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("FROM ")), len(lines))
    workdir, copies = "/", []
    for l in lines[start + 1:end]:
        m = re.match(r"WORKDIR\s+(\S+)", l)
        if m: workdir = m.group(1)
        m = re.match(r"COPY\s+(?!--from)(.+)", l)
        if m:
            *srcs, dst = m.group(1).split()
            dst = dst if dst.startswith("/") else posixpath.normpath(posixpath.join(workdir, dst))
            for s in srcs: copies.append((s, dst, len(srcs) > 1 or m.group(1).split()[-1].endswith("/") or m.group(1).split()[-1] in (".", "./")))
    return workdir, copies


def _in_stage(container_path):
    """Is this absolute container path put there by a COPY of the web stage (and does the source exist in the repo)?"""
    _, copies = _web_stage()
    for src, dst, into_dir in copies:
        s = ROOT / src
        if s.is_dir():                                           # COPY dir/ dst  -> the directory's contents land in dst
            rel = posixpath.relpath(container_path, dst)
            if not rel.startswith("..") and (s / rel).is_file(): return True
        elif s.is_file():
            target = posixpath.join(dst, s.name) if into_dir else dst
            if posixpath.normpath(target) == container_path: return True
    return False


def _build_scripts():
    """The node scripts `npm run build` runs, plus the vite config."""
    build = json.loads((ROOT / "web" / "package.json").read_text(encoding="utf-8"))["scripts"]["build"]
    return sorted(set(re.findall(r"node\s+(scripts/[\w.-]+\.mjs)", build))) + ["vite.config.ts"]


def _outside_reads(rel):
    """Container paths, outside /web, that a build script opens: new URL("../..", import.meta.url) and join(root, "..", ...)."""
    workdir, _ = _web_stage()
    here = posixpath.join(workdir, posixpath.dirname(rel)); src = (ROOT / "web" / rel).read_text(encoding="utf-8"); out = []
    for m in re.finditer(r"""new URL\(\s*["']([^"']+)["']\s*,\s*import\.meta\.url\s*\)""", src):
        out.append(posixpath.normpath(posixpath.join(here, m.group(1))))
    for m in re.finditer(r"""join\(\s*root\s*,\s*((?:["'][^"']+["']\s*,?\s*)+)\)""", src):   # root = the web folder in these scripts
        parts = re.findall(r"""["']([^"']+)["']""", m.group(1))
        out.append(posixpath.normpath(posixpath.join(workdir, *parts)))
    return [p for p in out if not (p + "/").startswith(workdir.rstrip("/") + "/") and posixpath.splitext(p)[1]]


def test_the_web_stage_is_the_one_this_test_understands():
    workdir, copies = _web_stage()
    assert workdir == "/web" and ("web/", "/web", True) in copies
    assert _build_scripts()[-1] == "vite.config.ts" and "scripts/door-assets.mjs" in _build_scripts()
    assert _in_stage("/web/package.json") and _in_stage("/web/scripts/door-assets.mjs") and not _in_stage("/web/no-such-file.json")


def test_every_file_a_build_script_reads_outside_web_is_copied_into_the_web_stage():
    reads = {(rel, p) for rel in _build_scripts() for p in _outside_reads(rel)}
    assert ("scripts/door-assets.mjs", "/operator_ai/brand_rule.json") in reads        # the read that broke the Render build
    missing = sorted((rel, p) for rel, p in reads if not _in_stage(p))
    assert not missing, f"`npm run build` reads these in the image but the web stage of deploy/Dockerfile never copies them: {missing}"


def test_the_copy_comes_before_the_build_step():
    lines = DOCKERFILE.split("\n")
    build = next(i for i, l in enumerate(lines) if l.strip() == "RUN npm run build")
    copy = next((i for i, l in enumerate(lines) if l.startswith("COPY") and "operator_ai/brand_rule.json" in l), None)
    assert copy is not None and copy < build


def test_the_clean_context_build_check_replays_the_web_stage_in_order():
    """scripts/web_stage_build_check.py is what actually runs the build from a clean context (it needs npm and the network, so it is
    run before a master push and in CI, not here). This keeps its reading of the Dockerfile honest."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("_wsbc", ROOT / "scripts" / "web_stage_build_check.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    steps = m.parse_stage(DOCKERFILE)
    kinds = [s[0] for s in steps]; runs = [s[1] for s in steps if s[0] == "run"]
    assert steps[0] == ("workdir", "/web") and runs == ["npm ci --include=dev --no-audit --no-fund && test -x node_modules/.bin/tsc && test -x node_modules/.bin/vite", "npm run build"]
    rule = next(i for i, s in enumerate(steps) if s[0] == "copy" and s[1] == ["operator_ai/brand_rule.json"])
    assert steps[rule][2] == "/operator_ai/brand_rule.json" and rule < len(kinds) - 1 - kinds[::-1].index("run")
    wf = (ROOT / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
    assert "python scripts/web_stage_build_check.py" in wf
