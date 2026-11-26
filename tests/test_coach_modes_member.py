"""Delphi-parity P0-4, member workspaces: the production default (strict) must not take a grounded member answer away.

tests/conftest.py keeps the older coach tests on creative mode. This file re-runs the member-workspace core-topic tests
(tests/test_fixall_core_topics_cited.py) with strict forced: an answer that rests on the programme's notes stays covered and
cited by neutral titles; a topic the notes don't carry keeps the honest line, no citation, no charge.
Offline: the model and the course index are fixtures."""
import os

os.environ["OPERATOR_COACH_MODE"] = "strict"

from operator_ai import console  # noqa: E402
from tests.test_fixall_core_topics_cited import *  # noqa: E402,F401,F403


def test_this_file_runs_in_strict():
    assert console.coach_mode() == "strict"
