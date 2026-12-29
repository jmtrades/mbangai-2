"""One deterministic test inventory for CI and the local shard runner."""
from pathlib import Path


def test_files(repo):
    root = Path(repo) / "tests"
    excluded = {"__pycache__", "fixtures", "standins"}
    return sorted(str(p) for p in root.rglob("test_*.py")
                  if not excluded.intersection(p.relative_to(root).parts) and p.is_file())
