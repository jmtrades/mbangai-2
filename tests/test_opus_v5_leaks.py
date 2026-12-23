"""Opus master fix v5, leak audit: what a member can read never carries a programme method name, a vendor, a CRM brand or a guard marker. Offline."""
import json
import re

from operator_ai import copy_repair, fallback, ops_features as F, sop_ledger
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401

LEAK = re.compile(r"\[(?:rewrite|cut|slot)\b[^\]]*\]|EVIDENCE \(only|DETERMINISTIC BOTTLENECK|Method layer:|Enrichment layer:|ads_library|ref_sales_line|\bSOPs?\b|Fly Trap|Cuban Link|Higgsfield|Kling|"
                  r"\bClaude\b|\bGPT\b|\bGrok\b|Anthropic|OpenAI|\bxAI\b|GoHighLevel|HighLevel|\bGHL\b|Haynes|course playbook|with we\b|profile and the\.|\[client name\]|\[who it's for\]")


def test_every_member_page_of_data_is_clean(app, net):
    c, _ = owner(app); seen, bad = 0, []
    for path, ops in app.openapi()["paths"].items():
        if "get" not in ops or "{" in path or not path.startswith("/api/") or re.search(r"stream|events|logout|export|backup|download", path): continue
        r = c.get(path, follow_redirects=False)
        if r.status_code != 200 or "json" not in r.headers.get("content-type", ""): continue
        seen += 1; bad += [(path, m.group(0), r.text[max(0, m.start() - 60):m.end() + 40]) for m in list(LEAK.finditer(r.text))[:3]]
    assert seen > 100 and bad == []


def test_a_method_workflow_opens_without_its_programme_name():
    for k in sop_ledger.WORKFLOWS:
        text = json.dumps({x: v for x, v in F.sop_get(k).items() if x != "key"}, default=str)
        assert not re.search(r"Cuban Link|Fly Trap|Hammer Them|Thunder ?dome|\bVenus\b", text, re.I), k
    assert {x["workflow"] for x in F.sop_list()} == set(sop_ledger.WORKFLOWS)   # the key a form sends back still works


def test_a_source_tag_is_not_a_gap_to_fill():
    line = "- Approved terms (price_status: approved): $3,000 [your profile] (your current terms as stated)"
    assert fallback.fill_placeholders(line, {}) == line
    assert "[your profile]" not in fallback.fill_placeholders("Paste [your profile] here.", {})


def test_check_in_is_a_whole_ending():
    md = "- Four weekly calls and one check-in\n- A page with a simple opt-in\n\nDone."
    assert copy_repair.mend(md, "", False) == md
    assert copy_repair.cut_lines("I help busy owners who are stuck in\n")
