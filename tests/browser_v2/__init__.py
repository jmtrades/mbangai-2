"""Isolated December release browser checks. Run as a package from the repository root."""

import os
from pathlib import Path

output_dir = Path(os.environ.get("DEMO_QA_OUTPUT", ".")).resolve()
