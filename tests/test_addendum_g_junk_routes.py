"""Addendum G31, run from its own file (see the note in tests/test_addendum_g_reviews_credits.py): every member write route answers
wrong-shaped JSON with a 4xx or a 200, never a 500. Ten junk bodies x every member POST / PUT / PATCH route.
CONTROLLED: a member workspace, no network, no AI."""
import time

import pytest

from tests.test_addendum_g_reviews_credits import JUNK, member, member_post_routes_never_500_on_wrong_shaped_json  # noqa: F401


@pytest.mark.parametrize("junk", list(JUNK))
def test_member_post_routes_never_500_on_wrong_shaped_json(member, junk):
    s = time.perf_counter()
    member_post_routes_never_500_on_wrong_shaped_json(member, junk)
    took = time.perf_counter() - s
    assert took < 90, f"{junk}: {took:.0f}s for one pass over the member routes (huge_strings was 132 s before the chat_quote fix)"
