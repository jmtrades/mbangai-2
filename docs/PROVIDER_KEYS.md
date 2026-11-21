# Provider keys: where they come from and how to rotate one (J6)

Rule: on the public host (Render, or any host with `OPERATOR_PUBLIC_EDGE=1`) every provider key is read from the **process
environment only**. No file, database row or settings value is consulted for a provider key there
(`config.secrets_file_allowed()` returns false, so `llm._load_key`, `oauth_connect._secret_file` and
`media_providers._secret` never open `OPERATOR_SECRETS_FILE`). A local dev box may still point `OPERATOR_SECRETS_FILE` at its
own file outside the repository; `OPERATOR_SECRETS_FILE_OFF=1` turns that off too.

Where to see it: owner System panel, `GET /api/owner/command/env` (env self-check). It lists each name with
**present / missing only** (never a value, length or prefix) and a `key_source` line ("environment only" on Render).
The same names-only report is logged once at start-up.

## Env var names (Render: Environment tab of the web service)

| What | Env var(s) |
|---|---|
| AI model (xAI) | `XAI_API_KEY` |
| Images / video (Higgsfield) | `OPERATOR_HIGGSFIELD_API_KEY`, `OPERATOR_HIGGSFIELD_API_SECRET` (optional `OPERATOR_HIGGSFIELD_WEBHOOK_SECRET`) |
| Meta Ad Library research | `OPERATOR_META_AD_LIBRARY_TOKEN` (optional `OPERATOR_FOREPLAY_API_KEY`) |
| Live voice (when connected, J10) | `OPERATOR_LIVEKIT_URL`, `OPERATOR_LIVEKIT_API_KEY`, `OPERATOR_LIVEKIT_API_SECRET` |
| Stripe (platform billing) | `OPERATOR_STRIPE_PLATFORM_SECRET_KEY`, webhook secret as listed in docs/billing/README.md |
| Discord bot | `OPERATOR_DISCORD_BOT_TOKEN` |
| OAuth connectors | the client id / secret names listed per provider in the env self-check (`oauth_connect.PROV`) |

Members' own connected accounts are not provider keys: they live encrypted in each workspace's vault and are never in env.

## Rotating a key (for example the xAI key)

No code change and no deploy of new code is needed.

1. Create the new key in the provider's console. Revoke the old one there.
2. Render: Environment tab, replace the value of the env var (for xAI: `XAI_API_KEY`). Save; Render restarts the service.
3. Render shell: re-run activation exactly as before (see `scripts/ai_activate.py` docstring), for example
   `python scripts/ai_activate.py --approver "Junior" --price-verified-by "<name>" --cap <cap>`, and set the env vars it prints.
4. Check the owner System panel: the key's line reads present, and `/api/owner/command/env` shows `key_source: environment only`.

Never paste a key into chat, a ticket, a commit or a file in the repository. Run `scripts/secret_scan.py --cached` before every push.
