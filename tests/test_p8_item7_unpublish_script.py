"""P8 #7: scripts/unpublish_pages.py is owner-only, dry run by default, touches only the named slugs, and with --apply needs
--ok-from-junior. A taken-down page is kept (published=None), not deleted."""
import importlib.util, json, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("unpub", ROOT / "scripts" / "unpublish_pages.py"); U = importlib.util.module_from_spec(spec); spec.loader.exec_module(U)


def _page(slug, tenant="main"):
    from operator_ai import sites
    d = sites.root() / slug; d.mkdir(parents=True, exist_ok=True)
    (d / "site.json").write_text(json.dumps({"slug": slug, "tenant": tenant, "kind": "site", "title": "Owner demo", "username": "owner",
                                             "published": {"url": f"https://example.invalid/p/{slug}", "at": 1}}), encoding="utf-8")
    return d / "site.json"


def test_dry_run_changes_nothing(capsys):
    f = _page("aa11bb22cc33"); before = f.read_text(encoding="utf-8")
    assert U.main(["aa11bb22cc33"]) == 0
    assert f.read_text(encoding="utf-8") == before and "DRY RUN" in capsys.readouterr().out


def test_apply_needs_the_owner_ok(capsys):
    f = _page("dd44ee55ff66"); before = f.read_text(encoding="utf-8")
    assert U.main(["dd44ee55ff66", "--apply"]) == 2
    assert f.read_text(encoding="utf-8") == before and "refused" in capsys.readouterr().out


def test_apply_takes_only_the_named_page_down_and_keeps_it():
    from operator_ai import db
    with db.use(db.DB):
        db.init()
        a = _page("a1b2c3d4e5f6"); b = _page("f6e5d4c3b2a1")
        assert U.main(["a1b2c3d4e5f6", "--apply", "--ok-from-junior"]) == 0
    ma, mb = json.loads(a.read_text(encoding="utf-8")), json.loads(b.read_text(encoding="utf-8"))
    assert ma["published"] is None and a.exists() and ma.get("archived") is not True
    assert mb["published"]["url"]                                   # not named -> untouched


def test_inactive_workspace_page_is_written_directly():
    f = _page("0a0b0c0d0e0f", tenant="test-delete-me-cap18-7456")
    assert U.main(["0a0b0c0d0e0f", "--apply", "--ok-from-junior"]) == 0
    assert json.loads(f.read_text(encoding="utf-8"))["published"] is None


def test_unknown_slug_is_harmless(capsys):
    assert U.main(["zzzzzzzzzzzz"]) == 0 and "not found" in capsys.readouterr().out
