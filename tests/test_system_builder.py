"""system-builder (2 Dec 2026): "build me X" from the one chat gives real files on a host WITHOUT the member computer (Render).

Offline, no model, no network: AI-on paths use a fake llm.chat. Covers routing (only the asks the member computer would take, only when it
is not available), the files (xlsx/csv, docx/pdf/preview, pptx, code output), grounding with lesson citations (programme audience) and
none for buyer workspaces, the wording guard on AI-written specs, the honest "Coming soon" for a database web app, the safe runner's
limits, and private downloads (owner of the build only)."""
import io, zipfile
from pathlib import Path
import pytest
from fastapi import HTTPException

from operator_ai import build_runner as BR, config, llm, mbang_method as MM, system_builder as S

PKG_METHOD = Path(__file__).resolve().parents[1] / "operator_ai" / "method_data" / "mbang_method.json"
OWNER = {"username": "owner", "role": "owner"}


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "METHOD_FILE", PKG_METHOD)   # the package copy of the method layer (the store view is not in a sparse checkout)
    monkeypatch.setattr(S, "_llm_on", lambda: False)
    yield


# ---------------------------------------------------------------- routing
@pytest.mark.parametrize("text,kind", [
    ("Make me an Excel spreadsheet to track my leads", "xlsx"),
    ("Make me a spreadsheet with columns for name, phone, source and status", "xlsx"),
    ("Please build a simple spreadsheet to track webinar registrations with columns for name, email, date, showed up, and purchased.", "xlsx"),
    ("Make me a Word doc welcome pack for new clients", "docx"),
    ("Please build a short Word document welcome letter for a new coaching client", "docx"),
    ("Make me a PDF welcome letter for a new client", "docx"),
    ("Make me a 6-slide deck for my offer", "pptx"),
    ("Run some python to calculate compound growth of 5% a month for 12 months", "code"),
    ("Build me a working booking app with a database", "webapp"),
    ("Export my pipeline as an Excel spreadsheet", None),          # office export flow
    ("Make a spreadsheet of my leads", None),                      # the member's own data: export flow
    ("Make me a webinar slide deck", None),                        # webinar_system
    ("Build me an ROI calculator for my physio clients", None),    # instant tool builder
    ("Build me a funnel for my physio assessment offer", None),    # funnel builder
    ("What is the first step to land a client?", None),
])
def test_kind_of_claims_only_build_asks(text, kind):
    assert S.kind_of(text) == kind


def test_route_only_when_the_member_computer_is_not_available(monkeypatch):
    from operator_ai.agentpc import chat as A
    monkeypatch.setattr(A, "enabled_for", lambda u: True)
    assert S.route("Make me an Excel spreadsheet to track my leads", None, OWNER) is None
    monkeypatch.setattr(A, "enabled_for", lambda u: False)
    r, lane = S.route("Make me an Excel spreadsheet to track my leads", None, OWNER)
    assert lane == "system_build" and r["calls"][0] == {"tool": "system_build", "request": "Make me an Excel spreadsheet to track my leads", "kind": "xlsx"}


def test_agent_wires_the_route_after_the_computer_and_registers_the_tool():
    src = (Path(S.__file__).parent / "agent.py").read_text()
    a, b = src.index("ar = _apc.route(text, tid, user)"), src.index("sr = _sbld.route(text, tid, user)")
    assert a < b and "_sbld.register()" in src
    assert "_system_builder.router" in (Path(S.__file__).parent / "app.py").read_text()


# ---------------------------------------------------------------- files
def _file(res, fmt):
    u = next(f["url"] for f in res["files"] if f["fmt"] == fmt)
    bid, name = u.split("/")[5], u.split("/")[-1]
    return (Path(config.DATA_DIR) / "builds" / "main" / bid / name).read_bytes()


def test_spreadsheet_is_a_real_xlsx_and_csv_with_the_asked_columns():
    res = S.build(OWNER, "Make me a spreadsheet with columns for name, phone, source and status", "xlsx")
    assert res["status"] == "done" and {f["fmt"] for f in res["files"]} == {"XLSX", "CSV"}
    z = zipfile.ZipFile(io.BytesIO(_file(res, "XLSX"))); assert "xl/workbook.xml" in z.namelist()
    shared = z.read("xl/sharedStrings.xml").decode()
    for c in ("Name", "Phone", "Source", "Status"): assert c in shared
    assert _file(res, "CSV").decode().splitlines()[0] == "Name,Phone,Source,Status"
    assert "AI writing is off" in res["text"]


def test_document_is_grounded_in_the_method_without_showing_lessons():
    res = S.build(OWNER, "Make me a Word document SOP for speed to lead follow-up on new enquiries", "docx")
    assert {f["fmt"] for f in res["files"]} == {"DOCX", "PDF", "Preview"}
    assert "Built on the method" not in res["text"] and "Lessons:" not in res["text"], res["text"]   # master 3 Dec rule 6
    doc = zipfile.ZipFile(io.BytesIO(_file(res, "DOCX"))).read("word/document.xml").decode()
    assert "Built on these lessons" not in doc
    assert _file(res, "PDF")[:4] == b"%PDF"
    assert "structure to fill in" in res["text"]   # AI off: labelled outline, never passed off as a finished draft


def test_buyer_workspace_gets_neutral_names_and_no_course_citations(monkeypatch):
    monkeypatch.setattr(MM, "audience", lambda: "buyer")
    g = S.grounding("speed to lead follow-up on new enquiries")
    assert g and all(not f["cites"] for f in g)
    res = S.build(OWNER, "Make me a Word document SOP for speed to lead follow-up on new enquiries", "docx")
    assert "Lessons:" not in res["text"]
    assert "Built on these lessons" not in zipfile.ZipFile(io.BytesIO(_file(res, "DOCX"))).read("word/document.xml").decode()


def test_slide_deck_opens_in_powerpoint_format():
    from pptx import Presentation
    res = S.build(OWNER, "Make me a 6-slide deck for my offer", "pptx")
    prs = Presentation(io.BytesIO(_file(res, "PPTX")))
    assert len(prs.slides) >= 2 and prs.slides[0].shapes.title.text


def test_database_web_app_routes_to_the_web_app_builder_labelled_beta():
    res = S.build(OWNER, "Build me a working booking app with a database for my clients and invoices", "webapp")
    assert res["status"] == "beta" and not res["files"] and res["link"] == "/api/mbang/webapps/studio"
    assert "/api/mbang/webapps/studio" in res["text"] and "Beta" in res["text"] and "Coming soon" not in res["text"] and "Clients" in res["text"]


# ---------------------------------------------------------------- AI on (fake model): spec used, claims dropped
def test_ai_written_specs_are_used_and_claim_sentences_are_dropped(monkeypatch):
    monkeypatch.setattr(S, "_llm_on", lambda: True)
    seen = []
    def fake(system, prompt, **k):
        seen.append(prompt)
        if "\"sections\"" in system:
            return {"title": "Client welcome pack", "intro": "Welcome aboard. You will make $10,000 in your first month guaranteed. Here is how we start.",
                    "sections": [{"heading": "Your first week", "paragraphs": ["We book your kickoff call."], "bullets": ["Fill in the intake form", "Guaranteed results in 7 days or your money back, 100% success rate"], "checklist": []}]}, 0.0
        return {"title": "Leads", "sheets": [{"name": "Leads", "columns": ["Name", "Status", "Value (£)"], "rows": [["Example client 1", "New", 500]], "totals": ["Value (£)"]}]}, 0.0
    monkeypatch.setattr(llm, "chat", fake)
    res = S.build(OWNER, "Make me a Word doc welcome pack for new clients", "docx")
    doc = zipfile.ZipFile(io.BytesIO(_file(res, "DOCX"))).read("word/document.xml").decode()
    assert "Fill in the intake form" in doc and "Here is how we start" in doc
    assert "$10,000" not in doc and "Guaranteed results" not in doc
    assert "AI writing is off" not in res["text"] and "METHOD NOTES" in seen[0]
    sh = S.build(OWNER, "Make me an Excel spreadsheet to track my leads", "xlsx")
    assert "Example client 1" in zipfile.ZipFile(io.BytesIO(_file(sh, "XLSX"))).read("xl/sharedStrings.xml").decode()


# ---------------------------------------------------------------- code
@pytest.fixture
def code_on(monkeypatch):
    """launch-push: running code is off by default (security A11); these tests exercise the runner as if the owner opted in."""
    monkeypatch.setattr(S, "code_run_on", lambda: True)


def test_members_own_code_runs_in_the_safe_runner_and_returns_files(code_on):
    res = S.build(OWNER, "Run this code\n```python\nprint(sum(i*i for i in range(10)))\nopen('out/sq.csv','w').write('n,sq\\n3,9\\n')\n```", "code")
    assert res["status"] == "done" and "285" in res["text"]
    names = {f["url"].rsplit("/", 1)[-1] for f in res["files"]}
    assert {"main.py", "output.txt", "sq.csv"} <= names


def test_code_that_reaches_for_the_network_is_stopped_and_said_plainly(code_on):
    res = S.build(OWNER, "Run this code\n```python\nimport urllib.request\nurllib.request.urlopen('https://example.com')\n```", "code")
    assert res["status"] == "partial" and "not available in this runner" in res["text"]


def test_no_ai_and_no_code_runs_nothing(code_on):
    res = S.build(OWNER, "Run some python to calculate compound growth of 5% a month for 12 months", "code")
    assert res["status"] == "needs" and not res["files"] and "switched off" in res["text"]


def test_ai_written_code_gets_one_fix_up_round(monkeypatch, code_on):
    monkeypatch.setattr(S, "_llm_on", lambda: True)
    calls = []
    def fake(system, prompt, **k):
        calls.append(prompt)
        return ({"code": "print(1/0)", "explain": "x"} if len(calls) == 1 else {"code": "print(round(100*1.05**12, 2))", "explain": "Compound growth."}), 0.0
    monkeypatch.setattr(llm, "chat", fake)
    res = S.build(OWNER, "Run some python to calculate compound growth of 5% a month for 12 months", "code")
    assert len(calls) == 2 and "ZeroDivisionError" in calls[1] and "179.59" in res["text"]


@pytest.mark.parametrize("code,why", [
    ("import socket", "not available"),
    ("print(open('/etc/passwd').read())", "outside the work folder"),
    ("import os; os.system('id')", "os.system"),
    ("import os; os.fork()", "os.fork"),
    ("import ctypes", "not available"),
    ("import os; print(os.listdir('/'))", "outside the work folder"),
    ("open('/tmp/x-sb','w').write('x')", "outside the work folder"),
    ("x = bytearray(900*1024*1024)", "memory"),
])
def test_runner_refuses_escapes(code, why):
    r = BR.run(code, limits={"wall_s": 10, "cpu_s": 5})
    assert not r["ok"] and why in r["error"], r


def test_runner_time_limit_and_clean_environment(monkeypatch):
    monkeypatch.setenv("SECRET_TOKEN_FOR_TEST", "not-real")
    r = BR.run("import os; print(sorted(os.environ))")
    assert r["ok"] and "SECRET_TOKEN_FOR_TEST" not in r["stdout"]
    r = BR.run("while True: pass", limits={"wall_s": 6, "cpu_s": 2})
    assert not r["ok"] and ("CPU" in r["error"] or "time limit" in r["error"])


# ---------------------------------------------------------------- private downloads
def test_downloads_are_private_to_the_member_who_built_them():
    me = {"username": "member-a", "role": "member"}
    res = S.build(me, "Make me an Excel spreadsheet to track my leads", "xlsx")
    u = res["files"][0]["url"]; bid, name = u.split("/")[5], u.split("/")[-1]
    assert S.build_file(bid, name, me).status_code == 200
    assert S.build_file(bid, name, OWNER).status_code == 200
    for who, b, n in ((({"username": "member-b", "role": "member"}), bid, name), (me, bid, "../build.json"), (me, "../../x", name), (me, bid, "build.json")):
        with pytest.raises(HTTPException) as e: S.build_file(b, n, who)
        assert e.value.status_code == 404
    doc = S.build(me, "Make me a Word doc welcome pack for new clients", "docx")
    pv = next(f["url"] for f in doc["files"] if f["fmt"] == "Preview")
    r = S.build_view(pv.split("/")[5], pv.split("/")[-1], me)
    assert "sandbox" in r.headers["content-security-policy"] and b"Private preview" in r.body


def test_from_chat_returns_downloadable_files():
    """A member chat ask builds the real spreadsheet / Word / slides, with private download links, not a how-to reply."""
    for text, kind, fmts in (
        ("Please build a simple spreadsheet to track webinar registrations with columns for name, email and date.", "xlsx", {"XLSX", "CSV"}),
        ("Please build a short Word document welcome letter for a new coaching client", "docx", {"DOCX", "PDF"}),
        ("Make me a 6-slide deck for my offer", "pptx", {"PPTX", "PDF", "Preview"}),
    ):
        out = S.from_chat(OWNER, text)
        assert out and out["file_build"] == kind, text
        assert out["files"] and {f["fmt"] for f in out["files"]} >= fmts, (text, out.get("files"))
        assert all(f["url"].startswith("/api/assistant/agent/builds/") for f in out["files"]), out["files"]
        assert "how-to" not in (out["answer"] or "").lower()
        # the files really landed on disk
        for f in out["files"]:
            parts = f["url"].rstrip("/").split("/")
            bid = parts[parts.index("builds") + 1]
            name = parts[-1]
            assert (Path(config.DATA_DIR) / "builds" / "main" / bid / name).is_file(), f


def test_from_chat_leaves_ordinary_questions_alone():
    assert S.from_chat(OWNER, "How should I structure a webinar that sells a high-ticket coaching offer?") is None
    assert S.from_chat(OWNER, "Make me a webinar slide deck") is None


def test_from_chat_answer_includes_download_links():
    out = S.from_chat(OWNER, "Make me a spreadsheet with columns for name, phone, source and status")
    assert "Download:" in out["answer"] and "/api/assistant/agent/builds/" in out["answer"]
    for f in out["files"]:
        assert f"({f['url']})" in out["answer"]


def test_member_run_view_keeps_file_download_links():
    """Members polling a coach file-build run still see the files (the allow-list used to drop them)."""
    from operator_ai import app as A
    from inspect import getsource
    from operator_ai.agents import coach
    assert "_started(r.id)" in getsource(coach._file_build)
    out = S.from_chat(OWNER, "Make me a spreadsheet with columns for name and email")
    view = A.member_run_view({"agent": "coach", "id": 1, "status": "done", "title": "File build", "output": out, "input": {"question": "x"}})
    assert view["output"].get("files") and view["output"]["files"][0]["url"].startswith("/api/assistant/agent/builds/")
    assert "Download:" in (view["output"].get("answer") or "")
