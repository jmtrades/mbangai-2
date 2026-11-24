"""LAUNCH_TODAY L-09 (NEW-32 / LP1-14 / sweep E-09, E-15): no red "Not available in your workspace" boxes and no 403s for members.

On 062cbe0b a member workspace owner's Settings showed two red boxes (GET /api/video-links/consent and GET /api/sending were 403),
Autopilot called the platform owner's /api/owner/judgement (403), and /api/voice/agent was 403 on #/ask and #/agent.

The list of GET calls is generated from web/src (every literal api("/api/...") / useAsync path without a body). Signed in as a member
workspace owner, none of them may answer 403. CONTROLLED: TestClient, no network, no AI."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
PW = "l09-test-password-1"
# api<T>("/api/x") or api("/api/x") with no second argument = a GET; template literals are taken up to the first ${
CALL = re.compile(r"""\bapi(?:<[^()]*?>)?\(\s*(["'`])(/api/[^"'`$?]*)[^"'`]*\1\s*\)""")
SRC = ROOT / "web" / "src"
_IMP = re.compile(r"""import\s+(?:\*\s+as\s+\w+|\{([^}]*)\}|(\w+))(?:\s*,\s*\{([^}]*)\})?\s+from\s+["']([^"']+)["']""")

_LAZY = re.compile(r"""const\s+(\w+)\s*=\s*(?:React\.)?lazyR?\(\s*\(\)\s*=>\s*import\(\s*["']([^"']+)["']""")


def _resolve(spec, here):
    base = (SRC / spec[2:]) if spec.startswith("@/") else (here.parent / spec) if spec.startswith(".") else None
    if base is None: return None
    for cand in (base.with_suffix(".tsx"), base.with_suffix(".ts"), base / "index.tsx"):
        if cand.exists(): return cand.resolve()
    return None


def _imports(path):
    out = {}
    for m in _IMP.finditer(path.read_text(encoding="utf-8")):
        f = _resolve(m.group(4), path)
        if not f: continue
        for grp in (m.group(1), m.group(3)):
            for n in (grp or "").split(","):
                n = n.strip().split(" as ")[-1].replace("type ", "").strip()
                if n: out[n] = f
        if m.group(2): out[m.group(2)] = f
    for m in _LAZY.finditer(path.read_text(encoding="utf-8")):   # const X = lazyR(() => import("@/views/X")...)
        f = _resolve(m.group(2), path)
        if f: out[m.group(1)] = f
    return out


def member_files(features):
    """The web files a member workspace can actually run: App.tsx SCREENS filtered the way App() filters them for a member
    (feature present, not MEMBER_HIDDEN), plus everything those views import, transitively."""
    app = SRC / "App.tsx"; t = app.read_text(encoding="utf-8")
    screens = t[t.index("export const SCREENS"):t.index("const OWNER_WS")]
    hidden = re.findall(r'"([\w-]+)"', re.search(r"MEMBER_HIDDEN = \[([^\]]*)\]", t).group(1))
    feat = lambda f: "mbang" if f == "ASK_FEATURE" else f.strip('"')
    imp = _imports(app); todo = []
    for m in re.finditer(r'\{\s*key:\s*"([\w-]+)"[^}]*?feature:\s*("?[\w-]+"?)[^}]*?el:\s*(\w+)', screens):
        key, f, el = m.group(1), feat(m.group(2)), m.group(3)
        if f in features and key not in hidden and el in imp: todo.append(imp[el])
    seen = set()
    while todo:
        f = todo.pop()
        if f in seen or not f.suffix == ".tsx": continue
        seen.add(f); todo.extend(_imports(f).values())
    return seen


def web_gets(features):
    out = set()
    for p in member_files(features):
        for m in CALL.finditer(p.read_text(encoding="utf-8")):
            out.add((m.group(2).rstrip("/"), p.name))
    return sorted(out)


@pytest.fixture(scope="module")
def member():
    from operator_ai import buyer
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    buyer._RL.clear(); code = buyer.new_invite("l09", 7, "test")
    c = TestClient(app, raise_server_exceptions=False); c.__enter__()
    r = c.post("/api/signup", json={"invite": code, "business": "QA TEST L09 Studio", "display": "QA TEST", "username": "qa-l09",
                                    "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    return c


def test_L09_the_four_reported_calls_are_not_403(member):
    for path in ("/api/video-links/consent", "/api/sending", "/api/voice/agent", "/api/autopilot/rules"):
        r = member.get(path)
        assert r.status_code != 403, (path, r.status_code, r.text[:200])
        assert "Not available in your workspace" not in r.text, path


# Platform-owner console calls that sit in files a member view imports, but only run behind a runtime guard that is false in a member
# workspace. The guard must be in the source, and the server must still refuse the route to a member (security tests require 401/403).
OWNER_ONLY = {
    "/api/owner/brief": ("CommandCentre.tsx", 'if (!owner) return <WorkspaceCommand'),
    "/api/owner/command/log": ("OwnerCommand.tsx", None),   # only mounted by CommandCentre after the same !owner return
    "/api/evals": ("CommandCentre.tsx", 'ws ? Promise.resolve([] as Eval[]) : api<Eval[]>("/api/evals")'),
    "/api/beyond/links": ("Coach.tsx", '!me.tenant && me.user.role === "owner" && <CaptionLinks'),
    "/api/live/accountability": ("Accountability.tsx", '!me.tenant && me.user.role === "owner") return'),
    "/api/live/onboarding": ("Onboarding.tsx", '!me.tenant && me.user.role === "owner" && <SkoolOnboarding'),
    "/api/owner/members": ("Inbox.tsx", 'me.features.includes("channels") && !me.tenant && <>'),   # WhatsAppSim: platform tools only
}


def test_L09_member_ui_no_403(member):
    me = member.get("/api/me").json(); feats = set(me["features"])
    assert me.get("tenant"), me   # a member workspace: every OWNER_ONLY guard above is false here
    calls = web_gets(feats)
    assert len(calls) > 25, len(calls)
    bad = []
    for path, view in calls:
        if path in OWNER_ONLY:
            src, guard = OWNER_ONLY[path]
            if guard: assert guard in (SRC / "views" / src).read_text(encoding="utf-8"), (path, src)
            assert member.get(path).status_code in (401, 403, 404), path   # never served to a member, even if asked directly
            continue
        r = member.get(path)
        if r.status_code == 403 or "Not available in your workspace" in r.text: bad.append((path, view, r.status_code, r.text[:120]))
    assert not bad, "\n".join(map(str, bad))


def test_L09_autopilot_rules_never_call_the_platform_owner_route(member):
    for p in member_files(set(member.get("/api/me").json()["features"])):
        t = re.sub(r"/\*.*?\*/|//[^\n]*", "", p.read_text(encoding="utf-8"), flags=re.S)   # code, not comments
        assert "/api/owner/judgement" not in t, p.name   # the member's Autopilot rules are /api/autopilot/rules (own workspace)
