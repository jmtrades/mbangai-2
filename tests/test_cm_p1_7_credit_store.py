"""P1-7 (fix-all 81b79317, R14/A20) and P2-8: one balance store for every credits display, the pill on the chat page, and no
GET /api/credits for a role without the "usage" feature. The store's behaviour is tested under Node (web/scripts/credits-store.test.mjs:
a mocked charge event updates every balance element); the wiring is checked at source level here."""
import re, shutil, subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web/src"
read = lambda p: (WEB / p).read_text(encoding="utf-8")


def test_store_behaviour_under_node():
    node = shutil.which("node")
    if not node: pytest.skip("node not installed")
    r = subprocess.run([node, "--test", str(ROOT / "web/scripts/credits-store.test.mjs")], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-2000:]
    assert re.search(r"pass 4\b", r.stdout) and re.search(r"fail 0\b", r.stdout), r.stdout[-1500:]


def test_every_balance_display_reads_the_one_store():
    lib = read("lib/credits.ts")
    assert "export const creditStore = createCreditStore<Credits>(() => api<Credits>(\"/api/credits\"))" in lib
    hook = lib[lib.index("export function useCredits"):]
    assert "creditStore.subscribe(set)" in hook and "api<" not in hook          # the hook never fetches on its own
    cr = read("components/credits.tsx")
    assert re.search(r"export function CostLines[\s\S]*?useCredits\(true\)[\s\S]*?data-testid=\"cost-balance\">Your balance: \{fmt\(bal\)\}", cr)
    assert "export function CreditsChip" in cr and 'data-testid="credits-pill"' in cr
    chip = cr.split("export function CreditsChip")[1].split("export function CreditsBanner")[0]
    assert "fmt(credits.available ?? credits.balance)" in chip and 'className="sr-only">{detail}' in chip
    assert "const d = live.credits ?? c.data;" in read("views/Credits.tsx")
    # nobody else fetches the balance behind the store's back
    for f in WEB.rglob("*.ts*"):
        rel = f.relative_to(WEB).as_posix()
        if rel in ("lib/credits.ts", "views/Credits.tsx"): continue
        assert '"/api/credits")' not in f.read_text(encoding="utf-8"), rel


def test_chat_page_shows_the_pill_and_a_charge_refetches():
    ag = read("views/Agent.tsx")
    assert re.search(r"const metered = !!me\.tenant && !me\.tenant\.sample && me\.features\.includes\(\"usage\"\);.*\n\s*const credits = useCredits\(metered\);", ag)
    assert '{metered && <CreditsChip credits={credits.credits}' in ag
    assert ag.count("noteCreditEvent(") >= 2                                    # the SSE done event and the polling fallback
    assert re.search(r'if \(e\.t === "done"\) \{\s*ended = true; es\.close\(\); live\.current = \{\}; onTurnDone\(\); if \(!noteCreditEvent\(e\)\) creditsChanged\(\);', ag)   # t966u: same handler, now on its own lines
    store = read("lib/creditStore.ts")
    assert 'e.t !== "done" || e.credits === undefined' in store


def test_p2_8_credits_are_fetched_only_with_the_usage_feature():
    app = read("App.tsx")
    assert 'setCreditsAllowed(!!me?.features?.includes("usage"))' in app
    store = read("lib/creditStore.ts")
    assert "if (!ok || !subs.size) return Promise.resolve();" in store            # closed store: no request at all
