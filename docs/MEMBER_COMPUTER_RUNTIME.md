# Member computer runtime (addendum sections 9 and 10)

What runs when a member opens "the computer" beside chat, how it is isolated, how it is watched and controlled, what the chat
shows while it works, and how Builder verifies it on the Linux host. Evidence labels: BUILT = code present, CONTROLLED = exercised in
isolated tests (fixtures, fakes labelled as such), BLOCKED = needs a host or authority this engineering session does not have.

## 1. Runtimes

| Runtime | Implementation | Where it runs | Status |
|---|---|---|---|
| Browser | `operator_ai/agentpc/browser_session.py` `PlaywrightDriver`: headless Edge/Chrome via Playwright, one persistent context per member (`<data>/member_browser/profiles/<sha256(tenant:user)>`), one thread per session | Windows (dev, verified here with Edge) and Linux (Chrome) | CONTROLLED against test-owned fixture pages on 127.0.0.1 |
| Desktop | `operator_ai/agentpc/desktop_runtime.py` `LinuxDesktopDriver`: one Xvfb display per session, ONE allow-listed app, XTEST input via `xdotool`, frames from `xwd -root` (parsed in Python) or `ffmpeg -f x11grab` | Linux only | BUILT; state machine CONTROLLED with a labelled fake framebuffer; real driver BLOCKED here (see section 7) |

Both runtimes sit behind the same session object and state machine (`Manager.start(..., runtime="browser"|"desktop")`). There is no
desktop on Windows: the capability flag reads `unsupported` with the exact missing binaries (`Xvfb, xauth, xdotool, mousepad|galculator`
on the build machine) and starting a desktop session records `failed / runtime_unavailable`. Nothing draws a fake desktop. The member's
own Windows desktop is never used.

## 2. Isolation boundary

Per member + tenant: separate browser profile (cookies persist so a login survives; password manager, autofill and session-restore
snapshots disabled), separate browser process and context, separate per-session artifacts dir, separate desktop home. Exactly one live
session per member. Every browser navigation and sub-request passes the SSRF guard (public http(s) only; redirects re-checked).

Desktop processes (Xvfb and the app) run in their own session/process group with rlimits (address space = `agentpc_browser_mem_mb`,
CPU seconds, 512 files, 256 MB file size, no core dumps), a private `0700` temporary HOME, a private `XAUTHORITY` cookie, `-nolisten tcp`
and a scrubbed environment (no app secrets, no `OPERATOR_*`). They are killed as a group on cancel, expiry, end, or when the supervisor
thread sees any of them exit (`failed / runtime_terminated`).

Not yet: running the desktop under the root sandbox launcher (bubblewrap namespaces + cgroup v2 + the `mbagent` user, as
`sbin/apc_serve.py` does for member apps). Until a `apc_desktop.py` launcher mode exists and passes the staging escape test, the
desktop's process isolation is rlimits + process group + private X auth, and the capability says `unverified` at best.

## 3. Display server and input protocol

- Display: `Xvfb -displayfd <fd> -screen 0 1280x800x24 -nolisten tcp -auth <private file> -noreset` (the server picks a free display
  number and reports it on the fd; no TCP listener). No window manager: the app window is moved to 0,0 and sized to the screen.
- Input: XTEST through `xdotool` (`mousemove --sync x y click 1`, `type --delay`, `key <keysym>`, wheel buttons 4/5). Keys are
  allow-listed (`desktop_runtime.KEYS_OK`).
- Frames: `xwd -root -silent` (ZPixmap 24/32 bpp, either byte order, decoded by `parse_xwd`), or `ffmpeg -f x11grab` when `xwd` is
  missing. Agent/watch frames are PNG; the controlling student's frames are JPEG, rendered in memory, never stored.
- Privacy: there is no DOM on a desktop. While the focused window title looks like a sign-in / password / unlock / verification prompt
  (`SENSITIVE_TITLE`), the agent's view is a solid mask, the agent may not type, and the session asks the member to take over.

## 4. Authenticated transport

- Frames: HTTP polling, `GET /api/browser/sessions/{id}/frame` with `X-Viewer-Token` (or `?vt=`). Viewer tokens are HMAC-SHA256
  signed (key: 32 random bytes in `DATA_DIR/run/viewer_token.key`, 0600, shared by workers), expire after 90 s
  (`OPERATOR_VIEWER_TOKEN_TTL_S`), and are bound to tenant + member + session id + the sha256 of the sign-in token + the session epoch
  (bumped when the session ends). A guessed URL, another member's token, a token from another sign-in, a forged, expired or old token is
  refused (401/403/404). Control needs the student's lease as well (`X-Browser-Lease`), rotated on every reconnect.
- Control/input: HTTP POST. Every POST and the token mint require this app's own `Origin` (or, without Origin, `Referer`) when the
  request is cookie-authenticated; header-authenticated API clients (`X-Session`) are exempt (not CSRF-able).
- Progress: `GET /api/progress/events?after=<seq>` (polling, used by the chat UI) and `GET /api/progress/stream` (Server-Sent Events,
  `id:` = seq, honours `Last-Event-ID`, ends after <= 55 s and the client reconnects).
- Lower latency: uvicorn on this repo has no WebSocket implementation installed. For a WebSocket frame/input channel the deployment
  needs `websockets` or `wsproto` (pip) and a route; not added here (no new dependencies in this pass).

## 5. Lifecycle (persisted: `browser_sessions` + `browser_session_history` in the workspace database)

| State | Controller | Entered from | Leaves to |
|---|---|---|---|
| created | nobody | start (member approved the plan) | starting, canceled, failed |
| starting | nobody | created | running, failed (`runtime_unavailable`), canceled |
| running | agent | starting, resumed | permission_required, login_required, paused, student_control, completed, canceled, expired, failed |
| permission_required | nobody | running/resumed at a `confirm` step | resumed (permit for THAT step + site), student_control, paused, canceled, expired (`permission_timeout`), failed |
| login_required | nobody | password/OTP/CAPTCHA/2FA detected | student_control, paused, canceled, expired (`handoff_timeout`), failed |
| student_control | student (lease) | take control | handback_pending, disconnected (lease lapsed), paused, canceled, expired, failed |
| disconnected | nobody | student's lease lapsed | reconnecting, paused (after `DISCONNECT_GRACE_S`), canceled, expired, failed |
| reconnecting | nobody | reconnect from disconnected | student_control (runtime alive), failed (`runtime_terminated`), paused, canceled, expired |
| handback_pending | nobody | hand back | resumed (binding re-checked), paused (fixable, e.g. approval expired), failed (task/plan/account/connection changed) |
| resumed | agent | handback_pending, permission_required | running and the same set as running |
| paused | nobody | revoke, lapsed grace, fixable re-check failure | student_control, handback_pending, canceled, expired, failed |
| completed / canceled / expired / failed | nobody | as above | retained_for_review (explicit member choice only) |
| retained_for_review | nobody | ended + member chose "keep" (<= 30 days) | expired (window ended, or member deleted the artifacts) |

- A viewer closing the pane is NOT a state change; permitted background work continues and `viewers` drops to 0.
- The agent never takes over from the student: every exit of student_control/disconnected/reconnecting goes through the member.
- Restart: a live runtime cannot survive. On the next lookup, a non-terminal record from another boot whose heartbeat is older than
  `ORPHAN_S` becomes `failed / runtime_lost_restart` (history appended), the chat gets a `failed` event, and an action that was in
  flight (persisted BEFORE every consequential step) gets `outcome_unknown`. Nothing is replayed.
- Renewal extends approval TIME only (same plan hash, steps, site, connection generation; never past the session end; at most 3 times).
- After hand-back the site's visible text must show the expected account when the task names one (`expect_account`), else `failed / wrong_account`.
- Retention: no recordings. Masked agent screenshots of an ended session are deleted after `ARTIFACT_TTL_S` (24 h) unless kept for review;
  the member can delete them at any time (`POST .../artifacts/delete`). State history rows (no pixels, no typed text) remain.

## 6. Typed progress in chat (`operator_ai/task_events.py`)

Event types: action_started, milestone, observation, approval_requested, intervention_needed, blocker, retry_disposition,
outcome_verified, outcome_unknown, canceled, heartbeat, failed. Each has a per-(tenant, member) monotonically increasing seq, task and
action ids, timestamps, actor and account context, a phase (preparing/executing/waiting/confirmed/unknown/stopped) and a safe summary.
Completion words (sent, published, booked, finished, watched, done, ...) are refused unless the event is `outcome_verified` with
evidence; negated/conditional uses and quoted member text are allowed. Secrets, codes, query strings, frames and reasoning-like evidence
keys are stripped. Duplicates (same dedupe key) are one event; late events never move a task backwards; final stays final. A working
task with no heartbeat for the TTL reads "No recent activity"; after 3 x TTL one non-final `outcome_unknown` is recorded. Emitters:
browser/desktop sessions (every meaningful transition, consequential steps, verification) and goal runs (`goals.py`: start, step
results, approval waits, retries, unknown outcomes, reconciliation after restart, cancel/pause/resume, end).

## 7. Deployment prerequisites (Debian 12 / Ubuntu 22.04+)

```
apt-get install -y xvfb xauth xdotool x11-apps ffmpeg mousepad galculator   # desktop runtime (x11-apps provides xwd)
apt-get install -y google-chrome-stable  # or: playwright install --with-deps chromium   (browser runtime)
pip: playwright (already in requirements); optional websockets or wsproto for a WebSocket transport
```
Allow-listed desktop apps default to `{"editor": ["mousepad"], "calculator": ["galculator"]}`; override with
`OPERATOR_DESKTOP_APPS` (JSON). Shells and terminals are refused. The live runtime lives in the web process that started it. With several
web processes, run one per port and set `OPERATOR_WORKER_URL` to each process's own internal address (for example `http://127.0.0.1:8851`):
a `/api/browser/*` request reaching another process is forwarded to the owner and signed in again there. If the owner can't be reached the
member gets a 503 (`worker_elsewhere`), never a false "not found" or a second session. Tested against a stand-in process, not yet on a real multi-process host. `operator_ai/public_proxy.py` already pins each workspace to one worker; forwarding also covers its failover to another worker and deployments without that proxy.

## 8. How Builder verifies on the Linux host

1. Install the packages above; run `python -c "from operator_ai.agentpc import desktop_runtime as d; print(d.probe())"` and expect
   `state: unverified, missing: []`.
2. `OPERATOR_DESKTOP_REAL=1 pytest -q tests/test_member_computer_lifecycle.py::test_linux_desktop_real` (real Xvfb + mousepad: clicks,
   types, and asserts the captured frame changed and the processes are gone after close).
3. `pytest -q tests/test_member_computer_lifecycle.py tests/test_browser_handoff.py tests/test_task_events.py` (the real-browser tests run
   with Chrome there).
4. Manual: open the app, start a desktop session from the computer pane, take control, type, hand back; open DevTools and confirm frame
   requests carry `X-Viewer-Token` and that a copied frame URL fails in another browser profile.
5. Only after 1-4 pass on that host may the desktop flag be promoted (today it never says `available`). Launcher-level isolation for
   desktop sessions (namespaces/cgroups) remains a separate item.
