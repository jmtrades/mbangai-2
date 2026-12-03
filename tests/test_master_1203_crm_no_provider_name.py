"""Master prompt 3 Dec 2026, item 2: the CRM page said "CRM (GoHighLevel)"; members never see the CRM provider's name.
The chat replies name "your CRM", and the member-surface backstop rewrites any GoHighLevel / HighLevel left in a member API body.
CONTROLLED: no network."""
import re
from pathlib import Path
from operator_ai import member_surface

ROOT = Path(__file__).resolve().parents[1]


def test_backstop_rewrites_the_provider_name():
    for s in ("Connect GoHighLevel first", "GoHighLevel's calendar", "Go High Level", "HighLevel is connected"):
        out = member_surface.text(s)
        assert not re.search(r"high ?level", out, re.I), out
        assert "your CRM" in out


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
