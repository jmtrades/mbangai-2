# Voice API

The in-app voice call (Chat, "Start call"). The provider is a mock in this build: nothing is dialled and nothing leaves the server.
Every route needs a signed-in session with the `voice` feature. Writes need the `X-CSRF-Token` header (the `opai_csrf` cookie value).

## POST /api/voice/start

Starts a voice session. **Consent is required.**

Request body (JSON):

| Field | Type | Required | Meaning |
|---|---|---|---|
| `consent` | boolean | yes, must be `true` | The caller agrees to the call being transcribed and saved to their chats. Only the JSON value `true` counts; `"true"`, `1`, a missing field or `false` do not. |

```http
POST /api/voice/start
Content-Type: application/json

{"consent": true}
```

Responses:

| Status | Body | When |
|---|---|---|
| 200 | `{"session_id": 12, "quota": {"quota_min": 60, "used_min": 0, "left_min": 60}, "provider": "mock"}` | Consent given and minutes left this month |
| 400 | `{"detail": "Voice calls need the caller's consent to record and transcribe first. Send {\"consent\": true} in the request body."}` | `consent` is not `true`. No session is created. |
| 400 | `{"detail": "Monthly voice minutes used up."}` | The monthly quota is spent |

The session row records `consent = 1` and the audit log records `voice_started` with "consent given".

### What the interface sends

`web/src/views/Chat.tsx` (the `VoicePanel`): the "Start call" button is disabled until the consent box ("I agree to this call being
transcribed and saved to my chats. I can delete it later.") is ticked, and the click posts `{ consent }` with the box's value, so the
interface always sends `{"consent": true}`. `tests/test_review_5f971863.py` checks both the route and that source line.

## POST /api/voice/{session_id}/say

Body `{"text": "..."}` (1 to 4,000 characters). 400 when empty. Only the caller who started the session (or the owner) may use it.

## POST /api/voice/{session_id}/end

No body. Ends the session and saves the transcript to the caller's chats.
