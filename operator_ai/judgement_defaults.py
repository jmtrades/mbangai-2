"""CLAUDE_JUNIOR_ITEMS_d108d5db JI-05 (NJ-AP-10): the Autopilot rules the training does not cover, as DATA with a proposed default.
PENDING JUNIOR'S APPROVAL: these are the defaults, not approved values. Read them only through judgement.get(rule_id).

Each row: id, plain wording (what the owner sees; members never see ids), default value (a dict), locked (a hard limit: never editable),
and fields (name, label, kind, bounds) used to validate an owner edit."""

RULES = [
    {"id": "vsl.j.thresholds", "wording": "A video sales letter needs at least this play rate and average watch to count as working",
     "value": {"play_rate_min": 50, "avg_watch_min": 25},
     "fields": [("play_rate_min", "Minimum play rate (%)", "number", 1, 100), ("avg_watch_min", "Minimum average watch (%)", "number", 1, 100)]},
    {"id": "funnel.j.min_sample", "wording": "Visitors a page needs before I judge it (more when opt-ins are very low)",
     "value": {"visitors": 100, "low_optin_visitors": 200, "low_optin_below_pct": 2},
     "fields": [("visitors", "Visitors", "number", 20, 5000), ("low_optin_visitors", "Visitors when opt-ins are low", "number", 20, 10000),
                ("low_optin_below_pct", "Low opt-in means below (%)", "number", 0.1, 50)]},
    {"id": "outreach.j.call_script_human", "wording": "Calls are always dialled by a person from my script; Autopilot never places calls",
     "value": {"on": True}, "locked": True, "fields": []},
    {"id": "outreach.j.dm_caps", "wording": "Most direct messages per account per day (halved for accounts under the age below; stop on any platform warning)",
     "value": {"instagram": 30, "facebook": 30, "linkedin": 20, "x": 20, "new_account_days": 30, "new_account_factor": 0.5, "stop_on_warning": True},
     "fields": [("instagram", "Instagram", "number", 0, 100), ("facebook", "Facebook", "number", 0, 100), ("linkedin", "LinkedIn", "number", 0, 100),
                ("x", "X", "number", 0, 100), ("new_account_days", "New account means under (days)", "number", 0, 365),
                ("new_account_factor", "New account multiplier", "number", 0, 1), ("stop_on_warning", "Stop on any platform warning", "bool", None, None)]},
    {"id": "email.j.stop_rates", "wording": "Stop sending email when complaints or bounces go above these rates",
     "value": {"spam_pct": 0.1, "bounce_pct": 5},
     "fields": [("spam_pct", "Spam complaints above (%)", "number", 0.01, 1), ("bounce_pct", "Bounces above (%)", "number", 1, 10)]},
    {"id": "sms.j.quiet_hours", "wording": "No texts between these times, in the recipient's local time",
     "value": {"start": "21:00", "end": "08:00"},
     "fields": [("start", "Quiet from", "time", None, None), ("end", "Quiet until", "time", None, None)]},
    {"id": "crm.j.idempotent_tags", "wording": "Tagging a contact twice never adds a second tag", "value": {"on": True}, "locked": True, "fields": []},
    {"id": "crm.j.no_delete", "wording": "Autopilot never deletes a contact or deal in your CRM", "value": {"on": True}, "locked": True, "fields": []},
    {"id": "crm.j.stages", "wording": "Pipeline stages and temperature tags (mapped onto your own stages where you have them)",
     "value": {"stages": ["New", "Contacted", "Booked", "Showed", "Offer made", "Won/Lost"], "tags": ["warm", "lukewarm", "cold"], "map_existing": True},
     "fields": [("stages", "Stages", "list", 2, 12), ("tags", "Tags", "list", 1, 6), ("map_existing", "Map to my existing stages", "bool", None, None)]},
    {"id": "crm.j.stale_7d", "wording": "A deal with no activity for this many days is flagged as going cold",
     "value": {"days": 7}, "fields": [("days", "Days", "number", 1, 60)]},
    {"id": "acct.j.daily_checkin", "wording": "Daily accountability check-in time (member's local time)",
     "value": {"time": "08:30", "days": "weekdays"},
     "fields": [("time", "Time", "time", None, None), ("days", "Days", "enum", ["weekdays", "every day"], None)]},
    {"id": "acct.j.member_owns", "wording": "The member owns their targets; Autopilot reminds, it never changes them", "value": {"on": True}, "locked": True, "fields": []},
    {"id": "acct.j.miss_twice", "wording": "Missed check-ins in a row before I raise it with you",
     "value": {"misses": 2}, "fields": [("misses", "Misses", "number", 1, 10)]},
    {"id": "acct.j.streak", "wording": "Show a check-in streak", "value": {"on": True}, "fields": [("on", "On", "bool", None, None)]},
    {"id": "ap.j.budget_readback_tolerance", "wording": "How far a budget read back from the ad account may differ from what I set before I stop and ask",
     "value": {"pct": 20}, "fields": [("pct", "Tolerance (%)", "number", 5, 50)]},
    {"id": "ap.j.max_step_default", "wording": "Largest single budget step when scaling a winner",
     "value": {"pct": 20}, "fields": [("pct", "Step (%)", "number", 10, 30)]},
    {"id": "ap.j.pause_standing", "wording": "Pausing a losing ad needs no approval (it only stops spend)",
     "value": {"on": True}, "fields": [("on", "On", "bool", None, None)]},
    {"id": "ap.j.retry", "wording": "Retries when a platform call fails with a server error or rate limit",
     "value": {"retries": 3, "backoff": True, "only": "5xx/429"},
     "fields": [("retries", "Retries", "number", 0, 5), ("backoff", "Wait longer each time", "bool", None, None)]},
    {"id": "ap.j.spike", "wording": "A day's spend above this multiple of the daily budget is a spike: I stop and ask",
     "value": {"x": 1.5}, "fields": [("x", "Multiple of the daily budget", "number", 1.1, 3.0)]},
    {"id": "ads.g.spend_no_conv_rule", "wording": "Pause an ad that spends this multiple of your target cost per acquisition with no conversions",
     "value": {"x_target_cpa": 1.5, "conversions": 0}, "fields": [("x_target_cpa", "Multiple of target cost", "number", 1.0, 5.0)]},
]

BY_ID = {r["id"]: r for r in RULES}
NOTE = ("The limits Autopilot works within. These are the starting values; change any of them within the range allowed. "
        "Hard limits can't be changed.")   # QA audit D10: what the owner of a workspace reads, in plain words
MIN_QUIET_HOURS = 8
