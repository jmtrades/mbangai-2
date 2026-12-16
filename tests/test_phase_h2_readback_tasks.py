"""Phase H, part 2: the read-back contract (tests/_readback_contract.py) for the task and file tools: ClickUp, Asana, Notion, Airtable,
Canva, Figma, Microsoft 365 and Vimeo. monday.com, Dropbox and Google Sheets have no GET read-back; each of their ops says why."""
import pytest

from operator_ai import exec_hub as hub
from tests import _readback_contract as C
from tests.exec_fakes import net  # noqa: F401

TOK = {"token": "demo_tok"}
BASE = "appDEMO0000000001"; R1, R2 = "recDEMO0000000001", "recDEMO0000000002"
NPAGE = "11111111-2222-3333-4444-555555555555"; NBLOCK = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"; NPARENT = "0123456789abcdef0123456789abcdef"
FKEY = "DEMOfileKey0001"

CASES = [
    dict(area="clickup", op="create_task", conn={"token": "cu_tok"}, payload={"list_id": "9", "name": "DEMO task"},
         res={"task_id": "86abc", "url": "https://app.clickup.com/t/86abc"}, get="/api/v2/task/86abc",
         found={"id": "86abc", "url": "https://app.clickup.com/t/86abc"}, link="https://app.clickup.com/t/86abc", other={"id": "zzz"}),
    dict(area="asana", op="create_task", conn={"token": "as_tok"}, payload={"name": "DEMO task", "workspace": "1"},
         res={"task_id": "1209", "url": "https://app.asana.com/0/1/1209"}, get="/tasks/1209",
         found={"data": {"gid": "1209", "permalink_url": "https://app.asana.com/0/1/1209"}}, link="https://app.asana.com/0/1/1209", other={"data": {"gid": "7"}}),
    # ---- ClickUp
    dict(area="clickup", op="comment", conn=TOK, payload={"task_id": "86abc", "text": "DEMO comment"}, res={"comment_id": 458},
         get="/api/v2/task/86abc/comment", found={"comments": [{"id": "457"}, {"id": "458"}]}, other={"comments": [{"id": "457"}]}),
    dict(area="clickup", op="update_task", conn=TOK, payload={"task_id": "86abc", "status": "complete"}, res={"task_id": "86abc", "status": "complete"},
         get="/api/v2/task/86abc", found={"id": "86abc", "status": {"status": "Complete"}, "url": "https://app.clickup.com/t/86abc"},
         link="https://app.clickup.com/t/86abc", other={"id": "zzz", "status": {"status": "complete"}},
         lag={"id": "86abc", "status": {"status": "open"}, "url": "https://app.clickup.com/t/86abc"}),
    dict(area="clickup", op="create_list", conn=TOK, payload={"space_id": "55", "name": "DEMO list"}, res={"list_id": "901"},
         get="/api/v2/list/901", found={"id": "901", "name": "DEMO list"}, other={"id": "7"}),
    # ---- Asana
    dict(area="asana", op="update_task", conn=TOK, payload={"task_id": "1209", "completed": True}, res={"task_id": "1209", "completed": True},
         get="/tasks/1209", found={"data": {"gid": "1209", "completed": True, "permalink_url": "https://app.asana.com/0/1/1209"}},
         link="https://app.asana.com/0/1/1209", other={"data": {"gid": "7", "completed": True}}, lag={"data": {"gid": "1209", "completed": False}}),
    dict(area="asana", op="create_project", conn=TOK, payload={"name": "DEMO project", "workspace_id": "1"}, res={"project_id": "1300", "url": "https://app.asana.com/0/1300"},
         get="/projects/1300", found={"data": {"gid": "1300", "permalink_url": "https://app.asana.com/0/1300"}}, link="https://app.asana.com/0/1300", other={"data": {"gid": "7"}}),
    # ---- Notion
    dict(area="notion", op="create_page", conn=TOK, payload={"page_id": NPARENT, "title": "DEMO page"},
         res={"page_id": NPAGE, "link": "https://www.notion.so/DEMO-page-1111", "title": "DEMO page"}, get=f"/v1/pages/{NPAGE}",
         found={"object": "page", "id": NPAGE, "url": "https://www.notion.so/DEMO-page-1111"}, link="https://www.notion.so/DEMO-page-1111", other={"object": "page", "id": NBLOCK}),
    dict(area="notion", op="append", conn=TOK, payload={"page_id": NPARENT, "text": "DEMO text"}, res={"appended_blocks": 1, "block_id": NBLOCK},
         get=f"/v1/blocks/{NBLOCK}", found={"object": "block", "id": NBLOCK, "type": "paragraph"}, other={"object": "block", "id": NPAGE}),
    # ---- Airtable (one filtered read of the table; the row ids are in the URL)
    dict(area="airtable", op="create_records", conn=TOK, payload={"base_id": BASE, "table": "Tasks", "records": [{"fields": {"Name": "DEMO row"}}]},
         res={"created": [R1]}, get=R1, found={"records": [{"id": R1, "fields": {"Name": "DEMO row"}}]}, other={"records": [{"id": R2}]}),
    dict(area="airtable", op="update_records", conn=TOK, payload={"base_id": BASE, "table": "Tasks", "records": [{"id": R1, "fields": {"Name": "DEMO row"}}]},
         res={"updated": [R1]}, get=R1, found={"records": [{"id": R1}]}, other={"records": []}),
    dict(area="airtable", op="upsert_records", conn=TOK, payload={"base_id": BASE, "table": "Tasks", "merge_on": ["Name"], "records": [{"fields": {"Name": "DEMO row"}}]},
         res={"created": [R1], "updated": [R2]}, get=R2, found={"records": [{"id": R1}, {"id": R2}]}, other={"records": [{"id": R1}]}),   # one of two rows missing is not a confirmation
    dict(area="airtable", op="create_table", conn=TOK, payload={"base_id": BASE, "name": "DEMO table", "fields": [{"name": "Name"}]}, res={"table_id": "tblDEMO00000001"},
         get=f"/meta/bases/{BASE}/tables", found={"tables": [{"id": "tblDEMO00000001", "name": "DEMO table", "fields": []}]}, other={"tables": [{"id": "tblOTHER0000001"}]}),
    dict(area="airtable", op="create_field", conn=TOK, payload={"base_id": BASE, "table": "Tasks", "field": {"name": "DEMO field"}}, res={"field_id": "fldDEMO00000001"},
         get=f"/meta/bases/{BASE}/tables", found={"tables": [{"id": "tblDEMO00000001", "fields": [{"id": "fldDEMO00000001"}]}]}, other={"tables": [{"id": "tblDEMO00000001", "fields": [{"id": "fldOTHER"}]}]}),
    # ---- Canva
    dict(area="canva", op="create_design", conn=TOK, payload={"type": "doc", "title": "DEMO design"},
         res={"design_id": "DAGdemo0001", "edit_url": "https://www.canva.com/design/DAGdemo0001/edit", "title": "DEMO design"}, get="/rest/v1/designs/DAGdemo0001",
         found={"design": {"id": "DAGdemo0001", "urls": {"edit_url": "https://www.canva.com/design/DAGdemo0001/edit"}}},
         link="https://www.canva.com/design/DAGdemo0001/edit", other={"design": {"id": "DAGother0002"}}),
    dict(area="canva", op="autofill_template", conn=TOK, payload={"template_id": "DAPdemoTpl1", "fields": {"headline": "DEMO headline"}},
         res={"job_id": "jobdemo01", "status": "in_progress", "kind": "autofill"}, get="/rest/v1/autofills/jobdemo01",
         found={"job": {"id": "jobdemo01", "status": "in_progress"}}, other={"job": {"id": "jobdemo01", "status": "failed"}}),   # a job Canva lists as failed did not go through
    dict(area="canva", op="upload_asset_from_url", conn=TOK, payload={"url": "https://example.invalid/demo.png", "name": "DEMO image"},
         res={"job_id": "jobdemo02", "status": "in_progress", "kind": "upload"}, get="/rest/v1/url-asset-uploads/jobdemo02",
         found={"job": {"id": "jobdemo02", "status": "success"}}, other={"job": {"id": "jobother"}}),
    dict(area="canva", op="export_design", conn=TOK, payload={"design_id": "DAGdemo0001", "format": "pdf"},
         res={"job_id": "jobdemo03", "status": "in_progress", "kind": "export"}, get="/rest/v1/exports/jobdemo03",
         found={"job": {"id": "jobdemo03", "status": "in_progress"}}, other={"job": {"id": "jobother"}}),
    # ---- Figma
    dict(area="figma", op="post_comment", conn=TOK, payload={"file_key": FKEY, "message": "DEMO comment"}, res={"comment_id": "9001", "file_key": FKEY},
         get=f"/v1/files/{FKEY}/comments", found={"comments": [{"id": "9000"}, {"id": "9001"}]}, other={"comments": [{"id": "9000"}]}),
    dict(area="figma", op="add_dev_resource", conn=TOK, payload={"file_key": FKEY, "node_id": "12:34", "url": "https://example.invalid/spec", "name": "DEMO spec"},
         res={"dev_resource_id": "dr-demo-1", "node_id": "12:34"}, get=f"/v1/files/{FKEY}/dev_resources",
         found={"dev_resources": [{"id": "dr-demo-1", "node_id": "12:34"}]}, other={"dev_resources": [{"id": "dr-other"}]}),
    # ---- Microsoft 365
    dict(area="microsoft_mail", op="draft", conn=TOK, payload={"subject": "DEMO subject", "body": "DEMO body"},
         res={"draft_id": "AAMkDEMOdraft1", "link": "https://outlook.office.com/mail/demo-draft", "subject": "DEMO subject"}, get="/me/messages/AAMkDEMOdraft1",
         found={"id": "AAMkDEMOdraft1", "webLink": "https://outlook.office.com/mail/demo-draft"}, link="https://outlook.office.com/mail/demo-draft", other={"id": "AAMkOTHER"}),
    dict(area="microsoft_calendar", op="create_event", conn=TOK, payload={"subject": "DEMO event", "start": "2026-12-20T10:00:00", "end": "2026-12-20T10:30:00"},
         res={"event_id": "AAMkDEMOevent1", "link": "https://outlook.office.com/calendar/demo-event", "teams_link": None, "attendees": 0}, get="/me/events/AAMkDEMOevent1",
         found={"id": "AAMkDEMOevent1", "webLink": "https://outlook.office.com/calendar/demo-event"}, link="https://outlook.office.com/calendar/demo-event", other={"id": "AAMkOTHER"}),
    dict(area="microsoft_files", op="upload", conn=TOK, payload={"path": "DEMO/demo.txt", "content": "DEMO text"},
         res={"item_id": "01DEMOITEM", "name": "demo.txt", "link": "https://onedrive.live.com/demo-file"}, get="/me/drive/items/01DEMOITEM",
         found={"id": "01DEMOITEM", "webUrl": "https://onedrive.live.com/demo-file"}, link="https://onedrive.live.com/demo-file", other={"id": "01OTHER"}),
    dict(area="microsoft_files", op="share_link", conn=TOK, payload={"item_id": "01DEMOITEM", "type": "view"},
         res={"link": "https://1drv.ms/demo-link", "type": "view", "scope": "organization"}, get="/me/drive/items/01DEMOITEM/permissions",
         found={"value": [{"id": "p0", "roles": ["owner"]}, {"id": "p1", "link": {"webUrl": "https://1drv.ms/demo-link", "type": "view"}}]},
         link="https://1drv.ms/demo-link", other={"value": [{"id": "p1", "link": {"webUrl": "https://1drv.ms/other-link"}}]}),
    dict(area="microsoft_teams", op="post_chat", conn=TOK, payload={"chat_id": "19:demo@thread.v2", "text": "DEMO message"}, res={"message_id": "1700000000001"},
         get="/messages/1700000000001", found={"id": "1700000000001"}, other={"id": "1700000000002"}),
    # ---- Vimeo
    dict(area="vimeo", op="upload_video", conn=TOK, payload={"url": "https://example.invalid/demo.mp4", "title": "DEMO video"},
         res={"video_id": "1001", "link": "https://vimeo.com/1001", "privacy": "nobody", "upload_status": "in_progress"}, get="/videos/1001",
         found={"uri": "/videos/1001", "link": "https://vimeo.com/1001", "privacy": {"view": "nobody"}}, link="https://vimeo.com/1001", other={"uri": "/videos/7"}),
    dict(area="vimeo", op="edit_video", conn=TOK, payload={"video_id": "1001", "title": "DEMO title"}, res={"video_id": "1001", "name": "DEMO title"},
         get="/videos/1001", found={"uri": "/videos/1001", "link": "https://vimeo.com/1001"}, link="https://vimeo.com/1001", other={"uri": "/videos/7"}),
    dict(area="vimeo", op="publish_video", conn=TOK, payload={"video_id": "1001"}, res={"video_id": "1001", "privacy": "anybody"},
         get="/videos/1001", found={"uri": "/videos/1001", "link": "https://vimeo.com/1001", "privacy": {"view": "anybody"}}, link="https://vimeo.com/1001",
         other={"uri": "/videos/7", "privacy": {"view": "anybody"}}, lag={"uri": "/videos/1001", "link": "https://vimeo.com/1001", "privacy": {"view": "nobody"}}),
    dict(area="vimeo", op="create_folder", conn=TOK, payload={"name": "DEMO folder"}, res={"folder_id": "2002", "name": "DEMO folder"},
         get="/me/projects/2002", found={"uri": "/users/1/projects/2002", "link": "https://vimeo.com/user/1/folder/2002"}, link="https://vimeo.com/user/1/folder/2002",
         other={"uri": "/users/1/projects/7"}),
]

MINE = ("airtable", "asana", "clickup", "monday", "notion", "canva", "figma", "dropbox", "microsoft_mail", "microsoft_calendar", "microsoft_files", "microsoft_teams", "sheets", "vimeo")


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c['area']}.{c['op']}")
def test_read_back_contract(net, case):  # noqa: F811
    C.run(net, case)


LAG = [c for c in CASES if c.get("lag")]


@pytest.mark.parametrize("case", LAG, ids=lambda c: f"{c['area']}.{c['op']}")
def test_right_thing_without_the_new_value_yet_is_accepted_not_double_checked(net, case):  # noqa: F811
    """The provider shows the same task / video, but not the new status yet (an automation may move it straight after the write):
    that is "accepted, not double-checked" (confirmed False), never "not there" and never "checked"."""
    net.on("GET", case["get"], case["lag"])
    out = C._confirm(case)
    assert out.get("confirmed") is False and "link" not in {k for k in out if k not in case["res"]}
    for k, v in case["res"].items(): assert out.get(k) == v
    assert net.calls and all(c["method"] == "GET" for c in net.calls)


def test_notion_append_without_a_block_id_claims_nothing(net):  # noqa: F811
    """Notion's answer named no block: the result has no block_id, nothing is looked up and nothing is claimed either way."""
    from operator_ai.areas import notion
    net.on("PATCH", "/children", {"results": []})
    res = notion.run_append(hub.Http("notion", "live", "xdemo"), {"page_id": NPARENT, "text": "DEMO text"}, {"conn": dict(TOK), "mode": "live"})
    assert res == {"appended_blocks": 1}
    del net.calls[:]
    out = C._confirm(dict(area="notion", op="append", conn=TOK, payload={"page_id": NPARENT, "text": "DEMO text"}, res=res))
    assert out == {"appended_blocks": 1} and not net.calls
    net.routes.clear(); net.on("PATCH", "/children", {"results": [{"object": "block", "id": NBLOCK}]})
    assert notion.run_append(hub.Http("notion", "live", "xdemo"), {"page_id": NPARENT, "text": "DEMO text"}, {"conn": dict(TOK), "mode": "live"}) == {"appended_blocks": 1, "block_id": NBLOCK}


def test_every_write_has_a_read_back_or_says_why_not():
    hub.load_areas()
    covered = {(c["area"], c["op"]) for c in CASES}
    for aid in MINE:
        for op, o in hub.AREAS[aid]["ops"].items():
            has, why = callable(o.get("verify")), o.get("no_verify")
            if not o.get("gate"):   # a pure read carries neither
                assert not has and not why, f"{aid}.{op} is a read: no verify and no no_verify"
                continue
            assert has != bool(why), f"{aid}.{op} needs exactly one of verify / no_verify"
            if why: assert isinstance(why, str) and len(why) > 20 and chr(8212) not in why
            if has: assert (aid, op) in covered, f"{aid}.{op} has a read-back but no contract case"
