# grow-v1: real prospect scan + Higgsfield ad creatives (branch only, not live)

## Prospect scan (`operator_ai/prospect_scan.py`, `scripts/prospect_scan.py`)
- Finding: runner-based. Box agent ran public web searches (coach/creator/course-seller ICP across Instagram, TikTok, YouTube, Skool, websites) -> `operator_ai/fixtures/prospect_candidates_2026-10-29.json` (27 candidates).
- Verifying: automated. Every profile URL + offer URL fetched; IG/TikTok must show the real handle (login wall/missing profile = dropped). 26/27 verified (1 dropped: 404).
- Output: `operator_ai/fixtures/prospects_verified_2026-10-29.json`, `DATA_DIR/prospects/latest.json`, `/workspace/strategy/MBANG_PITCH/prospects_demo_2026-10-29.csv`.
- Wiring: the Ask MBang AI outreach skill appends "Prospects found (DEMO DATA, public sources, not contacted)" table. `GET /api/mbang/prospects?q=` (owner tenant only).
- Public business info only; no emails/phones/logins/DMs; nobody contacted. Follower counts are as stated publicly (source noted per row).

## Creatives (`operator_ai/creatives.py`, `scripts/creative_runner.md`, `scripts/creatives_import.py`)
- Ads / media-buying skills queue image jobs from their creative briefs (automated). Generation itself is runner-based via the user-Higgsfield connector (cost-checked first).
- 29 Oct demo set: 3 images (gpt_image_2_5, 0.25 credits each) + 1 5s video (kling3_0, 7.5 credits) = 8.25 credits of 1004.7 existing; no purchase.
- Files: `operator_ai/static/creatives/`, `/workspace/strategy/MBANG_PITCH/creatives/`; served at `/api/mbang/creatives/{file}`; listed in ads deliverables.

## Promote (only when Junior says go, after the call)
1. Run `tests/test_grow_v1.py` + full suite one file at a time; scorecard.
2. Merge grow-v1 into main (resolve with voice-v6 / caps-v1), restart :8850 via watchdog.
3. Copy `prospects_verified_*.json` to live `data/prospects/latest.json` (optional; snapshot fallback works).
