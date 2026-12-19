"""Keep the provisioned tools in step with what the member computer advertises."""
import ast
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from operator_ai.agentpc import tools

DEPLOY = Path(__file__).resolve().parents[1] / "deploy"


def test_package_manifest_and_import_check_cover_the_advertised_tools():
    installer = (DEPLOY / "agentpc_install.sh").read_text()
    manifest = (DEPLOY / "requirements-agentpc.txt").read_text()
    names = set()
    for line in manifest.splitlines():
        if not line or line.startswith("#"):
            continue
        assert re.fullmatch(r"[a-z0-9-]+==[0-9][0-9.]+", line)
        package, version = line.split("==")
        assert package not in names
        names.add(package)
        if package == "sqlalchemy":
            assert version.startswith("2.")
    assert "requirements-agentpc.txt" in installer
    snippet = installer.split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
    checked = {m.name for node in ast.parse(snippet).body if isinstance(node, ast.Import) for m in node.names}
    aliases = {"PIL/Pillow": ("pillow", "PIL"), "bs4": ("beautifulsoup4", "bs4"),
               "python-docx": ("python-docx", "docx"), "python-pptx": ("python-pptx", "pptx"),
               "python-multipart": ("python-multipart", "multipart"), "pyyaml": ("pyyaml", "yaml"),
               "python-dotenv": ("python-dotenv", "dotenv"), "python-dateutil": ("python-dateutil", "dateutil")}
    for label in tools.PACKAGES.split(","):
        key = label.strip().split(" (")[0]
        package, module = aliases.get(key, (key, key.replace("-", "_")))
        assert module in checked
        if package != "sqlite3":
            assert package in names
    assert "playwright" in names & checked


@pytest.mark.skipif(not shutil.which("bash"), reason="POSIX shell scripts")
def test_deployment_shell_syntax():
    for script in ("agentpc_install.sh", "smoke_local.sh"):
        subprocess.run(["bash", "-n", DEPLOY / script], check=True, timeout=5)
