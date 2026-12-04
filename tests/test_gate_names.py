"""G1.12: the member-facing name gate (scripts/gate_names.py). The scan rules are unit-tested here; the live sweep over every route
runs once per role set (slow: it calls every GET route and the fixture POSTs against the seeded demo database, AI off)."""
import importlib.util
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("gate_names", ROOT / "scripts" / "gate_names.py")
G = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(G)
TYPO = "MB" + "ank"


def kinds(text, owner=False, ctype="application/json"):
    return [(v["kind"], v["match"]) for v in G.scan_body(text, ctype, owner)]


def test_the_brand_passes_in_a_reply_a_page_title_and_an_email_draft():
    assert kinds('{"reply": "MBang AI drafted three hooks for you."}') == []
    assert kinds("<html><title>Pricing · MBang AI</title><style>body{font:16px}</style><p>MBang<span class='x'> AI</span></p></html>", ctype="text/html") == []
    assert G.scan_text("Subject: your plan from MBang AI\n\nHi Sam, MBang AI's draft is ready.") == []


@pytest.mark.parametrize("text,kind", [("MBang says raise the price.", "person"), ("I'm MBang.", "person"), (TYPO + " AI wrote it", "misspelling"),
                                       ("As Jeremy teaches", "people"), ("the MGO way", "internal"), ("It's on Kajabi", "course_brand")])
def test_people_and_misspelling_fail_for_every_role(text, kind):
    for owner in (False, True):
        assert kind in [k for k, _ in kinds('{"t": %r}' % text.replace("'", "\\u0027") if False else __import__("json").dumps({"t": text}), owner=owner)]


def test_vendor_names_fail_for_members_and_pass_on_owner_routes():
    body = '{"engine": "Higgsfield render via OpenAI"}'
    assert {k for k, _ in kinds(body)} == {"vendor"} and kinds(body, owner=True) == []


def test_keys_are_scanned_and_urls_and_route_paths_are_not_text():
    assert kinds('{"higgsfield": {"aspect": "9:16"}}') == [("vendor", "higgsfield")] or kinds('{"Higgsfield": 1}') == [("vendor", "Higgsfield")]
    assert kinds('{"u": "/api/mbang/agent/uploads/3", "link": "https://example.com/mbang/x"}') == []
    assert kinds('{"u": "see /api/mbang/x and ask MBang"}') == [("person", "MBang")]


def test_allow_list_entries_need_a_reason_and_stale_entries_are_reported(tmp_path, monkeypatch):
    f = tmp_path / "allow.txt"
    f.write_text("* :: GET /privacy$ :: .  # legal list of processors\n* :: GET /never$ :: .  # unused\n", encoding="utf-8")
    monkeypatch.setattr(G, "ALLOW", f)
    hits = [("student", "GET /privacy", {"kind": "vendor", "match": "Twilio", "start": 0, "context": "Twilio SendGrid"}),
            ("student", "GET /api/x", {"kind": "person", "match": "MBang", "start": 0, "context": "MBang says"})]
    left, stale = G.apply_allow(hits, G.load_allow())
    assert [s for _, s, _ in left] == ["GET /api/x"] and [e["line"] for e in stale] == [2]
    f.write_text("* :: GET /privacy$ :: .\n", encoding="utf-8")
    with pytest.raises(SystemExit): G.load_allow()


def test_the_checked_in_allow_list_is_small_and_every_entry_has_a_reason():
    entries = G.load_allow()
    assert 0 < len(entries) <= 6
    text = (ROOT / "scripts" / "gate_names_allow.txt").read_text(encoding="utf-8")
    assert "MBang" not in text and "Jeremy" not in text          # no entry excuses a person's name...
    # ...except the one founder-approved landing line (Junior t913s5736): only the exact "Joël Mbang" match, only on GET / and the door files
    import re as _re
    mb = [l for l in text.splitlines() if _re.search(r"(?i)m[\s-]?bang(?!\s+AI)", l.split("  # ")[0]) and not l.startswith("#")]
    assert all(" :: Joël Mbang  # founder-approved" in l and ("^GET /(preview/\\{path:path\\})?$ ::" in l or "door\\.html" in l) for l in mb), mb


def test_member_computer_flags_keep_their_states_and_carry_no_server_path_for_a_member(monkeypatch):
    """Linux review of b789e869, item 4: on a Linux host without the launcher, /api/agentpc/capabilities and /status told every role
    the launcher path under /opt (the gate reads the folder name as a person's name). Members now get the states in plain words."""
    import json
    from operator_ai.agentpc import sandbox as sb
    probe = {"platform": "linux", "linux": True, "bwrap": True, "sudo": True, "sudo_ok": False, "launcher": False, "cgroup2": True, "members_dir": False,
             "af_unix": True, "chrome_path": "/usr/bin/google-chrome", "chrome": False, "playwright": True, "symlink_create": True, "real_verified": False}
    full = sb.capabilities(probe); member = sb.member_view(full)
    assert sb.LAUNCHER in full["process_isolation"]["why"]                      # the owner's diagnosis still names what is missing
    assert {k: v["state"] for k, v in full.items() if isinstance(v, dict)} == {k: v["state"] for k, v in member.items() if isinstance(v, dict)}
    assert member["platform"] == "linux" and all(v["why"] for v in member.values() if isinstance(v, dict))
    text = json.dumps(member)
    assert kinds(text) == [] and "/opt" not in text and "/usr" not in text and "apc_run" not in text and "deploy/" not in text and sb.base() not in text
    # the two routes: a student gets the member view, the platform owner the full one
    from tests.test_parity_v3 import client
    monkeypatch.setattr(sb, "probe", lambda *a, **k: dict(probe))
    for path in ("/api/agentpc/capabilities", "/api/agentpc/status"):
        r = client("student").get(path); assert r.status_code == 200, r.text
        assert kinds(r.text) == [] and "/opt" not in r.text and "apc_run" not in r.text, path
        assert r.json()["capabilities"]["process_isolation"]["state"] == "access_blocked"
        o = client("owner").get(path); assert o.status_code == 200 and sb.LAUNCHER in o.text, path


def test_non_owner_sweep_is_clean():
    """Every GET route and the fixture POSTs as anonymous, student, setter, closer and coach: no forbidden name. Runs the gate as a
    process (its own temp data dir and hard exit), exactly as the group gate runs it."""
    import os, subprocess, sys
    env = {**os.environ, "PYTHONUTF8": "1"}
    for k in ("OPERATOR_DATA_DIR", "OPERATOR_DEMO_DB"): env.pop(k, None)
    r = subprocess.run([sys.executable, str(ROOT / "scripts" / "gate_names.py"), "--roles", "anonymous,student,setter,closer,coach", "--no-bundle", "--list"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=1500, cwd=str(ROOT))
    lines = [x for x in r.stdout.splitlines() if x.startswith(("GET ", "POST ", "draft", "gate_names", "stale"))]
    assert r.returncode == 0, "\n".join(lines[-40:]) or r.stderr[-2000:]
    assert "0 distinct hits" in lines[-1]
