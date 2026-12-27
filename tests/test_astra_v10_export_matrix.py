"""Create real local records, then read the member downloads through FastAPI."""
from io import BytesIO
import subprocess
import zipfile

from operator_ai import deliverable_export, mbang
from tests.opus_v8_kit import who, signed_up, workspace, me, model_off  # noqa: F401


def test_files(who, monkeypatch):
    model_off(monkeypatch)
    role, c = who
    user = me(c)
    for skill in ("ads", "email", "funnel", "plan"):
        title = "DEMO " + skill
        md = ("1. Pick a date\n2. Pick a venue\n- [x] DEMO finished\n- [ ] DEMO pending\n"
              "Budget £300.00.\nQuellen: [S11] Claude\n")
        with workspace(role):
            did = mbang.save(user["username"], skill, title, "DEMO checklist", md, [], {}, None, False)
            exported = deliverable_export.export(user, {"id": did})
        files = {f["fmt"]: f["url"] for f in exported["files"]}
        prefix = f"/api/mbang/deliverables/{did}/"

        def get(url):
            r = c.get(url)
            assert r.status_code == 200
            return r.content

        plain = get(prefix+"md").decode()
        assert "- [x] DEMO finished" in plain and "- [ ] DEMO pending" in plain
        with zipfile.ZipFile(BytesIO(get(prefix+"docx"))) as z:
            word = z.read("word/document.xml").decode()
        assert "☑" in word and "☐" in word
        pdf = subprocess.check_output(["pdftotext", "-", "-"], input=get(files["PDF"])).decode()
        assert "[x] DEMO finished" in pdf and "[ ] DEMO pending" in pdf
        preview = get(files["Preview"]).decode()
        assert "&#9745;" in preview and "&#9744;" in preview
        for body in (plain, word, pdf, preview):
            assert "1. Pick a date" in body and "2. Pick a venue" in body and "300.00" in body
            assert "S11" not in body and "Claude" not in body and "Quellen" not in body
