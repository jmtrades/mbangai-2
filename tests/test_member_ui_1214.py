"""Master prompt 14 Dec 2026, bugs 5 and 7.

Bug 5: a member had no Clients page: #/clients said "That page doesn't exist" and the menu had no Clients entry. Now #/clients opens
the member's client list (research status, dossier view), backed by /api/assistant/clients, and a client with a dossier reads "done".

Bug 7: the member webinar page showed "No sources cited. This draft does not rest on a cited passage...". A member's document never
carries that note, and the built member bundle is scanned for every banned word (sentences only; each exception is listed with its
reason). Build first: cd web && npm run build."""
import re, time
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from operator_ai import tenancy

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "web" / "dist" / "assets"
DEMO = "DEMO Zorblax Fictional Coaching Test Co"
BANNED = re.compile(r"(?<![A-Za-z])(claude|gpt(?:-?\d\w*)?|chatgpt|grok|anthropic|openai|xai|lessons?|modules?|cited|citations?|sops?"
                    r"|gohighlevel|highlevel|ghl|haynes)(?![A-Za-z])", re.I)


@pytest.fixture(scope="module")
def app():
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("demo_member_ui_1214.db")
    from operator_ai.app import app
    TestClient(app).__enter__(); return app


_n = [0]
def member(app):
    from operator_ai import buyer; buyer._RL.clear(); _n[0] += 1
    c = TestClient(app); c.__enter__()
    un = f"ui1214-{_n[0]}-{int(time.time() * 1000) % 100000}"
    r = c.post("/api/signup", json={"invite": buyer.new_invite("test", 7, "test"), "business": f"DEMO Fictional Ui Co {_n[0]}", "display": "Boss",
                                    "username": un, "password": "buyer-test-password-1", "accept_terms": True})
    assert r.status_code == 200, r.text
    return c, un, c.get("/api/me").json()["tenant"]["id"]


# ---- bug 5: the member Clients page ----

def test_member_clients_api_lists_the_client_with_research_done_and_its_dossier(app):
    from operator_ai import client_memory as CM
    c, un, tid = member(app)
    r = c.post("/api/assistant/clients", json={"name": DEMO, "research": False}); assert r.status_code == 200, r.text
    cid = r.json()["client"]["id"]
    assert c.get("/api/assistant/clients").json()["clients"][0]["research_status"] in ("none", "", None)
    brief = ("## What they do\n\nDEMO Zorblax Fictional Coaching Test Co coaches fictional founders. This was cited in lesson 4 of module 3 "
             "and the SOP in GoHighLevel, written by Claude.\n")
    with tenancy.use(tid):
        CM.attach_dossier({"username": un}, cid, brief, [{"title": "DEMO Zorblax Fictional Coaching Test Co", "url": "https://zorblax-fictional.test/"},
                                                        {"title": "Some Stranger | LinkedIn", "url": "https://www.linkedin.com/in/some-stranger-123"}])
    row = c.get("/api/assistant/clients").json()["clients"][0]
    assert row["name"] == DEMO and row["research_status"] == "done", row          # the list says done once a dossier exists
    one = c.get(f"/api/assistant/clients/{cid}"); assert one.status_code == 200, one.text
    d = one.json()
    assert d["name"] == DEMO and d["research_status"] == "done"
    urls = [s.get("url") for s in (d.get("sources") or (d.get("profile") or {}).get("dossier", {}).get("sources") or [])]
    assert not any("some-stranger" in (u or "") for u in urls), urls              # a stranger's profile is never a source
    text = " ".join(str(v) for v in _strings(d, skip={"name", "website", "url", "id", "slug"}))
    assert "fictional founders" in text                                          # the dossier itself is there to read
    assert not BANNED.search(text), BANNED.findall(text)                         # and it carries no banned word for a member


def _strings(v, skip=(), key=None):
    if isinstance(v, dict):
        for k, x in v.items(): yield from _strings(x, skip, k)
    elif isinstance(v, list):
        for x in v: yield from _strings(x, skip, key)
    elif isinstance(v, str) and key not in skip: yield v


def test_clients_route_and_menu_entry_exist():
    appsrc = (ROOT / "web/src/App.tsx").read_text(encoding="utf-8")
    m = re.search(r"\bclients:\s*\[([^\]]*)\]", appsrc); assert m and '"my-clients"' in m.group(1), "#/clients must open the member Clients page"
    menu = (ROOT / "web/src/components/SimpleMenu.tsx").read_text(encoding="utf-8")
    assert re.search(r'key:\s*"my-clients",\s*label:\s*"Clients"', menu), "the member menu has a Clients entry"
    page = (ROOT / "web/src/views/MyClients.tsx").read_text(encoding="utf-8")
    for need in ("research_status", "client-dossier", "clients-list", "/research"): assert need in page, need
    assert "min-w-0" in page and "break-words" in page                           # long names wrap on a phone, no sideways scroll


def test_my_clients_is_not_hidden_from_a_member_workspace(app):
    c, _un, _t = member(app)
    me = c.get("/api/me").json()
    assert c.get("/api/assistant/clients").status_code == 200
    assert "my-clients" not in (me.get("hidden") or []), me.get("hidden")


# ---- bug 7: no banned word in a member's documents or in the member bundle ----

def test_a_member_document_never_carries_the_no_sources_note(app):
    from operator_ai import mbang
    c, un, tid = member(app)
    with tenancy.use(tid):
        did = mbang.save(un, "webinar", "Webinar plan", "Build my webinar", "# Webinar plan\n\nA plan for fictional founders.\n", [], {}, None, False)
        # a document saved before this fix has the note in its text and its meta
        old = mbang.save(un, "webinar", "Older plan", "Build my webinar", "# Older plan\n\nAn older plan.\n", [], {}, None, False)
        from operator_ai import db
        db.x("UPDATE deliverables SET markdown = markdown || ?, meta = ? WHERE id = ?",
             ("\n\n_" + mbang.UNCITED + "_\n", '{"uncited": true, "sources_note": "%s"}' % mbang.UNCITED, old))
        raw = db.q("SELECT markdown, meta FROM deliverables WHERE id = ?", (old,))[0]
        assert mbang.UNCITED in raw["markdown"] and "sources_note" in raw["meta"]      # the stored row really is an old-style one
    for i in (did, old):
        r = c.get(f"/api/mbang/deliverables/{i}"); assert r.status_code == 200, r.text
        body = r.text
        assert "No sources cited" not in body and "cited passage" not in body, body[:400]
        assert not re.search(r"\bcited\b", body, re.I), body[:400]
    md = c.get(f"/api/mbang/deliverables/{old}/md"); assert md.status_code == 200 and "cited" not in md.text.lower()


def test_the_owner_workspace_still_records_the_note():
    from operator_ai import mbang
    assert "No sources cited" in mbang.UNCITED and mbang.member_plain("x\n\n_" + mbang.UNCITED + "_\n").strip() == "x"


# Chunks a member never loads. Console..Audit: owner-only screens (same list as test_next_da246_bundle_scan). Chain and DayOne: the
# features "chain" and "handover" are hidden in every member workspace (auth.TENANT_HIDE, asserted below).
OWNER_ONLY = re.compile(r"^(?:Console|Scorecard|Ops[A-Z]\w*|Owner[A-Z]\w*|Evals|SupportQueue|Members|Students|KbImport|Knowledge|Audit|Chain|DayOne)[-.]")
# Public pages shown before anyone is a member (the landing page and the reliability page): marketing copy that says "our SOPs" in
# Joel's own words. Reported to Junior as a wording decision; not member-facing product text.
PUBLIC_DOOR = re.compile(r"^(?:door|Resilience)[-.]")
# One line each: (chunk, text in the literal, why a member never reads it)
ALLOW = (
    ("Coach", "/citations:", "a CSS container-query class name, not shown text"),
    ("Coach", "general expertise (not cited)", "source chips render only when useStaffSources() is true (owner and coaches)"),
    ("Coach", "Course lesson", "source kind label, same staff-only chips"),
    ("DeepReview", "references point to", "the Sources card returns null unless useStaffSources() is true"),
    ("Home", "linked to the lesson behind it", "owner-instance branch of Home (not a member workspace)"),
    ("app", "connectors integrations connect apps", "menu search keywords, matched against what the member types and never displayed"),
)
STR = re.compile(r'"((?:[^"\\\n]|\\.){3,400})"|`((?:[^`\\]|\\.){3,600})`|\'((?:[^\'\\\n]|\\.){3,400})\'')


def _member_sentences():
    if not DIST.exists(): pytest.skip("web/dist not built (run: cd web && npm run build) - required in the pre-push check")
    for p in sorted(DIST.glob("*.js")):
        if OWNER_ONLY.match(p.name) or PUBLIC_DOOR.match(p.name): continue
        s = p.read_text(encoding="utf-8", errors="replace")
        for m in STR.finditer(s):
            lit = next(g for g in m.groups() if g is not None)
            if " " not in lit.strip(): continue                                  # a sentence or label, not an identifier
            if re.search(r"[{};=]|=>|\bfunction\b|\breturn\b|\)\.replace\(", lit): continue   # code caught between two quotes (the scrub rules)
            yield p.name.split("-")[0], lit


def test_built_member_bundle_has_no_banned_word():
    bad = []
    for chunk, lit in _member_sentences():
        b = BANNED.search(lit)
        if b and not any(chunk == c and t in lit for c, t, _why in ALLOW): bad.append((chunk, b.group(1), lit[:140]))
    assert not bad, bad


def test_the_chunks_skipped_as_staff_only_really_are_hidden_from_members():
    from operator_ai import auth
    assert {"chain", "handover"} <= set(auth.TENANT_HIDE)
    src = (ROOT / "web/src/components/DeepReview.tsx").read_text(encoding="utf-8")
    assert re.search(r"const show = useStaffSources\(\);\s*if \(!show \|\| !items\.length\) return null;", src)
    coach = (ROOT / "web/src/views/Coach.tsx").read_text(encoding="utf-8")
    assert "useStaffSources()" in coach


def test_command_centre_quality_labels_and_neutral_wording_are_clean():
    cc = (ROOT / "web/src/views/CommandCentre.tsx").read_text(encoding="utf-8")
    labels = re.findall(r'\["[a-z@_0-9]+", "([^"]+)", [0-9.]+\]', cc); assert len(labels) >= 4
    assert not [l for l in labels if BANNED.search(l)], labels
    scrub = (ROOT / "web/src/lib/scrub.ts").read_text(encoding="utf-8")
    assert '"The SOPs"' not in scrub and "the playbook" in scrub
