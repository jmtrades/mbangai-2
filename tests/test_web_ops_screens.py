"""Static checks for the ops screens (web/src/views/Ops*.tsx + web/src/components/OpsKit.tsx) against the real backend contract
(operator_ai/api_ops.py, docs/API_OPS_CONTRACT.md), the Package 37 follow-up in OwnerCommand.tsx and the classic UI citation copy.
No browser, no server: the route table is parsed from api_ops.py source, the screens from their declared panel data.

What it asserts:
  - every /api/ops path a screen names exists in api_ops.py with that HTTP method (lists/views are GETs);
  - the role a screen shows an action to is at least the role the route requires (no owner-only route offered to a coach/member);
  - the screens call no API outside /api/ops, and every one is in the nav registry (App.tsx SCREENS) under an ops_* feature;
  - every list declares its empty state; the kit renders empty / error / waiting-for-approval / BLOCKED states and maps 400/403/404/409;
  - no hard-coded sample metrics (currency amounts, percentages, 3+ digit numbers, the word sample/demo fixture) and no product name;
  - OwnerCommand.tsx no longer reads request/response text the backend stopped returning, and reads the fields it does return;
  - the classic UI no longer promises mandatory citations but keeps its uncertainty wording.
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "web" / "src"
VIEWS = ["OpsMoney", "OpsTeam", "OpsClients", "OpsGrowth", "OpsMine", "OpsMigration"]
RANK = {"ops_member": 0, "ops_lead": 1, "ops_owner": 2}
DEP = {"MEMBER": "ops_member", "LEAD": "ops_lead", "OWNER": "ops_owner"}


def _strip_comments(t: str) -> str:
    return re.sub(r"/\*[\s\S]*?\*/|(?<!:)//.*$", "", t, flags=re.M)


def _routes():
    """[(METHOD, regex, required_role)] parsed from api_ops.py: @router.<m>(P + "/x") on the line above def ...(u=Depends(ROLE))."""
    src = (ROOT / "operator_ai" / "api_ops.py").read_text(encoding="utf-8")
    out = []
    for m in re.finditer(r'@router\.(get|post|put|delete)\(P \+ "([^"]+)"\)\s*\ndef [^\n]*?Depends\((OWNER|LEAD|MEMBER)\)', src):
        rx = re.sub(r"\\\{\w+\\\}", "[^/?]+", re.escape("/api/ops" + m.group(2)))
        out.append((m.group(1).upper(), re.compile("^" + rx + "$"), DEP[m.group(3)]))
    return out


ROUTES = _routes()


def _calls(name):
    """(method, path, declared_role) for every path a screen declares. Actions carry `method:`; lists/views are GETs. The declared
    role is the object's own `role:` or else its panel's role."""
    t = _strip_comments((SRC / "views" / f"{name}.tsx").read_text(encoding="utf-8"))
    panels = [(m.start(), m.group(1)) for m in re.finditer(r'key: "[^"]+", label: "[^"]+", role: "(ops_\w+)"', t)]
    out = []
    for m in re.finditer(r'path: "([^"]+)"', t):
        line_start = t.rfind("\n", 0, m.start()) + 1
        start = max(t.rfind("{ id:", 0, m.start()), t.rfind("{ path:", 0, m.end()), t.rfind("list: {", 0, m.start()))
        before = t[start:m.start()]
        meth = re.search(r'method: "(GET|POST|PUT)"', before)
        tail = t[m.end():]
        stop = min([i for i in (tail.find("fields:"), tail.find("\n"), tail.find("}")) if i >= 0] or [len(tail)])
        own = re.search(r'role: "(ops_\w+)"', t[start:m.end() + stop])
        panel = [r for p, r in panels if p < m.start()]
        assert panel, f"{name}: path {m.group(1)} is outside any panel"
        out.append((meth.group(1) if meth else "GET", m.group(1), own.group(1) if own else panel[-1], t[line_start:m.start()].strip()[:40]))
    return out


def test_route_table_parsed_from_api_ops():
    assert len(ROUTES) >= 120, len(ROUTES)          # the contract lists 136 routes; a broken parse would find far fewer
    assert any(m == "POST" and rx.match("/api/ops/rev-share/agreements/abc/approve") for m, rx, _ in ROUTES)


@pytest.mark.parametrize("name", VIEWS)
def test_screen_calls_only_routes_that_exist_with_that_method(name):
    calls = _calls(name)
    assert len(calls) >= 3, f"{name}: expected its panels to declare routes"
    bad = []
    for meth, path, _role, _ctx in calls:
        assert path.startswith("/api/ops/"), f"{name}: {path} is not an ops route"
        if not any(m == meth and rx.match(path) for m, rx, _ in ROUTES):
            bad.append(f"{meth} {path}")
    assert not bad, f"{name} calls routes api_ops.py does not have:\n" + "\n".join(bad)


@pytest.mark.parametrize("name", VIEWS)
def test_screen_never_offers_a_route_to_a_role_that_cannot_use_it(name):
    bad = []
    for meth, path, declared, _ctx in _calls(name):
        need = [r for m, rx, r in ROUTES if m == meth and rx.match(path)][0]
        if RANK[declared] < RANK[need]:
            bad.append(f"{meth} {path}: shown to {declared}, route needs {need}")
    assert not bad, "\n".join(bad)


@pytest.mark.parametrize("name", VIEWS)
def test_screen_has_no_other_api_calls_and_declares_empty_states(name):
    t = _strip_comments((SRC / "views" / f"{name}.tsx").read_text(encoding="utf-8"))
    others = [u for u in re.findall(r'"(/api/[^"]*)"', t) if not u.startswith("/api/ops/")]
    assert not others, f"{name} calls non-ops APIs: {others}"
    assert "fetch(" not in t and "XMLHttpRequest" not in t, "screens go through OpsKit (api()/send()), never raw fetch"
    lists = len(re.findall(r"\blist: \{", t))
    assert len(re.findall(r'\bempty: "[^"]{8,}"', t)) == lists, f"{name}: every list needs a plain-words empty state"
    assert "<OpsScreen" in t and "panels={PANELS}" in t


@pytest.mark.parametrize("name", VIEWS)
def test_screen_has_no_hard_coded_sample_metrics_or_product_name(name):
    t = _strip_comments((SRC / "views" / f"{name}.tsx").read_text(encoding="utf-8"))
    assert not re.search(r"[£$€]\s?\d", t), "currency amount in a screen"
    assert not re.search(r"\d+(?:\.\d+)?\s?%", t), "percentage literal in a screen"
    assert not re.findall(r"(?<![\w.])\d{3,}(?![\w])", t), f"{name}: 3+ digit number literal: {re.findall(r'(?<![\\w.])\\d{3,}(?![\\w])', t)}"
    assert not re.search(r"\bsample\b|\bfake\b|\blorem\b|\"demo\":\s*true|demo_snapshot", t, re.I), "sample data or the DEMO fixture switch in a production screen"
    assert not re.search(r"\bOperator\b|MBank|OWNER_BRAND|NEUTRAL_BRAND|m\s?-?bang", t, re.I), "product name hard-coded in a new screen"


def test_kit_renders_honest_states():
    k = _strip_comments((SRC / "components" / "OpsKit.tsx").read_text(encoding="utf-8"))
    assert 'export const QUEUE_HREF = "#/queue"' in k and "Waiting for approval" in k and "Open the approval queue" in k
    assert 'data-testid="ops-gate"' in k and '"queue_id" in r && r.executed === false' in k, "Gate objects must render as waiting for approval"
    assert 'data-testid="ops-blocked"' in k and 'st.toUpperCase() === "BLOCKED"' in k and "reasons.push(asText(x))" in k, "BLOCKED reasons verbatim"
    assert 'data-testid="ops-empty"' in k and "<Empty title={l.empty}" in k
    for code, title in [(400, "Not accepted"), (403, "Not available for your role"), (404, "Not found"), (409, "Not allowed in its current state")]:
        assert f'case {code}: return {{ title: "{title}"' in k, code
    assert 'role="alert"' in k and "aria-live" in k
    assert not re.search(r"<(div|span|li|p|section)\b[^>]*onClick", k), "no div onClick in the kit"
    assert "Not known yet" in k and "not recorded" in k, "unknowns and missing values are labelled, never filled in"
    assert not re.search(r"\bOperator\b|MBank|OWNER_BRAND|NEUTRAL_BRAND", k)


def test_screens_are_in_the_nav_registry_with_ops_features():
    app = (SRC / "App.tsx").read_text(encoding="utf-8")
    for name in VIEWS:
        assert f'import("@/views/{name}")' in app, name
        m = re.search(r'\{ key: "[\w-]+", label: "[^"]+", feature: "(ops_\w+)", group: "[^"]+", el: ' + name + r" \}", app)
        assert m, f"{name} is not in SCREENS under an ops_* feature"
    api = (ROOT / "operator_ai" / "api_ops.py").read_text(encoding="utf-8")
    assert '"ops_owner": {"owner"}' in api and '"ops_lead": {"owner", "coach"}' in api and '"ops_member": set(auth.ROLES)' in api


def test_member_screens_keep_member_data_member_scoped():
    mine = (SRC / "views" / "OpsMine.tsx").read_text(encoding="utf-8")
    assert '{ k: "scope", label: "Scope", fixed: "platform_member" }' in mine, "a member's refund requests are always platform_member scope"
    for p in ['"/api/ops/practice-plan"', '"/api/ops/thinking-time/sessions"', '"/api/ops/refunds"']:
        assert p in mine
    assert 'role: "ops_member"' in mine and 'role: "ops_owner"' not in mine


def test_owner_command_reads_the_fields_the_backend_returns():
    oc = (SRC / "views" / "OwnerCommand.tsx").read_text(encoding="utf-8")
    be = (ROOT / "operator_ai" / "owner_command.py").read_text(encoding="utf-8")
    code = _strip_comments(oc)
    assert not re.search(r"\b(?:r|it)\.(?:request|response)\b", code), "OwnerCommand still reads request/response text the API no longer returns"
    assert not re.search(r"\brequest: string; response: string\b", code)
    for f in ["request_chars", "response_chars", "freshness", "approvals", "blockers", "providers", "reconciliation"]:
        assert f'"{f}"' in be, f"backend no longer returns {f}"
        assert f in code, f"OwnerCommand does not read {f}"
    assert 'data-testid="cc-freshness"' in code and 'data-testid="cc-health"' in code
    assert "useDialog(" in code and 'aria-modal="true"' in code


def test_classic_ui_drops_mandatory_citation_promises_but_keeps_uncertainty():
    from operator_ai import grok_parity as G
    html = (ROOT / "operator_ai" / "static" / "index.html").read_text(encoding="utf-8")
    hits = [h for h in G.citation_promises_scan() if h["file"].endswith("static/index.html")]
    assert not hits, hits
    for gone in ["every claim cited to the line", "with the exact line cited", "searchable with line citations", "every answer shows its source",
                 "each tied to the lesson or SOP behind it", "suggests cited fixes"]:
        assert gone not in html, gone
    assert "says plainly when your material doesn't cover it or the answer is uncertain" in html
    assert "When your material doesn't cover something, or the answer is uncertain, it says so." in html
    assert "Not in the course material" in html and "Partly covered" in html, "the not-covered / partly-covered labels stay"
