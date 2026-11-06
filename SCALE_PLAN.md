# Operator AI / MBang AI — SCALE PLAN (scale1)

Written for Junior. No per-worker memory caps: the box absorbs load by sharing one knowledge index across workers and by adding machines horizontally.

## What broke on 4 Nov (and the fix)

- One of three live workers grew to **8.5 GB RSS / 10.9 GB peak** while the other two stayed ~0.3 GB.
- Cause: the owner KB signature changed and **no `emb_<key>.npy` existed**, so that worker re-embedded ~153k chunks in-process (onnxruntime + glibc arenas never return the heap). Each worker also held its own unpickled BM25 index + 153k Chunk objects (~1 GB private).
- Fix (this branch):
  1. **ONE shared pack** `data/kbpack_<sig>/` — flat numpy arrays for BM25 postings, lengths, per-chunk columns, blocked bitmap, text blob. Workers `np.load(..., mmap_mode="r")` so the bytes live once in the OS page cache.
  2. **Embeddings stay as `emb_<key>.npy` mmap** (already shared); app workers **never** embed a corpus larger than `OPERATOR_KB_INLINE_MAX` (default 20k). Missing files are built by **one** separate process: `scripts/kb_pack.py` (file-locked, nice'd, reuses prior vectors).
  3. **Job worker process** (`scripts/jobworker.sh` → `python -m operator_ai.jobworker`, `OPERATOR_ROLE=jobs`) runs the queue, schedules, tickers and leader heartbeat. HTTP workers set `OPERATOR_ROLE=web` and stay near-stateless. If the job worker is down for `OPERATOR_WEB_FALLBACK_S` (90s), a web worker takes over so nothing is lost.
  4. Bounded caches: tenant indexes (`OPERATOR_TENANT_IX_MAX`), content_policy blocked cache, layers doc-id cache. `MALLOC_ARENA_MAX=2` so freed heap returns to the OS.

## Capacity: 700 members (now)

| Resource | Number | Notes |
|---|---|---|
| App workers (HTTP, role=web) | 3–6 on one 16–32 GB box | Each ~0.4–0.8 GB once the pack is mmapped (page cache shared). |
| Job worker | 1 (+ hot standby optional) | Owns leader.lock; restarts via `scripts/jobworker.sh`. |
| Shared KB pack + emb | ~0.5–1 GB in page cache once | Not multiplied by worker count. |
| Per-member tenant DB | < 1 GB for 700 | Lexical search only; no per-member embeddings. |
| Peak concurrent chats | ~150–200 safe on 16 GB | LLM is the bottleneck (32 in-flight slots/worker). |
| AI spend (est.) | $45–60/day typical; ~$150 worst | Per CAPACITY.md; platform daily cap `OPERATOR_GLOBAL_DAILY_TOKENS` (default 60M). |

**Wave plan** (from launch48 `CAPACITY.md` / `scripts/waves.py`, dry-run until Junior OKs):

| Wave | Size | Cumulative | Min days | Go/no-go |
|---|---|---|---|---|
| 1 pilot | 50 | 50 | 7 | 0 cross-tenant incidents; p95 turn < 20s; spend within 2× estimate; error rate < 1% |
| 2 | 150 | 200 | 7 | + global cap not hit before 18:00 UTC; RAM available > 4 GB at peak |
| 3 | 250 | 450 | 14 | + cost/active member/day ≤ $0.40 |
| 4 | 250 | 700 | 14 | same |

One 16 GB box is enough for wave 1–2. Wave 3–4: prefer 32 GB RAM **or** a second app box sharing the same `data/` over NFS/block storage (pack + emb are read-mostly).

## Capacity: 10,000 members (later)

Honest: **one 16 GB box cannot serve 10,000.** Target architecture:

| Tier | Spec | Role |
|---|---|---|
| Object / block store | Shared volume or S3+local cache | `kbpack_*`, `emb_*.npy`, course blobs (read-only replicas OK) |
| App tier | 4–8 × 8–16 GB VMs (or containers) | `OPERATOR_ROLE=web`, Caddy/LB in front, sticky not required |
| Job tier | 2 × (active + standby) | `OPERATOR_ROLE=jobs`, shared leader.lock on the volume |
| Postgres (or managed SQLite proxy) | sized for 10k tenant DBs / or one DB with tenant column | Today: one SQLite per tenant; at 10k move to Postgres |
| Redis / queue | small | Optional: replace in-process job claim with Redis for multi-box jobs |
| LLM | same xAI key, higher global cap | Expect ~$600–900/day at 40% DAU × typical; set `OPERATOR_GLOBAL_DAILY_TOKENS` and per-member caps deliberately |

Rough RAM at 10k: app tier holds almost no KB privately (mmap); dominant cost is concurrent request heaps + LLM client buffers. Plan **~64–128 GB aggregate app RAM** and a dedicated job box.

## Deploy switch (this box)

1. Build the pack once (out of process):  
   `PYTHONPATH=. MALLOC_ARENA_MAX=2 .venv/bin/python scripts/kb_pack.py --why bootstrap`
2. Enable split roles: copy `deploy/scale.env.example` → `deploy/scale.env` (or set env in the process supervisor).
3. Start job worker: `scripts/jobworker.sh start`
4. Restart HTTP workers (they load `deploy/scale.env` via `scripts/run.sh`).
5. Confirm `/readyz` → `ready:true`, `kbstore.status` shows `packed` + `embedded`, and RSS per web worker stays flat after traffic.

Rollback: set `OPERATOR_KB_PACK=0` and/or remove `deploy/scale.env`, restart; old pickle path still works. Promote tag: `pre-promote-scale1`.

## Load test gate (before promote)

- 700-member simulated ramp (read-only + chat stubs), p95 turn < 20s, 0 cross-tenant leaks, web worker RSS flat (no multi-GB climb), job worker sole holder of leader.lock.
- Full suite + new-member end-to-end after this tag is promoted.

## Waiting on Junior

Hosting sized per this plan (16–32 GB now; multi-box for 10k), Stripe/Calendar/email/Twilio/Meta for fully live (not practice), legal, support email, off-site backup, MBang likeness consent.
