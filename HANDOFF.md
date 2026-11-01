# HANDOFF: viktor-v1 → launch-v1

Branch `viktor-v1` (worktree /workspace/operator-ai-viktor). It merges cleanly into both `master` and `launch-v1` (checked with `git merge-tree`).
To take everything: `git merge viktor-v1`. All commits are small and independent enough to cherry-pick in this order:

| # | Commit | What | Risk |
|---|---|---|---|
| 1 | 28bcd3a | docs/VIKTOR_PARITY.md audit | none |
| 2 | 19a90cd | credits: optional 1-month allowance rollover, `rollover_months` (default **0 = OFF**, today's behaviour) | flag OFF |
| 3 | e43f544 | office layer `/api/office/*`: today/plan/pulse/suggestions/usage/playbooks/rules/deals/finance/export/workspace-data; pdfout.py | new routes only (owner/coach `office`, owner `office_admin`) |
| 4 | 5ab3ee6 | exec_hub.propose: per-tool rules (block / always ask). Tightening only; default "ask" = unchanged | low |
| 5 | 54420d8 | tools_builder.py + sites.py: hosted mini-apps (`kind: tool`) under CSP sandbox; `latest()` skips tools so funnel follow-ups are untouched | low |
| 6 | 203658d | agent.run_turn hook → office.chat_turn (try/except, returns False on any miss); tests/test_viktor_office.py | low |
| 7 | d3c81de | web: Office.tsx screens + OfficeCards.tsx chat cards + SCREENS entries; check.mjs exempts Office (own live data + demo badge) | UI only |
| 8 | 9ba050f | mini-app titles capitalise ROI/KPI | none |
| 9 | a315f1f | docs/VIKTOR_PARITY.md updated to reality | none |
| 10 | 4f2dc55 | HANDOFF.md | none |
| 11 | b6628bd | fix: rules page showed "Standing OK on" for every area (dict truthiness); pipeline board wraps; "1 open deal" | low |
| 12 | (this update) | HANDOFF.md: browser check notes | none |

## Flags (both default OFF; leave OFF for launch unless Junior says otherwise)
- `credits.config()["rollover_months"] = 0`. Set to 1 to roll unused allowance one cycle.
- `OPERATOR_VIKTOR_WIPE` env unset. Set to `1` to enable self-serve clean-wipe and immediate suspend on delete. With it off, Wipe is disabled in the UI and Delete only files a request with a WD reference.

## Tests (run one file at a time)
Green on viktor-v1: test_viktor_office (10), test_viktor_credits, test_credits, test_sites, test_api_exec, test_agent (24), test_edge_cases, test_agent_exec, test_agent_memory_recall, all test_exec_*, test_funnel_live.
Web: `npm run build` clean. `node scripts/check.mjs` fails only on views/Goals.tsx and views/Members.tsx "no DEMO label", which also fail on master and are not from this branch.

## Smoke test (local :8883, fresh OPERATOR_DATA_DIR, LLM off)
New client signup → all `/api/office/*` GETs 200; plan-day, add deal and pipeline.pdf work; Finance shows "not_connected"; Workspace data shows `enabled:false` (flag off); chat "Build me an ROI calculator…" → tool hosted at `/s/<slug>/app` with the sandbox CSP.

## Browser check (system Chrome, one instance, launch worker idle)
Today, Usage, Playbooks, Approval rules, Pipeline, Finance, Workspace data and Tools all render with no page errors. Screenshots: /workspace/strategy/MBANG_PITCH/redesign/progress/agent11/viktor_*.png.
The hosted ROI mini-app's JS runs under the sandbox CSP: inputs recalculate live, and it says "Not a prediction or a promise". The chat deep link wasn't screenshotted on viktor-v1 because a buyer tenant's AI-chat feature key is fixed on launch-v1 (2a1c43f), not here. The merge-tree check against launch-v1 is clean.

## Not done / for after launch
See "Still missing / later" in docs/VIKTOR_PARITY.md. Live Stripe finance is untested because there's no live key on the box.
