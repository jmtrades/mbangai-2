"""A filter must never apply an action to a chat that the member cannot see."""
import sqlite3
from collections import Counter
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import expect

from operator_ai import agent, db, sample_scope, threads
from tests.test_enterprise_ui import student  # noqa: F401
from tests.test_member_momentum_ui import _ctx


def test_archive_scope_and_undo(tmp_path, monkeypatch):
    member = {"username": "DEMO author"}
    with db.use(tmp_path / "archive.db"):
        mine = agent.new_thread(member, "DEMO plan")
        other = agent.new_thread({"username": "DEMO visitor"}, "DEMO copy")
        different_source = threads.create(member)
        hidden = agent.new_thread(member, "DEMO expired")
        monkeypatch.setattr(sample_scope, "hidden", lambda kind: {str(hidden)})
        for invalid in (None, str(mine), {"id": mine}, [True], [10**30], ["9" * 5000], [mine] * 501):
            assert agent.set_archived(member, invalid) == []
        assert db.q("SELECT id FROM threads WHERE archived=1") == []
        ids = [other, str(mine), mine, different_source, f"0{hidden}"]
        assert agent.set_archived(member, ids) == [mine]
        assert db.q("SELECT id FROM threads WHERE archived=1") == [{"id": mine}]
        db.x("UPDATE threads SET archived=1")
        assert agent.set_archived(member, ids, False) == [mine]
        assert db.q("SELECT id FROM threads WHERE archived=0") == [{"id": mine}]


def test_archive_rolls_back_entire_selection_and_batches_500(tmp_path):
    member = {"username": "DEMO author"}
    with db.use(tmp_path / "atomic.db"):
        threads.init()
        with db.locked_statements() as conn:
            conn.executemany("INSERT INTO threads(id, username, source) VALUES (?, ?, ?)",
                             [(i, member["username"], agent.SOURCE) for i in range(1, 501)])
        ids = list(range(1, 501))
        db.x("""CREATE TRIGGER fail_archive BEFORE UPDATE ON threads WHEN OLD.id=250
                BEGIN SELECT RAISE(ABORT, 'DEMO write interrupted'); END""")
        with pytest.raises(sqlite3.IntegrityError, match="DEMO write interrupted"):
            agent.set_archived(member, ids)
        assert db.q("SELECT id FROM threads WHERE archived=1") == []
        db.x("DROP TRIGGER fail_archive")
        assert agent.set_archived(member, ids) == ids
        assert agent.set_archived(member, ids, False) == ids
        assert db.q("SELECT id FROM threads WHERE archived=1") == []


BASE = "/api/assistant/agent/"


def _open_history(page, server, size):
    if page.url == "about:blank":
        page.goto(server.base + "/#/agent", wait_until="commit")
    else:
        page.reload(wait_until="commit")
    expect(page.get_by_role("textbox", name="Message", exact=True)).to_be_editable(timeout=30000)
    if size == "iphone":
        page.get_by_role("button", name="Open chats").click()
    return page.get_by_role("navigation", name="Chats", exact=True)


@pytest.mark.parametrize("size", ["desktop", "iphone"])
def test_history_filters_abort_stale_reads_and_clear_hidden_selections(student, size):
    server, browser, token = student
    ctx = _ctx(browser, server, size, token)
    try:
        page = ctx.new_page()
        seen, held, writes, errors = Counter(), [], [], []
        page.on("pageerror", lambda err: errors.append(type(err).__name__))

        def handle(route):
            url = urlsplit(route.request.url)
            if route.request.method != "GET":
                writes.append(url.path)
                return route.abort()
            if url.path.endswith("/projects"):
                seen["folders"] += 1
                return route.fulfill(json={"items": []})
            q = parse_qs(url.query).get("q", [""])[0]
            seen[q] += 1
            if q == "slow":
                return held.append(route)
            return route.fulfill(json={"items": [{"id": 21 if q else 10, "updated": 1,
                                                  "title": "DEMO campaign" if q else "DEMO brief"}]})

        page.add_init_script("""
          const fetchRead = window.fetch.bind(window);
          window.fetch = (url, init) => {
            if (String(url).endsWith("/threads?q=slow"))
              init?.signal?.addEventListener("abort", () => { window.slowAborted = true; });
            return fetchRead(url, init);
          };
        """)
        page.route("**" + BASE + "threads*", handle)
        page.route("**" + BASE + "projects", handle)
        chats = _open_history(page, server, size)
        expect(chats.get_by_text("DEMO brief", exact=True)).to_be_visible()
        page.get_by_role("button", name="Select", exact=True).click()
        page.get_by_role("checkbox", name="Select DEMO brief").check()
        expect(page.get_by_role("button", name="Archive 1", exact=True)).to_be_enabled()
        search = page.get_by_role("textbox", name="Search chats", exact=True)
        with page.expect_request("**/threads?q=slow"):
            search.fill("slow")
        # The request event fires before the interception callback. Wait
        # for the actual held route before replacing the search.
        for _ in range(100):
            if held:
                break
            page.wait_for_timeout(25)
        assert held
        search.fill("campaign")
        page.wait_for_function("window.slowAborted === true", timeout=5000)
        expect(chats.get_by_text("DEMO campaign", exact=True)).to_be_visible()
        held.pop().fulfill(json={"items": [{"id": 10, "updated": 1, "title": "DEMO stale"}]})
        expect(chats.get_by_text("DEMO stale", exact=True)).to_have_count(0)
        expect(page.get_by_role("button", name="Archive 1", exact=True)).to_have_count(0)
        page.get_by_role("button", name="Select", exact=True).click()
        expect(page.get_by_role("button", name="Archive", exact=True)).to_be_disabled()
        assert seen == Counter({"": 1, "folders": 1, "slow": 1, "campaign": 1})
        assert not writes and not errors
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    finally:
        ctx.close()


@pytest.mark.parametrize("size", ["desktop", "iphone"])
def test_failed_history_and_sharing_never_report_empty_or_success(student, size):
    server, browser, token = student
    ctx = _ctx(browser, server, size, token)
    try:
        page = ctx.new_page()
        calls, errors = Counter(), []
        page.on("pageerror", lambda err: errors.append(type(err).__name__))

        def handle(route):
            path = urlsplit(route.request.url).path.removeprefix(BASE)
            calls[path] += 1
            if path == "threads" and calls[path] >= 2:
                return route.fulfill(json={"items": [{"id": 4, "updated": 1, "title": "DEMO recovery", "shared": 1}]})
            if path == "archived-threads" and calls[path] == 2:
                return route.fulfill(json={"items": []})
            return route.fulfill(status=403, json={"detail": "DEMO access unavailable"})

        page.route("**" + BASE + "threads**", handle)
        page.route("**" + BASE + "archived-threads", handle)
        chats = _open_history(page, server, size)
        retry = chats.get_by_role("button", name="Couldn’t load chats. Try again")
        expect(retry).to_be_visible()
        expect(chats.get_by_text("Your chats show up", exact=False)).to_have_count(0)
        retry.click()
        expect(chats.get_by_text("DEMO recovery")).to_be_visible()
        options = chats.get_by_role("button", name="Chat options")
        if size == "desktop":
            chats.get_by_text("DEMO recovery").hover()
        else:
            assert options.evaluate("el => getComputedStyle(el).opacity === '1'")
        options.click()
        chats.get_by_role("button", name="Turn link off", exact=True).click()
        expect(chats.get_by_text("Link may still be active")).to_be_visible()
        expect(chats.get_by_text("Link turned off")).to_have_count(0)
        assert calls["threads/4/share"] == 1
        chats.get_by_role("button", name="Archived chats", exact=True).click()
        archived = page.get_by_role("navigation", name="Archived chats")
        expect(archived.get_by_text("Nothing archived.")).to_have_count(0)
        archived.get_by_role("button", name="Couldn’t load archived chats. Try again").click()
        expect(archived.get_by_text("Nothing archived.")).to_be_visible()
        assert calls["archived-threads"] == 2 and not errors
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    finally:
        ctx.close()


@pytest.mark.parametrize("size", ["desktop", "iphone"])
def test_member_archive_and_undo_persist_across_reload(student, size):
    """Real loopback API and database. No prompt, model, share link or delivery."""
    server, browser, token = student
    ctx = _ctx(browser, server, size, token)
    try:
        page = ctx.new_page()
        errors = []
        page.on("pageerror", lambda err: errors.append(type(err).__name__))
        _open_history(page, server, size)
        headers = server.write_headers(ctx)
        root = server.base + BASE
        created = ctx.request.post(root + "threads", headers=headers, data={})
        assert created.ok
        tid = created.json()["id"]
        title = "DEMO project " + size
        renamed = ctx.request.patch(root + f"threads/{tid}", headers=headers, data={"title": title})
        assert renamed.ok and renamed.json()["title"] == title
        chats = _open_history(page, server, size)
        expect(chats.get_by_text(title, exact=True)).to_be_visible(timeout=15000)
        page.get_by_role("button", name="Select", exact=True).click()
        page.get_by_role("checkbox", name="Select " + title).check()
        with page.expect_response("**/threads/archive") as write:
            page.get_by_role("button", name="Archive 1", exact=True).click()
        assert write.value.ok and write.value.json()["archived"] == [tid]
        expect(chats.get_by_text(title, exact=True)).to_have_count(0)
        with page.expect_response("**/threads/unarchive") as write:
            page.get_by_role("button", name="Undo", exact=True).click()
        assert write.value.ok and write.value.json()["restored"] == [tid]
        expect(chats.get_by_text(title, exact=True)).to_be_visible()
        chats = _open_history(page, server, size)
        expect(chats.get_by_text(title, exact=True)).to_be_visible(timeout=15000)
        assert not errors
    finally:
        ctx.close()
