"""t945 (c): Google Docs + Drive inside drive.file (only files MBang AI created). Making a Doc or folder is internal setup in the
member's own Drive (no tap); listing only shows MBang AI's own files. CONTROLLED: Google is a fake; not proven against a real Drive."""
import pytest
from operator_ai import tenancy, exec_hub as hub, oauth_connect as oc
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

pytestmark = pytest.mark.setup_runs_now
G = {"client_id": "cid", "client_secret": "gsecret", "refresh_token": "rtok"}


def _g(): return tenant("sheets", G, live=True, area="sheets")


def test_scope_stays_drive_file():
    assert oc.requested_scopes("sheets") == ["https://www.googleapis.com/auth/drive.file", "openid", "email"]


def test_doc_and_folder_run_now(net):
    net.on("POST", "oauth2.googleapis.com/token", {"access_token": "at"})
    net.on("POST", "upload/drive/v3/files", {"id": "D1", "name": "Client onboarding", "webViewLink": "https://docs.google.com/document/d/D1/edit"})
    net.on("POST", "drive/v3/files", {"id": "F1", "name": "Clients", "webViewLink": "https://drive.google.com/drive/folders/F1"})
    with tenancy.use(_g()):
        d = hub.propose("sheets", "create_doc", {"name": "Client onboarding", "text": "Step 1: say hi"}, OWNER)
        f = hub.propose("sheets", "create_folder", {"name": "Clients"}, OWNER)
    assert hub.effective_gate("sheets", "create_doc") is None and hub.effective_gate("sheets", "create_folder") is None
    assert d["status"] == "done" and d["result"]["url"].endswith("/D1/edit") and f["status"] == "done" and f["result"]["id"] == "F1"
    up = [c for c in net.calls if "upload/drive" in c["url"]][0]
    raw = up.get("data") or b""
    raw = raw.decode() if isinstance(raw, bytes) else str(raw)
    assert "application/vnd.google-apps.document" in raw and "Step 1: say hi" in raw
    assert "gsecret" not in str(d) and "rtok" not in str(d)


def test_list_and_empty_name(net):
    net.on("POST", "oauth2.googleapis.com/token", {"access_token": "at"})
    net.on("GET", "drive/v3/files", {"files": [{"id": "D1", "name": "Plan", "mimeType": "application/vnd.google-apps.document"}]})
    with tenancy.use(_g()):
        l = hub.propose("sheets", "list_files", {}, OWNER)
        bad = hub.propose("sheets", "create_doc", {"name": "  "}, OWNER)
    assert l["result"]["files"][0]["kind"] == "Doc" and bad["status"] == "failed"


@pytest.mark.parametrize("text,tool", [("create a Google Doc called Client onboarding: welcome to the programme", "drive_doc"),
                                       ("make a Drive folder called Clients 2027", "drive_folder"),
                                       ("show my Google Drive files", "drive_files"),
                                       ("export this week to my google sheet", "sheets_report")])
def test_chat_routes(text, tool):
    from operator_ai import agent_plus as AP
    r = AP.fast_plan(text, 1, OWNER)
    assert r and r[0]["calls"][0]["tool"] == tool, (text, r)
