#!/usr/bin/env python3
"""Member-facing name gate (v5 G1.12, rule R5).

With the demo database seeded and AI disabled, this calls every GET route (and a fixture POST for the chat / review / coaching /
check-in / voice / report / community routes) as anonymous, student, setter, closer, coach and owner, reads every queued draft
body, and greps the built member web bundle. It fails on any name the shared rule forbids
(operator_ai/brand_rule.json via operator_ai/brand_rule.py):

  - "MBang AI" (the brand) is allowed everywhere;
  - "MBang" as a person, the misspelt brand, MGO, Megalodon, outside people and course brands fail for every role;
  - AI model / vendor names fail for every role except owner (owner-only routes are exempt from vendor names only).

Allow-list: scripts/gate_names_allow.txt, one entry per line, each with a reason:
    <role or *> :: <surface regex> :: <match regex>  # reason
The gate also fails on an allow-list entry that no longer matches anything (stale).

Usage: python scripts/gate_names.py [--roles student,coach] [--no-posts] [--no-bundle] [--json out.json] [--list]
exit 0 = clean, 1 = hits or stale entries."""
from __future__ import annotations
import argparse, json, os, pathlib, re, sys, tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
ALLOW = ROOT / "scripts" / "gate_names_allow.txt"
ROLES = ("anonymous", "student", "setter", "closer", "coach", "owner")
POST_HINT = re.compile(r"chat|review|coach|check-?in|voice|report|communit|assistant|ask|critique|diagnos", re.I)
POST_SKIP = re.compile(r"delete|remove|reset|logout|login|signup|join|upload|import|export|approve|decide|send|publish|connect|oauth|checkout|"
                       r"billing|stripe|webhook|password|token|backup|restore|wipe|purge|kill|stop|pause|deploy|domain|seed|burst", re.I)
POST_BODY = {"question": "How do I improve my show rate for booked calls?", "message": "How do I improve my show rate for booked calls?",
             "text": "Hook: stop wasting ad spend. Body: we book calls for coaches. CTA: book a call.", "q": "show rate", "prompt": "show rate",
             "content": "Hook: stop wasting ad spend. Body: we book calls for coaches. CTA: book a call.", "title": "QA TEST", "name": "QA TEST"}
OWNER_CHUNK = re.compile(r"^(?:Owner|Console|Knowledge|KbImport|Live|Admin|Settings)", re.I)


def _env():
    """Same offline, temp-data environment as tests/conftest.py. Nothing here can touch the live data dir or a provider."""
    tmp = tempfile.mkdtemp(prefix="opai_gate_names_")
    os.environ["OPERATOR_DATA_DIR"] = tmp
    os.environ["OPERATOR_DEMO_DB"] = os.path.join(tmp, "operator.db")
    os.environ.setdefault("OPERATOR_AGENTPC_BASE", os.path.join(tmp, "agentpc-off"))
    os.environ["OPERATOR_DISABLE_LLM"] = "1"
    for k, v in (("OPERATOR_UPKEEP", "0"), ("OPERATOR_TEMPLATE_FALLBACK", "1"), ("OPERATOR_PW_ITERATIONS", "1000"),
                 ("OPERATOR_DRAFT_PREVIEW_OPEN", "1"), ("OPERATOR_FLOWS_WORKER", "0")):
        os.environ.setdefault(k, v)
    if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))
    return tmp


def strings(obj):
    """Every string in a decoded JSON value (keys too: a key is text a client can render)."""
    if isinstance(obj, str): yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str): yield k
            yield from strings(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj: yield from strings(v)


SCRIPTS = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.I | re.S)
TAGS = re.compile(r"<[^>]+>")
URLISH = re.compile(r"(?:https?://|/api/|/preview/|/static/)[^\s\"'<>)]*", re.I)


def scan_text(text, owner=False):
    """Violations in text a person reads. URLs and route paths are removed first: an internal route name is not member-facing text
    (R5), but nothing else is exempt."""
    from operator_ai import brand_rule
    return brand_rule.violations(URLISH.sub(" ", text or ""), owner=owner)


def scan_body(body, ctype, owner=False):
    out = []
    if "json" in (ctype or ""):
        try: data = json.loads(body)
        except Exception: data = None
        if data is not None:
            for s in strings(data):
                for v in scan_text(s, owner): out.append({**v, "context": s[max(0, v["start"] - 40): v["start"] + 60]})
            return out
    if "html" in (ctype or ""):          # what a reader sees: scripts and styles go, tags go ("MBang<span> AI</span>" reads "MBang AI")
        body = TAGS.sub(" ", SCRIPTS.sub(" ", body))
    for v in scan_text(body, owner): out.append({**v, "context": body[max(0, v["start"] - 40): v["start"] + 60]})
    return out


def _client(role):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    c = TestClient(app, raise_server_exceptions=False); c.__enter__()
    if role != "anonymous":
        from operator_ai import auth, db
        with db.use(db.DEMO_DB if db.split() else db.DB):
            db.init()
            u = db.q("SELECT * FROM users WHERE role=? AND demo=1 ORDER BY id LIMIT 1", (role,), one=True)
            if not u: raise SystemExit(f"gate_names: no seeded demo user for role {role}")
            c.cookies.set("opai_session", auth._session(u))
        from operator_ai import csrf_guard; csrf_guard.arm_client(c)   # P0-09: a signed-in write needs the token, as in the web app
    return c


def _routes():
    from operator_ai.app import app
    def flat(rs):
        for r in rs:
            if hasattr(r, "effective_route_contexts"): yield from r.effective_route_contexts()
            elif hasattr(r, "path"): yield r
    seen, out = set(), []
    for r in flat(app.routes):
        path = getattr(r, "path", None); methods = getattr(r, "methods", None) or set()
        if not path or not methods: continue
        for m in sorted(methods & {"GET", "POST"}):
            if (m, path) not in seen: seen.add((m, path)); out.append((m, path))
    return sorted(out)


def _fill(path):
    return re.sub(r"\{[^}]+\}", "1", path)


def collect(roles=ROLES, posts=True, bundle=True, progress=None):
    """[(role, surface, violation)] over every surface. Imports the app, so call _env() first."""
    hits, counts = [], {"requests": 0, "scanned": 0}
    routes = _routes()
    for role in roles:
        c = _client(role); owner = role == "owner"
        for method, path in routes:
            if method == "POST" and (not posts or not POST_HINT.search(path) or POST_SKIP.search(path)): continue
            if method == "GET" and re.search(r"logout|/stream\b|/events\b|/sse\b|/ws\b|export|download|backup", path): continue
            url = _fill(path); surface = f"{method} {path}"
            try:
                r = c.get(url, follow_redirects=False) if method == "GET" else c.post(url, json=POST_BODY, follow_redirects=False)
            except Exception as e:
                if progress: progress(f"{role} {surface}: {type(e).__name__}")
                continue
            counts["requests"] += 1
            ctype = r.headers.get("content-type", "")
            if r.status_code >= 500 or not re.search(r"json|html|text|xml|javascript", ctype): continue
            counts["scanned"] += 1
            for v in scan_body(r.text, ctype, owner): hits.append((role, surface, v))
    # queued draft bodies: text a real person would receive once approved
    from operator_ai import db
    for dbp in {str(db.DB), str(db.DEMO_DB)}:
        try:
            with db.use(dbp):
                rows = db.q("SELECT id, kind, subject, body FROM queue") or []
        except Exception: rows = []
        for row in rows:
            for field in ("subject", "body"):
                for v in scan_text(row.get(field) or "", False):
                    hits.append(("draft", f"queue:{row.get('kind')}:{field}", {**v, "context": (row.get(field) or "")[max(0, v["start"] - 40): v["start"] + 60]}))
    if bundle: hits += bundle_hits()
    return hits, counts


def bundle_hits(dist=None):
    """The built member bundle. Minified code is checked case-sensitively and only inside string-like text: lower-case identifiers
    (route keys, feature ids) are not text a member reads. Owner-only lazy chunks are exempt from vendor names."""
    from operator_ai import brand_rule
    dist = pathlib.Path(dist or ROOT / "web" / "dist")
    out = []
    if not dist.is_dir(): return out
    for p in sorted(dist.rglob("*")):
        if not p.is_file() or p.suffix not in (".js", ".css", ".html", ".json", ".webmanifest", ".txt"): continue
        text = brand_rule._mask_operator_credit(p.read_text(encoding="utf-8", errors="replace"))   # t996u: approved operator credit
        owner = bool(OWNER_CHUNK.match(p.name))
        for kind, rx in brand_rule.RULES:
            if owner and kind in brand_rule.OWNER_EXEMPT: continue
            cs = re.compile(rx.pattern)                                    # case-sensitive: names as a reader would see them
            for m in cs.finditer(text):
                if not m.group(0)[:1].isupper() and not m.group(0)[:1] == "x": continue
                out.append(("bundle", f"web/dist/{p.relative_to(dist).as_posix()}", {"kind": kind, "match": m.group(0), "start": m.start(),
                                                                                    "context": text[max(0, m.start() - 40): m.start() + 60]}))
    return out


def load_allow():
    entries = []
    if not ALLOW.is_file(): return entries
    for n, line in enumerate(ALLOW.read_text(encoding="utf-8").splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"): continue
        body, _, reason = s.partition("  # ")
        parts = body.split(" :: ", 2)
        if len(parts) != 3 or not reason.strip(): raise SystemExit(f"gate_names: allow-list line {n} needs role :: surface :: match  # reason")
        entries.append({"line": n, "role": parts[0].strip(), "surface": re.compile(parts[1].strip()), "match": re.compile(parts[2].strip()), "used": 0})
    return entries


def apply_allow(hits, entries):
    left = []
    for role, surface, v in hits:
        for e in entries:
            if e["role"] in ("*", role) and e["surface"].search(surface) and e["match"].search(v["context"]):
                e["used"] += 1; break
        else: left.append((role, surface, v))
    return left, [e for e in entries if not e["used"]]


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--roles", default=",".join(ROLES)); ap.add_argument("--no-posts", action="store_true")
    ap.add_argument("--no-bundle", action="store_true"); ap.add_argument("--json"); ap.add_argument("--list", action="store_true")
    a = ap.parse_args(argv)
    _env()
    roles = [r for r in a.roles.split(",") if r]
    hits, counts = collect(roles, posts=not a.no_posts, bundle=not a.no_bundle)
    entries = load_allow()
    left, stale = apply_allow(hits, entries)
    full_run = set(roles) == set(ROLES) and not a.no_posts and not a.no_bundle
    if not full_run: stale = []                                            # a partial run can't call an entry stale
    grouped = {}
    for role, surface, v in left: grouped.setdefault((surface, v["kind"], v["match"]), set()).add(role)
    if a.json:
        pathlib.Path(a.json).write_text(json.dumps({"counts": counts, "hits": [{"surface": s, "kind": k, "match": m, "roles": sorted(r)} for (s, k, m), r in sorted(grouped.items())],
                                                    "stale": [e["line"] for e in stale]}, indent=1), encoding="utf-8")
    if a.list or left:
        for (surface, kind, match), rs in sorted(grouped.items()):
            ctx = next(v["context"] for r, s, v in left if s == surface and v["match"] == match)
            print(f"{surface} [{','.join(sorted(rs))}] {kind}: {match!r}  ...{' '.join(ctx.split())[:100]}...")
    for e in stale: print(f"stale allow-list entry at line {e['line']}")
    print(f"gate_names: {counts['requests']} requests, {counts['scanned']} bodies scanned, {len(grouped)} distinct hits, {len(stale)} stale allow entries")
    return 1 if (left or stale) else 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)                                                       # background workers must not hold the process open
