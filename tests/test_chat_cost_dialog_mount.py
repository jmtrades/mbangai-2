"""The cost dialog host must be mounted for every signed-in screen, including the chat screen.

Found live on 3d7a56b6 (8 Dec 2026): the chat screen (#/agent) is rendered outside the Shell, and CostConfirmHost was mounted only
inside the Shell. A chat message that needs a live web search got 409 confirm_cost, no dialog opened, api() treated that as a
cancel, and the member saw "Not sent, and nothing was used." with no way to say yes. Source checks only; no network."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "web/src/App.tsx").read_text(encoding="utf-8")


def _body(name: str) -> str:
    """The source of one top-level function in App.tsx, up to the next top-level declaration."""
    m = re.search(r"^(?:export )?(?:default )?function " + name + r"\b[\s\S]*?(?=^(?:export |function |const )|\Z)", APP, re.M)
    assert m, f"{name} not found in App.tsx"
    return m.group(0)


def test_cost_dialog_host_is_mounted_exactly_once():
    assert APP.count("<CostConfirmHost />") == 1


def test_cost_dialog_host_is_not_inside_the_shell():
    assert "<CostConfirmHost />" not in _body("Shell")   # the chat screen never renders the Shell


def test_cost_dialog_host_sits_beside_the_chat_or_shell_switch():
    host = APP.index("<CostConfirmHost />")
    switch = APP.index('cur?.key === "agent"\n      ? <ScreenBoundary name="AI chat" full>')
    start = APP.rfind("\nfunction ", 0, switch)
    assert start < host < switch, "the host must render in the same component as the chat/Shell switch, before it"


def test_without_a_host_the_api_layer_still_cancels_safely():
    api = (ROOT / "web/src/lib/api.ts").read_text(encoding="utf-8")
    assert "confirmHandler ? confirmHandler(q) : Promise.resolve(false)" in api   # no host means nothing is spent
