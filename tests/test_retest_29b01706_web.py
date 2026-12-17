"""Live retest of 29b01706 (20 Nov 2026), web items 6-9: the header credits pill refetches after every charge, the Leads "Add a lead"
form sends its fields, webinar costs show the shortfall everywhere and Billing shows the plan allowance, and an existing member can
reopen the 7-step setup wizard. No model calls, no network."""
from pathlib import Path

from operator_ai import price_book
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "web" / "src"


def _read(rel):
    return (SRC / rel).read_text(encoding="utf-8")


# ---- item 6: the credits pill ----------------------------------------------------------------------------------------------------
def test_item6_every_write_and_every_finished_job_refetches_the_pill_from_one_place():
    api = _read("lib/api.ts")
    assert "export function pokeCredits" in api and 'new Event("credits-changed")' in api
    assert "export function chargesCredits" in api
    # api() and send() both feed it after a successful response; a 402 also refetches
    assert api.count("if (chargesCredits(") == 2 and "if (r.status === 402) pokeCredits()" in api
    # GET /api/credits itself never triggers a refetch (no loop); a polled job moving from running to done does
    assert "QUIET.test(p)" in api and 'typeof st !== "string") return false' in api
    assert '"running"' in api and "WORKING.has(prev) && !WORKING.has(st)" in api
    cr = _read("lib/credits.ts")
    # P1-7: one shared store (lib/creditStore.ts) listens once for every display, instead of one listener per hook
    assert 'addEventListener("credits-changed", () => { void creditStore.refresh(); })' in cr and "visibilitychange" in cr


# ---- item 7: add a lead ----------------------------------------------------------------------------------------------------------
def test_item7_leads_page_posts_the_fields_themselves_not_a_fetch_options_wrapper():
    s = _read("views/Leads.tsx")
    assert "JSON.stringify" not in s and '{ method: "POST"' not in s
    assert 'api<{ message: string; lead?: { id: number } }>("/api/leads", f)' in s
    assert 'api("/api/leads/import", { csv, dry_run: true })' in s and "{ answers: ans }" in s
    assert "setSel(id)" in s   # the new lead opens in the detail panel, with Qualify and Propose a time


def test_item7_the_old_wrapper_body_was_the_bug_and_the_real_body_is_accepted(app, boss):
    c, _ = owner(app)
    bad = c.post("/api/leads", json={"method": "POST", "body": '{"name": "Test Lead", "email": "lead2@example.invalid"}'})
    assert bad.status_code == 400 and "name or an email" in bad.json()["detail"]   # what the member saw, 3 tries
    r = c.post("/api/leads", json={"name": "Test Lead", "email": "lead2@example.invalid", "phone": "", "source": "", "notes": ""})
    assert r.status_code == 200, r.text
    lead = r.json()["lead"]
    assert lead["name"] == "Test Lead" and lead["email"] == "lead2@example.invalid" and lead["demo"] == 0 and r.json()["sent"] == 0
    # reachable from the new lead: Qualify records answers, Propose a time drafts for approval (nothing sent)
    q = c.post(f"/api/leads/{lead['id']}/qualify", json={"answers": {"revenue": "12k", "timeline": "now"}})
    assert q.status_code == 200 and q.json()["sent"] == 0
    p = c.post(f"/api/leads/{lead['id']}/propose-time", json={"slots": ["2030-02-05T15:00:00+00:00"], "minutes": 30})
    assert p.status_code == 200 and p.json()["sent"] is False and p.json()["booked"] is False


# ---- item 8: webinar shortfall and the Billing allowance -------------------------------------------------------------------------
def test_item8_credits_payload_carries_the_price_list_and_the_script_only_estimate(app, boss):
    c, _ = owner(app)
    j = c.get("/api/credits").json()
    assert j.get("charged"), j   # a signed-up member workspace is charged credits
    assert j["actions"]["webinar_build"]["credits"] == price_book.current()["actions"]["webinar_build"]["credits"]
    assert 0 < j["estimates"]["webinar_script"]["credits"] < j["actions"]["webinar_build"]["credits"]
    assert isinstance(j.get("allowance"), (int, float))   # the plan's monthly allowance, separate from the balance


def test_item8_every_webinar_cost_surface_shows_the_shortfall_before_starting():
    cl = _read("components/credits.tsx")
    assert "const available = c.available ?? bal" in cl
    assert "export function CostLines" in cl and "You need {fmt(need)} more credits" in cl and "shortfall(i.credits!, available)" in cl
    ops = _read("views/WebinarOps.tsx")
    assert "<CostLines" in ops and 'key: "webinar_script"' in ops and 'key: "webinar_build"' in ops
    assert ops.index("<CostLines") < ops.index("<BuildPanel")   # shown before the member starts a build
    wr = _read("components/WebinarRunCard.tsx")
    assert wr.count("<CostLines") == 2   # the chat intake card and the Webinars page
    card = _read("components/CostConfirmCard.tsx")
    assert "You need" in card and "disabled={after < 0}" in card and "Math.max(0, after)" not in card


def test_item8_billing_waiting_build_price_list_and_allowance():
    b = _read("views/Billing.tsx")
    assert "const available = d.available ?? d.balance ?? 0" in b
    assert "shortfall(j.need_credits ?? 0, available) > 0" in b and "disabled={shortfall(j.need_credits" in b
    assert '"webinar_build"' in b and "You need {fmt(need)} more" in b
    assert 'data-testid="monthly-allowance"' in b and "fmt(d.allowance)" in b
    lib = _read("lib/billing.ts")
    assert "allowance: \"Left from this cycle's allowance\"" in lib and "This cycle's allowance\"," not in lib


# ---- item 9: reopen the 7-step wizard --------------------------------------------------------------------------------------------
def test_item9_existing_member_can_reopen_the_setup_wizard():
    w = _read("components/Welcome.tsx")
    assert 'new Event("open-setup-wizard")' in w and "WIZARD_HASH" in w and 'addEventListener("hashchange", onHash)' in w
    assert "reopen ? 0 :" in w                      # starts at step 1 of 7, answers prefilled from the saved state
    assert "if (reopen) { onClose(); return; }" in w  # closing a reopened wizard never records a skip over a finished setup
    app_src = _read("App.tsx")
    assert '"setup-wizard": ["setup", "profile", "start"]' in app_src
    for rel in ("views/Setup.tsx", "views/Profile.tsx", "views/Settings.tsx"):
        s = _read(rel)
        assert "openSetupWizard" in s and "Open the setup wizard" in s, rel


def test_item9_onboard_state_returns_every_step_with_saved_answers_after_finishing(app, boss):
    c, _ = owner(app)
    r = c.get("/api/tenant/onboard")
    assert r.status_code == 200, r.text
    j = r.json()
    assert len(j["steps"]) >= 7 and all(s["fields"] for s in j["steps"] if s["id"] != "autonomy") and "answers" in j
