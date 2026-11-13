"""Read-only diagnosis: can this host launch the headless browser the ad renderer uses? (fix prompt v2, Chromium crash)

Run in the Render shell as the app user:
  setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python scripts/chrome_check.py

Prints the binary it found, the launch args, the writable HOME it uses, and either "launch OK" (with a 1x1 page render)
or the exact launch error. Makes no ad, charges no credits, calls no provider."""
import os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operator_ai import inhouse_ad as ia  # noqa: E402


def main():
    print("chrome binary:", ia.CHROME or "(none found)", "| exists:", bool(ia.CHROME) and os.path.isfile(ia.CHROME))
    print("uid:", getattr(os, "getuid", lambda: "n/a")(), "| HOME:", os.environ.get("HOME"), "| writable:", os.access(os.environ.get("HOME") or ".", os.W_OK))
    print("launch args:", " ".join(ia.LAUNCH_ARGS))
    try:
        env = ia._chrome_env(); print("renderer HOME:", env.get("HOME"))
    except Exception as e:
        print("renderer env failed:", type(e).__name__, str(e)[:200])
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        print("playwright not importable:", type(e).__name__, str(e)[:200]); return 2
    try:
        with sync_playwright() as pw:
            b = ia._browser(pw)
            pg = b.new_page(viewport={"width": 200, "height": 200}); pg.set_content("<p>ok</p>"); pg.screenshot()
            b.close()
        print("launch OK: headless browser renders, so ads use the full designed layout")
        return 0
    except Exception as e:
        print("launch FAILED:", type(e).__name__, str(e)[:900])
        print("last launch error:", ia.LAST_LAUNCH_ERROR.get("text"))
        print("explain():", ia.explain(e))
        print("Ads still deliver in the simple layout (labelled), so this is not a blocker for making ads.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
