# Operator AI

A white-label, agentic AI operator for a growth-operator coaching programme: a student coach that answers from the
programme's own course material with citations (and still answers thin spots in the same method, with provenance shown to the owner only), a work reviewer for ads,
funnels, VSLs and Looms, sales/setter agents, onboarding, accountability, webinar and ads ops, a shared channel inbox
(web chat, WhatsApp, Telegram, SMS, Slack simulators), a voice coach, an agent workspace and an "AI departments" builder, and an "Ask" bar that turns one plain-English request into a cited deliverable across the growth-operator cycle.
Every outgoing action waits in an approval queue and is audit-logged. Live integrations (Meta, Google Calendar, Twilio,
GoHighLevel, etc.) are coded but **switched off by default** and can only be enabled per tenant by the owner.

Stack: FastAPI (Python 3.13) backend in `operator_ai/`, React + Vite frontend in `web/`, SQLite per tenant.
Full feature overview: `docs/OVERVIEW.md`. Architecture: `docs/ARCHITECTURE.md`. Go-live checklist: `docs/LIVE_READINESS.md`.
Hosted deploy (systemd or docker compose + Caddy): `deploy/README.md`.

## Not included in this repository

- **No course material.** Course transcripts, SOPs, the knowledge base, embeddings and indexes are **not** in this repo
  and must be supplied by the owner (licensed for the owner's use only, not for resale). Point the app at them with
  `OPERATOR_TRANSCRIPTS`, `OPERATOR_SOPS`, `OPERATOR_COURSE_DIR` and `OPERATOR_KB_DIR` (see `.env.example`), then build the
  KB with `scripts/kb_build.py` / `scripts/kb_ingest.py`. Without them the coach has nothing to cite.
- **No data.** `data/`, `backups/`, tenant databases, vault keys and caches are git-ignored.
- **No secrets.** All keys and passwords are read from the environment (or a 0600 secrets file). Copy `.env.example`
  to `.env` and fill it in; never commit `.env` or `deploy/.env`.

## Demo data

The pitch-demo workspace (`data/demo.db`, created on first run) and the fixtures in `operator_ai/fixtures/` are
**fictional demo data**, labelled DEMO in the UI: made-up students, leads, phone numbers in Ofcom/555 drama ranges and
`example.com` addresses. Nothing in the demo contacts a real person.

## Run locally

```bash
python3.13 -m venv .venv && .venv/bin/pip install -r requirements.lock
(cd web && npm ci && npm run build)            # builds web/dist, served by the backend
cp .env.example .env && chmod 600 .env          # fill in XAI_API_KEY etc.; export it or use OPERATOR_SECRETS_FILE
set -a; . ./.env; set +a
OPERATOR_PORT=8850 scripts/run.sh               # http://127.0.0.1:8850  (health: /ready)
# keep it alive (watchdog + cron, optional):  OPERATOR_PORT=8850 scripts/ensure_running.sh
```

Sign in: on the login screen pick **Pitch demo** and a role, or `owner_demo` with `OPERATOR_DEMO_PASSWORD`.
A real owner account: `scripts/create_live_owner.py` (password from `OPERATOR_LIVE_OWNER_PASSWORD`, or generated into a 0600 file).

## Tests

Offline (AI disabled, temp data dir). Run one file at a time:

```bash
for f in tests/test_*.py; do .venv/bin/python -m pytest -q "$f" || break; done
```

## Safety defaults

All `live_*` switches are OFF. They can only be flipped with `scripts/tenant_admin.py` and the owner's recorded yes.
Meta objects are only ever created PAUSED, calendar invites and messages wait for an owner tap, and the owner's own
addresses are on a hard never-invite list.
