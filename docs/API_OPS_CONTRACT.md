# API ops contract (`operator_ai/api_ops.py`)

Backend contract for the routes that connect the previously standalone build modules to authorised HTTP routes, chat tools,
persistence and a worker. Build UI screens against this document. Source of truth: `operator_ai/api_ops.py` (routes),
`operator_ai/ops_features.py` (service layer), `operator_ai/ops_store.py` (persistence), `operator_ai/chat_ops_tools.py`
(chat tools), `operator_ai/ops_worker.py` (periodic work). Tests: `tests/test_api_ops.py`.

## Conventions (all routes)

- Prefix: `/api/ops`. Auth: the normal session cookie (`opai_session`) or `x-session` header. Signed out: `401`.
- Roles (set in `auth.ACCESS` by `api_ops.py`):

  | feature | roles | used for |
  |---|---|---|
  | `ops_owner` | owner | money, hiring, rev-share admin, ecommerce, experiments, migration, community, worker tick, grok parity, report export, lifecycle enrol/cancel, lead-magnet delivery approval |
  | `ops_lead` | owner, coach | reporting, retention evidence, team cadence, fulfilment state, lifecycle plans, cohort economics, refund export |
  | `ops_member` | owner, coach, setter, closer, student | the caller's OWN data (practice plan, thinking time, positioning, creative brief, cold pitch, referrals, content, lead magnets, profile funnel, local SEO, book funnel, challenge, SOP ledger, refunds) |

- Wrong role: `403 {"detail": "Role 'coach' can't use ops_owner"}`.
- Scoping: every read and write is bound to the signed-in workspace (separate database per member workspace, plus a tenant key on every
  `ops_records` row). A record id from another workspace is `404 {"detail": "Not found"}`. Member-scoped records (marked **own** below)
  are `404` for every other user, including the workspace owner (practice plan, thinking sessions, positioning, creative briefs, cold
  pitches, content calendars, referrals, lead-magnet captures, profile-funnel observations, local SEO plans of other members).
- Bodies: must be a JSON object (empty body = `{}`). A list, a scalar or invalid JSON is `400 {"detail": "Body must be a JSON object"}`.
  A field of the wrong type or a module refusal is `400 {"detail": "<plain reason>"}`. An illegal state transition (refunds, fulfilment)
  is `409`. Never `422`, never `500` for input shape.
- Stored records come back in one shape (`Record`):
  `{"id": "rev_9f1c...", "kind": "rev_share_agreement", "member": "boss", "ref": "Acme", "status": "draft", "data": {...}, "version": 1, "created": 1794000000.0, "updated": 1794000000.0}`.
  Lists: `{"items": [Record, ...]}` (newest first).
- Outgoing steps: never executed here. They return a `Gate` object and create ONE approval-queue item (`queue` table, status `pending`, or
  `blocked_guardrail` when the guardrail flags it) that a person decides in the existing approval queue (the same queue `exec_hub` gates
  through):
  `{"queue_id": 42, "status": "pending", "executed": false, "delivered": false, "note": "Waiting in the approval queue. ..."}`.
  The reporting export instead goes through `exec_hub.propose("sheets", "report", ...)` and returns the hub's action (`status: "awaiting"`
  = waiting for the owner's tap; `"failed"` with a setup message when Sheets is not connected and practice is off).
- Member workspaces: `/api/ops` is added to `app.CLIENT_ALLOW` (and `/api/ops/errors` to `CLIENT_DENY`) by `api_ops` at import; see
  "app.py patch" below to make that static.

---

## 1. Rev share (Package 16, `rev_share.py`) - `ops_owner`

| method | path | request | response |
|---|---|---|---|
| GET | `/rev-share/agreements` | - | `{"items": [Record]}` |
| POST | `/rev-share/agreements` | `{"client": str*, "percentage": num, "retainer": num, "basis": "gross"\|"net", "net_definition": str, "attributable_revenue": str, "attribution_window_days": int, "regulated_sector": bool, "regulated_note": str, "currency": str, "milestones": [{"name","amount","evidence"}], "deposit_conditions": [], "guarantee_conditions": []}` | `Record` kind `rev_share_agreement`, `data = {"client", "versions": [Terms]}`, status `draft` |
| GET | `/rev-share/agreements/{aid}` | - | `Record` |
| POST | `/rev-share/agreements/{aid}/versions` | `{"changes": {<any term field>}}` | `Record` with a new version appended (`supersedes` = previous, status back to `draft`) |
| POST | `/rev-share/agreements/{aid}/approve` | - | `Record` status `owner_approved` (current version only) |
| POST | `/rev-share/agreements/{aid}/statements` | `{"period_data": {"period": "YYYY-MM", "receipts": [{"id","amount","date","attributed_at","attribution"}], "refunds": [...], "net_deductions": {}, "payments_received": [num], "milestones_achieved": {}}}` | `Record` kind `rev_share_statement`, `data` = statement (`fee_total`, `total_due`, `balance_due`, `held`, `contract_questions`, `executed: false`, `terms_version`, `terms_status`, `warning` when terms are a draft) |
| GET | `/rev-share/statements?agreement={aid}` | - | `{"items": [Record]}` |
| POST | `/rev-share/statements/{sid}/invoice` | - | `Gate` (400 unless the statement's terms were owner-approved and something is due; 400 when already queued) |
| POST | `/rev-share/audience-fit` | `{"ticket": num, "audience_relationship": str, "case_studies": int, "offer_quality": str}` | `{"fit": bool, "reason": str}` |

Refusals (400): additive credit rule (`credit_rule: "additive"`), non-numeric percentage, missing client, wrong-shaped period data.

Example:
```
POST /api/ops/rev-share/agreements {"client": "Acme", "percentage": 10, "retainer": 2000, "attributable_revenue": "Meta Q4 cohort"}
-> {"id": "rev_1a2b3c4d5e6f", "kind": "rev_share_agreement", "status": "draft", "data": {"client": "Acme", "versions": [{"version": 1, "percentage": "10", "retainer": "2000", "credit_rule": "same_period_credit", "contract_questions": [], ...}]}, ...}
POST /api/ops/rev-share/statements/sta_.../invoice -> {"queue_id": 17, "status": "pending", "executed": false, "delivered": false, "note": "..."}
```

## 2. Reporting (Package 31, `reporting.py`)

| method | path | role | request | response |
|---|---|---|---|---|
| POST | `/reporting/clients/{client}/measurements` | ops_lead | `{"measurements": [{"name": str*, "value": num\|null, "as_of": ISO*, "person": str}]}` | `Record` kind `report_measurements` (appends; provenance table `member_entry`) |
| GET | `/reporting/clients/{client}/measurements` | ops_lead | - | `Record` |
| GET | `/reporting/clients/{client}/report?tz=Europe/London&as_of=ISO` | ops_lead | - | `reporting.build_report` output: `{"numbers": {"month_to_date": {...}, ...}, "unknowns": [...], "periods": {...}}`; missing numbers are `{"status": "no record", "value": null}` |
| POST | `/reporting/clients/{client}/export` | ops_owner | `{"tz", "as_of", "period": "month_to_date"}` | `{"status": "awaiting"\|..., "action": {exec_hub action}, "period_key", "rows"}` (exec_hub gate) |
| POST | `/reporting/eod` | ops_lead | `{"client"*, "expected": [str]*, "day": "YYYY-MM-DD"*, "tz"}` | `{"people": {name: {"status": "recorded"\|"no record"}}, "missing": [...], "complete": bool}` |
| POST | `/reporting/eod/config` | ops_lead | `{"client"*, "expected": [str]*, "tz"}` | `Record` kind `eod_config` (the worker checks yesterday's local day once per day) |

## 3. Retention (Package 32, `retention.py`)

| method | path | role | request | response |
|---|---|---|---|---|
| PUT | `/retention/clients/{cid}/evidence` | ops_lead | `{"evidence": {<retention.EVIDENCE keys, FIT_FIELDS, CONTRACT_FIELDS>}, "merge": true}` | `{"client_id", "stored": {...}}` |
| GET | `/retention/clients/{cid}` | ops_lead | - | `{"client_id", "star": {"stars", "of": 5, "at_risk", "unknown", "pillars"}, "fit", "touchpoints", "onboarding_sequence"}` |
| POST | `/retention/clients/{cid}/drafts` | ops_lead | - | `{"queued": [queue_id], "status": "pending approval; the owner sends", ...plan}` (each id is an approval-queue draft) |
| GET | `/retention/onboarding-sequence` | ops_member | - | the taught onboarding order (`status: "option to adapt..."`) |

Evidence is bound to the user who recorded it (the module's owner key): a coach's client is `404` for the owner and vice versa.

## 4. Hiring pipeline, team plan, capacity (Packages 33/49, `hiring.py`, `team_ops.py`, `capacity_model.py`) - `ops_owner`

| method | path | request | response |
|---|---|---|---|
| GET | `/hiring/roles` | - | `{"items": [Record]}` |
| POST | `/hiring/roles` | `{"role": str*, "mission": str, "outcomes": [str], "competencies": [str], "non_negotiables": [str], "company": str, "pay": str}` | `Record` kind `hiring_role`, `data = {"scorecard", "applicants": [], "decisions": [], "drafts": []}`, status `open` |
| GET | `/hiring/roles/{rid}` | - | `Record` |
| GET | `/hiring/roles/{rid}/application-form` | - | `{"form": {...never_asked, consent, accessibility}, "video_plan": {...}}` |
| POST | `/hiring/roles/{rid}/job-post` | `{"channel": str}` | job-post draft (`posted: false`, `earnings_claims`, `missing`) + `"queue": Gate` (`queue: null` + `blocked` when the post contains an income claim) |
| POST | `/hiring/roles/{rid}/applicants` | `{"application": {"name", "text" \| other text fields, "video": {"ref","consent"}}}` | scored applicant (`score` or null, per-criterion quotes, `decision: "for you to review..."`); appended to the role |
| GET | `/hiring/roles/{rid}/shortlist` | - | `{"batch_size", "shortlist", "wait"?, "decision": "owner"}` |
| POST | `/hiring/roles/{rid}/outreach` | `{"candidate": {"name"*, "url", "why"}, "channel"}` | outreach draft (`sent: false`) + `"queue": Gate` |
| POST | `/hiring/roles/{rid}/decisions` | `{"person"*, "kind": "offer"\|"decline"\|"extend_trial"\|"end_trial"\|"promote"\|"end_employment", "evidence": [str], "review": {}}` | decision draft (`fairness_checks`, `ready_for_owner`); stored on the role; nothing executed |
| POST | `/team/capacity` | `{"numbers": {capacity_model inputs: goal_revenue, price, *_pct, team: [{name, role, hours_per_day, ...}], ...}}` | `{"model", "summary", "need": {"finding": "hiring_need"\|"enablement"\|"demand"\|"none"\|"unknown", "recommendation", "decision": "owner"}}`; stored as `capacity_model` |
| GET | `/team/capacity` | - | `{"items": [Record]}` (history) |
| POST | `/team/plan` | `{"numbers": {...}, "role": str}` | `team_ops.team_plan` (drafts only when the model says hire) |

## 5. Team cadence (Package 53, `team_cadence.py`) - `ops_lead`

| method | path | request | response |
|---|---|---|---|
| POST | `/team-cadence` | `{"member": {"sales_cycle_days", "timezone", "team": [{name, role, workdays\|workdays_per_week, start_hour, end_hour, recording_consent}], "handoffs": [], "evidence": [], "workload": {}, "target_results": []}}` | `{"kind": "team_operating_plan", "member_id": <workspace>, "cadence", "handoffs", "progression", "split", "target_reviews", "decision": "owner"}`; stored |
| GET | `/team-cadence` | - | latest `Record` (`data = {"input", "cadence"}`) |
| POST | `/team-cadence/handoff` | `{"task": {"assignee", "outcome", "how", "deadline", "resources", "motivation", "blockers"}}` | `{"status": "draft_ready_for_owner_approval"\|"returned_for_completion", ...}` |
| POST | `/team-cadence/progression` | `{"person"*, "records": [{type, source, ...}]*, "thresholds": {}}` | progression stage proposal |
| POST | `/team-cadence/split` | `{"workload": {...}}` | split proposal (needs >= 10 days of records) |
| POST | `/team-cadence/missed-target` | `{"person"*, "target", "actual", "days_observed", "sales_cycle_days", "provided": {}, "notes"}` | enablement-first review |

## 6. Refunds (Package 56, `refund_triage.py`) - `ops_member` route, module enforces roles

Scopes: `platform_member` (a member about their own platform charge; students only for themselves) and `customer_event` (owner/coach/
setter/closer on behalf of a customer). Assess/propose/deny/reply: owner or coach. Approve/handoff: owner, and not the proposer.

| method | path | request | response |
|---|---|---|---|
| POST | `/refunds` | `{"scope"*, "customer_ref" (defaults to the caller for platform_member), "charge_ref", "category", "severity", "wants_cancel", "hardship", "no_offers", "reason", "amount_minor": int, "currency", "product_ref"}` | case (`state: "requested"`); a cancel is honoured immediately |
| GET | `/refunds?scope=...&open_only=true` | - | `{"items": [case]}` (students: their own only) |
| GET | `/refunds/{case_id}?scope=...` | - | case |
| GET | `/refunds/{case_id}/export?scope=...` | ops_lead | scrubbed case artifact |
| POST | `/refunds/{case_id}/assess` | `{"scope", "terms": {"policy": "full"\|"prorata"\|"none"\|"custom", "source"*, "window_days", ...}}` | case `assessed` |
| POST | `/refunds/{case_id}/propose` | `{"scope", "amount_minor": int, "kind", "note"}` | case `proposed` |
| POST | `/refunds/{case_id}/approve` | `{"scope", "confirm": true, "amount_minor"}` | case `approved` (owner, not the proposer) |
| POST | `/refunds/{case_id}/deny` \| `/withdraw` \| `/retention-options` | `{"scope", "reason"}` | case / options |
| POST | `/refunds/{case_id}/handoff` | `{"scope", "integration_status": "connected"}` | `{"request": {executor request, "executed_here": false}, "state": "authorized", "queue": Gate}` |
| POST | `/refunds/{case_id}/reply` | `{"scope", "text"*}` | `{"queue_id", "status": "pending", "delivered": false, ...}` |

## 7. Ecommerce (Package 58, `ecommerce.py`) - `ops_owner`

| method | path | request | response |
|---|---|---|---|
| PUT | `/ecommerce/catalogue` | `{"demo": true}` (labelled DEMO fixture) or `{"manifest": {"catalog_id"*, "provider"*, "store_id": "main", "account_id", "products": [{"product_id", "title", "variants": [{"variant_id", "price", "currency", "availability", "stock_qty"}], "images": [{"url","license"}], "complements": []}], "terms": {...}, "offers": [], "reviews": {}, "acceptance": {}}}` | `Record` kind `ecommerce_catalogue`, status = provider status (`unverified` until a provider readback) |
| GET | `/ecommerce/catalogue?store_id=main` | - | `{"id", "summary", "checkout_clarity": {"items", "missing"}, "events": n}` |
| POST | `/ecommerce/copy-check` | `{"text"*, "product_id", "store_id"}` | `{"ok": bool, "violations": [{"rule", "text"}]}` |
| POST | `/ecommerce/events` | `{"event_id"*, "kind": "viewed"\|"add_to_cart"\|"checkout"\|"purchased"\|"refund", "member_id"*, "product_id"*, "variant_id"*, "price"*, "currency"*, "at": ISO*, "payment_state"}` | `{"accepted": bool, "is_order": bool, "reasons": []}` (signed with a per-workspace key; deduped) |
| POST | `/ecommerce/proposals` | `{"kind": "recovery"\|"product_ad"\|"complementary", "member_id"*, "channel": "email"\|"sms"\|"ads"\|"chat", "consent": {"email": true}, "cancelled", "exclusions", "now": ISO}` | `{"proposal": {...outgoing: true, approval_required: true}, "id", "duplicate": bool}` or `{"proposal": null, "suppressed": true, "reason"}` |
| GET | `/ecommerce/proposals` | - | `{"items": [Record]}` |
| POST | `/ecommerce/proposals/{pid}/submit` | - | `Gate` (once; 400 afterwards) |

## 8. Experiments (Package 57, `experiments.py`) - `ops_owner`

| method | path | request | response |
|---|---|---|---|
| GET | `/experiments` | - | `{"items": [Record]}` |
| POST | `/experiments` | `{"hypothesis"*, "factor"*, "account", "control": {"name","content"}*, "variants": [{"name","content"}]*, "audience": {"cohort"*}, "allocation": {arm: share}*, "metric": {"name","numerator","denominator"}*, "limits": {"max_spend","currency","start","end","approved"}*, "design", "provider_evidence", "multivariate"}` | `Record` kind `experiment`; `limits.approved_by` is always the signed-in owner; tenant/member set server-side |
| GET | `/experiments/{xid}` | - | `Record` (`data.evaluations` history) |
| POST | `/experiments/{xid}/evaluate` | `{"observations": {"arms": {arm: {"numerator","denominator","spend","window","attribution","tracking_ok"}}}, "now"}` | evaluation (`verdict`, read only) |
| POST | `/experiments/{xid}/cancel` | `{"reason"}` | `Record` status `cancelled` |
| POST | `/experiments/{xid}/propose` | `{"adapter": "meta_ads"\|"tiktok_ads"\|"google_ads", "payload": {}}` | `{"proposal": {...requires_approval: true}, "queue": Gate}` (400 for cancelled/unapproved/expired plans) |

## 9. Lifecycle (Package 15, `lifecycle.py`)

| method | path | role | request | response |
|---|---|---|---|---|
| GET | `/lifecycle/plans` | ops_lead | - | `{"items": [Record]}` |
| POST | `/lifecycle/plans` | ops_lead | `{"contact": {"name", "email"\|"phone"*, "source", "stage", "events", "consent": {"email": true}}, "member": {business facts}, "kind", "channel"}` | `Record` kind `lifecycle_plan` status `draft` (`data.planned` = the sequence plan) |
| POST | `/lifecycle/plans/{pid}/enroll` | ops_owner | - | `{"seq_id", "recipient", "timezone", "steps": [{id, step, due, channel, kind}], "note"}`; steps become approval-queue drafts when due (worker) |
| GET | `/lifecycle/sequences/{seq_id}/steps` | ops_lead | - | `{"steps": [...]}` (only sequences enrolled from this workspace's plans) |
| POST | `/lifecycle/sequences/{seq_id}/cancel` | ops_owner | `{"why"}` | `{"cancelled_steps": n}` |
| GET / PUT | `/lifecycle/preferences/{recipient}` | ops_lead | PUT `{"frequency", "channels": [], "topics": [], "timezone"}` | the recipient's preferences |

## 10. Lead magnets (Package 52, `lead_magnet.py`) - own

| method | path | role | request | response |
|---|---|---|---|---|
| GET | `/lead-magnets/ladder` | ops_member | - | ladder of the caller's registered assets (gaps stay gaps) |
| POST | `/lead-magnets/assets` | ops_member | `{"magnet"*, "title"*, "tier": "quick_resource"\|"free_training"\|"webinar", "location"*, "keyword", "kind"}` | asset row (`status: "unverified"` until a hosting readback) |
| GET | `/lead-magnets/weekly-plan` | ops_member | - | weekly email plan |
| GET | `/lead-magnets/{magnet}` | ops_member | - | `{"asset", "state"}` |
| POST | `/lead-magnets/{magnet}/captures` | ops_member | `{"recipient"*, "source": "opt_in_form"\|"comment_keyword", "channel", "consent": {"given": true, "text", "pre_ticked": false}, "event_id", "comment", "commenter"}` | `{"ok", "capture_id", "status", "duplicate", "reasons"}` |
| POST | `/lead-magnets/{magnet}/paths` | ops_owner | `{"channel": "email"}` | approves the owner's own delivery path |
| GET | `/lead-magnets/captures/{cid}` | ops_member | - | capture status (own captures only) |
| POST | `/lead-magnets/captures/{cid}/fulfil` | ops_member | `{}` (any `integration` in the body is ignored: the capability comes from the workspace's own readback) | `{"status": "BLOCKED"\|"saved_to_leads"\|"draft_pending_approval", "queue_id"?, "delivered": false}` |
| POST | `/lead-magnets/withdraw` | ops_member | `{"recipient"*, "channel"}` | suppression result |

## 11. Profile funnel (Package 50) - own, `ops_member`

| method | path | request | response |
|---|---|---|---|
| POST | `/profile-funnel/align` | `{"member": {industry, offer, proof, ...}}` | `{"align", "positioning", "content_plan"}` |
| POST | `/profile-funnel/authority-check` | `{"text"*, "member"}` | authority check |
| POST | `/profile-funnel/observations` | `{"competitor"*, "change"*, "url"*, "observed_at"*, "source_text"*, "quote"*}` | observation row (member-supplied) |
| GET | `/profile-funnel/observations` | - | `{"items": [...]}` (own) |
| POST | `/profile-funnel/copy-check` | `{"draft"*}` | overlap check against own observations |
| POST | `/profile-funnel/engagement` | `{"engagement": {}*, "permission", "approve": bool, "member"}` | `{"next_step", "qualification"}` |

## 12. Local SEO (Package 55, `local_seo.py`) - own, `ops_member`

| method | path | request | response |
|---|---|---|---|
| POST | `/local-seo/plans` | `{"facts": {business_name, services, coverage: [{name, evidence, demand}], capacity, address}*, "pairs": [[location, service]]*, "existing_pages": {path: title}, "domain", "gate": bool (owner only)}` | manifest (`status: "approval_ready"`, drafts noindex until the gate) |
| GET | `/local-seo/plans` | - | `{"items": [manifest]}` (own; the owner sees the workspace's) |
| GET | `/local-seo/plans/{mid}` | - | manifest |

## 13. Migration (`migration.py`) - `ops_owner`

| method | path | request | response |
|---|---|---|---|
| GET | `/migration/plans` | - | `{"items": [Record]}` |
| POST | `/migration/plans` | `{"demo": true}` or `{"source_platform"*, "source_account_id"*, "dest_location_id"*, "dest_platform", "field_map", "stage_map", "tag_map", ...}` | `Record` kind `migration_plan` (`data.problems` from validation) |
| GET | `/migration/plans/{mid}` | - | `Record` |
| POST | `/migration/plans/{mid}/dry-run` | `{"snapshot": {...}}` or `{"demo_snapshot": true}`, `"target_snapshot"` | dry-run report (`ok`, `counts`, `blocked`) |
| POST | `/migration/plans/{mid}/approve` | `{"authority"*, "builder_clearance": bool, "backup_verified": bool, "rollback_acknowledged": bool}` | approval record (approver = signed-in owner) |
| POST | `/migration/plans/{mid}/apply` | - | `{"status": "action_list", "actions": n, "network": "none ...", "queue": Gate}` or `{"status": "refused", "reasons": [...], "queue": null}` |

## 14. Referrals (Package 09, `referrals.py`) - own, `ops_member`

| method | path | request | response |
|---|---|---|---|
| GET | `/referrals` | - | `{"summary", "contacts", "terms"}` |
| POST | `/referrals/contacts` | `{"name"*, "how_known"*, "company", "channel"}` or second degree `{"name"*, "via_id"*, "link_evidence"*}` | contact |
| POST | `/referrals/map` | `{"text"*}` | contacts parsed from typed text |
| PUT | `/referrals/terms` | `{"pct", "earned_on", "pay_timing"}` | terms |
| POST | `/referrals/contacts/{cid}/terms-agreed` | `{"written_record"*}` | contact |
| POST | `/referrals/contacts/{cid}/intro` | - | `{"queue": Gate, "draft": {recipient, channel, subject, body, kind}}` |
| POST | `/referrals/contacts/{cid}/advance` | `{"to"*, "evidence"*, "amount"}` | contact |

## 15. Content engine (Package 36, `content_engine.py`) - own, `ops_member`

| method | path | request | response |
|---|---|---|---|
| POST | `/content/assets` | `{"kind"*, "title"*, "ref"*, "rights", "rights_evidence", "duration_s"}` | asset |
| GET | `/content/assets` | - | `{"items": [...]}` |
| POST | `/content/calendar` | `{"days": 14, "networks": ["instagram"], "resources": {} \| "text", "member": {}, "queue": true}` | calendar (`items`, `blocked`, `queued`, `markdown`); queued posts are approval-queue drafts (approving is not publishing) |
| GET | `/content/calendars` | - | `{"items": [Record]}` |

## 16. Practice plan (Package 60, `practice_plan.py`) - own only (not even the owner sees it), `ops_member`

| method | path | request | response |
|---|---|---|---|
| POST | `/practice-plan` | `{"consent": {"plan": true, "review": bool, "media": bool}, "goals": [str], "chosen": skill_id, "profile": {}, "accessibility": {}, "minutes", "sessions_week"}` | `Record` kind `practice_plan` (status `not_started`\|`needs_clarification` with `candidates`\|`active`); a second POST rebuilds the same record |
| GET | `/practice-plan` | - | `Record` + `"view"` (member view) + `"summary"` |
| POST | `/practice-plan/check-in` | `{"report": {"did_it": bool, "note"}}` (no report = unknown, never a miss) | `{"accepted", "entry", "summary"}` |
| POST | `/practice-plan/pause` \| `/resume` \| `/opt-out` | `{"until"}` / `{}` / `{"reason"}` | `{"accepted", "status", "summary"}` |
| POST | `/practice-plan/evidence` | `{"item": {"ref", "kind": "text"\|"audio"\|"visual", "content", "description", "consent": bool}}` | `{"accepted", "evidence"}` |

## 17. Cohort economics (Package 54) - `ops_lead`

| method | path | request | response |
|---|---|---|---|
| POST | `/cohort-economics/readiness` | `{"cohort": {CohortModel fields}}` or `{"ads": {...}, "econ": {...}}`, `"ratio"` | `{"metrics", "readiness"}` |
| POST | `/cohort-economics/minimum-roas` | `{"expenses", "ad_spend", "target_margin"}` | minimum ROAS |

## 18. Positioning, creative brief, cold pitch, book funnel, challenge - own, `ops_member`

| method | path | request | response |
|---|---|---|---|
| POST | `/positioning` | `{"member": {offer, avatar, pain, price, ...}, "research": [text\|url]}` | `{"cpo", "offer", "hooks"}`; stored |
| GET | `/positioning` | - | latest `Record` |
| POST | `/positioning/usp-check` | `{"text"*, "price_known"}` | USP check |
| POST | `/creative-brief` | `{"profile": {}, "testimonials": [], "buying_reasons": [], "awareness", "action", "competitors": [], "presenter", "background"}` | `{"id", "brief", "markdown"}` |
| GET | `/creative-brief` | - | `{"items": [Record]}` |
| POST | `/cold-pitch` | `{"prospect": {"name", "url", "platform", "facts": [{text, url, fetched_at, kind, inspected}]}*, "member": {business, offer, proof}, "strategy", "process": [str]*, "cta": {"ask"}, "video"}` | `{"id", ...artifact}` (`status: "ready"\|"needs_human"\|"blocked"`) |
| GET | `/cold-pitch` / `/cold-pitch/{pid}` | - | list / `Record` |
| POST | `/cold-pitch/{pid}/queue` | - | `Gate` (only a `ready` pitch) |
| POST | `/book-funnel` | `{"member": {"book": {title, format, fulfilment\|delivery}, offer, audience, proof}}` | `{"applicability", "headlines", "creative_brief"}` |
| POST | `/book-funnel/copy-check` | `{"text"*, "book_format"*}` | `{"problems": [...]}` |
| POST | `/challenge/manifest` | `{"member": {currency, offer_price, promo_budget, cash_reserve, prep_weeks_available, team_roles, audience_size, audience_stage}, "plan": {format, pricing, ad_budget, target_registrations}*}` | `{"id", "kind": "challenge_manifest", "overall", "stages", "spend_approved": false, "approval_required": true}` |
| GET | `/challenge/manifests` | - | `{"items": [Record]}` |
| POST | `/challenge/fit` | `{"member", "plan"*}` | fit gate |

## 19. Fulfilment state (Package 30, `fulfilment_state.py`) - `ops_lead`

| method | path | request | response |
|---|---|---|---|
| POST | `/fulfilment/clients/{client}/plan` | `{"tasks": [{...}], "constraints": {resources, unavailable}, "sop": [step names]}` | planned tasks (defaults labelled `assumption`) |
| GET | `/fulfilment/clients/{client}` | - | `{"tasks", "order", "summary"}` |
| GET | `/fulfilment/tasks/{tid}` | - | task |
| POST | `/fulfilment/tasks/{tid}/assign` \| `start` \| `block` \| `artifact` \| `readback` \| `quality` \| `complete` | `{"owner"}` / `{}` / `{"reason"}` / `{"kind","ref","ok","detail"}` / `{"source","ok","detail"}` / `{"check","passed","note"}` / `{}` | task (`complete` without artifact + readback returns the task `blocked` with the reasons) |

## 20. Community ops (Package 59) - `ops_owner`

| method | path | request | response |
|---|---|---|---|
| GET | `/community/manifest?account=&channel=` | - | capability manifest for this workspace |
| POST | `/community/permissions` | `{"account"*, "channel"*, "actor"*, "capability"*, "granted": bool}` | permission |
| POST | `/community/opt-out` | `{"account"*, "channel"*, "member_ref"*}` | opt-out |
| POST | `/community/drafts` | `{"account"*, "channel"*, "text"*, "kind", "confirmed": [str]}` | `{"status": "queued (not posted)", "queue_id"}` or `needs_confirmation: ...` (live-event promises) / `blocked_guardrail` |
| POST | `/community/moderation-preview` | `{"account"*, "channel"*, "report": {message_ref, author_ref, text, reason, rule_id}*, "rules": [{id, text}]*}` | preview (reversible remedies first; nothing executed) |

## 21. Thinking time (Package 51) - own, `ops_member`

| method | path | request | response |
|---|---|---|---|
| POST | `/thinking-time/questions` | `{"profile": {}, "diagnostics": {}, "commitments": [{title, due, hours, start, end}]}` | `{"questions", "bottleneck", "constraints"}` |
| POST | `/thinking-time/sessions` | `{"question"*, "answers": [], "perspectives": [], "done": bool}` | `{"id", ...session}`; stored |
| GET | `/thinking-time/sessions` | - | `{"items": [Record]}` |
| POST | `/thinking-time/blocks` | `{"items": [...]*, "commitments": [], "working_hours": ["09:00","17:00"], "thinking_minutes", "deep_work_minutes"}` | time blocks |
| POST | `/thinking-time/rank` | `{"candidates": [...]*, "assumptions": []}` | ranked solutions |

## 22. SOP ledger (Package 02), grok parity (Package 44), worker

| method | path | role | request | response |
|---|---|---|---|---|
| GET | `/sop/workflows` | ops_member | - | `{"items": [{"workflow", "title", "purpose"}]}` |
| GET | `/sop/workflows/{wf}` | ops_member | - | member-safe workflow (404 unknown) |
| POST | `/sop/workflows/{wf}/adapt` | ops_member | `{"member": {}}` | `{"applies", "why", "adapted"}` |
| POST | `/sop/workflows/{wf}/check` | ops_member | `{"output"*: str\|obj, "member"}` | fidelity check |
| GET | `/grok-parity` | ops_owner | - | honest parity status (`product_embedded: false`) |
| POST | `/worker/tick` | ops_owner | - | `{"lifecycle": {"drafted", ...}, "eod_checked": n, "retention_checked": n, "practice_stale_flagged": n}` for THIS workspace |

Not re-routed: `diagnostic.py` already has `POST /api/diagnostic` and `GET /api/diagnostic/demo` in app.py (owner + coach).

---

## Chat tool registration patch (agent.py is owned by another stream)

`operator_ai/chat_ops_tools.py` defines 13 tools (`ops_practice_plan`, `ops_thinking_time`, `ops_positioning`, `ops_creative_brief`,
`ops_referrals`, `ops_content_calendar`, `ops_lead_magnets`, `ops_sop`, `ops_refunds`, `ops_retention` (owner/coach), `ops_rev_share`,
`ops_experiments`, `ops_team_plan` (owner)). `api_ops` already calls `chat_ops_tools.register()` at import, so the tools are in
`agent.TOOLS` / `agent.LABELS` whenever the app runs. Two hooks in `operator_ai/agent.py` make the planner reach them:

```diff
@@ def _register_plus():
     try:
         from . import roles   # roles-v1: growth team (media buyer, copywriter, ad designer, ideation, editor, gap tasks)
         roles.register()
     except ImportError: pass
+    try:
+        from . import chat_ops_tools   # api_ops wiring: practice plan, thinking time, positioning, referrals, rev share, ...
+        chat_ops_tools.register()
+    except ImportError: pass

@@ def plan(text, tid, user):
     gr = _goals.route_chat(text, tid, user)       # "hire me a VA" / ...
     if gr: return gr
+    try:   # api_ops wiring: explicit asks for the ops views/drafts ("show my practice plan", "thinking time questions", ...)
+        from . import chat_ops_tools as _cot
+        cr = _cot.route(text, tid, user)
+        if cr: return cr
+    except ImportError: pass
     try:
         from . import agent_methodlab   # methodgap-v1: ...

@@ def tool_doc(owner):
-{_ops_doc()}{_ops_doc_methodlab()}"""
+{_ops_doc()}{_ops_doc_methodlab()}
+{_ops_doc_api_ops(owner)}"""
+
+def _ops_doc_api_ops(owner):
+    try:
+        from . import chat_ops_tools
+        return chat_ops_tools.doc(owner)
+    except ImportError: return ""
```

`route()` never returns an owner-only tool for another role, and each tool re-checks the role and refuses (`{"refused": true}`) if called
anyway. Verified in `tests/test_api_ops.py::test_chat_tools_registered_routed_and_role_checked` by calling `register()`, `route()` and the
tools directly.

## Worker registration patch (app.py background loop is owned by another stream)

`operator_ai/ops_worker.py` has `tick(now=None)` (every workspace, same contexts as `agent_schedules.tick`) and `tick_here(now=None)`
(the bound workspace; also exposed as `POST /api/ops/worker/tick`). It releases due lifecycle steps as approval-queue drafts, checks EOD
completeness once per local day per `eod_config`, re-assesses retention evidence once a day (proposals counted, never queued) and flags
stale practice plans (no nudge). Add it to the existing background loop in app.py, next to the `agent_schedules` tick, at most every
5 minutes:

```diff
+_OPS_LAST = [0.0]
 ...inside the existing background schedule loop, after agent_schedules.tick(...):
+            if time.time() - _OPS_LAST[0] >= 300:
+                _OPS_LAST[0] = time.time()
+                try:
+                    from . import ops_worker; ops_worker.tick()
+                except Exception: traceback.print_exc()
```

Until then the lifecycle steps, EOD checks and retention checks run when the owner calls `POST /api/ops/worker/tick` (and in tests).

## app.py patch (optional, makes the runtime registration static)

`api_ops._allow_member_workspaces()` appends `/api/ops` to `app.CLIENT_ALLOW` and `/api/ops/errors` to `app.CLIENT_DENY` at import (the
same way the api_* modules extend `auth.ACCESS`). To make it explicit in app.py:

```diff
-CLIENT_ALLOW = ("/api/me", "/api/support", ...
+CLIENT_ALLOW = ("/api/me", "/api/support", ..., "/api/ops")
-CLIENT_DENY = ("/api/coaching/demo", "/api/profile/demo", "/api/profile/from-sources", "/api/voice/clone", "/api/settings/live")
+CLIENT_DENY = ("/api/coaching/demo", "/api/profile/demo", "/api/profile/from-sources", "/api/voice/clone", "/api/settings/live", "/api/ops/errors")
```

Note for the integrator: `/api/browser` (api_browser.py, another stream) is not on `CLIENT_ALLOW` either, so member-workspace sessions get
`403 Not available in your workspace` there until it is added (`/api/voice/audio` is already covered by the `/api/voice` entry).

## 12. Cleaner role (Package 14, `growth_systems.py`) - added 2026-11-08

These functions existed with no caller; the routes make the taught cleaner role reachable. Transfers are recorded rows; drafts go to the approval queue only.

| Route | Role | Body / result |
|---|---|---|
| `POST /api/ops/cleaner/assign` | `ops_owner` | `{cleaner, older_than_days?=21 (1-365), reason?}` -> `{assigned:[lead ids], transfers:[...], skipped:{why: n}}`; one `lead_owner_transfers` row per lead, lifecycle `cleaner` |
| `POST /api/ops/cleaner/{cleaner}/sweep` | `ops_owner` | reactivation drafts for that cleaner's leads -> `{checked, drafted, queue_ids, held}`; nothing sent |
| `GET /api/ops/cleaner/{cleaner}` | `ops_lead` | `{assigned, drafted, re_engaged, booked, open, transfers}` measured against the transfer |
| `GET /api/ops/cleaner-transfers?cleaner=&lead_id=` | `ops_lead` | `{items:[transfer rows]}` |
| `POST /api/ops/cleaner/leads/{lid}/outcome` | `ops_lead` | `{outcome: replied\|booked\|opted_out}`; anything else 400 |

Tests: tests/test_api_ops_cleaner.py.
