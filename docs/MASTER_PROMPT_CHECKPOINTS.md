# Master prompt run: checkpoints

Run requested 2026-11-08. Order: member citation paths, 11 controlled scenarios, approval packet, voice and video calls, procedure links if usage allows, final full run, private bundle. Stops early if weekly all-models usage passes 60%.

## 1. Member citation paths (usage at start: 34%)

Searched every exit a citation can take to a member. Evidence level: CONTROLLED.

| Exit | Before | Now |
|---|---|---|
| Client tenant JSON (`app._bind_db`) | Citations rebuilt; only `/workspace/` paths caught in other fields | Any path under this install's roots removed, whatever the folder |
| Student JSON on owner workspace (`_student_json`) | Same filter, same gap | Same fix |
| Agent stream (`api_agent.message_stream`) | Filtered for client tenants only; students had no filter | Students filtered too; JSON-escaped Windows paths covered |
| Source cards in chat (`agent._emit`) | Rebuilt to the member shape | Unchanged |
| `/api/source`, coaching, critique, diagnostic, `/api/runs/{id}`, funnel grounding | Fixed in b61cfc0a and 2cf73ec3 | Unchanged |

Not covered: staff roles on the owner workspace (coach, setter, closer) are not members and don't pass through this filter. Browser stream (`api_browser`) carries screen frames, not citations, and was not changed.

Tests: 182 passed, 1 failed, 4 skipped. The failure is `test_deception::test_live_26_source_lines_cited_in_docs_exist`, "Live #26 breakdown missing", a corpus file check that doesn't touch this code. It was already on the failing list of the earlier full run at `389f3894`.

## 2. Acceptance scenarios, controlled (usage: 35%)

`tests/test_acceptance_a.py` (Scenarios 1, 2, 4, 5, 6), `tests/test_acceptance_b.py` (7 to 11), `tests/test_member_calls.py` (3). Evidence level: CONTROLLED. Nothing here is live proof.

| File | Result |
|---|---|
| test_acceptance_a with test_goal_scenarios | 44 passed, 6 xfailed |
| test_acceptance_b with neighbouring files | 1,428 passed, 9 xfailed |
| test_member_calls with voice, browser and outgoing files | 204 passed, 7 skipped, 4 xfailed |

Every xfail is strict and carries an assertion of the required behaviour, so the test fails loudly when the step gets built. The list is in `docs/APPROVAL_PACKET.md` sections 10 and 12.

Product defects these journeys found and fixed: signed opt-out ignored; opt-out left an offer approvable; late events reopened leads; a moved booking stayed at its old time; a signed cancellation read as a confirmation; infeasible intake raised; attached file text could add email recipients; replayed provider events made duplicate drafts; an emailed STOP stopped nothing.

Limits: the agents read existing tests for setup but the journeys use fakes at every provider edge. Scenario 10's "restart" clears caches; it doesn't kill a process.

## 3. Approval packet (usage: 35%)

`docs/APPROVAL_PACKET.md`. Nothing in it has been approved or done. Fields only you can decide are left blank.

## 4. Voice and video calls (usage: 35%)

Built: `operator_ai/member_call.py`, `operator_ai/api_calls.py`, `web/src/components/MemberCall.tsx`, and a Call tab in the voice agent screen.

- Hands-free calls: ringing, answered, declined, missed, busy, failed, reconnecting, ended. One live call per member, enforced by a database index.
- Mute, camera, pause listening. Paused or muted audio is refused on the server, and a computer takeover pauses a live call by itself.
- Reconnect keeps the same session and takes no new minutes. A turn running when the connection drops can't finish afterwards.
- `voice_audio`: engine jobs are capped (2 by default), and the recogniser process is kept alive between turns in place of a model load per turn.
- Stage timing is stored per turn and shown on the call.

Disclosed on the screen and in `capabilities`: turn-taking with barge-in, not full duplex. Camera stays in the browser. The agent is a labelled AI tile. Not a phone line or a meeting platform.

Not built (strict xfails): chat tools on a call, the agent on video, the agent seeing the member, full duplex.

Measured: on this Windows laptop with the local System.Speech engine and real synthesised speech, three runs of one sentence: text to speech 1,101 to 1,596 ms, speech to text 1,551 to 2,699 ms, and the words came back correctly. That is one sentence on one machine with no model step. It says nothing about the Linux engines or a full turn.

Not tested: no microphone, camera or speaker was used, and the screen was type-checked and built but never opened. The hands-free speech detection in the browser has never run against a real voice, so its thresholds are untuned. Linux engines remain unrun.

## 5. Procedure-to-code links: skipped (usage: 35%)

Skipped under your condition, not for lack of usage. The links are still empty. Each of the 969 procedures needs its own read to name a real code path and a meaningful test. The reviewed ledger is 4.3 MB, so that is the wholesale re-read you ruled out. Filling links by keyword match would look complete without being true, so I didn't do it. The 967 refused-tactic entries also remain unreviewed by anyone but the model. A bounded version, such as one package's procedures at a time, is possible if you want it later.

## 6. Final full run (usage: 35%)

At code commit `84b72843`, 3 shards, 41 minutes: 5,181 passed, 21 failed, 1 error, 31 skipped, 19 xfailed. Logs and failing ids: `docs/baselines/final-candidate`. Previous full run at `389f3894`: 5,024 passed, 25 failed, 1 error, 31 skipped.

- **No new failures.** All 22 failing ids were already on the previous list. They were not re-examined in this run and are not cleared: each still needs its own classification, and some look Windows-specific only by their error text.
- Four ids from the previous list no longer fail: `test_coaching`, two OpsMigration screen tests, and `test_signup_nocode::test_logout_ends_the_server_side_session`. The logout failure never reproduced and its cause is still unknown.
- An earlier full run at `414841d5` (logs: `docs/baselines/first-final-run-414841d5`) found problems of mine, fixed in `84b72843`: run details lost the path the member filter needs to label citations for students, the filter's cached pattern ignored the configured folders, and the runbook missed a new column. Two more failures came from my partial screen build, fixed by rebuilding with the project script.

No Linux run. No independent review. Nothing is REAL VERIFIED.

## 7. Private bundle

Rebuilt at final HEAD with `scripts/make_private_bundle.py`, outside the repository. Its `MANIFEST.json` holds the SHA, counts and secret-scan result.

## Rendered call screen, 2026-11-09

Opened in the browser pane against an isolated server: port 8861, scratch data, no secrets file, no model keys, test voice engine. The scratch data was deleted afterwards. Port 8850 wasn't touched.

- With the microphone refused (the pane blocks it): the screen said "Couldn't connect: Microphone permission was refused." and the call was recorded as failed.
- With a silent stand-in stream injected: voice call answered; Mute, Pause listening and Hang up worked and matched server state; "Do this" returned the on-call note and is disabled while listening is paused. Video call showed the labelled AI tile beside "You. Only on this screen" and ended cleanly.
- New panels on the growth, money and team screens open with no error shown.

Not proven: real microphone, camera, speaker, speech or remote agent video. Only the screen wiring is. A local camera plus an AI tile isn't a video call in the sense the prompt requires. The API still names this mode `video_call`, with `agent_video: false` beside it.

## Completion run, 2026-11-09 (supersedes item 5 above)

Procedure links are no longer skipped: `docs/procedure_ledger/LINKS_SUMMARY.md`. Strict xfails left: the three call rows in `tests/test_member_calls.py` (real media path, agent on video, camera seen by agent). Each is marked BLOCKED with its reason. See `docs/RESIDUAL_CROSSWALK.md`, last section.

## Final run, 2026-11-09

Pin `8db95f010ee9960c338dc971b436e679aad216fc`, tree `c84a2767285a27668d2c662614380ef65e3ec967`. Windows only, 3 shards, about 67 minutes: **5,246 passed, 16 failed, 1 error, 31 skipped, 3 xfailed.** Logs and ids: `docs/baselines/final-completion-8db95f01`. Handoff: `docs/FINAL_HANDOFF_2026-11-09.md`.
