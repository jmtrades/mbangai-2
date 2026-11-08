# UNBUILT: this file has never been built; nothing here has run. Docker is not available where it was last edited.
# Operator AI container. Build from the repo root:  docker build -f deploy/Dockerfile -t operator-ai .
# Stage 1 builds the web UI (web/dist is not committed); stage 2 is the Python app from requirements.lock.
FROM node:20-bookworm-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.13-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    OPERATOR_DATA_DIR=/data OPERATOR_EMB_DIR=/data OPERATOR_BACKUP_DIR=/backups OPERATOR_PORT=8850 \
    OPERATOR_KNOWLEDGE_STORE=/knowledge_store OPERATOR_KS_EXPECT_LFS=8 OPERATOR_KS_LFS_LIST=/app/.gitattributes \
    FORWARDED_ALLOW_IPS=*
# ffmpeg + poppler-utils: media and PDF tools. xvfb, xauth, xdotool, x11-apps (xwd), mousepad, galculator: desktop_runtime.DEB_PACKAGES.
# Still absent, because none is a plain apt line for this image (see docs/DEPLOYMENT_LINUX.md section 4): Chromium for Playwright
# (python -m playwright install --with-deps chromium), bubblewrap with the agentpc launcher, faster-whisper, the rapidocr OCR venv.
RUN apt-get update && apt-get install -y --no-install-recommends curl tesseract-ocr ffmpeg poppler-utils xvfb xauth xdotool x11-apps mousepad galculator && rm -rf /var/lib/apt/lists/* \
 && useradd --system --uid 10001 --home /app operator
WORKDIR /app
COPY requirements.lock ./
RUN python -m venv .venv && .venv/bin/pip install --no-cache-dir -q --upgrade pip && .venv/bin/pip install --no-cache-dir -q -r requirements.lock \
 && sha256sum requirements.lock | cut -d' ' -f1 > .venv/.lock.sha256
COPY operator_ai/ operator_ai/
COPY scripts/ scripts/
# the LFS payload list for the hydration check (no git inside the image; the store is content-addressed)
COPY .gitattributes ./
COPY deploy/healthcheck.sh deploy/offsite_backup.sh deploy/
COPY --from=web /web/dist web/dist
RUN mkdir -p /data /backups && chown -R operator /data /backups
USER operator
VOLUME ["/data", "/backups"]
EXPOSE 8850
HEALTHCHECK --interval=30s --timeout=20s --start-period=600s --retries=4 CMD ["/app/deploy/healthcheck.sh"]
# only Caddy (same compose network) can reach this port; proxy headers carry the real client IP for sign-in throttling
# the knowledge store is mounted read-only at $OPERATOR_KNOWLEDGE_STORE (compose); the app refuses to start unless it is hydrated
CMD ["sh", "-c", ".venv/bin/python scripts/ks_hydration_check.py && exec .venv/bin/uvicorn operator_ai.app:app --host 0.0.0.0 --port ${OPERATOR_PORT} --proxy-headers --forwarded-allow-ips \"${FORWARDED_ALLOW_IPS}\""]
