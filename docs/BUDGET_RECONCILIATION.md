# AI spend: budget and ledger reconciliation state (2026-11-08, Europe/London)

Status: **HELD**. A ledger hold now also denies new chargeable calls until a named person releases it (2026-11-09). Every chargeable path fails closed (operator_ai/ai_ledger.py: mandatory gate, no environment switch). Nothing in this
document is an authorisation; it records what could be established on this machine without any initialisation, activation or paid call.

Hold coverage: tests/test_ledger_hold_callers.py exercises each chargeable caller with fake transports. No ledger was created or changed by this work and no paid call was made.

## Authority as recorded
- Ceiling: **USD 40 TOTAL for the evaluation, with the USD 15 smoke slice INCLUDED** (not 55, not new credit, not a confirmed remaining balance).
- Any activation needs: verified current pricing for the exact model(s) (`ai_ledger.pricing_verified`), a human-written activation record
  (`OPERATOR_AI_LEDGER_ACTIVATION`: approver, candidate commit, primary model), and an initialised ledger in the real data directory.
- Separate from this ceiling and NOT authorised by it: hosting, browser runtime, voice STT/TTS, SMS/email, media generation, ads, payments, load tests.

## What exists on this machine (read-only inventory, no secrets opened)
| Item | Finding |
|---|---|
| Real data dir ledger `data/ai_ledger/` | absent (no `ledger.jsonl`, `ledger_id.json`, `ledger_head.json`) |
| Tenant data dirs `data/tenants/*/` | no ledger files |
| Demo/test data dirs (`data/*_demo`) | no ledger files; the controlled tests create temp-dir ledgers only |
| Private bundles `..\handoff_private\*` | no ledger files (secret scan clean) |
| Spend by this build session | none: no provider call left this machine; the running server (stopped 2026-11-08) answered rules-only |

## What this does NOT establish
- Global zero usage. Earlier sessions or other machines may have spent against the same provider account; that history is not on this disk.
- Identity of the authoritative ledger. If one exists elsewhere (Builder's host, Junior's records), it is the one to continue; a fresh
  `ai_ledger init` here would be a blank ledger presented as a continuation and is therefore refused as an automatic remedy.
- Current pricing. `ai_ledger.pricing()` reads a pricing file that must be verified against the provider's published prices by Builder;
  placeholders cannot meter spend.

## Required before any paid call (owner/Builder, in this order)
1. Locate and reconcile the authoritative ledger/usage identity and all prior usage and unknown charges (Builder, with Junior's records).
2. Verify current pricing for the exact model/provider/unit set to be used; record source URL and date in the pricing file (Builder).
3. Explicit reviewed initialisation that carries the reconciled history and identity (never a blank root), then the activation record
   binding approver + candidate SHA + primary model (Junior approves, Builder writes).
4. Run the evaluation plan in docs/EVAL_RUBRIC_FRESH.md with per-case ledger entries; hard stop at the reserved worst case; unknown charges stay HELD.

## Minimal cost estimate for the fresh evaluation (to be re-priced after step 2)
Inputs are the plan's case counts and token budgets; prices are deliberately not filled in here because unverified prices must not be
used to meter spend. Builder fills the price column from step 2 and the ledger computes the reservation at run time.

| Provider / unit | Cases | Max tokens or units per case | Retry reserve | Hard stop |
|---|---|---|---|---|
| xAI chat (text) | per EVAL_RUBRIC_FRESH | per case budget | 1 retry max | reservation = cases x worst case; stop at ceiling |
| xAI vision/image/video, Higgsfield, ElevenLabs, STT/TTS | 0 in the fresh coaching evaluation | n/a | n/a | not part of this plan |
