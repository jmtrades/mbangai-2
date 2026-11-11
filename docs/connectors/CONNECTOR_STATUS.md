# Connector status (launch package E)

**How to read this.** The live state of every connector comes from the code, not from this file:
- the owner inventory (`connections.inventory()`), whose `launch_state` / `launch_reason` / `missing_env` fields are added in this pass;
- `connector_states.summary()`.

The states are `connected`, `ready_to_connect`, `setup_required`, `provider_rejected`, `redirect_not_registered`,
`pending_provider_review`, `manual_only` and `unsupported`. Members see a fixed sentence and never a raw provider error.
The owner sees env **names**, never values.

**No row is green yet.** A row turns green only after a real connect on Junior's own test workspace plus one read-only call.
This pass did no real connects: the rules forbid real provider calls from the build agent. Every proof column below is
therefore "not proven". The code paths (authorize URL, state, PKCE, exchange, vault, refresh, disconnect) are covered by
mocked tests: `tests/test_oauth_connect.py`, `tests/test_connection_lifecycle.py`, `tests/test_connector_states.py`.

## Items Ramsey owes (E2)
| Item | State shown now | What clears it |
|---|---|---|
| Whop | `provider_rejected`: the secret lacks `oauth:token_exchange` | Turn that permission on in the Whop app. The first successful sign-in clears the state. |
| Salesforce | `provider_rejected`: re-copy the consumer key | Paste a fresh consumer key/secret from the Connected App. The synonyms `_CLIENT_ID` / `_CLIENT_SECRET` are accepted. |
| Square sandbox | `provider_rejected`: 401 `SERVICE.NOT_AUTHORIZED` | Register `https://mbangai.com/oauth/square/callback` (and the localhost:8850 one). Mode stays sandbox. |
| Stripe Connect (test) | `redirect_not_registered` | Register `https://mbangai.com/api/oauth/callback/stripe` in Connect settings (test mode). |
| Close | `redirect_not_registered` | Register `https://mbangai.com/oauth/close/callback`. |
| Netlify | `setup_required` (missing `OPERATOR_NETLIFY_CLIENT_ID`, `_SECRET`) | Create the OAuth app and set both names. |
| TikTok Ads | `setup_required` until `OPERATOR_TIKTOK_APP_ID` / `_SECRET` are set | TikTok approval. Content and sandbox keys are never used as a fallback (tested). |
| Stripe live Connect id | stays test | Part of `docs/launch/PRODUCTION_FLIP.md` section 4. |
| TikTok sandbox vs content | accepted under both names | `connector_states.env_notes()` flags identical values with "confirm that is intentional". |
| Monday alias | `OPERATOR_MONDAY_CLIENT_ID` wins over `MONDAY_CLIENT_ID` (tested) | Optionally remove the old name. |
| Commas | not a one-click provider; no API invented | Stays `manual_only` / `setup_required`. |
| Key rotation | see `ROTATION.md` | No code change needed. |

## Per-connector proof
Every row is "not proven". The full list of providers, redirect URIs and env names is in `REDIRECT_URIS.md`.

| Columns | Status for every provider |
|---|---|
| env present, authorize URL builds, client accepted | check the owner inventory (`missing_env`, `launch_state`) |
| test account connected, read-only call | not proven: needs Junior's consent clicks below |
| refresh, disconnect + revoke, gated sandbox write | mocked tests only |

## Consent links for Junior (one sitting, on his own test workspace)
Signed in as owner on the test workspace, open **Settings → Connections** and press **Connect** on each row whose
`launch_state` is `ready_to_connect`. Each Connect builds a fresh single-use 15-minute `state`, so links can't be pre-made
in a file. After each one, run that card's **Test** button (read-only). The row is then proven: fill in this file with the date.
