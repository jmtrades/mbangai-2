"""system-builder end to end through the real chat API (offline, AI off, no member computer on this host, like Render):
a member asks for a spreadsheet and a document in plain words, gets a files card, the links download for them, and another member
gets 404 on the same links. Before system-builder these asks ended in "What do you want me to build or fix first?"."""
import json, re
from fastapi.testclient import TestClient
from tests.test_buyer_isolation import env, signup  # noqa: F401
from tests.test_member_office_cards import turn


def test_member_builds_files_from_chat_and_only_they_can_download_them(env):
    from operator_ai import llm
    from operator_ai.agentpc import chat as A
    llm._OFF.on = True
    assert not A.enabled_for({"username": "x"})   # this host has no member computer, like Render
    a, _ = signup(env, env["codes"][0], "Alpha Physio DEMO", "alpha-sb")
    b, _ = signup(env, env["codes"][1], "Beta Physio DEMO", "beta-sb")
    urls = []
    for ask, fmts in (("Make me an Excel spreadsheet to track my leads", {"XLSX", "CSV"}), ("Make me a Word doc welcome pack for new clients", {"DOCX", "PDF", "Preview"}),
                      ("Make me a 6-slide deck for my offer", {"PPTX", "PDF", "Preview"})):
        _, m = turn(a, ask)
        cards = [e for e in m["meta"]["events"] if e.get("t") == "card" and e.get("kind") == "files"]
        assert cards and {f["fmt"] for f in cards[0]["files"]} == fmts, (ask, m["meta"]["events"][-3:])
        assert "What do you want me to build" not in json.dumps(m)
        assert "Nothing was published, sent or spent" in json.dumps(m)
        urls += [f["url"] for f in cards[0]["files"]]
    for u in urls:
        assert re.fullmatch(r"/api/assistant/agent/builds/[a-f0-9]{16}/(?:view/)?[A-Za-z0-9._-]+", u), u
        r = a.get(u); assert r.status_code == 200 and len(r.content) > 100, (u, r.status_code)
        assert b.get(u).status_code == 404
        assert TestClient(env["app"]).get(u).status_code in (401, 403)
