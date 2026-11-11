# Key rotation runbook

Rotate every key that was ever pasted into a chat: Vimeo, TikTok sandbox, LiveKit, Higgsfield, the Discord bot, Typeform,
Whop, Calendly, Monday and any other. **No code change is needed.** The app reads every key from its env name on each use
(`oauth_connect.env`, which also checks the listed aliases).

## Platform app keys (Ramsey)
1. In the provider console, create the new secret. Keep the old one active if the provider allows two at once.
2. In Render (service `mbang-ai`), open **Environment** and replace the value under the **same name**. The names are in `REDIRECT_URIS.md`.
3. Save, which redeploys.
4. Check that the owner inventory shows the provider as `ready_to_connect` or `connected` and that `missing_env` is empty.
5. Revoke the old secret in the console.
6. If an old alias name, such as `MONDAY_CLIENT_ID`, is also set, delete it so only the canonical name holds a value.

Existing member grants stay valid when the **client secret** changes for most providers, because refresh uses the new secret.
If a provider invalidates grants, members see `ready_to_connect` and reconnect. Nothing breaks silently: a failed refresh
shows `provider_rejected` with "Token refresh failed: reconnect this account."

## Member-pasted keys (manual connectors)
The member opens the connection card, chooses **Disconnect**, then pastes the new key. The vault (AES-GCM, per workspace) moves
the connection's generation, so in-flight actions with the old key stop.

## Vault master key
Follow `docs/RELEASE_RUNBOOK.md` (backups first). The vault key is not a provider key, and rotating it is a separate procedure.
