# grow-v1: real prospect scan + Higgsfield ad creatives (branch only, not live)

## Prospect scan (`operator_ai/prospect_scan.py`, `scripts/prospect_scan.py`)
- Finding: runner-based. Box agent ran public web searches (coach/creator/course-seller ICP across Instagram, TikTok, YouTube, Skool, websites) -> `operator_ai/fixtures/prospect_candidates_2026-10-29.json` (27 candidates).
- Verifying: automated. Every profile URL + offer URL fetched; IG/TikTok must show the real handle (login wall/missing profile = dropped). 26/27 verified (1 dropped: 404).
- Output: `operator_ai/fixtures/prospects_verified_2026-10-29.json`, `DATA_DIR/prospects/latest.json`, `/workspace/strategy/MBANG_PITCH/prospects_demo_2026-10-29.csv`.
- Wiring: the Ask MBang AI outreach skill appends "Prospects found (DEMO DATA, public sources, not contacted)" table. `GET /api/mbang/prospects?q=` (owner tenant only).
- Public business info only; no emails/phones/logins/DMs; nobody contacted. Follower counts are as stated publicly (source noted per row).

## Creatives (`operator_ai/creatives.py`, `scripts/creative_runner.md`, `scripts/creatives_import.py`)
- Higgsfield is the ONLY image/video provider (operator_ai/media_providers.py blocks every other generator URL/model in net.request and llm.chat; tests/test_higgsfield_only.py).
- In-app: Ads ops > "Generate image ad" / "Generate video ad". Every press = a NEW background job on Higgsfield's public API (POST /api/mbang/creatives/generate, poll /api/mbang/creatives/jobs/{id}), at the locked max settings (GPT Image 2.5 Flare quality=max 4k; Kling 3.0 4K 5s silent), quality-gated with up to 2 retries, then an honest failure. Needs env `HIGGSFIELD_API_KEY=KEY_ID:KEY_SECRET` (Higgsfield Console API key; or HF_API_KEY_ID + HF_API_KEY_SECRET). Without it the UI shows a friendly "not switched on yet" note. Daily cap HIGGSFIELD_DAILY_MAX (default 12), one running job per kind, owner/coach only.
- Ads / media-buying skills still queue jobs from their briefs; scripts/creative_runner.md is the connector fallback (same gate in scripts/creatives_import.py).
- 29 Oct demo set (made BEFORE the quality lock: 1k images, 720p video): fails the new gate on resolution and is labelled "draft, not ad-ready". Locked cost now: image 15 credits, video 30 credits (connector pricing; API-key billing is on the Higgsfield Console balance).
- Files: `operator_ai/static/creatives/`, `/workspace/strategy/MBANG_PITCH/creatives/`; served at `/api/mbang/creatives/{file}`; listed in ads deliverables.

## Promote (only when Junior says go, after the call)
1. Run `tests/test_grow_v1.py` + full suite one file at a time; scorecard.
2. Merge grow-v1 into main (resolve with voice-v6 / caps-v1), restart :8850 via watchdog.
3. Copy `prospects_verified_*.json` to live `data/prospects/latest.json` (optional; snapshot fallback works).
