"""Goal-engine jobs beyond inbound qualification and the webinar funnel (independent autonomy review of cdf49f73, items 1-2).

Before this, goal_engine.OUTCOMES held two outcomes and every other job (ads, follow-ups, onboarding, accountability, fulfilment,
reporting) that reached intake was planned and run on the qualification template: the wrong job, reported as progress. Now:

  * each job below has its OWN outcome, strategy, steps, binding, success criteria and evaluation, wired to the module that already
    does the work (meta_ads, lead_followups, member_onboard, member_journey, fulfilment_state, weekly_report). Nothing here sends,
    publishes or spends: an ad launch is a spend-approval card (meta_ads.propose), follow-ups and the report email copy are drafts in
    the approval queue, and "done" is only ever claimed from a read-back;
  * a job with no plan in the engine (NOT_BUILT: a VSL, organic content) is REFUSED at intake with a plain "not built" (GoalError
    subclass, HTTP 422), before any goal row exists. It is never accepted and run on another job's template;
  * every plan step carries `cites`: chunk ids from the knowledge pack the app answers from (kbpack_<sig>), licensed sources only.
    verify_citations() fails a step with no citation, with only artifact refs (flw_..., ge_...) or with an id that is not in the pack.
    With no pack on the machine the plan says so (knowledge.status = "unavailable"); it never invents an id.

Handlers take goal_engine.Ctx and are registered by goal_engine (HANDLERS / VERIFY / META) so they run through the same step wrapper:
prerequisites, account drift, plan approval, verification, effect ledger."""
from __future__ import annotations
from . import plurals as _pl
from . import swallowed as _sw   # audit 596beae5 item 31: swallowed exceptions on outbound paths are logged
import json, re
from . import db, goals

OUTCOMES = {"ads_launch": "Paused ad launch prepared for your spend approval, then read back",
            "followup_lifecycle": "Value-led follow-ups drafted for leads who have not replied (drafts only)",
            "onboarding_roadmap": "Onboarding roadmap built from your own intake answers",
            "accountability": "Weekly accountability check from your own check-ins",
            "fulfilment": "Client fulfilment plan and state (done only with an output and a read-back)",
            "reporting": "Weekly report from recorded numbers, each with its source"}
NOT_BUILT = {"vsl": ("a VSL (video sales letter)", "ask in chat for a VSL script or a VSL page; that builder is separate and its drafts wait for your approval"),
             "organic_content": ("organic content (a content calendar or posts)", "ask in chat for a content calendar; its posts are drafts in your approval queue")}

_PATTERNS = (
    ("ads_launch", re.compile(r"\b(?:(?:paid|meta|facebook|instagram|fb|ig)\s+ads?|ads?\s+(?:launch\w*|campaigns?|tests?|packs?|accounts?|sets?|creatives?)|ad\s+campaigns?|"
                              r"(?:launch|run|start|test)\w*\s+(?:\w+\s+){0,4}ads?|ad\s+spend|advertis\w+)\b", re.I)),
    ("followup_lifecycle", re.compile(r"\bfollow[- ]?ups?\b|\bfollowing up\b|\b(?:haven'?t|have not|hasn'?t|has not|not|never)\s+replied\b|\bno[- ]repl(?:y|ies)\b|"
                                      r"\bchase\s+(?:up\s+)?(?:my\s+|the\s+|our\s+)?leads\b|\breactivat\w+\b|"
                                      # real-model review of b789e869 (R2): the same job in a member's other words. "enquiries" here says WHO to follow up
                                      r"\b(?:chas(?:e|ing)|nudg(?:e|ing)|re-?engag\w+|win(?:ning)?\s+back|bring(?:ing)?\s+back|get(?:ting)?\s+back\s+to|check(?:ing)?\s+back\s+(?:in\s+)?with)\b"
                                      r"[^.\n]{0,40}\b(?:leads?|enquir\w+|inquir\w+|prospects?|people|everyone|contacts?)\b|"
                                      r"\b(?:went|gone|go|going)\s+(?:quiet|cold)\b|\benquired\s+but\s+(?:didn'?t|did not|never|haven'?t|have not)\b", re.I)),
    ("onboarding_roadmap", re.compile(r"\bon-?board\w*\b|\b(?:client|member|launch|build)\s+roadmap\b", re.I)),
    ("accountability", re.compile(r"\baccountab\w+\b|\bcheck[- ]?ins?\b", re.I)),
    ("fulfilment", re.compile(r"\bfulfil+\w*\b|\bclient\s+delivery\b|\bdeliver(?:y|ing|ables?)\s+(?:for|to)\s+(?:my\s+|the\s+|our\s+|a\s+)?clients?\b", re.I)),
    ("reporting", re.compile(r"\b(?:weekly|monthly|kpi|performance|eod|end[- ]of[- ]day)\s+(?:\w+\s+){0,2}(?:reports?|summar(?:y|ies)|round-?ups?|digests?)\b|\breporting\b|\bkpis?\b|"
                             r"\breports?\s+(?:on|of|showing|covering)\b|"
                             r"\b(?:reports?|summar(?:y|ies))\b[^.\n]{0,50}\b(?:every|each|per|a)\s+(?:week|month|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", re.I)),
    ("vsl", re.compile(r"\bvsls?\b|\bvideo\s+sales\s+letters?\b", re.I)),
    ("organic_content", re.compile(r"\borganic\b|\bcontent\s+(?:calendar|plan|engine|strategy|schedule)\b|\b(?:social(?:\s+media)?\s+)?posts?\b|\breels?\b", re.I)),
)
_NEG_ADS = re.compile(r"\b(?:no|never|don'?t|do not|not|without)\b[^.\n]{0,20}\b(?:paid\s+ads?|ads|advertising|ad\s+spend)\b", re.I)
R_CLIENT = re.compile(r"\bfor\s+(?:my\s+|our\s+|the\s+)?client[:,]?\s+([A-Z0-9][\w&'.-]*(?:\s+[A-Z0-9][\w&'.-]*){0,4})")


def match(text):
    """Job ids (built and not built) named in the goal text, in a fixed order. 'No paid ads' is a rule, not an ads job."""
    t = _NEG_ADS.sub(" ", str(text or ""))
    found = [k for k, rx in _PATTERNS if rx.search(t)]
    if "reporting" in found and "followup_lifecycle" in found and _report_covers_followups(t): found.remove("followup_lifecycle")
    return found

_PAT = dict(_PATTERNS)
_R_REPORT_OF = re.compile(r"\b(?:reports?|summar(?:y|ies)|round-?ups?|digests?)\b\s*(?:of|on|showing|covering|with|about|for|:)", re.I)

def _report_covers_followups(t):
    """Review of 5f971863, item 2: 'Prepare a weekly report of enquiries, bookings and follow-ups for the owner' is ONE job, the report.
    True when every follow-up wording in the text sits inside what a report is asked to cover (after 'report of / on / showing ...', same
    sentence), so 'follow-ups' is a line of the report and not a second job. 'Follow up my leads and send me a weekly report' keeps both."""
    m = _R_REPORT_OF.search(t)
    if not m: return False
    end = len(t)
    stop = re.search(r"[.!?;\n]", t[m.end():])
    if stop: end = m.end() + stop.start()
    return all(m.end() <= f.start() < end for f in _PAT["followup_lifecycle"].finditer(t))

def not_built_message(keys):
    what = " and ".join(NOT_BUILT[k][0] for k in keys)
    how = " ".join(f"For {NOT_BUILT[k][0].split(' (')[0]}: {NOT_BUILT[k][1]}." for k in keys)
    return (f"Not built: the goal engine has no plan for {what} yet, so I have not taken this on and nothing was started. "
            f"I won't run it on another job's plan. {how} Goals I can run end to end: " + "; ".join(OUTCOMES.values()) + ".")

def _GE():
    from . import goal_engine
    return goal_engine

def _user(ctx): return _GE()._user_of(ctx.g)
def _member(ctx): return ctx.g["member"]
def _text(intake): return " ".join([str(intake.get("outcome") or "")] + [str(c) for c in intake.get("constraints") or []] + [str((intake.get("resources") or {}).get("link") or "")])


# ------------------------------------------------------------------------------------------------------------------- questions
def client_of(intake, dec):
    v = dec.get("client") or (intake.get("resources") or {}).get("client")
    if v: return str(v).strip()[:80]
    m = R_CLIENT.search(str(intake.get("outcome") or "") + " " + str(intake.get("scope") or ""))
    return m.group(1).strip()[:80] if m else None

def ads_platform():
    """S10c: which ad platform the ads goal runs on, from what is connected. Google Ads when it is connected and live and Meta is
    not live; otherwise Meta (live, or its labelled practice account, exactly as before)."""
    try:
        from . import meta_ads as MA
        MA.init(); meta_live = MA.mode() == "live"
    except Exception: meta_live = False
    try:
        from . import connections, exec_hub as hub
        hub.load_areas(); google_live = connections.has("google_ads") and hub.mode("google_ads") == "live"
    except Exception: google_live = False
    return "google" if (google_live and not meta_live) else "meta"

def ads_daily(intake, dec):
    from . import meta_ads as MA
    return MA.parse_request(_text(intake) + " " + str(dec.get("ads_budget") or "")).get("daily")

def _day(user=None, text=""):
    from . import member_context
    return member_context.sym_for(user, text) + "20/day"

def questions(outcome, intake, dec, user=None):
    """The one decisive missing fact for a job, as a question the member can answer in one line (or [])."""
    if outcome == "fulfilment" and not client_of(intake, dec):
        return [{"id": "q_client", "text": "Which client is this fulfilment plan for? Type the client's name as you record it (for example 'Acme Physio').",
                 "options": [], "why": "fulfilment tasks are kept per client, and I won't guess whose they are", "example": "Acme Physio"}]
    if outcome == "ads_launch" and not ads_daily(intake, dec):
        eg = _day(user, _text(intake)) + " for 7 days"   # v6 P0-3: the example is in their own currency
        return [{"id": "q_ads_budget", "text": f"What daily budget should this ad test run at? Type an amount per day (for example '{eg}').",
                 "options": [], "why": "spend is your decision; I won't pick a budget for you", "example": eg}]
    return []

def answer(qid, text, dec, user=None):
    """Apply a typed answer to a job question. Returns an error string, or None when it was stored."""
    t = str(text or "").strip()
    if qid == "q_client":
        if not t: return "Type the client's name."
        dec["client"] = t[:80]; return None
    if qid == "q_ads_budget":
        from . import meta_ads as MA
        if not MA.parse_request(t).get("daily"):
            eg = _day(user, t); return f"I couldn't read a daily amount there. Try '{eg}' or '{eg} for 7 days'."
        dec["ads_budget"] = t[:80]; return None
    return "That question is not open."


# ------------------------------------------------------------------------------------------------------------------- plan parts
def criteria(outcome):
    D = lambda i, m, t, op="all", target=None: {"id": i, "metric": m, "op": op, "target": target, "source": "default", "text": t}
    return {
        "ads_launch": [D("d_spec", "ads_spec_valid", "the launch spec is complete: creative, link, page, a daily budget, an end date and the most it can spend"),
                       D("d_card", "ads_spend_card", "one spend-approval card with those caps is in your approval queue; nothing exists in the ad account before your tap"),
                       D("d_tap", "ads_owner_tap", "the launch ran only on your own approval of that card"),
                       D("d_readback", "ads_readback", "the campaign was read back from the ad account after the launch")],
        "followup_lifecycle": [D("d_leads", "followup_open_leads", "there are open leads on record to follow up"),
                               D("d_accounted", "followup_accounted", "every open lead is drafted, or held or skipped with its reason"),
                               D("d_pending", "followup_drafts_pending", "every follow-up is a draft waiting for your approval; none was sent")],
        "onboarding_roadmap": [D("d_roadmap", "roadmap_read_back", "the roadmap is built from your own answers and read back unchanged"),
                               D("d_intake", "intake_complete", "the intake it is built from has no required answer missing"),
                               D("d_blocked", "blocked_phases_explained", "every blocked phase says exactly what is missing; no date is invented")],
        "accountability": [D("d_status", "checkin_status_read", "this week's status is worked out from your recorded check-ins against your own targets"),
                           D("d_no_record", "no_record_never_zero", "a week with no check-in reads 'no record', never a row of zeros"),
                           D("d_nudge", "nudge_in_app", "a missed week gets one in-app nudge; nothing is emailed or texted"),
                           D("d_checked_in", "checked_in_this_week", "this week's check-in is recorded")],
        "fulfilment": [D("d_planned", "fulfilment_planned", "the client's tasks exist and are read back in execution order"),
                       D("d_done_rule", "done_needs_readback", "no task is done without its output artifact and a read-back"),
                       D("d_all_done", "fulfilment_all_done", "every task for the client is verified done")],
        "reporting": [D("d_saved", "report_saved", "the weekly report is saved as a deliverable and read back"),
                      D("d_provenance", "numbers_sourced", "every number says where it came from; a missing one reads 'no record', never 0"),
                      D("d_no_send", "report_not_sent", "nothing was emailed: an email copy, if any, is a draft waiting for your approval")],
    }[outcome]

def strategy_candidates(outcome, st, derived, intake):
    C = lambda i, label, ok, why: {"id": i, "label": label, "feasible": ok, "why": why}
    if outcome == "ads_launch":
        no_ads = bool(derived.get("no_ads"))
        return [C("paused_build_then_spend_card", "Build the launch spec, queue one spend-approval card, launch (created paused first) only on your tap, then read back", not no_ads,
                  "you ruled out paid ads, so no ad launch is prepared" if no_ads else "spend stays your decision: the card carries the daily budget, the most it can spend and the end date"),
                C("launch_live_now", "Launch straight away", False, "rejected: spending needs your approval of the exact card every time"),
                C("standing_spend_cap", "Let a standing spend cap launch and scale on its own", False, "rejected: the standing cap is locked off in this release")]
    if outcome == "followup_lifecycle":
        return [C("value_led_drafts", "Draft one value-led follow-up per stale open lead on the shared cadence, held with a reason when there is nothing real to add", True,
                  "every draft adds one asset you actually have; all of them wait in your approval queue"),
                C("send_automatically", "Send follow-ups automatically", False, "rejected: nothing is sent without your approval"),
                C("generic_chaser", "Send a short 'just checking in' chaser", False, "rejected: a follow-up with nothing to add is held, not drafted")]
    if outcome == "onboarding_roadmap":
        return [C("roadmap_from_intake", "Derive the phases, owners and blockers from your own onboarding answers", True, "re-derived from the current answers; missing intake is listed, not guessed"),
                C("fixed_template", "Use a fixed 30-day template", False, "rejected: no launch date or build duration is invented")]
    if outcome == "accountability":
        return [C("own_checkins_in_app", "Read your own check-ins against your own targets; a missed week gets one in-app nudge", True, "uses only what you recorded; 'no record' is never shown as zero"),
                C("email_nudges", "Email or text a nudge automatically", False, "rejected: nothing is sent without your approval")]
    if outcome == "fulfilment":
        return [C("evidence_gated_state", "Plan the client's tasks, order them by SOP, dependencies and resources, and count 'done' only with an output and a read-back", True,
                  "a draft, a plan or a paper run never turns a task green"),
                C("mark_done_from_plan", "Mark tasks done once they are planned or drafted", False, "rejected: done needs the output artifact and a read-back")]
    return [C("measured_numbers", "Build the weekly report from recorded numbers, each with its source; save it and draft the optional email copy", True, "no AI and no estimates: a missing number reads 'no record'"),
            C("estimate_missing", "Fill missing numbers with estimates", False, "rejected: an absent measurement is not performance")]

def steps(outcome, S):
    insp = S("inspect", "inspect", "researcher", "Inspect the business and connected accounts as they are now", artifacts=["state snapshot"], acceptance="snapshot read", verify="snapshot read")
    if outcome == "ads_launch" and ads_platform() == "google":   # S10c: the same step kinds, described as what Google Ads needs
        body = [S("account", "ads_account", "researcher", "Check the Google Ads account: it must be a client account, not a manager (and a test account in a test workspace)", ["inspect"],
                  artifacts=["Google Ads account check"], acceptance="the customer id is read back with GAQL; a manager account is refused with its client accounts listed", verify="customer.manager / customer.test_account read"),
                S("make", "ads_make", "builder", "Write the Google Search ad: headlines, descriptions and keywords from your offer (no spend)", ["inspect"], effect="internal_record",
                  artifacts=["search ad copy (draft)"], acceptance="copy is written from your own offer, with no invented results, prices or guarantees", verify="copy passes Google's length rules"),
                S("creatives", "ads_creatives", "builder", "Collect the search ad copy and keywords", ["inspect", "make"], artifacts=["headlines, descriptions, keywords"],
                  acceptance="at least 3 headlines, 2 descriptions and 1 keyword; none is invented", verify="copy present"),
                S("spec", "ads_spec", "strategist", "Build the launch spec: one Search campaign, a daily budget and an end date", ["account", "creatives"], artifacts=["launch spec"],
                  acceptance="no spec problems; daily budget, most it could spend and end date are all fixed up front", verify="google_ads.validate + caps"),
                S("card", "ads_card", "builder", "Queue ONE spend-approval card for this exact spec (nothing is created or spent)", ["spec"], boundary="plan_approval", effect="internal_record",
                  artifacts=["spend approval card"], acceptance="one card with the caps, waiting; the ad account is untouched until you approve it", verify="action + queue row read-back",
                  risk="ad spend: only ever on your approval of the exact card"),
                S("launch", "ads_follow", "reporter", "Wait for your decision on the card, then read the campaign back from Google Ads (created PAUSED)", ["card"], artifacts=["campaign read-back"],
                  acceptance="created only by your own tap, every object PAUSED; switching it on is a separate card of its own. A rejected or expired card creates nothing",
                  verify="google_ads action + campaign status read-back", risk="reporting a launch that did not happen")]
    elif outcome == "ads_launch":
        body = [S("account", "ads_account", "researcher", "Check which ad account this would run in (PRACTICE or LIVE)", ["inspect"], artifacts=["ad account mode"],
                  acceptance="the mode is read from the account gates and labelled; a practice account is never presented as live", verify="meta_ads.mode read"),
                # audit 596 item 8: the plan had no creative step, so a member with no finished ad always ended "partial"
                S("make", "ads_make", "builder", "Make the ad creatives from your offer when none is finished yet (designed in-house, no spend)", ["inspect"], effect="internal_record",
                  artifacts=["ad creatives (drafts)"], acceptance="finished creatives of yours are kept as they are; otherwise the ads are made from your own offer and audience, with no invented results",
                  verify="creative jobs finished"),
                S("creatives", "ads_creatives", "builder", "Collect your finished ad creatives", ["inspect", "make"], artifacts=["creative list"],
                  acceptance="only finished creatives of yours are used; none is invented (no creative: this branch stops and says so)", verify="creative files exist"),
                S("spec", "ads_spec", "strategist", "Build the launch spec: one ad per ad set, budget on each ad set, an end date", ["account", "creatives"], artifacts=["launch spec"],
                  acceptance="no spec problems; daily budget, most it can spend and end date are all fixed up front", verify="meta_ads.problems + summary caps"),
                S("card", "ads_card", "builder", "Queue ONE spend-approval card for this exact spec (nothing is created or spent)", ["spec"], boundary="plan_approval", effect="internal_record",
                  artifacts=["spend approval card"], acceptance="one card with the caps, waiting; the ad account is untouched until you approve it", verify="action + queue row read-back",
                  risk="ad spend: only ever on your approval of the exact card"),
                S("launch", "ads_follow", "reporter", "Wait for your decision on the card, then read the campaign back from the ad account", ["card"], artifacts=["campaign read-back"],
                  acceptance="launched only by your own tap; created paused first; read back afterwards. A rejected or expired card launches nothing", verify="meta_ads action + campaigns read-back",
                  risk="reporting a launch that did not happen")]
    elif outcome == "followup_lifecycle":
        body = [S("leads", "fu_leads", "researcher", "Read the open leads and the follow-up cadence", ["inspect"], artifacts=["open lead count", "cadence"],
                  acceptance="open leads counted from the leads table; closed, opted-out and never-contact leads are not counted", verify="leads read"),
                S("sweep", "fu_sweep", "followup", "Draft one value-led follow-up per stale lead into your approval queue", ["leads"], boundary="plan_approval", effect="internal_record",
                  artifacts=["follow-up drafts (pending)"], acceptance="each draft adds a real asset of yours; a lead with a follow-up already waiting, a recent contact or an opt-out is held with its reason",
                  verify="queue rows pending", risk="contacting someone who opted out (suppressed in every path)"),
                S("readback", "fu_readback", "reviewer", "Read the drafts back: all pending, none sent", ["sweep"], artifacts=["draft read-back"],
                  acceptance="every drafted row is still waiting for approval; held leads are listed with reasons", verify="queue read-back")]
    elif outcome == "onboarding_roadmap":
        body = [S("intake", "ob_intake", "researcher", "Read your onboarding answers and list what is missing", ["inspect"], artifacts=["intake check"],
                  acceptance="answers read from your profile and onboarding; anything missing is listed, never guessed", verify="answers read"),
                S("roadmap", "ob_roadmap", "strategist", "Derive the roadmap: phases, owners, blockers", ["intake"], artifacts=["roadmap.md"],
                  acceptance="phases come from your answers; a blocked phase names what is missing; no date is promised", verify="roadmap structure"),
                S("readback", "ob_readback", "reviewer", "Read the saved roadmap back", ["roadmap"], artifacts=["roadmap read-back"],
                  acceptance="the saved roadmap matches what was derived", verify="hash re-read")]
    elif outcome == "accountability":
        body = [S("status", "acct_status", "researcher", "Read this week's check-in status against your own targets", ["inspect"], artifacts=["check-in status"],
                  acceptance="status from recorded check-ins only; a week with no check-in reads 'no record'", verify="weeks view"),
                S("nudge", "acct_nudge", "followup", "If this week has no check-in, leave one in-app nudge (nothing emailed)", ["status"], effect="internal_record",
                  artifacts=["in-app nudge"], acceptance="at most one nudge per week, in the app only; a checked-in week gets none", verify="notification read-back")]
    elif outcome == "fulfilment":
        body = [S("plan", "ful_plan", "strategist", "Plan the client's fulfilment tasks (a default plan is labelled as an assumption)", ["inspect"], effect="internal_record",
                  artifacts=["fulfilment tasks (planned)"], acceptance="tasks exist for this client; a default plan is labelled 'assumption', never a client result", verify="tasks read-back"),
                S("order", "ful_order", "strategist", "Work out the order of execution (SOP sequence, dependencies, resources)", ["plan"], artifacts=["execution order"],
                  acceptance="no task precedes what it depends on; a task needing an unavailable resource is labelled as waiting", verify="order read"),
                S("state", "ful_state", "reviewer", "Read the task states back: done only with an output artifact and a read-back", ["order"], artifacts=["state summary"],
                  acceptance="no task is 'done' with evidence missing", verify="missing_evidence per done task")]
    else:
        body = [S("numbers", "rep_numbers", "researcher", "Read this week's recorded numbers with their sources", ["inspect"], artifacts=["numbers with provenance"],
                  acceptance="every number has a source; nothing recorded reads 'no record', never 0", verify="provenance on every number"),
                S("deliver", "rep_deliver", "reporter", "Save the weekly report and draft the optional email copy for your approval", ["numbers"], effect="internal_record",
                  artifacts=["report deliverable", "email copy draft (pending)"], acceptance="one report per week; the email copy is a draft, never sent on its own", verify="deliverable id"),
                S("readback", "rep_readback", "reviewer", "Read the saved report back", ["deliver"], artifacts=["report read-back"],
                  acceptance="the saved report carries the sourced numbers; the email copy (if any) is still pending", verify="deliverable + queue read-back")]
    all_ = [insp] + body
    return all_ + [S("evaluate", "evaluate", "reporter", "Evaluate the goal against its success criteria", [s["id"] for s in all_], acceptance="each criterion met / not met with evidence; remaining obligations listed", verify="criteria check")]

def binding(outcome, intake, dec, derived):
    if outcome == "ads_launch":
        from . import meta_ads as MA
        if ads_platform() == "google":   # S10c: Google Ads is what is connected
            return {"recipients": "people searching the keywords in the launch spec", "channels": ["google_ads"], "platform": "google", "ad_account_mode": "live",
                    "ads_daily": ads_daily(intake, dec), "external": ["Google Ads Search campaign, created PAUSED (its own spend-approval card)",
                                                                       "Switching the campaign on (a second spend-approval card of its own)"]}
        try: mode = MA.mode()
        except Exception: mode = "practice"
        return {"recipients": "the ad audience in the launch spec", "channels": ["meta_ads"], "platform": "meta", "ad_account_mode": mode, "ads_daily": ads_daily(intake, dec),
                "external": ["Meta ad launch (its own spend-approval card)"]}
    if outcome == "followup_lifecycle":
        return {"recipients": "open leads with no reply (drafts only)", "channels": ["email"] if derived.get("no_sms") else ["email", "sms"], "external": ["each follow-up draft (its own approval)"]}
    if outcome == "fulfilment":
        return {"recipients": "none (internal task records)", "channels": [], "client": client_of(intake, dec), "external": []}
    if outcome == "reporting":
        return {"recipients": "you (optional email copy, your approval)", "channels": ["in_app"], "external": ["report email copy (its own approval)"]}
    return {"recipients": "you (in the app)", "channels": ["in_app"], "external": []}


# ------------------------------------------------------------------------------------------------------------------- ads launch
def _platform(ctx):
    return ((getattr(ctx, "plan", None) or {}).get("binding") or {}).get("platform") or "meta"

def _g_spec(ctx):
    """The Google Search launch spec for this goal (copy, keywords, link, budget), built once and kept with the goal."""
    GE = _GE(); it = GE._item(ctx.gid, "ads:gspec")
    if it: return it
    from . import agent_exec as AX
    spec = AX.gads_spec(_user(ctx), _text(ctx.intake) + " " + str(ctx.dec.get("ads_budget") or ""))
    GE._put(ctx.gid, "ads:gspec", "ads", spec)
    return spec

def _g_account(ctx):
    from . import exec_hub as hub
    from .areas import google_ads as GA
    m = hub.mode("google_ads")
    if m != "live": return {"mode": m, "platform": "google", "label": "Google Ads is not live", "note": "Google Ads is connected but not switched live, so nothing can be created there."}
    c = hub.ctx_for("google_ads", "live"); h = hub.Http("google_ads", "live"); hd = GA.headers(h, c["conn"]); cust = GA._cust(c)
    why = GA.account_problem(h, hd, cust)
    if why:
        ctx.emit("blocker", f"Google Ads account: stopped. {why} Nothing was created or spent.", "gads_account")
        raise goals.Blocked({"blocked": why, "customer": cust}, why)
    info = GA.account_info(h, hd, cust)
    return {"mode": "live", "platform": "google", "customer": cust, "test_account": info["test_account"],
            "label": f"LIVE Google Ads client account {cust}" + (" (a test account: it never serves ads)" if info["test_account"] else ""),
            "note": f"Google Ads account checked: client account {cust}" + (", a TEST account (it never serves ads or spends)." if info["test_account"] else ": real ads and real money, only on your approval.")}

def h_ads_account(ctx):
    if _platform(ctx) == "google": return _g_account(ctx)
    from . import meta_ads as MA
    MA.init(); m = MA.mode()
    return {"mode": m, "label": "PRACTICE (simulated Meta account, no money)" if m == "practice" else "LIVE Meta ad account",
            "note": "Ad account checked: " + ("PRACTICE, a simulated account: no real ads and no money." if m == "practice" else "LIVE: real ads and real money, only on your approval.")}

def v_ads_account(ctx, out): return {"ok": out.get("mode") in ("practice", "live"), "findings": [] if out.get("mode") in ("practice", "live") else ["ad account mode unreadable"]}

def h_ads_make(ctx):
    """Audit 596 item 8: the creative step. Finished creatives on file are used as they are; with none, the ads are made here from the
    member's own offer (in-house render: free, nothing leaves the app). Never blocks: 'Collect creatives' is still the gate."""
    if _platform(ctx) == "google":   # S10c: a Search ad is copy and keywords, written here from the member's own offer
        spec = _g_spec(ctx); n = len(spec.get("headlines") or [])
        return {"made": n, "found": 0, "jobs": [], "note": f"Wrote the Google Search ad: {_pl.n(n, 'headline')}, {_pl.n(len(spec.get('descriptions') or []), 'description')} and {_pl.n(len(spec.get('keywords') or []), 'keyword')}. Drafts only."}
    from . import agent_meta as AM, ads_thread as AT, member_context
    ids = (ctx.intake.get("resources") or {}).get("creative_jobs")
    have = AM.creative_inputs(None, _user(ctx), job_ids=list(ids) if isinstance(ids, list) and ids else None)
    if have: return {"made": 0, "found": len(have), "jobs": [], "note": f"You already have {_pl.n(len(have), 'finished ad creative')}, so none was made."}
    try: prof = dict(member_context.profile(_member(ctx)))
    except Exception: prof = {}
    if not str(prof.get("offer") or "").strip():   # B-06a (system-builder): the offer the goal already read from the business record
        snap_offer = ((ctx.prior("inspect").get("snapshot") or {}).get("offer") or {})
        nm = str(snap_offer.get("name") or "").strip() if isinstance(snap_offer, dict) else ""
        if nm: prof["offer"] = nm
    made = AT.make_for_goal(_user(ctx), _text(ctx.intake), prof)
    _GE()._put(ctx.gid, "ads:made", "ads", {"jobs": made})
    return {"made": len(made), "found": 0, "jobs": made,
            "note": (f"Made {_pl.n(len(made), 'ad creative')} from your offer (designed in-house, no spend). They are drafts until you approve the launch card." if made
                     else "No ad creative could be made: your profile has no offer to build one from. Add your offer, or say 'make me ads' in chat.")}

def v_ads_make(ctx, out): return {"ok": True, "findings": [] if (out.get("made") or out.get("found")) else ["no creative was made"]}

def _made_jobs(ctx):
    """The creative jobs the 'make' step of THIS goal finished, or None (a goal with no such record reads None, never an error)."""
    try: return (_GE()._item(ctx.gid, "ads:made") or {}).get("jobs") or None
    except Exception: _sw.note("goal_jobs._made_jobs"); return None

def h_ads_creatives(ctx):
    from . import agent_meta as AM
    import os
    if _platform(ctx) == "google":
        spec = _g_spec(ctx); n = len(spec.get("headlines") or [])
        if n < 3 or len(spec.get("descriptions") or []) < 2 or not spec.get("keywords"):
            why = "the search ad copy is not complete (it needs at least 3 headlines, 2 descriptions and a keyword). Add your offer to your profile and ask for a fresh plan"
            ctx.emit("blocker", f"Collect ad copy: stopped, {why}. Nothing was proposed.", "nocopy"); raise goals.Blocked({"blocked": why, "creatives": 0}, why)
        return {"creatives": n, "jobs": [], "note": f"Search ad copy ready: {n} headlines, {len(spec['descriptions'])} descriptions, {len(spec['keywords'])} keywords."}
    ids = (ctx.intake.get("resources") or {}).get("creative_jobs") or _made_jobs(ctx)
    crs = [c for c in AM.creative_inputs(None, _user(ctx), job_ids=list(ids) if isinstance(ids, list) and ids else None) if c.get("path") and os.path.exists(str(c["path"]))]
    if not crs:
        # R11: the stop names the next step and offers it. Making the ads is a build (drafts, no spend); the launch still needs the card.
        why = ("no finished ad creative of yours was found, so there is nothing to launch yet. Next step: I can make the ads for you. Say 'make me ads' in chat "
               "and I'll make them from your offer; then ask for a fresh plan here and this job picks them up")
        ctx.emit("blocker", f"Collect creatives: stopped, {why}. Nothing was built or proposed.", "nocreative")
        raise goals.Blocked({"blocked": why, "creatives": 0, "next_step": {"offer": "make_ads", "say": "Make me ads", "where": "chat", "then": "ask for a fresh plan"}}, why)
    _GE()._put(ctx.gid, "ads:creatives", "ads", crs)
    return {"creatives": len(crs), "jobs": [c.get("job") for c in crs], "note": f"Found {_pl.n(len(crs), 'finished ad creative')} of yours."}

def v_ads_creatives(ctx, out): return {"ok": int(out.get("creatives") or 0) > 0, "findings": [] if out.get("creatives") else ["no creative"]}

def _g_summary(spec, sym="£"):
    import datetime as _dt
    daily = float(spec.get("daily_budget") or 0); days = int(spec.get("days") or 7); end = _dt.date.today() + _dt.timedelta(days=days)
    return {"daily_txt": f"{sym}{daily:,.0f}/day" if daily == int(daily) else f"{sym}{daily:,.2f}/day", "days": days, "max_total_txt": f"{sym}{daily * days:,.2f}", "end_txt": end.strftime("%d %b %Y"),
            "name": spec.get("name"), "link": spec.get("final_url")}

def h_ads_spec(ctx):
    from . import meta_ads as MA, member_context
    GE = _GE()
    if _platform(ctx) == "google":
        from .areas import google_ads as GA
        spec = _g_spec(ctx); problems = GA.validate({**spec, "approved": bool(spec.get("final_url")) and spec["final_url"] in _text(ctx.intake)})   # the page they typed in the goal is theirs
        if problems:
            why = "the launch spec is not complete: " + " ".join(problems)[:300]
            ctx.emit("blocker", f"Launch spec: stopped, {why} Nothing was proposed.", "specproblems"); raise goals.Blocked({"blocked": why, "problems": problems}, why)
        from . import member_context as _mcs
        summ = _g_summary(spec, _mcs.sym_for(_user(ctx), _text(ctx.intake))); GE._put(ctx.gid, "ads:spec", "ads", {"spec": spec, "summary": summ, "platform": "google"})
        return {"summary": summ, "mode": "live", "adsets": 1, "structure": "one Search campaign, one ad group, one responsive search ad", "link": spec.get("final_url"),
                "note": f"Launch spec built (Google Ads): {summ['daily_txt']} for {summ['days']} days, most it could spend {summ['max_total_txt']}, ends {summ['end_txt']}. Nothing exists in the ad account."}
    crs = GE._item(ctx.gid, "ads:creatives") or []
    try: prof = dict(member_context.profile(_member(ctx)))   # the one profile read every generator goes through (tests/test_p9_item13_member_context.py)
    except Exception: prof = {}
    spec = MA.build_spec(_user(ctx), _text(ctx.intake) + " " + str(ctx.dec.get("ads_budget") or ""), crs, prof)
    if spec["problems"]:
        why = "the launch spec is not complete: " + " ".join(spec["problems"])[:300]
        ctx.emit("blocker", f"Launch spec: stopped, {why} Nothing was proposed.", "specproblems")
        raise goals.Blocked({"blocked": why, "problems": spec["problems"]}, why)
    planned = (ctx.plan.get("binding") or {}).get("ad_account_mode")
    if planned and spec["mode"] != planned:   # practice <-> live changed after the plan was made: the plan (and its approval) no longer describes this launch
        why = f"the ad account changed from {planned.upper()} to {spec['mode'].upper()} after this plan was made"
        GE._set(ctx.gid, pending_replan={"reason": why, "at": GE.now()})
        ctx.emit("blocker", f"Launch spec: stopped, {why}. A new plan version will need your approval.", "modedrift")
        raise goals.Blocked({"blocked": why, "account_changed": True}, why)
    summ = MA.summary(spec)
    GE._put(ctx.gid, "ads:spec", "ads", {"spec": spec, "summary": summ})
    return {"summary": summ, "mode": spec["mode"], "adsets": len(spec["creatives"]), "structure": spec["structure"], "link": spec["link"],
            "note": f"Launch spec built ({spec['mode'].upper()}): {summ['daily_txt']} for {summ['days']} days, most it can spend {summ['max_total_txt']}, ends {summ['end_txt']}. Nothing exists in the ad account."}

def v_ads_spec(ctx, out):
    s = out.get("summary") or {}; f = [k for k in ("daily_txt", "max_total_txt", "end_txt") if not s.get(k)]
    return {"ok": not f, "findings": [f"missing cap: {k}" for k in f]}

def h_ads_card(ctx):
    from . import meta_ads as MA
    GE = _GE()
    it = GE._item(ctx.gid, "ads:spec") or {}
    spec, summ = it.get("spec"), it.get("summary")
    if not spec: raise goals.Blocked({"blocked": "no launch spec"}, "no launch spec was built")
    if _platform(ctx) == "google": return _g_card(ctx, spec, summ)
    key = GE._ekey(ctx.gid, "ads_card", "meta", {"spec": GE._h(spec)})
    prior = GE._item(ctx.gid, "ads:action") or {}
    if prior.get("key") == key and prior.get("id"):
        a = MA.public(prior["id"])
    else:
        if not GE._effect_begin(ctx.g, key, "ads_card", "meta launch approval card", {"spec": GE._h(spec)}, ctx.v, ctx.spec["id"]):
            raise goals.Blocked({"blocked": "a card for this exact spec was already started", "effect": key}, "a spend card for this exact spec was already started; it is not repeated")
        try: a = MA.propose("launch", spec, summ, _user(ctx))
        except Exception as e:
            GE._effect_settle(key, "unknown", evidence={"error": type(e).__name__}); raise
        GE._put(ctx.gid, "ads:action", "ads", {"id": a["id"], "key": key})
        GE._effect_settle(key, "completed" if a["status"] == "awaiting" else "absent", ref=a["id"], evidence={"readback": f"meta action {a['status']}"})
    if not a or a["status"] == "failed":
        err = (a or {}).get("error"); why = (err.get("message") if isinstance(err, dict) else str(err or "")) or "the spend guard refused it"
        ctx.emit("blocker", f"Spend card: not queued, {why[:200]}. Nothing was created or spent.", "cardrefused")
        raise goals.Blocked({"blocked": why[:300], "action_id": (a or {}).get("id")}, "the launch card was refused: " + why[:200])
    s = a.get("summary") or {}
    ctx.emit("approval_requested", f"A spend-approval card is in your approval queue ({a['mode'].upper()}): {s.get('daily_txt')}, most it can spend {s.get('max_total_txt')}, ends {s.get('end_txt')}. "
             "Nothing exists in the ad account and nothing can spend until you approve that card.", "card", phase="waiting")
    return {"action_id": a["id"], "action_status": a["status"], "mode": a["mode"], "summary": s}

def _g_card(ctx, spec, summ):
    """S10c: the same one-card rule on Google Ads, through the executor hub (spend guard, binding, card == payload)."""
    from . import exec_hub as hub
    GE = _GE()
    key = GE._ekey(ctx.gid, "ads_card", "google", {"spec": GE._h(spec)})
    prior = GE._item(ctx.gid, "ads:action") or {}
    if prior.get("key") == key and prior.get("id"): a = hub.public(prior["id"])
    else:
        if not GE._effect_begin(ctx.g, key, "ads_card", "google ads launch approval card", {"spec": GE._h(spec)}, ctx.v, ctx.spec["id"]):
            raise goals.Blocked({"blocked": "a card for this exact spec was already started", "effect": key}, "a spend card for this exact spec was already started; it is not repeated")
        try: a = hub.propose("google_ads", "launch", spec, _user(ctx))
        except Exception as e:
            GE._effect_settle(key, "unknown", evidence={"error": type(e).__name__}); raise
        GE._put(ctx.gid, "ads:action", "ads", {"id": a["id"], "key": key, "platform": "google"})
        GE._effect_settle(key, "completed" if a["status"] == "awaiting" else "absent", ref=a["id"], evidence={"readback": f"google_ads action {a['status']}"})
    if not a or a["status"] == "failed":
        err = (a or {}).get("error"); why = (err.get("message") if isinstance(err, dict) else str(err or "")) or "the spend guard refused it"
        ctx.emit("blocker", f"Spend card: not queued, {why[:200]}. Nothing was created or spent.", "cardrefused")
        raise goals.Blocked({"blocked": why[:300], "action_id": (a or {}).get("id")}, "the launch card was refused: " + why[:200])
    ctx.emit("approval_requested", f"A spend-approval card is in your approval queue (Google Ads): {summ.get('daily_txt')}, most it could spend {summ.get('max_total_txt')}, ends {summ.get('end_txt')}. "
             "Approving it creates the campaign PAUSED; nothing spends until you approve a second card to switch it on.", "card", phase="waiting")
    return {"action_id": a["id"], "action_status": a["status"], "mode": a["mode"], "summary": summ, "platform": "google"}

def _g_follow(ctx, aid):
    from . import exec_hub as hub
    GE = _GE(); a = hub.public(aid) if aid else None
    if not a: raise goals.Blocked({"blocked": "no launch card"}, "there is no launch card to follow")
    st = a["status"]; dl = ctx.g.get("deadline") or ctx.g.get("expires")
    if st == "done":
        res = a.get("result") or {}
        camps = [{"campaign_id": res.get("campaign"), "status": res.get("status")}] if res.get("campaign") else []
        return {"action_id": aid, "action_status": "done", "launched": True, "decided_by": a.get("decided_by"), "auto": bool(a.get("auto")), "mode": a["mode"], "campaigns": camps,
                "platform": "google", "switch_on": res.get("switch_on"),
                "note": f"You approved the card; the campaign was created on Google Ads and is {res.get('status') or 'PAUSED'}. Nothing spends until you approve the separate card to switch it on."}
    if st in ("awaiting", "running") and not (st == "awaiting" and dl and GE.now() >= float(dl)):
        raise goals.Wait({"waiting": True, "needs": "your decision on the spend-approval card" if st == "awaiting" else "the launch to finish", "action_status": st}, GE.now() + 60)
    return {"action_id": aid, "action_status": st, "launched": False, "mode": a["mode"], "campaigns": [], "platform": "google",
            "note": f"The launch card is {st}: nothing was created and nothing was spent."}

def _ads_qrow(aid):
    if str(aid or "").startswith("ex_"):
        r = db.q("SELECT qid FROM ex_actions WHERE id=?", (aid,), one=True)
        return db.q("SELECT id, status FROM queue WHERE id=?", (r["qid"],), one=True) if r and r["qid"] else None
    r = db.q("SELECT qid FROM meta_actions WHERE id=?", (aid,), one=True)
    return db.q("SELECT id, status FROM queue WHERE id=?", (r["qid"],), one=True) if r and r["qid"] else None

def v_ads_card(ctx, out):
    f = []
    if out.get("action_status") not in ("awaiting", "approved", "running", "done"): f.append(f"launch action is {out.get('action_status')}")
    if out.get("action_status") == "awaiting":
        q = _ads_qrow(out.get("action_id"))
        if not q or q["status"] != "pending": f.append("no pending approval card for the launch")
    return {"ok": not f, "findings": f}

def h_ads_follow(ctx):
    from . import meta_ads as MA
    GE = _GE()
    aid = (GE._item(ctx.gid, "ads:action") or {}).get("id")
    if _platform(ctx) == "google": return _g_follow(ctx, aid)
    a = MA.public(aid) if aid else None
    if not a: raise goals.Blocked({"blocked": "no launch card"}, "there is no launch card to follow")
    st = a["status"]; dl = ctx.g.get("deadline") or ctx.g.get("expires")
    if st == "done":
        camps = [{"campaign_id": c.get("campaign_id"), "status": c.get("status")} for c in (MA.campaigns() or [])]
        return {"action_id": aid, "action_status": "done", "launched": True, "decided_by": a.get("decided_by"), "auto": bool(a.get("auto")), "mode": a["mode"], "campaigns": camps,
                "note": f"You approved the card; the launch ran ({a['mode'].upper()}) and {_pl.n(len(camps), 'campaign')} {_pl.verb(len(camps), 'was', 'were')} read back from the ad account."}
    if st in ("awaiting", "approved", "running") and not (st == "awaiting" and dl and GE.now() >= float(dl)):
        raise goals.Wait({"waiting": True, "needs": "your decision on the spend-approval card" if st == "awaiting" else "the launch to finish", "action_status": st}, GE.now() + 60)
    return {"action_id": aid, "action_status": st, "launched": False, "mode": a["mode"], "campaigns": [],
            "note": f"The launch card is {st}: nothing was launched and nothing was spent."}

def v_ads_follow(ctx, out):
    if out.get("launched") and not out.get("campaigns"): return {"ok": False, "findings": ["the launch reported done but no campaign could be read back"]}
    return {"ok": True, "findings": []}


# ------------------------------------------------------------------------------------------------------------------- follow-ups
def _qrows(ids):
    ids = [int(i) for i in ids or []]
    if not ids: return []
    return [dict(r) for r in db.q("SELECT id, status FROM queue WHERE id IN (%s)" % ",".join("?" * len(ids)), ids)]

def h_fu_leads(ctx):
    from . import lead_followups as LF, followup_cadence as FC
    n = len(LF.open_leads() or []); cad = list(FC.days())
    return {"open_leads": n, "cadence_days": cad, "note": f"{_pl.n(n, 'open lead')} on record; follow-up cadence is day {', '.join(str(d) for d in cad)} after first contact."}

def h_fu_sweep(ctx):
    from . import lead_followups as LF
    GE = _GE()
    try: nd = LF.days(str(ctx.intake.get("outcome") or ""))
    except Exception: nd = None
    r = LF.sweep(n_days=nd, now=GE.now(), owner=_member(ctx))
    prev = GE._item(ctx.gid, "fu:sweep") or {}
    ids = sorted(set(prev.get("queue_ids") or []) | set(r.get("queue_ids") or []))
    data = {"checked": r["checked"], "drafted": len(ids), "queue_ids": ids, "skipped": r.get("skipped") or {}, "held": r.get("held") or [], "n_days": nd}
    GE._put(ctx.gid, "fu:sweep", "followups", data)
    return {**data, "note": f"Checked {_pl.n(r['checked'], 'open lead')}: {_pl.n(len(ids), 'follow-up draft')} waiting for your approval, {len(data['held'])} held with a reason. Nothing was sent."}

def v_fu_sweep(ctx, out):
    bad = [r for r in _qrows(out.get("queue_ids")) if r["status"] in ("sent", "delivered")]
    return {"ok": not bad, "findings": [f"queue row {r['id']} is {r['status']}" for r in bad]}

def h_fu_readback(ctx):
    sw = _GE()._item(ctx.gid, "fu:sweep") or {}
    rows = _qrows(sw.get("queue_ids")); by = {}
    for r in rows: by[r["status"]] = by.get(r["status"], 0) + 1
    return {"rows": len(rows), "by_status": by, "sent": sum(v for k, v in by.items() if k in ("sent", "delivered")), "missing": len(sw.get("queue_ids") or []) - len(rows),
            "held": sw.get("held") or []}

def v_fu_readback(ctx, out):
    f = []
    if out.get("missing"): f.append(f"{_pl.n(out['missing'], 'drafted row')} could not be read back")
    return {"ok": not f, "findings": f}


# ------------------------------------------------------------------------------------------------------------------- onboarding roadmap
def h_ob_intake(ctx):
    from . import member_onboard as MO
    rm = MO.roadmap(_member(ctx)); miss = list(rm.get("missing") or [])
    return {"missing": miss, "answered": bool(MO.answers(_member(ctx))),
            "note": ("Your intake is complete." if not miss else f"{_pl.n(len(miss), 'required intake answer')} {_pl.verb(len(miss), 'is', 'are')} missing: {', '.join(miss)[:160]}. The roadmap is built from what is there.")}

def _roadmap_md(rm):
    out = ["# Onboarding roadmap", "", rm.get("note") or "", ""]
    for ph in rm.get("phases") or []:
        out.append(f"## {ph['title']} ({ph['status']}; owner: {ph['owner']})")
        if ph.get("blocked_reason"): out.append(f"BLOCKED: {ph['blocked_reason']}")
        out += [f"- {t}" for t in ph.get("tasks") or []]
        if ph.get("unknown"): out.append("Not given yet: " + ", ".join(ph["unknown"]))
        out.append("")
    return "\n".join(out)

def h_ob_roadmap(ctx):
    from . import member_onboard as MO
    GE = _GE()
    rm = MO.roadmap(_member(ctx)); h = GE._h(rm)
    GE._put(ctx.gid, "ob:roadmap", "roadmap", {"roadmap": rm, "hash": h})
    try: GE._write(ctx.gid, "roadmap.md", _roadmap_md(rm))
    except Exception: _sw.note("goal_jobs.h_ob_roadmap")
    bl = rm.get("blocked") or []
    return {"hash": h, "phases": [{"id": p["id"], "status": p["status"], "owner": p["owner"], "blocked_reason": p.get("blocked_reason")} for p in rm["phases"]],
            "first_phase": rm.get("first_phase"), "blocked": bl, "missing": rm.get("missing") or [],
            "note": f"Roadmap derived: {len(rm['phases'])} phases, first is '{rm.get('first_phase')}', {len(bl)} blocked with reasons. No dates are promised."}

def v_ob_roadmap(ctx, out):
    f = []
    if not out.get("phases"): f.append("no phases")
    f += [f"phase {p['id']} is blocked without a reason" for p in out.get("phases") or [] if p["status"] == "blocked" and not p.get("blocked_reason")]
    return {"ok": not f, "findings": f}

def h_ob_readback(ctx):
    GE = _GE()
    it = GE._item(ctx.gid, "ob:roadmap") or {}
    same = bool(it.get("roadmap")) and GE._h(it["roadmap"]) == it.get("hash") == ctx.prior("ob_roadmap").get("hash")
    return {"read_back": same, "hash": it.get("hash")}

def v_ob_readback(ctx, out): return {"ok": bool(out.get("read_back")), "findings": [] if out.get("read_back") else ["the saved roadmap does not match what was derived"]}


# ------------------------------------------------------------------------------------------------------------------- accountability
def h_acct_status(ctx):
    from . import member_journey as MJ
    m = _member(ctx)
    st = MJ.status(m); wk = MJ.weeks_view(m, 4); ng = MJ.nudge(m)
    weeks = [{"week": w.get("week"), "record": "no record" if "record" in w else "recorded", "has_numbers": "outreach" in w} for w in wk]
    return {"level": st.get("level"), "label": st.get("label"), "flags": st.get("flags") or [], "week": st.get("week"), "weeks": weeks, "nudge_due": bool(ng),
            "nudge_text": (ng or {}).get("text"), "note": f"This week: {st.get('label') or st.get('level')}. " + " ".join((st.get("flags") or [])[:2])}

def v_acct_status(ctx, out):
    bad = [w["week"] for w in out.get("weeks") or [] if w["record"] == "no record" and w["has_numbers"]]
    return {"ok": bool(out.get("level")) and not bad, "findings": [f"week {w} has no check-in but shows numbers" for w in bad] + ([] if out.get("level") else ["no status"])}

NUDGE_TITLE = "Weekly check-in: no record yet this week"

def h_acct_nudge(ctx):
    from . import action_safety as AS, notifications
    st = ctx.prior("acct_status"); m = _member(ctx)
    if not st.get("nudge_due"): return {"nudged": False, "needed": False, "emailed": False, "note": "You have checked in this week: no nudge needed."}
    first = AS.once(f"goal_acct_nudge:{m}:{st.get('week')}", "goal_engine")
    if first: notifications.add(m, NUDGE_TITLE, "#/checkin", kind="schedule", body=str(st.get("nudge_text") or "")[:400])
    return {"nudged": True, "needed": True, "new": bool(first), "in_app": True, "emailed": False, "week": st.get("week"),
            "note": "No check-in this week: one in-app nudge is on your bell. Nothing was emailed or texted."}

def v_acct_nudge(ctx, out):
    if not out.get("nudged"): return {"ok": True, "findings": []}
    from . import notifications
    ok = any(n.get("title") == NUDGE_TITLE for n in notifications.items(_member(ctx)))
    return {"ok": ok, "findings": [] if ok else ["the in-app nudge could not be read back"]}


# ------------------------------------------------------------------------------------------------------------------- fulfilment
def _client(ctx): return client_of(ctx.intake, ctx.dec)

def h_ful_plan(ctx):
    from . import fulfilment_state as FS
    c = _client(ctx); u = _user(ctx)
    rows = FS.tasks_for(c, u); created = False
    if not rows: rows = FS.plan_client(c, u); created = True
    src = sorted({t.get("source") or "member" for t in rows})
    return {"client": c, "tasks": len(rows), "created": created, "sources": src,
            "note": f"{_pl.n(len(rows), 'fulfilment task')} for {c}" + (" created from the default plan (labelled as an assumption, not a client result)." if created and "default" in src else " already on record.")}

def v_ful_plan(ctx, out):
    from . import fulfilment_state as FS
    n = len(FS.tasks_for(out.get("client"), _user(ctx)))
    return {"ok": n > 0 and n == out.get("tasks"), "findings": [] if n > 0 and n == out.get("tasks") else ["the planned tasks could not be read back"]}

def h_ful_order(ctx):
    from . import fulfilment_state as FS
    o = FS.execution_order(_client(ctx), _user(ctx))
    return {"order": [{k: x.get(k) for k in ("position", "key", "title", "state", "resource", "note")} for x in o["order"]], "constraints_source": o.get("constraints_source")}

def h_ful_state(ctx):
    from . import fulfilment_state as FS
    c = _client(ctx); u = _user(ctx)
    s = FS.summary(c, u); rows = FS.tasks_for(c, u)
    bad = [t["key"] for t in rows if t["state"] == "done" and FS.missing_evidence(t)]
    return {"client": c, "tasks": s["tasks"], "by_state": s["by_state"], "results": s["results"], "plan_only": s["plan_only"], "blocked": s["blocked"], "assumptions": s["assumptions"],
            "done_without_evidence": bad, "label": s["label"], "note": f"{c}: {s['label']}."}

def v_ful_state(ctx, out):
    bad = out.get("done_without_evidence") or []
    return {"ok": not bad, "findings": [f"task {k} is done without its artifact and read-back" for k in bad]}


# ------------------------------------------------------------------------------------------------------------------- reporting
def h_rep_numbers(ctx):
    from . import weekly_report as WR
    nums = WR.numbers(_member(ctx), _GE().now())
    from . import member_face
    nr = [member_face.presentation(x["name"]) for x in nums if x["value"] == WR.NO_RECORD]
    return {"numbers": len(nums), "no_record": nr, "unsourced": [x["name"] for x in nums if not x.get("source")],
            "note": f"{_pl.n(len(nums), 'number')} read from your workspace; {len(nr)} have no record this week (shown as 'no record', not 0)."}

def v_rep_numbers(ctx, out):
    f = [f"{n} has no source" for n in out.get("unsourced") or []]
    if not out.get("numbers"): f.append("no numbers")
    return {"ok": not f, "findings": f}

def h_rep_deliver(ctx):
    from . import weekly_report as WR
    GE = _GE(); m = _member(ctx)
    r = WR.deliver({"username": m}, GE.now()); reused = False
    did, qid = r.get("deliverable_id"), r.get("queue_id")
    if not did:
        row = db.q("SELECT id FROM deliverables WHERE owner=? AND skill='report' ORDER BY id DESC LIMIT 1", (m,), one=True)
        did = row["id"] if row else None; reused = bool(did)
    if not did: raise goals.Blocked({"blocked": "the report was not saved", "skipped": r.get("skipped")}, "the weekly report could not be saved or found")
    GE._put(ctx.gid, "rep:deliver", "report", {"deliverable_id": did, "queue_id": qid, "reused": reused})
    return {"deliverable_id": did, "queue_id": qid, "reused": reused,
            "note": ("This week's report already existed; using it." if reused else "Weekly report saved to Deliverables.") + (" An email copy is waiting in your approval queue (not sent)." if qid else "")}

def h_rep_readback(ctx):
    it = _GE()._item(ctx.gid, "rep:deliver") or {}
    row = db.q("SELECT id, meta FROM deliverables WHERE id=?", (it.get("deliverable_id"),), one=True)
    try: meta = json.loads(row["meta"] or "{}") if row else {}
    except Exception: meta = {}
    nums = meta.get("numbers") or []
    q = db.q("SELECT status FROM queue WHERE id=?", (it["queue_id"],), one=True) if it.get("queue_id") else None
    return {"saved": bool(row), "numbers": len(nums), "sourced": bool(nums) and all(n.get("source") for n in nums), "email_copy": (q["status"] if q else "none"),
            "sent": 1 if q and q["status"] in ("sent", "delivered") else 0}

def v_rep_readback(ctx, out):
    f = []
    if not out.get("saved"): f.append("the report deliverable could not be read back")
    if not out.get("sourced"): f.append("a number in the saved report has no source")
    return {"ok": not f, "findings": f}


HANDLERS = {k[2:]: v for k, v in list(globals().items()) if k.startswith("h_") and callable(v)}
VERIFY = {k[2:]: v for k, v in list(globals().items()) if k.startswith("v_") and callable(v)}
# (side effects, idempotent) for goals.TOOL_META. Every write here is an internal record guarded by its own once/read-back (the launch
# card by the effect ledger + the stored action id; follow-up drafts by lead_followups' own "one waiting follow-up per lead" rule).
META = {"ads_account": (False, True), "ads_make": (True, True), "ads_creatives": (False, True), "ads_spec": (False, True), "ads_card": (True, True), "ads_follow": (False, True),
        "fu_leads": (False, True), "fu_sweep": (True, True), "fu_readback": (False, True), "ob_intake": (False, True), "ob_roadmap": (False, True),
        "ob_readback": (False, True), "acct_status": (False, True), "acct_nudge": (True, True), "ful_plan": (True, True), "ful_order": (False, True),
        "ful_state": (False, True), "rep_numbers": (False, True), "rep_deliver": (True, True), "rep_readback": (False, True)}


# ------------------------------------------------------------------------------------------------------------------- evaluation
def evaluate(outcome, plan, st, out):
    """-> (criteria results, counts, remaining obligations). st: step kind -> status; out: step kind -> output. A criterion is met only
    from a step that is done AND passed its own verification; anything else is False with the reason as evidence."""
    def ok(k): return st.get(k) == "done" and (out.get(k) or {}).get("verification", {}).get("ok", False)
    o = lambda k: out.get(k) or {}
    res, counts, todo = [], {}, []
    def R(cid, met, ev):
        c = next(c for c in plan["success_criteria"] if c["id"] == cid)
        res.append({"id": cid, "text": c["text"], "met": bool(met), "evidence": ev})
    if outcome == "ads_launch":
        f = o("ads_follow"); s = o("ads_spec").get("summary") or {}
        counts = {"creatives": o("ads_creatives").get("creatives", 0), "campaigns_read_back": len(f.get("campaigns") or []), "launched": bool(f.get("launched")), "mode": o("ads_account").get("mode")}
        R("d_spec", ok("ads_spec"), f"spec {st.get('ads_spec')}" + (f": {s.get('daily_txt')}, max {s.get('max_total_txt')}, ends {s.get('end_txt')}" if s else ""))
        R("d_card", ok("ads_card"), f"card {st.get('ads_card')}" + (f" (action {o('ads_card').get('action_id')})" if o("ads_card").get("action_id") else ""))
        R("d_tap", ok("ads_follow") and f.get("launched") and f.get("decided_by") and not f.get("auto"),
          (f"approved by {f.get('decided_by')}" if f.get("launched") else f"not launched (card {f.get('action_status') or 'never queued'})"))
        R("d_readback", ok("ads_follow") and f.get("launched") and f.get("campaigns"), f"{_pl.n(len(f.get('campaigns') or []), 'campaign')} read back")
        if not ok("ads_creatives"): todo.append("next step: have me make the ads (say 'make me ads' in chat), then ask for a fresh plan so this job picks them up")
        elif not f.get("launched"): todo.append("no ad was launched and nothing was spent" + ("" if st.get("ads_card") != "done" else ": the launch card was not approved"))
        else: todo.append("watch the first results; pausing or changing budget is its own approval card")
    elif outcome == "followup_lifecycle":
        sw = o("fu_sweep"); rb = o("fu_readback"); sk = sw.get("skipped") or {}
        counts = {"open_leads": o("fu_leads").get("open_leads", 0), "checked": sw.get("checked", 0), "drafted": sw.get("drafted", 0), "held": len(sw.get("held") or []), "skipped": sk, "sent": rb.get("sent", 0)}
        R("d_leads", ok("fu_leads") and counts["open_leads"] > 0, f"{_pl.n(counts['open_leads'], 'open lead')} on record")
        new = len(set(sw.get("queue_ids") or []))
        R("d_accounted", ok("fu_sweep") and counts["checked"] > 0, f"checked {counts['checked']}: {new} drafted, skipped/held {json.dumps(sk, sort_keys=True)}")
        pend = (rb.get("by_status") or {})
        R("d_pending", ok("fu_readback") and rb.get("sent", 1) == 0, f"read back {_pl.n(rb.get('rows', 0), 'draft')}: {json.dumps(pend, sort_keys=True)}; sent {rb.get('sent', 0)}")
        if counts["open_leads"] == 0: todo.append("no open leads are on record, so there was nothing to follow up")
        if counts["drafted"]: todo.append(f"approve or edit {_pl.n(counts['drafted'], 'follow-up draft')} in your approval queue")
        if counts["held"]: todo.append(f"{_pl.n(counts['held'], 'lead')} {_pl.verb(counts['held'], 'was', 'were')} held: " + ", ".join(sorted({str(h.get('reason')) for h in sw.get('held') or []}))[:160])
    elif outcome == "onboarding_roadmap":
        r = o("ob_roadmap"); miss = r.get("missing") if "missing" in r else o("ob_intake").get("missing")
        counts = {"phases": len(r.get("phases") or []), "blocked": len(r.get("blocked") or []), "missing_intake": len(miss or [])}
        R("d_roadmap", ok("ob_roadmap") and ok("ob_readback"), f"roadmap {st.get('ob_roadmap')}, read-back {st.get('ob_readback')}")
        R("d_intake", ok("ob_intake") and not miss, "intake complete" if not miss else "missing: " + ", ".join(miss or [])[:200])
        R("d_blocked", ok("ob_roadmap"), f"{_pl.n(counts['blocked'], 'blocked phase')}, each with its reason")
        if miss: todo.append("finish the intake: " + ", ".join(miss)[:200])
        todo += [f"unblock '{b['phase']}': {b['reason']}"[:200] for b in (r.get("blocked") or [])[:3]]
        if r.get("first_phase"): todo.append(f"start the first phase: {r['first_phase']}")
    elif outcome == "accountability":
        s = o("acct_status"); n = o("acct_nudge")
        counts = {"level": s.get("level"), "week": s.get("week"), "nudged": bool(n.get("nudged"))}
        R("d_status", ok("acct_status"), f"status: {s.get('label') or s.get('level')}")
        R("d_no_record", ok("acct_status"), "weeks with no check-in read 'no record'")
        R("d_nudge", ok("acct_nudge"), "one in-app nudge, nothing emailed" if n.get("nudged") else "checked in this week: no nudge needed")
        R("d_checked_in", ok("acct_status") and s.get("level") not in (None, "no_record"), "this week's check-in is recorded" if s.get("level") not in (None, "no_record") else "no check-in recorded this week")
        if s.get("level") in (None, "no_record"): todo.append("log this week's check-in (zeros are fine)")
        todo += [str(x)[:160] for x in (s.get("flags") or [])[:2] if s.get("level") not in (None, "no_record")]
    elif outcome == "fulfilment":
        s = o("ful_state"); by = s.get("by_state") or {}
        counts = {"client": s.get("client") or o("ful_plan").get("client"), "tasks": s.get("tasks", 0), "by_state": by}
        R("d_planned", ok("ful_plan") and ok("ful_order"), f"{_pl.n(o('ful_plan').get('tasks', 0), 'task')}, order {st.get('ful_order')}")
        R("d_done_rule", ok("ful_state"), "no task is done without evidence" if ok("ful_state") else "state check " + str(st.get("ful_state")))
        R("d_all_done", ok("ful_state") and s.get("tasks", 0) > 0 and by.get("done", 0) == s.get("tasks"), s.get("label") or "no state read")
        if s.get("plan_only"): todo.append(f"{_pl.n(len(s['plan_only']), 'task')} {_pl.verb(len(s['plan_only']), 'is', 'are')} still plan: each needs its output artifact and a read-back before it can be done")
        todo += [f"unblock {b['key']}: {b['reason']}"[:200] for b in (s.get("blocked") or [])[:3]]
        if s.get("assumptions"): todo.append("the default plan is an assumption: replace it with this client's real tasks when you have them")
    else:
        d = o("rep_deliver"); rb = o("rep_readback"); n = o("rep_numbers")
        counts = {"numbers": n.get("numbers", 0), "no_record": len(n.get("no_record") or []), "deliverable_id": d.get("deliverable_id"), "email_copy": rb.get("email_copy")}
        R("d_saved", ok("rep_deliver") and ok("rep_readback"), f"deliverable {d.get('deliverable_id')} read back" if rb.get("saved") else "not saved")
        R("d_provenance", ok("rep_numbers") and ok("rep_readback"), f"{_pl.n(n.get('numbers', 0), 'number')}, all sourced; {len(n.get('no_record') or [])} read 'no record'")
        R("d_no_send", ok("rep_readback") and rb.get("sent", 1) == 0, f"email copy: {rb.get('email_copy') or 'none'}; sent 0")
        if rb.get("email_copy") == "pending": todo.append("approve the email copy only if you want it emailed; the report is already in Deliverables")
        if n.get("no_record"): todo.append("log your weekly check-in so these have a record next time: " + ", ".join(n["no_record"])[:160])
    return res, counts, todo


# ------------------------------------------------------------------------------------------------------------------- knowledge citations
# What each step kind is about, as a search over the method pack. A step is cited from the lessons / SOPs that teach that part of the job.
TOPICS = {
    "inspect": "know your numbers offer audience and assets before you build anything",
    "qualify_design": "qualify leads before the call qualification questions application",
    "crm_mapping": "crm pipeline lead tracking fields application form",
    "crm_field": "crm pipeline lead tracking fields",
    "build_flow": "automation follow up sequence after application before the call",
    "validate_flow": "test the funnel end to end before sending traffic",
    "prepare_slots": "booking calendar availability book the call show rate",
    "await_go_live": "launch checklist review before going live",
    "follow_updates": "follow up with leads confirm the call reduce no shows",
    "browser_fallback": "crm pipeline lead tracking manual process",
    "inventory": "webinar assets checklist registration page deck replay",
    "schedule": "webinar date and time when to run the webinar",
    "build_event": "webinar structure run of show presentation",
    "build_pages": "webinar registration page confirmation page",
    "validate_artifacts": "test the funnel end to end before sending traffic",
    "replay": "webinar replay follow up after the webinar",
    "entitlements": "offer price deposit payment plan refund",
    "lifecycle": "webinar reminder emails show up rate sequence",
    "polish_copy": "copywriting headline hook",
    "publish_request": "launch checklist review before going live",
    "evaluate": "bottleneck analysis which metric to fix first review your numbers",
    "ads_account": "ad account setup business manager pixel",
    "ads_creatives": "ad creative hook testing creatives",
    "ads_make": "ad creative hook testing creatives",
    "ads_spec": "ad set budget testing structure one ad per ad set daily budget",
    "ads_card": "ad spend budget how much to spend testing",
    "ads_follow": "launching ads reading results when to kill an ad cost per lead",
    "fu_leads": "leads who have not replied pipeline follow up",
    "fu_sweep": "follow up message give value leads who have not replied",
    "fu_readback": "follow up cadence how many follow ups",
    "ob_intake": "client onboarding intake form expectations",
    "ob_roadmap": "client onboarding roadmap launch phases first week",
    "ob_readback": "client onboarding expectations timeline",
    "acct_status": "accountability weekly check in daily revenue driven actions",
    "acct_nudge": "consistency accountability missed week restart",
    "ful_plan": "fulfilment client delivery sop tasks",
    "ful_order": "sop order of operations launch process dependencies",
    "ful_state": "client results delivery quality check",
    "rep_numbers": "kpis tracking numbers weekly metrics",
    "rep_deliver": "weekly report client reporting kpis",
    "rep_readback": "reporting numbers accuracy tracking",
}
FALLBACK_TOPIC = "bottleneck analysis track your numbers and fix one metric at a time"
ARTIFACT_REF = re.compile(r"^(?:flw|ge|ft|evt|wb|ma|q)_[0-9a-z]+$", re.I)
_CITES: dict = {}
_DIAG: dict = {"errors": [], "searched": 0, "unlicensed": 0}   # what the citation searches of the current attach_citations() call ran into

def _diag_reset():
    _DIAG.clear(); _DIAG.update(errors=[], searched=0, unlicensed=0)

def _licensed_roots():
    from . import library_licences
    return tuple(str(x or "").replace("\\", "/") for x in library_licences.roots())

def pack():
    """(index, info) for the knowledge pack this process answers from. Never builds an index: with no pack it returns (None, why)."""
    from . import index, config, kbstore
    ix = index._INDEX
    import os
    pin = os.environ.get("OPERATOR_KB_PACK_PATH")
    if pin and getattr(ix, "pinned_from", None) != pin:   # item 14: a named pack is opened as it is, or the plan says why it could not be
        try: ix = index._pinned_index(pin)
        except Exception as e: return None, {"status": "unavailable", "why": f"the pinned knowledge pack could not be opened ({type(e).__name__}: {str(e)[:160]})"}
    if ix is None:
        try:
            if not any(config.DATA_DIR.glob("kbpack_*/meta.json")): return None, {"status": "unavailable", "why": "no knowledge pack on this machine"}
            # the method pack is the OWNER's index (as index.course_index does): its signature is read with no workspace bound, because
            # inside a member workspace the document list is that member's own uploads
            from pathlib import Path
            from . import tenancy
            tok = tenancy._CUR.set(None); dtok = db.bind(Path(db.DB))
            try:
                sig = index.signature()
                if not kbstore.exists(config.DATA_DIR, sig): return None, {"status": "unavailable", "why": f"no pack is built for the current knowledge signature ({sig})"}
                ix = index._owner_index(False)   # opens the existing pack (memory-mapped, read-only); never builds one here
            finally: db.unbind(dtok); tenancy._CUR.reset(tok)
        except Exception as e:
            return None, {"status": "unavailable", "why": f"knowledge index unreadable ({type(e).__name__})"}
    sig = getattr(ix, "sig", None); n = getattr(ix, "N", None)
    if n is None:
        try: n = len(ix.chunks)
        except Exception: n = None
    full = isinstance(sig, str) and bool(sig)
    info = {"status": "ok", "pack": f"kbpack_{sig}" if full else "kbpack_legacy", "sig": sig if full else pack_fingerprint(ix),
            "scope": "full" if full else "course_only", "chunks": int(n) if n is not None else None}
    if getattr(ix, "pinned_from", None): info["pinned"] = True   # opened as-is from OPERATOR_KB_PACK_PATH, not chosen by this box's signature
    if not full:   # said on the plan, never implied: this process answers from the course-only index, not the full knowledge pack
        info["scope_note"] = ("course-only index (kbpack_legacy): the wider knowledge library is not switched on for this data directory, so these ids "
                              "resolve in this index and not in a full kbpack_<signature>")
    return ix, info

def pack_fingerprint(ix):
    """A signature for an index that was built without one (the course-only 'legacy' index): 'legacy-' + sha1 of its chunk ids, in order.
    Two machines with the same course chunks get the same value; a plan can then always name the exact pack its ids come from."""
    fp = getattr(ix, "_ge_fingerprint", None)
    if fp: return fp
    import hashlib
    from . import index
    h = hashlib.sha1()
    for x in index.column(ix, "id"): h.update(str(x).encode() + b"|")
    fp = "legacy-" + h.hexdigest()[:12]
    try: ix._ge_fingerprint = fp
    except Exception: _sw.note("goal_jobs.pack_fingerprint")
    return fp

def has_chunk(ix, chunk_id):
    """True when chunk_id is a row of THIS index (looked up through its document, no full scan, no id set held in memory)."""
    from . import index
    cid = str(chunk_id or ""); doc = cid.split("#")[0]
    if not doc or "#" not in cid: return False
    try: return any(str(getattr(c, "id", "")) == cid for c in index.chunks_of(ix, doc))
    except Exception: _sw.note("goal_jobs.has_chunk"); return False

def cites_for(ix, query, k=2):
    """Up to k chunk references for one step topic: licensed sources only, screened, not garbled, one per document."""
    key = (id(ix), getattr(ix, "sig", None), query, k)
    if key in _CITES: return [dict(c) for c in _CITES[key]]
    from . import config, guardrails, library_licences as LL
    _n = lambda x: str(x or "").replace("\\", "/")
    roots = _licensed_roots(); sop = _n(config.SOPS_DIR); out, docs = [], set()
    # R3: licensed by absolute prefix here OR by the same store-relative path (after views/<view>/) when the pack was built under another
    # root. A failed search is recorded and reported on the plan (knowledge.errors), never swallowed into "no citations".
    failed = False
    try:
        found = list(ix.search(query, k=60))
        hits = [h for h in found if LL.allowed(getattr(h["chunk"], "path", ""), roots)]
        _DIAG["searched"] += len(found); _DIAG["unlicensed"] += len(found) - len(hits)
        if found and not hits and not _DIAG.get("sample_path"): _DIAG["sample_path"] = _n(getattr(found[0]["chunk"], "path", ""))[-120:]
        hits, _ = guardrails.screen_results(hits)
    except Exception as e:
        hits = []; failed = True
        msg = f"{type(e).__name__}: {str(e)[:160]}"
        if msg not in _DIAG["errors"]: _DIAG["errors"].append(msg)
        __import__("logging").getLogger("operator_ai.goal_jobs").warning("citation search failed for %r: %s", query, msg)
    for h in hits:
        c = h["chunk"]
        if getattr(c, "quality", "ok") == "garbled" or c.doc_id in docs or not getattr(c, "id", None): continue
        docs.add(c.doc_id)
        try:
            from . import member_method as MM, attribution as AT
            title = MM.neutral_title(MM._clean(getattr(c, "title", "") or "")) or "Programme lesson"
            origin = AT.origin_of(str(c.path), c.doc_id, getattr(c, "title", ""), "", "")
        except Exception: title, origin = "Programme lesson", "programme"
        is_sop = _n(c.path).startswith(sop) or str(LL.store_rel(c.path) or "").startswith("sops/")
        out.append({"chunk_id": str(c.id), "doc_id": str(c.doc_id), "title": title, "kind": "SOP" if is_sop else "lesson",
                    "source": "programme" if origin == "programme" else "library", "lines": f"{getattr(c, 'line_start', '')}-{getattr(c, 'line_end', '')}"})
        if len(out) >= k: break
    if failed: return out   # never cache a failure as "this topic has no passages"
    _CITES[key] = [dict(c) for c in out]
    if len(_CITES) > 400: _CITES.pop(next(iter(_CITES)))
    return out

def attach_citations(steps_):
    """Put `cites` on every step and return the plan's knowledge record. Honest when there is no pack: status says so, cites stay []."""
    ix, info = pack()
    _diag_reset()
    for s in steps_:
        # the step's own topic first; when no licensed passage matches it, the step's label, then the general method of working from numbers
        s["cites"] = (cites_for(ix, TOPICS.get(s["kind"]) or s["label"]) or cites_for(ix, s["label"]) or cites_for(ix, FALLBACK_TOPIC)) if ix is not None else []
    if ix is not None:
        # each id is looked up again in the index that is open in THIS process; one that is not a row of it is dropped, never shown
        dropped = []
        for s in steps_:
            keep = [c for c in s["cites"] if has_chunk(ix, c["chunk_id"])]
            dropped += [c["chunk_id"] for c in s["cites"] if c not in keep]; s["cites"] = keep
        n = sum(1 for s in steps_ if s["cites"])
        info = {**info, "status": "ok" if n == len(steps_) else "partial", "steps_cited": n, "steps": len(steps_),
                "cites": sum(len(s["cites"]) for s in steps_), "cites_resolved_in": info["pack"], "cites_dropped": len(dropped),
                "note": f"each step cites the method passages it follows, by chunk id in {info['pack']} (signature {info['sig']}; licensed sources only)"}
        # R3: why a plan has no (or too few) citations is said on the plan, not hidden
        if _DIAG["errors"]:
            info["errors"] = list(_DIAG["errors"])[:5]
            info["note"] = f"the citation search failed ({info['errors'][0]}); steps without a citation are uncited, not grounded. " + info["note"]
        if not info["cites"] and not _DIAG["errors"]:
            if not _licensed_roots(): why = "every licensed source is switched off"
            elif _DIAG["searched"] and _DIAG["unlicensed"] == _DIAG["searched"]:
                why = (f"{_pl.n(_DIAG['searched'], 'passage')} matched but none is under a licensed source path "
                       f"(a pack path looks like '...{_DIAG.get('sample_path', '')}'; licensed paths are matched after 'views/<view>/')")
            else: why = "no passage in this pack matched the step topics"
            info["why_uncited"] = why; info["note"] = f"no method citations: {why}. The plan is not grounded in the pack."
    else:
        info = {**info, "steps_cited": 0, "steps": len(steps_), "note": "no method citations: " + info["why"] + ". The plan is not grounded in the course pack on this machine."}
    return info

def pack_ids(ix):
    from . import index
    return {str(x) for x in index.column(ix, "id")}

def verify_citations(plan, has_id):
    """Problems with a plan's citations ([] = every step cites at least one chunk id that resolves). has_id(chunk_id) -> bool looks the id
    up in the pack. An artifact ref (flw_..., ge_...) is not a citation: a step with only those fails."""
    out = []
    for s in plan.get("steps") or []:
        cs = [c for c in (s.get("cites") or []) if isinstance(c, dict)]
        ids = [str(c.get("chunk_id") or "") for c in cs]
        real = [i for i in ids if i and not ARTIFACT_REF.match(i)]
        if not ids: out.append(f"{s['id']}: no citation")
        elif not real: out.append(f"{s['id']}: only artifact refs ({', '.join(ids)[:80]})")
        out += [f"{s['id']}: {i} is not in the pack" for i in real if not has_id(i)]
    return out
