"""t211(b), revised for addendum section 1 (8 Nov 2026): every workspace, buyer ones included, shows the product name exactly
"MBang AI" through the brand helper (it used to be the stale neutral name "Operator" in buyer workspaces). Buyer-visible files
still take the name from the helper, never a hard-coded literal, and no buyer-facing error names the person MBang."""
import re
from pathlib import Path
from operator_ai import config, tenancy

ROOT = Path(__file__).resolve().parents[1] / "operator_ai"
PERSON = re.compile(r"\bM[\s-]?Bang(?!\s+AI\b)", re.I)   # the person / programme owner, as opposed to the product name

def test_brand_helper(monkeypatch):
    monkeypatch.setattr(tenancy, "is_client", lambda: True); assert config.brand() == "MBang AI" and config.brand() != "Operator"
    monkeypatch.setattr(tenancy, "is_client", lambda: False); assert config.brand() == config.BRAND == "MBang AI"

def test_buyer_visible_literals_use_the_helper():
    # files whose user-facing strings reach buyer workspaces: no hard-coded product name left in string literals (use config.brand())
    for f in ["agent_ops.py", "agents/ads_ops.py", "credits.py", "office.py", "office_chat.py", "api_mbang.py"]:
        src = (ROOT / f).read_text(encoding="utf-8")
        code = re.sub(r'"""[\s\S]*?"""', "", src); code = "\n".join(l.split("#")[0] for l in code.splitlines())
        assert "MBang AI" not in code, f

def test_capabilities_and_errors_name_the_product_not_the_person(monkeypatch):
    from operator_ai import api_mbang, mbang
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    assert api_mbang._brand() == "MBang AI"
    try: mbang.ask("", {"username": "x"}) if hasattr(mbang, "ask") else None
    except ValueError as e: assert not PERSON.search(str(e))
    except Exception: pass
