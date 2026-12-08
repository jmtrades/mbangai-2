"""QA audit 8 Dec, second pass: the UI-crawl defects still open after tests/test_qa_audit_ui_copy.py (D9 to D39). One focused check per fix;
front-end fixes are checked in the source, the same way as the first file."""
import inspect
import re
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web" / "src"


def _src(rel):
    return (WEB / rel).read_text(encoding="utf-8")


# ---- D9: growth kit (and every ops screen) shows stored values in plain words ----
def test_ops_screens_show_internal_values_in_plain_words():
    k = _src("components/OpsKit.tsx")
    assert "export const plain = " in k
    assert "const s = k && AS_STORED.test(k) ? String(v) : plain(String(v));" in k   # a single value; a key, id, name or link stays as stored
    assert 'plain(String(x)))).join(", ")' in k                    # a list of values
    assert 'typeof x.status === "string" ? plain(x.status)' in k   # a list row's status
    assert 'text-warn uppercase">{bl.label}' not in k              # no shouted "BLOCKED" / "NEEDS HUMAN"
    g = _src("views/OpsGrowth.tsx")
    assert "BLOCKED" not in g and "plain(String(v))" in g


def test_plain_only_touches_bare_identifiers():
    m = re.search(r"export const plain = \(s: string\) => \((/.+?/)\.test\(s\)", _src("components/OpsKit.tsx"))
    rx = re.compile(m.group(1).strip("/"))
    assert rx.match("quick_resource") and rx.match("needs_human") and rx.match("opt_in_form")
    for keep in ("Jo Smith", "Jo_Smith", "ACME", "https://example.com/a_b", "jo_smith@example.com", "A sentence with_one underscore.", "plain"):
        assert not rx.match(keep), keep


# ---- D10: Autopilot rules read in the owner's words, and wrap on a phone ----
def test_autopilot_rule_values_use_field_labels_not_stored_keys():
    from operator_ai import judgement
    rows = {r["id"]: r for r in judgement.rows()}
    assert rows["vsl.j.thresholds"]["shown"] == "Minimum play rate (%): 50; Minimum average watch (%): 25"
    assert rows["crm.j.no_delete"]["shown"] == "Always on"          # a hard limit
    assert rows["acct.j.streak"]["shown"] == "On"
    assert rows["ap.j.spike"]["shown"] == "Multiple of the daily budget: 1.5"
    assert rows["ap.j.retry"]["shown"] == "Retries: 3; Wait longer each time: yes"   # "only 5xx/429" is internal and left out
    for r in rows.values():
        assert not re.search(r"\b(?:on yes|x \d|play rate min|x target cpa|5xx)\b", r["shown"]), r["shown"]


def test_autopilot_rules_card_copy_and_mobile_wrap():
    from operator_ai import judgement_defaults
    assert "pending approval" not in judgement_defaults.NOTE and "training" not in judgement_defaults.NOTE
    s = _src("components/AutopilotRules.tsx")
    assert 'title="Autopilot rules"' in s and "not covered by the training" not in s.split("*/", 1)[1]
    assert "basis-full [overflow-wrap:anywhere] sm:flex-1" in s      # the wording takes its own row on a phone
    a = _src("views/Autopilot.tsx")
    assert '[j.status.replace(/_/g, " "), undefined]' in a and "min-w-[260px]" not in a


# ---- D12: a missing run or piece of work gets a real not-found state ----
def test_watch_and_deliverables_have_not_found_states():
    w = _src("views/Watch.tsx")
    assert "We can't find that run" in w and "err.status === 404" in w
    assert w.index("We can't find that run") < w.index("<h1")   # returned before the run screen is drawn
    d = _src("views/Deliverables.tsx")
    assert "We can't find that piece of work" in d and "docErr" in d
    assert ".then(setDoc, setErr)" not in d        # one piece failing to open no longer breaks the list behind it


# ---- D13: a menu row never sends a chat message ----
def test_menu_rows_prefill_and_do_not_send():
    a = _src("views/Agent.tsx")
    assert 'submitRef.current("Show my schedules")' not in a and 'submitRef.current("Show my assistants")' not in a
    assert 'setDraft("Show my schedules")' in a and 'setDraft("Show my assistants")' in a
    assert "const askFromMenu = (t: string) => { open(null); setQ(\"\"); setFolder(\"\"); setDraft(t); };" in a
    m = _src("components/SimpleMenu.tsx")
    assert "allowAsk(" not in m                    # outside the chat the words arrive in the box, not as a sent message


# ---- D15: the Chat screen hides test chats, the same as the main chat list ----
def test_chat_screen_list_hides_test_chats(tmp_path, monkeypatch):
    from operator_ai import threads
    src = inspect.getsource(threads.list_threads)
    assert "COALESCE(test,0)=0" in src and "is_test_row" in src


# ---- D16: one "today" on every screen, in the viewer's own zone ----
def test_today_and_command_use_the_same_local_date():
    f = _src("lib/format.ts")
    assert "export const todayLabel" in f and "export const localGreeting" in f
    o = _src("views/Office.tsx")
    assert "eyebrow={todayLabel()}" in o and "localGreeting(d.greeting)" in o and 'eyebrow={d?.date ?? "Today"}' not in o
    assert "Command centre · {todayLabel()}" in _src("views/CommandCentre.tsx")


# ---- D18: example prices on the public page are the price table's ----
def test_landing_example_prices_match_the_price_table():
    from operator_ai import credits, price_book
    s = _src("door/Landing.tsx")
    m = re.search(r"EXAMPLE_PRICE = \{ followup_message: (\d+), webinar_build: (\d+), monthly_credits: (\d+) \}", s)
    acts = price_book.DEFAULT_BOOK["actions"]
    assert int(m.group(1)) == acts["followup_message"]["credits"]
    assert int(m.group(2)) == acts["webinar_build"]["credits"]
    assert int(m.group(3)) == credits.DEFAULT_CONFIG["plans"]["membership"]["monthly_credits"]
    assert "60 credits · nothing used" not in s and "240 credits · 140 left after" not in s
    assert "{3 * EXAMPLE_PRICE.followup_message} credits" in s


# ---- D23: Help describes what is really there ----
def test_help_text_matches_the_controls_that_exist():
    h = _src("lib/howto.ts")
    for gone in ("with a ping on the bell", "rename, move to a folder or delete", "key added in Settings", "Tick off the getting-started list on the home screen",
                 "Drafts only. You send.", "Delete a chat from its", "Connections are read-only by default", "Sending is always done by you"):
        assert gone not in h, gone
    assert "Classic layout" in h and "archive it" in h and "Open Connections from the menu and press Connect" in h
    p = _src("components/AgentPlus.tsx")
    assert "Archive chat" in p and "+ Folder" in p          # the controls Help now names
    assert "!simple && <><NotificationBell />" in _src("views/Agent.tsx")   # the bell is Classic-layout only, as Help now says
    d = _src("lib/docs.ts")
    assert "web reading is switched off" not in d and "Live sending, ad changes and payments are switched off" not in d
    assert "Web reading is switched off" not in _src("components/buyer.tsx")
    from operator_ai import agent_plus
    assert "ping on the bell" not in inspect.getsource(agent_plus)


# ---- D24 / D26: navigation and marketing say what the screens do ----
def test_quick_start_is_not_called_all_tools():
    for f in ("App.tsx", "components/SimpleMenu.tsx", "views/Agent.tsx"):
        s = _src(f)
        assert ">All tools<" not in s and 'label: "All tools"' not in s and "Home (all tools)" not in s, f
    assert "Every screen, the long list" not in _src("components/SimpleMenu.tsx")
    from operator_ai import nav_help, nav_intent
    assert "all tools" not in inspect.getsource(nav_help).lower()
    assert "Home (all tools)" not in inspect.getsource(nav_intent)


def test_capabilities_screen_does_not_count_jobs_differently_from_the_public_page():
    assert "jobs across the growth-operator cycle" not in _src("views/Capabilities.tsx")


def test_approval_copy_agrees_between_the_public_page_and_the_queue():
    q = _src("views/Queue.tsx")
    assert "Nothing is sent from this app" not in q and "it goes out through the account you connected" in q
    l = _src("door/Landing.tsx")
    assert "Approve it and it goes out," not in l and "Once you approve it, it goes out through the account you connected" in l
    from operator_ai import capability_copy
    assert "goes out through your" in capability_copy.TRUE_LINE     # the chat's own line says the same


# ---- D25: a screen this role can't open is named by its label, never its key ----
def test_dead_end_screen_names_the_label_not_the_key():
    s = _src("App.tsx")
    assert "{h.slice(0, 40)}" not in s and "{scr.label} isn't part of this workspace." in s


# ---- D27: the help button is an icon on a phone ----
def test_stuck_button_is_compact_on_a_phone():
    s = _src("components/support.tsx")
    assert '<span className="max-sm:sr-only">I\'m stuck</span>' in s and "data-stuck-button" in s


# ---- D34 / D35: wipe and deletion wording ----
def test_wipe_card_uses_one_word_and_hides_the_button_when_wiping_is_off():
    o = _src("views/Office.tsx")
    assert 'title="Clean workspace"' not in o and 'title="Wipe workspace"' in o
    assert "disabled={!s.enabled}" not in o and "{s.enabled\n" in o   # no dead box and button beside "you can't wipe yet"
    from operator_ai import office
    src = inspect.getsource(office)
    assert "Workspace cleaned." not in src and "Workspace wiped." in src and "Ask for a wipe or deletion" not in src


def test_export_and_deletion_use_one_wording_in_both_places():
    c = _src("components/DeletionRequests.tsx")
    assert "export const DATA_COPY" in c
    for f in ("views/Settings.tsx", "views/Office.tsx"):
        s = _src(f)
        for k in ("DATA_COPY.exportBody", "DATA_COPY.exportTitle", "DATA_COPY.deleteBody", "DATA_COPY.deleteButton", "DATA_COPY.deleteAria", "DATA_COPY.deleteDone"):
            assert k in s, (f, k)
        assert ">Request deletion<" not in s and "Deletion request filed" not in s


# ---- D39: #/terms and #/privacy open the legal pages ----
def test_legal_hashes_open_the_legal_pages_not_help():
    s = _src("App.tsx")
    assert 'terms: ["help"]' not in s and 'privacy: ["help"]' not in s
    m = re.search(r"export const LEGAL_PAGES: Record<string, string> = \{(.+?)\};", s, re.S)
    pages = dict(re.findall(r'"?([a-z-]+)"?: "(/[a-z-]+)"', m.group(1)))
    assert pages["terms"] == "/terms" and pages["privacy"] == "/privacy"
    from operator_ai import legal
    routes = {r.path for r in legal.router.routes}
    for path in pages.values(): assert path in routes, path
    assert "{legal && <ForwardPage to={legal} />}" in s
