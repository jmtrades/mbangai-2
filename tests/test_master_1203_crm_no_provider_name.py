"""Master prompt 3 Dec 2026, item 2: the CRM page said "CRM (GoHighLevel)"; members never see the CRM provider's name.
The chat replies name "your CRM", and the member-surface backstop rewrites any GoHighLevel / HighLevel left in a member API body.
CONTROLLED: no network."""
import re
from pathlib import Path
from operator_ai import member_surface

ROOT = Path(__file__).resolve().parents[1]


def test_backstop_rewrites_the_provider_name():
    for s in ("Connect GoHighLevel first", "GoHighLevel's calendar", "Go High Level", "HighLevel is connected"):
        out = member_surface.text(s)   # members never see the CRM vendor; the sentence says "your CRM"
        assert "your CRM" in out and "HighLevel" not in out and "GoHighLevel" not in out and "Go High Level" not in out, out


def test_crm_label_and_chat_copy_are_neutral():
    crm = (ROOT / "operator_ai" / "crm.py").read_text(encoding="utf-8")
    assert 'f"your CRM ({self.location_name})"' in crm
    import ast
    tree = ast.parse((ROOT / "operator_ai" / "crm_chat.py").read_text(encoding="utf-8"))
    docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef)) and n.body
            and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    said = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]
    said += [v.value for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for v in n.values if isinstance(v, ast.Constant)]
    assert not [s for s in said if "HighLevel" in s]   # every string a member can be shown (docstrings and comments aside)


def test_web_ui_has_no_crm_provider_name():
    hits = [str(p.relative_to(ROOT)) for p in (ROOT / "web" / "src").rglob("*.tsx")
            if re.search(r"Go ?High ?Level|\bHighLevel\b", p.read_text(encoding="utf-8"))]
    assert hits == []


def test_short_name_ghl_never_reaches_a_member():
    """Final 3 Dec 1.5.2: the pipeline heading said "Sales pipeline (local, GHL not connected)"; the backstop missed the short name."""
    for s in ("Sales pipeline (local, GHL not connected)", "switch on live GHL in Settings", "nothing changes in GHL until you approve it"):
        out = member_surface.text(s)
        assert "GHL" not in out and "HighLevel" not in out and "your CRM" in out, out
    assert member_surface.text("/api/crm/ghl") == "/api/crm/ghl"   # lower-case ids and paths are not copy


def test_crm_sources_say_your_crm():
    for f in ("adapters/ghl.py", "agent_ops.py"):
        src = (ROOT / "operator_ai" / f).read_text(encoding="utf-8")
        for bad in ("GHL not connected", "GoHighLevel isn't connected", "your real GoHighLevel", "live GHL in Settings", "LIVE GoHighLevel:"):
            assert bad not in src, (f, bad)


def test_sandbox_guard_diagnostics_are_neutral_for_members(monkeypatch):
    from operator_ai import test_accounts as scope
    from operator_ai.live import ghl_http
    monkeypatch.setattr(scope, "in_scope", lambda: True)
    monkeypatch.setattr(scope, "ghl_allowed", lambda: {"DEMO_ONE", "DEMO_TWO"})
    monkeypatch.setattr(scope, "ghl_preferred", lambda: "DEMO_TWO")
    reasons = [scope.ghl_location_reason("DEMO_ONE"), ghl_http.reason(ghl_http.url("/contacts/"))]
    monkeypatch.setattr(scope, "ghl_allowed", lambda: set())
    reasons.append(scope.ghl_location_reason("DEMO_TWO"))
    for reason in reasons:
        copy = member_surface.text(reason)
        assert "your CRM" in copy and not re.search("HighLevel|GHL|OPERATOR_|DEMO_", copy, re.I)
