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
    OPERATOR_TRANSCRIPTS=/course/transcripts OPERATOR_SOPS=/sops OPERATOR_COURSE_DIR=/course \
    FORWARDED_ALLOW_IPS=*
RUN apt-get update && apt-get install -y --no-install-recommends curl tesseract-ocr && rm -rf /var/lib/apt/lists/* \
 && useradd --system --uid 10001 --home /app operator
WORKDIR /app
COPY requirements.lock ./
RUN python -m venv .venv && .venv/bin/pip install --no-cache-dir -q --upgrade pip && .venv/bin/pip install --no-cache-dir -q -r requirements.lock \
 && sha256sum requirements.lock | cut -d' ' -f1 > .venv/.lock.sha256
COPY operator_ai/ operator_ai/
COPY scripts/ scripts/
COPY deploy/healthcheck.sh deploy/offsite_backup.sh deploy/
COPY --from=web /web/dist web/dist
RUN mkdir -p /data /backups && chown -R operator /data /backups
USER operator
VOLUME ["/data", "/backups"]
EXPOSE 8850
HEALTHCHECK --interval=30s --timeout=20s --start-period=600s --retries=4 CMD ["/app/deploy/healthcheck.sh"]
# only Caddy (same compose network) can reach this port; proxy headers carry the real client IP for sign-in throttling
CMD ["sh", "-c", "exec .venv/bin/uvicorn operator_ai.app:app --host 0.0.0.0 --port ${OPERATOR_PORT} --proxy-headers --forwarded-allow-ips \"${FORWARDED_ALLOW_IPS}\""]
