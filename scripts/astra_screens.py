"""Run with python -m scripts.astra_screens. Never accepts a remote target."""
from pathlib import Path
from unittest.mock import patch

from operator_ai import screens
from tests._ui_server import Server


def main():
    if not Path("web/dist/index.html").is_file():
        raise SystemExit("Build web/ first")
    server = Server()
    failed = False
    try:
        sessions = {role: server.session(role) for role in screens.ROLES}
        screens.VIEWPORTS["desktop"] = {"width": 1440, "height": 940}
        allowed = screens.allowed_screens
        for viewport in ("mobile", "desktop"):
            counts = {}

            def inventory(me, *args, counts=counts, **kwargs):
                pages = allowed(me, *args, **kwargs)
                counts[me["user"]["role"]] = len(pages)
                return pages

            # Count the routes inspected, not screenshots (mobile only saves owner shots).
            with patch.object(screens, "allowed_screens", inventory):
                issues, _, _ = screens.capture(server.base, viewports=[viewport], sessions=sessions)
            print(viewport, counts, "issues", len(issues), flush=True)
            for issue in issues:
                print(issue.split(":")[0], issue.split(": ")[1].split()[0])
            failed |= bool(issues) or set(counts) != set(sessions)
    finally:
        server.close()
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
