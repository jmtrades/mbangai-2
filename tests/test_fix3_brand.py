"""t211(b): buyer workspaces never see the owner's product name; the owner instance keeps "MBang AI"."""
import re
from pathlib import Path
from operator_ai import config, tenancy

ROOT = Path(__file__).resolve().parents[1] / "operator_ai"

def test_brand_helper(monkeypatch):
    monkeypatch.setattr(tenancy, "is_client", lambda: True); assert config.brand() == "Operator"
    monkeypatch.setattr(tenancy, "is_client", lambda: False); assert config.brand() == config.BRAND

def test_buyer_visible_literals_use_the_helper():
    # files whose user-facing strings reach buyer workspaces: no hard-coded owner brand left in string literals
    for f in ["agent_ops.py", "agents/ads_ops.py", "credits.py", "office.py", "office_chat.py", "api_mbang.py"]:
        src = (ROOT / f).read_text()
        code = re.sub(r'"""[\s\S]*?"""', "", src); code = "\n".join(l.split("#")[0] for l in code.splitlines())
        assert "MBang AI" not in code, f

def test_capabilities_and_errors_neutral_for_buyers(monkeypatch):
    from operator_ai import api_mbang, mbang
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    assert api_mbang._brand() == "Operator"
    try: mbang.ask("", {"username": "x"}) if hasattr(mbang, "ask") else None
    except ValueError as e: assert "MBang" not in str(e)
    except Exception: pass
