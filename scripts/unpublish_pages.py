#!/usr/bin/env python3
"""P8 #7: OWNER-ONLY unpublish of named live pages. DRY RUN BY DEFAULT: prints what would be taken down and changes nothing.
Only the slugs you name are touched (never "all"). A page is taken off the public web (visitors get 404) and KEPT: it stays in its
workspace's list as a draft and can be published again with an explicit 'publish it'. Nothing is deleted, sent or emailed.

Run in the Render shell as the app user (list first with scripts/published_pages.py):
  setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python /app/scripts/unpublish_pages.py e21d5258703f cc27323c48a0 f04bb4abd0a4
      # dry run: shows each page (workspace, kind, title, url) and "would unpublish"
  setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python /app/scripts/unpublish_pages.py e21d5258703f --apply --ok-from-junior
      # takes ONLY the named page(s) down (Junior's explicit decision), writes an audit row in that page's workspace."""
import argparse, json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

OWNER = {"role": "owner", "username": "owner-script", "id": 0}


def describe(slug):
    from operator_ai import sites
    f = sites.root() / slug / "site.json"
    if not sites.SLUG_RX.match(slug or "") or not f.is_file(): return None
    m = json.loads(f.read_text(encoding="utf-8"))
    pub = m.get("published") or {}
    return {"slug": slug, "tenant": m.get("tenant") or "main", "kind": m.get("kind") or "site", "title": m.get("title") or "",
            "url": pub.get("url"), "published_at": pub.get("at"), "live": bool(pub.get("url") or pub.get("at")) and not m.get("archived")}


def take_down(slug, tenant):
    """Unpublish one page inside its own workspace (same code path as the page's Unpublish button). A workspace that is no longer
    active (e.g. a removed test workspace) gets the same fields written directly: published=None, indexable off, nothing deleted."""
    from operator_ai import sites, tenancy, db
    if tenant == "main":
        sites.unpublish(slug, OWNER); db.audit("owner-script", "site_unpublished", slug, "P8 #7 unpublish_pages.py (owner decision)"); return "unpublished"
    t = tenancy.get(tenant)
    if t and t.get("status") == "active":
        with tenancy.use(t):
            sites.unpublish(slug, OWNER); db.audit("owner-script", "site_unpublished", slug, "P8 #7 unpublish_pages.py (owner decision)")
        return "unpublished"
    p = sites.root() / slug / "site.json"
    m = json.loads(p.read_text(encoding="utf-8"))
    m.update(published=None, unpublished_at=time.time())
    if isinstance(m.get("lifecycle"), dict): m["lifecycle"]["indexable"] = False
    p.write_text(json.dumps(m), encoding="utf-8")
    return f"unpublished (workspace {tenant} is {(t or {}).get('status', 'gone')}: fields written directly, no audit row there)"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("slugs", nargs="+", help="page slug(s) to take down (from scripts/published_pages.py)")
    ap.add_argument("--apply", action="store_true", help="really unpublish (default: dry run)")
    ap.add_argument("--ok-from-junior", action="store_true", help="required with --apply: the owner decided to take these pages down")
    a = ap.parse_args(argv)
    if a.apply and not a.ok_from_junior:
        print("refused: --apply also needs --ok-from-junior (the owner's decision). Nothing changed."); return 2
    rows = []
    for s in a.slugs:
        d = describe(s)
        if not d: print(f"{s}: not found (nothing to do)"); continue
        if not d["live"]: print(f"{s}: already not published ({d['tenant']}, {d['kind']}, {d['title']!r})"); continue
        rows.append(d)
        print(f"{s}: LIVE in {d['tenant']} ({d['kind']}, {d['title']!r}) {d['url'] or ''} -> {'unpublishing' if a.apply else 'would unpublish (dry run)'}")
    if not a.apply:
        print(f"\nDRY RUN: {len(rows)} page(s) would be taken down. Nothing changed. Add --apply --ok-from-junior to do it."); return 0
    for d in rows:
        try: print(f"{d['slug']}: {take_down(d['slug'], d['tenant'])}")
        except Exception as e: print(f"{d['slug']}: NOT changed ({type(e).__name__}: {e})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
