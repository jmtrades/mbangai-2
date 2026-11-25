# Operator AI → 100%: progress log
Branch: claude/operator-ai-100 (cut from windows-local-setup 67849aa4; Whop work stays parked on parity-20261125)
Started: 2026-11-25 19:38 Europe/London   Last update: 2026-11-25 21:05
Current item/task: W0 baseline (paused at 48 of 641 files) ; W1.2 adapters next
Next action: resume the baseline in ../wt_100base with the files not yet in ../base100_out00.txt / 01 (never alongside a gate), give every red a T0 row and fix it; then make the seven review modules return a ReviewResult (W1.2), then wire loom_review into chat + uploads (W1.3).

Queue file: PASTE_INTO_CLAUDE.md (repo root, uncommitted, never committed). It supersedes the parity prompt; T1 Whop and M1 Meta are out of scope.

## Item status
| Item | % | Status | Last full-suite result |
|---|---|---|---|
| W0 | 20 | in progress | baseline run of all 641 files (alone, clean env) started 20:20 at 67849aa4 in ../wt_100base; results in ../base100_out00.txt / 01 |
| W1 | 10 | in progress | - |
| W2 | 0 | todo | - |
| W3 | 0 | todo | - |
| W4 | 0 | todo | - |
| W5 | 0 | todo | - |
| W6 | 0 | todo | - |
| W7 | 0 | todo | - |
| W8 | 0 | todo | - |

## Task ledger
| Task | Status | Tests (ids) | Files changed | Notes |
|---|---|---|---|---|
| W0.1 leader-lock hang | done (earlier sessions) | tests/test_audit_fixes2.py::test_lock_probe_does_not_steal_a_held_lock | - | No hang since session 8. Two other tests in that file are red on Windows only (chmod 0o600, no flock): see T0 table |
| W0.2 name leak in /api/coaching | todo (verify in the baseline run) | tests/test_coaching.py | - | |
| W0.3 network guard + isolation | todo | - | - | alone.sh already points HTTP(S)_PROXY at 127.0.0.1:9; the autouse socket guard is still to add |
| W0.4 every other red | todo | - | - | Waiting for the baseline list |
| W1.1 calendar port | done (gated, pushed) | tests/test_calendar_port.py (17) | operator_ai/calendar_port.py (new), agents/common.py, outreach_loop.py, goals.py, voice_agent.py, db.py, spend_guard.py, app.py, web/src/views/Queue.tsx | See Decisions 1-3 |
| W1.2 review contract | doing | tests/test_review_contract.py (25) | operator_ai/review_contract.py | Contract + validate done; the 7 review modules do not return it yet |
| W1.3 Loom review | doing | tests/test_loom_review.py (7) | operator_ai/loom_review.py | Module done; not wired into chat / uploads; STT hook missing; video_links.py can pull Loom audio with yt-dlp when OPERATOR_YTDLP is set: must go (never scrape Loom) |
| W1.4 check-in engine | todo | | | |
| W1.5 fulfilment flows | todo | | | |
| W1.6 citations | todo | | | |
| W1.7 lead grades | todo | | | |
| W1.8 no-placeholder gate | done | tests/test_gate_no_placeholder.py (14) | scripts/gate_no_placeholder.py, scripts/gate_no_placeholder_allow.txt | 38 allow-list entries, each with a reason |

## T0 triage table (one row per baseline failure)
Known reds at 67849aa4 before the fresh baseline finishes (from the session 8 gate):
| Test id | Root cause | Fix type (code / stale test) | Commit |
|---|---|---|---|
| test_audit_fixes2::test_login_limiter_is_shared_across_processes | Windows: no flock / chmod 0o600 | todo | |
| test_audit_fixes2::test_backup_catchup_runs_only_when_stale | Windows only | todo | |
| test_grokparity2::test_publish_validation | OSError WinError (path) | todo | |
| test_parity_v5::test_voice_clone_needs_owner_own_voice_and_exact_consent | todo: read | todo | |
| test_parity_v5::test_ghl_live_adapter_against_fake_transport | todo: read | todo | |
| test_readiness_candidate::test_candidate_is_the_git_sha_of_the_running_checkout | todo: read | todo | |
| test_watchdog_policy x2 | slow waits (N-1) | todo | |
| test_dr_gaps x11 | Linux desktop binaries (Xvfb, xauth, xdotool) absent on Windows | todo | |
| test_robustness | 600 s timeout | todo | |
| test_autonomy_acceptance::test_a_webinar_plan_launch_run_and_follow_through | '24h before' reminder missing; red at 67849aa4 too (looks time-of-day dependent) | todo | |
| test_acceptance_b::TestScenario9Content | red in earlier baselines (order / flaky) | todo | |
| test_outgoing_paths::test_direct_senders_only_called_from_approval_hooks | new caller of .create_event (calendar_port) | stale test + code: live adapters now require an approved item; allowed-caller set extended with new assertions | this commit |

## Decisions (choices made without asking)
1. Branch: claude/operator-ai-100 from windows-local-setup, not from parity-20261125, so the parked Whop work is not in it.
2. Push: the queue file says "never push"; Ramsey's message for this session says "push the branch after each group". The branch is pushed
   (Ramsey's instruction is the newer and more direct one). master / main are not touched: the file forbids merges and deploys.
3. W1.1: the current code already has a real Google booking engine (areas/booking + booking_state through exec_hub, applied by
   delivery_bridge for drafts carrying meta.booking). That path is kept as it is. calendar_port is the single slot source and the
   approval path for 'calendar-book' items (Google adapter, GoHighLevel adapter, Demo calendar). member_booking.offer keeps its three
   honest states for messages a real lead reads: a Demo calendar time is never written into a message to a real lead as if it were
   read from the member's calendar (guardrail 4). The voice setter keeps kind 'ghl-change' (test_parity_v5 pins it).
4. Demo calendar busy blocks are seeded in code (weekdays 09:00-10:00, 12:00-13:00, 15:00-15:30 in the calendar's zone), not as rows,
   so the tenant's own local calendar table holds only real bookings.
5. Slots are offered at least 12 hours out (same rule gcal.offer_slots had).

## Conflicts with guardrails (what was not built and why)
- None yet. Open point carried from session 9: rule 5 forbids "MBang" in member-facing text while the customer brand is "MBang AI"
  (web check already bans the name in UI code). To settle at the name gate (W8 / §9.4): flag for Ramsey/Junior, do not guess.

## Full-suite runs (timestamp, summary line, log path)
- 2026-11-25 20:20 baseline at 67849aa4: paused at 48 of 641 files (it starved the gate).
- 2026-11-25 group 1 gate: 130 related files alone, clean env; only baseline reds left (see HANDOFF_AP top).
