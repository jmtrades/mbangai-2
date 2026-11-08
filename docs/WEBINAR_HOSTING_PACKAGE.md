# Webinar hosting (Zoom Webinar / YouTube Live): approval and dependency package

**Status: UNSUPPORTED in this build. Nothing was created in this session.** No Zoom webinar, no YouTube broadcast, no stream, no
registrant, no token request and no connection test went to any provider while this package was built. The code is the finished internal
interface (`operator_ai/webinar_hosting.py`) behind the same gates as every other outgoing write; `webinar_system.adapters()` reads its
status and keeps saying `supported: False / on: False`. An embedded YouTube/Zoom link in the watch room is a player on a page, not
provisioned live hosting.

This document is the package the owner (Junior) approves or declines. Builder fills the price fields from the provider pages; nothing here
invents a price.

## 1. What is built (internal, not switched on)

| Operation | Zoom Webinar | YouTube Live |
|---|---|---|
| `describe()` | supported False, needs, scopes, what only a real broadcast proves | same |
| `create_event` | `POST /users/{userId}/webinars` (type 5, single showing) | `liveBroadcasts.insert` -> `liveStreams.insert` -> `liveBroadcasts.bind` (three writes under one tap) |
| `add_registrant` | `POST /webinars/{webinarId}/registrants` (+ `occurrence_ids`) | unsupported (YouTube has no registrant API; registration stays on the MBang AI page) |
| `event_readback` | `GET /webinars/{webinarId}` | `liveBroadcasts.list?id=` |
| `attendance_readback` | `GET /report/webinars/{webinarId}/participants` (paged) | unsupported in the Data API (TODO: YouTube Analytics API, separate package) |
| `end_event` | TODO: endpoint not verified on the official page -> returns `unsupported` | `liveBroadcasts.transition?broadcastStatus=complete` |
| `delete_event` (rollback) | `DELETE /webinars/{webinarId}` | `liveBroadcasts.delete` (TODO: page not read, verify before first live rollback) |

Every write refuses (`{"state": "blocked", "why": ...}`) unless all of: the production guard allows outgoing hosting writes; the connection is
complete in this workspace's vault; an approval record exists for exactly this provider + operation + payload + connection generation +
workspace; the connection is still the same grant at call time. One tap = one write. DEMO events and DEMO registrants are never sent.
An answer that never came back is `unknown`: held on the action row and audited (`ex_unknown`), never retried, never given an invented id;
recovery is the read-only readback. Tests: `tests/test_webinar_hosting.py` (offline, FakeNet, DEMO data).

## 2. Provider choice (owner decides; one, both, or neither)

### Option A: Zoom Webinar
- **Plan / cost:** Zoom Pro or higher plan **with the Webinar add-on licence** on the host user. The API returns error code 200 "Webinar plan
  is missing" without it. Price: *from provider page, to be filled by Builder* (plan + webinar add-on, per host, per month/year).
- **App:** a **Server-to-Server OAuth** app in the Zoom App Marketplace (account admin creates it, activates it). Credentials: Account ID,
  Client ID, Client Secret (stored in the workspace vault as connection `zoom_webinar`; never in chat).
- **Scopes:** `webinar:write:admin` (create webinar, add registrant, delete), `webinar:read:admin` (get webinar), `report:read:admin`
  (participant report). Granular equivalents: `webinar:write:webinar:admin`, `webinar:write:registrant:admin`, `webinar:delete:webinar:admin`,
  `webinar:read:webinar:admin`, `report:read:list_webinar_participants:admin`.
- **Rights:** account owner/admin for the app; the host user holds the webinar licence; registrants' consent to be registered on Zoom (their
  name and email go to Zoom).
- **Limits noted on the docs:** create is rate-limited LIGHT, 100 requests/day per host userId.
- **Gives us:** native registration + join links per registrant, a participant report with join/leave times (attendance readback).

### Option B: YouTube Live
- **Plan / cost:** no paid plan; a YouTube channel with **live streaming enabled** (channel verification; first-time enablement can take 24
  hours). Price: *from provider page, to be filled by Builder* (expected none; confirm).
- **App:** Google Cloud project with the YouTube Data API v3 enabled, an OAuth client, and a one-time consent by the channel owner
  (refresh token stored as connection `youtube_live`).
- **Scopes:** `https://www.googleapis.com/auth/youtube` (or `youtube.force-ssl`); `youtube.readonly` is enough for `liveBroadcasts.list`.
- **Rights:** the channel owner's own grant; the authorised user must be permitted to stream live.
- **Limits noted on the docs:** quota cost per method is not stated on the method pages (TODO); `scheduledEndTime` is listed optional but an
  error `scheduledEndTimeRequired` exists (test it).
- **Gives us:** a scheduled broadcast + RTMP stream key for the presenter (OBS etc.), a public/unlisted watch page. **No** per-viewer
  attendance and **no** registrant API: registration and attendance stay on the MBang AI pages.

### Option C: neither (current)
The in-app evergreen room keeps running: uploaded recording or slide deck with spoken notes at the set time, chat, attendance pings, offer
button. Never called live. No new cost, no new scopes.

## 3. Test procedure (only after the owner approves an option)

Nominated account: **an owner-controlled test account** named by the owner in writing (not a client's, not a member's). Nothing runs against
a client workspace until this passes.

1. Builder creates the provider app and licence on the nominated account; the owner pastes the credentials into the connection card
   (`zoom_webinar` / `youtube_live`) of a **test workspace**. Keys never appear in chat or in a commit.
2. Set `OPERATOR_WEBINAR_HOSTING_OUTGOING=1` on that test deployment only (production guard switch; it is off by default in production).
3. Create a DEMO-free test event titled `TEST - delete me - <date>` with a start time at least 2 hours ahead; approve the card (one tap).
   Expected: `state: created` with the provider id; the card shows the provider's own id and URLs (never the Zoom `start_url` or the
   YouTube stream key, which are credentials).
4. **Native readback:** open the provider's own dashboard (Zoom web portal > Webinars; YouTube Studio > Live) and confirm the event exists
   with the same title and start time; run `event_readback` and compare the provider id, start time and (YouTube) `lifeCycleStatus`.
5. Zoom only: add one test registrant (an owner-controlled address); confirm the registration email arrives and `add_registrant` returned a
   `registrant_id`; confirm the person appears under the webinar's registrants in the Zoom portal.
6. Join as that person at the start time for 2 minutes, then end from the host controls (Zoom) or `end_event` (YouTube: `complete`).
7. Zoom only: `attendance_readback` after the webinar ends lists that person with join/leave times; compare with Zoom's own report page.
8. Record the results (ids, times, screenshots of the native pages) in this file under "Proof" before anything is switched to supported.

## 4. Rollback

- Zoom: `delete_event` (`DELETE /webinars/{webinarId}`, approval-gated) removes the test webinar; confirm it is gone in the Zoom portal.
  `cancel_webinar_reminder` is left `false` so no email goes to registrants; delete the test registrant first if an email would be wrong.
- YouTube: `delete_event` (`liveBroadcasts.delete`, approval-gated; verify the page first) removes the broadcast; the stream resource can
  stay (it holds no audience) or be removed in YouTube Studio. Confirm in YouTube Studio > Live.
- Unknown outcome during the test: do **not** retry. Run `event_readback`; if the object exists, delete it with `delete_event`; if not, the
  held action stays `unknown` until the owner checks the provider's page and closes it.
- Remove the test credentials from the test workspace's connection card afterwards (generation moves; any leftover approval is void).

## 5. What a real broadcast would prove (and nothing else can)

- The licence/scopes are right (the API accepts the create and the report calls).
- The event the provider shows matches what the member saw on the card (title, start time, duration).
- A real person can register, join and be read back by name/time (Zoom) or the broadcast reaches `live` and `complete` (YouTube).
- Until that proof is recorded here, `describe()` stays `supported: False`, the chat never offers "I'll create the Zoom webinar", and the
  room keeps saying what it is: a scheduled showing, not live video hosting.

## 6. Decisions requested from the owner

1. Option A, B, both, or C (stay as is)?
2. Which owner-controlled account is the nominated test account?
3. Approve Builder to create the provider app(s) and fill the price fields above (no payment without a separate OK).

## Proof

_(empty: nothing has been created or tested on any provider)_

## Sources read for this package (official pages, 2026-11-08)

- https://developers.zoom.us/docs/internal-apps/s2s-oauth/
- https://developers.zoom.us/docs/api/meetings/ (Webinars and Reports tags: Create a webinar, Add a webinar registrant, Get a webinar, Delete a webinar, Get webinar participant reports)
- https://developers.zoom.us/docs/integrations/oauth-scopes/
- https://developers.google.com/youtube/v3/live/docs/liveBroadcasts/insert
- https://developers.google.com/youtube/v3/live/docs/liveStreams/insert
- https://developers.google.com/youtube/v3/live/docs/liveBroadcasts/bind
- https://developers.google.com/youtube/v3/live/docs/liveBroadcasts/transition
- https://developers.google.com/youtube/v3/live/docs/liveBroadcasts/list
- https://developers.google.com/youtube/v3/live/docs/liveBroadcasts
- https://developers.google.com/youtube/v3/live/docs/liveStreams
