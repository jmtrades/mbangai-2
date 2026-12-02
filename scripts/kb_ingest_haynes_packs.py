#!/usr/bin/env python3
"""Thin wrapper: incremental ingest of packed Haynes lessons. See operator_ai/ingest_haynes.py."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from operator_ai.ingest_haynes import main
if __name__ == "__main__":
    raise SystemExit(main() or 0)
