# Creative runner (box-side, Higgsfield)

The app server cannot call MCP connectors, so creative generation is **runner-based**:

1. `.venv/bin/python -c "from operator_ai import creatives as C; import json; print(json.dumps(C.pending(), indent=1))"` lists queued jobs.
2. For each job an agent on the box uses the **user-Higgsfield** connector:
   - cost first: `generate_image` / `generate_video` with `get_cost: true` (gpt_image_2_5 image = 0.25 credits; kling3_0 5s std silent video = 7.5 credits, checked 29 Oct 2026).
   - if the cost is above the remaining credits, do **not** submit: `C.mark(id, status="needs_price_ok", price=...)` and tell Junior the price.
   - submit with `generate_image_batch` / `generate_video_batch` (`use_unlim: false`), wait with `jobs_wait`, download `result_url`.
3. `.venv/bin/python scripts/creatives_import.py JOB_ID FILE --model M --title T --higgsfield-job HID --credits C`
4. The ads deliverable then shows the files (creatives.section()), served at `/api/mbang/creatives/{file}` (signed-in only).

Automated: queueing from the ads/media-buying skills, listing, serving. Runner-based: the actual Higgsfield generation + download.
Nothing is uploaded to any ad account.
