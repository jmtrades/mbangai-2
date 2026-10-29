# Creative runner (fallback path; the app now generates in-app via the Higgsfield public API)

Higgsfield is the only image/video provider. Use this runner only when HIGGSFIELD_API_KEY is not set on the app host.

1. Read jobs: `.venv/bin/python -c "from operator_ai import creatives as C; import json; print(json.dumps(C.pending(), indent=1))"`.
   Each job carries `higgsfield` = the exact locked params (`creatives.locked()`); use them unchanged. No fast/turbo/std/draft modes, `use_unlim: false`.
2. Cost preflight, per job, BEFORE submitting: `balance`, then `generate_image` / `generate_video` with the job's params + `get_cost: true`.
   Locked costs (checked 29 Oct 2026 on this account): image gpt_image_2_5 quality=max 4k = **15 credits**; video kling3_0 mode=4k 5s silent = **30 credits**.
   If cost > remaining credits or anything looks off, do **not** submit: `C.mark(id, status="needs_price_ok", price=...)` and report the price. Never buy credits.
3. Submit with the locked params, `jobs_wait`, download the result.
4. Gate + import: `.venv/bin/python scripts/creatives_import.py JOB_ID FILE --model M --aspect A --status completed --title T --higgsfield-job HID --credits C`
   - runs `operator_ai/creative_gate.py` (job status completed; file exists and is big enough; image: decodes, long side >= 3000px, aspect within 4%,
     not blank/flat; video: ffprobe stream, short side >= 2000px, duration >= 4.5s, aspect, middle frame not blank).
   - exit 1 = rejected (job marked `failed_gate` with reasons). Then retry with the job's `retry_ladder` step (image: variant sunburst, then flare;
     video: 4k again), at most `max_retries` = 2 retries. After that, leave it failed and report honestly. Never import a file that failed the gate.
   - spot-check: `.venv/bin/python scripts/creative_gate.py FILE image|video [ASPECT]` prints the gate JSON.
5. Prompts: never name real people or coaches, no testimonials, no income figures except the $50k–$100k/month headline.
