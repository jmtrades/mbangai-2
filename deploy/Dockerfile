# UNBUILT: this file has never been built; nothing here has run. Docker is not available where it was last edited.
# Render (one Docker service, one disk at /data): no env needed beyond PORT; OPERATOR_KS_LFS_TOKEN only if LFS is not cloned.
# Operator AI container. Build from the repo root:  docker build -f deploy/Dockerfile -t operator-ai .
# Stage 1 builds the web UI (web/dist is not committed); stage 2 is the Python app from requirements.lock.
FROM node:20-bookworm-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --include=dev --no-audit --no-fund && test -x node_modules/.bin/tsc && test -x node_modules/.bin/vite
COPY web/ ./
# The last build step (web/scripts/door-assets.mjs) reads the shared brand rule at ../../operator_ai/brand_rule.json, i.e.
# /operator_ai/brand_rule.json here. Without this line the build exits 1 (Render, 15f58089). tests/test_docker_web_stage_inputs.py.
COPY operator_ai/brand_rule.json /operator_ai/brand_rule.json
RUN npm run build

FROM python:3.13-slim-bookworm
# One-disk hosts (Render): everything persistent lives under /data, including the knowledge store, which the entrypoint
# seeds from the copy baked into this image on first boot. Compose overrides these with its own volumes and read-only mount.
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    OPERATOR_DATA_DIR=/data OPERATOR_EMB_DIR=/data OPERATOR_BACKUP_DIR=/data/backups OPERATOR_PORT=8850 \
    OPERATOR_KNOWLEDGE_STORE=/data/knowledge_store OPERATOR_KS_EXPECT_LFS=8 OPERATOR_KS_LFS_LIST=/app/.gitattributes \
    FORWARDED_ALLOW_IPS=*
# ffmpeg + poppler-utils: media and PDF tools. xvfb, xauth, xdotool, x11-apps (xwd), mousepad, galculator: desktop_runtime.DEB_PACKAGES.
# Still absent, because none is a plain apt line for this image (see docs/DEPLOYMENT_LINUX.md section 4) (Chromium is installed further down):
# (python -m playwright install --with-deps chromium), bubblewrap with the agentpc launcher, faster-whisper, the rapidocr OCR venv.
RUN apt-get update && apt-get install -y --no-install-recommends curl tesseract-ocr ffmpeg poppler-utils xvfb xauth xdotool x11-apps mousepad galculator && rm -rf /var/lib/apt/lists/* \
 && groupadd --system --gid 10001 opai \
 && useradd --system --uid 10001 --gid 10001 --no-create-home --home /app operator
# Debian already has an `operator` group (gid 37), so the user gets its own group `opai` (gid 10001). Always chown by number.
WORKDIR /app
COPY requirements.lock ./
RUN python -m venv .venv && .venv/bin/pip install --no-cache-dir -q --upgrade pip && .venv/bin/pip install --no-cache-dir -q -r requirements.lock \
 && sha256sum requirements.lock | cut -d' ' -f1 > .venv/.lock.sha256
# The app's own Python first on PATH, so a plain `python` in the Render shell is the app's interpreter (the system one has no packages).
ENV PATH="/app/.venv/bin:${PATH}" VIRTUAL_ENV=/app/.venv
# Fix 13 Nov (P0 ads): Chromium for the in-house ad designer and the read-only browser: Playwright's own build plus its system
# libraries and fonts, in a shared path the app user can read (operator_ai/chrome_bin.py finds it there). If the download fails the
# image still builds; ads then come out in the simpler Pillow/ffmpeg layout and say so (operator_ai/inhouse_basic.py).
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright
RUN (.venv/bin/python -m playwright install --with-deps chromium && chmod -R a+rX /opt/ms-playwright && rm -rf /var/lib/apt/lists/*)
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/* \
    || echo "build: fonts-dejavu-core not installed; the simple ad layout uses Pillow's built-in face"
COPY operator_ai/ operator_ai/
# Embed the same licensed faces in PDF exports without converting them during a request.
RUN python -m operator_ai.brand_fonts
COPY scripts/ scripts/
# 14 Dec (deploy downtime): PYTHONDONTWRITEBYTECODE=1 above meant every boot compiled all ~330 app modules again before the port
# opened (about 3.5 s of an 8 s import on a fast machine, more on a small instance). Compile once here; Python reads the .pyc files.
RUN .venv/bin/python -m compileall -q operator_ai scripts
# P5 (17 Nov): the approved evals run in the Render shell from /app/evals (evals/visual/run_visual_eval.py + questions.json import
# only operator_ai/). Results go to $OPERATOR_DATA_DIR/evals/, not /app (root-owned). tests/test_image_includes_evals.py guards this.
COPY evals/ evals/
# P9 addendum O2: #/evals reads the eval sets from /app/tests (evaluation.T); only the three JSON sets, not the test code.
COPY tests/gold_questions.json tests/not_covered_questions.json tests/audit_tasks.json tests/
# P9 #21: evals/personal/run_personal_eval.py reads the 3 DEMO members from here (data only, no test code).
COPY tests/fixtures/members3.json tests/fixtures/
RUN test -f evals/visual/run_visual_eval.py && test -f evals/visual/questions.json && test -f operator_ai/ai_pricing.json
# the LFS payload list for the hydration check (no git inside the image; the store is content-addressed)
COPY .gitattributes ./
COPY deploy/healthcheck.sh deploy/offsite_backup.sh deploy/entrypoint.sh deploy/
COPY --from=web /web/dist web/dist
# The knowledge store as committed (Render's clone; a local build needs `git lfs pull` first). Read-only seed for the
# entrypoint. If the clone left LFS pointers here, the entrypoint fetches the payloads on first boot (OPERATOR_KS_LFS_TOKEN).
COPY data/knowledge_store /opt/knowledge_store
RUN .venv/bin/python scripts/ks_lfs_fetch.py --store /opt/knowledge_store --dry-run \
      || echo "build: the knowledge store copy holds LFS pointers; the first boot will fetch them" \
 && sed -i 's/\r$//' deploy/*.sh && chmod 755 deploy/*.sh \
 && mkdir -p /data && chown 10001:10001 /data
# No USER line: deploy/entrypoint.sh starts as root to make a mounted disk writable, then runs everything as `operator` (uid 10001).
VOLUME ["/data"]
EXPOSE 8850
HEALTHCHECK --interval=30s --timeout=20s --start-period=600s --retries=4 CMD ["/app/deploy/healthcheck.sh", "--ready"]
# proxy headers carry the real client IP for sign-in throttling; the bootstrap serves liveness only until the store is hydrated
ENTRYPOINT ["/app/deploy/entrypoint.sh"]
CMD ["--serve", "sh", "-c", "exec .venv/bin/uvicorn operator_ai.container_app:app --host 0.0.0.0 --port ${PORT:-${OPERATOR_PORT}} --proxy-headers --forwarded-allow-ips \"${FORWARDED_ALLOW_IPS}\""]
