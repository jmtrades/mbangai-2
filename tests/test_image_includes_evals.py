"""P5 (17 Nov): the deployed image must carry the approved eval. Render ran `python /app/evals/visual/run_visual_eval.py` and got
ENOENT because deploy/Dockerfile copied only operator_ai/ and scripts/. These tests replay the Dockerfile's COPY lines over the
build context (honouring deploy/Dockerfile.dockerignore) and fail if the eval, its questions, or anything it imports is not at its
/app path. Offline, no Docker needed, no model call."""
import ast, fnmatch, json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = ROOT / "deploy" / "Dockerfile"
IGNORE = ROOT / "deploy" / "Dockerfile.dockerignore"
APP = "/app"
EVAL = f"{APP}/evals/visual/run_visual_eval.py"


def _ignore_rules():
    rules = []
    for line in IGNORE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"): continue
        neg = line.startswith("!")
        rules.append((neg, line[1:] if neg else line))
    return rules


def _ignored(rel, rules):
    """Docker semantics, enough for this file: last matching rule wins; a pattern also matches everything below a matched dir."""
    out = False
    parts = rel.split("/")
    for neg, pat in rules:
        pat = pat.rstrip("/")
        hit = False
        for i in range(1, len(parts) + 1):
            pre = "/".join(parts[:i])
            if fnmatch.fnmatchcase(pre, pat) or (pat.startswith("**/") and fnmatch.fnmatchcase(parts[i - 1], pat[3:])):
                hit = True; break
        if hit: out = not neg
    return out


def _tracked():
    from tests._tools import git_exe   # the suite runs with a minimal PATH: find the installed git itself
    r = subprocess.run([git_exe(), "ls-files"], cwd=ROOT, capture_output=True, text=True, timeout=120)
    files = [f for f in r.stdout.splitlines() if f] if r.returncode == 0 else []
    if not files:   # not a git checkout: walk the tree instead
        files = [p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*") if p.is_file() and ".git" not in p.parts]
    return files


def image_files():
    """Map of /app path -> repo path for the final stage's plain `COPY <src> <dst>` lines (the knowledge store and web build skipped)."""
    stage = DOCKERFILE.read_text(encoding="utf-8").split("\nFROM python:")[1]
    workdir, out, rules, tracked = APP, {}, _ignore_rules(), _tracked()
    for line in stage.splitlines():
        line = line.strip()
        m = re.match(r"WORKDIR\s+(\S+)", line)
        if m: workdir = m.group(1); continue
        if not line.startswith("COPY ") or "--from=" in line: continue
        args = line.split()[1:]
        srcs, dst = args[:-1], args[-1]
        base = dst if dst.startswith("/") else f"{workdir}/{dst}"
        for src in srcs:
            src = src.rstrip("/")
            for f in tracked:
                if f != src and not f.startswith(src + "/"): continue   # cheap test first: the ignore rules are only applied to files this COPY names (same result, far less work on ~76,000 tracked files)
                if _ignored(f, rules): continue
                if f == src:
                    out[base.rstrip("/") + "/" + Path(f).name if dst.endswith("/") else base] = f
                elif f.startswith(src + "/"):
                    out[base.rstrip("/") + "/" + f[len(src) + 1:]] = f
    return out


def test_eval_runner_is_at_the_deploy_path():
    files = image_files()
    assert EVAL in files, f"{EVAL} is not copied into the image; deploy/Dockerfile must COPY evals/ (got evals paths: " \
                          f"{sorted(p for p in files if '/evals/' in p)[:5]})"
    for need in (f"{APP}/evals/visual/questions.json", f"{APP}/evals/__init__.py", f"{APP}/operator_ai/ai_pricing.json",
                 f"{APP}/scripts/ai_activate.py", f"{APP}/operator_ai/ai_ledger.py", f"{APP}/operator_ai/agents/coach.py",
                 f"{APP}/operator_ai/visual_knowledge.py"):
        assert need in files, f"{need} is not in the image"


def test_everything_the_eval_imports_is_in_the_image():
    files = image_files()
    tree = ast.parse((ROOT / "evals" / "visual" / "run_visual_eval.py").read_text(encoding="utf-8"))
    mods = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.module and n.module.split(".")[0] in ("operator_ai", "evals"):
            for a in n.names:
                mods.add(f"{n.module}.{a.name}")
        elif isinstance(n, ast.Import):
            mods.update(a.name for a in n.names if a.name.split(".")[0] in ("operator_ai", "evals"))
    assert mods, "expected the eval to import operator_ai modules"
    for m in mods:
        p = m.replace(".", "/")
        assert f"{APP}/{p}.py" in files or f"{APP}/{p}/__init__.py" in files or f"{APP}/{p.rsplit('/', 1)[0]}.py" in files, \
            f"{m} (imported by the eval) is not in the image"


def test_questions_file_is_the_31_question_set():
    # CLAUDE_N02_DECISION (20 Nov): n02 became the Reddit Ads not-covered row; the old PMAX question stays as vision row v25 -> 31
    q = json.loads((ROOT / "evals" / "visual" / "questions.json").read_text(encoding="utf-8"))["questions"]
    assert len(q) == 36 and all("q" in x and "expect" in x and "id" in x for x in q)


def test_dockerfile_build_checks_the_eval_is_present():
    t = DOCKERFILE.read_text(encoding="utf-8")
    assert re.search(r"^COPY evals/ evals/$", t, re.M)
    assert "test -f evals/visual/run_visual_eval.py" in t


def test_eval_result_defaults_to_the_data_disk_and_is_checked_before_spend(tmp_path, monkeypatch):
    """/app is root-owned in the image; the app user (uid 10001) must be able to write the result, and a bad path refuses at $0."""
    import importlib.util
    monkeypatch.setenv("OPERATOR_DATA_DIR", str(tmp_path))
    sys.path.insert(0, str(ROOT))
    spec = importlib.util.spec_from_file_location("run_visual_eval_p5", ROOT / "evals" / "visual" / "run_visual_eval.py")
    ve = importlib.util.module_from_spec(spec); spec.loader.exec_module(ve)
    from operator_ai import config
    assert Path(ve.default_out()) == Path(config.DATA_DIR) / "evals" / "visual" / "last_run.json"
    assert ve.out_problem(str(tmp_path / "evals" / "visual" / "last_run.json")) is None
    blocker = tmp_path / "afile"; blocker.write_text("x")
    called = []
    monkeypatch.setattr(ve, "preflight", lambda rid: called.append(rid))
    res = ve.run("Junior", str(blocker / "sub" / "last_run.json"))
    assert res["refused"].startswith("not started (nothing spent)") and not called


def test_ai_activate_names_the_absolute_eval_path():
    t = (ROOT / "scripts" / "ai_activate.py").read_text(encoding="utf-8")
    assert 'EVAL_RUNNER = Path(__file__).resolve().parents[1] / "evals" / "visual" / "run_visual_eval.py"' in t
    assert "is not in this image" in t
