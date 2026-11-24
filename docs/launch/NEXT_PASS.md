# Next pass: findings not fixed in the push that found them

Newest first. Times Europe/London.

## 2026-11-24 (session 5)
- **Deploy switchover 502s.** Push 1b3da393: https://mbangai.com/health returned 502 for about 2 minutes (18:31 to 18:33 GMT) before the
  new instance answered. Earlier pushes looked the same. Check Render's health-check path and zero-downtime settings (Ramsey; no env
  flip from Claude).
- **AG-10 leftover.** creative_jobs._run_inhouse itemises "N credits were used to write the copy" from the workspace balance drop, so a
  parallel job's spend is counted too: use this job's own ledger rows (needs a charge box around the copy write; changes billing, so its
  own pass).
- **AG-27 stall time.** The stall monitor stops a silent turn after 300 s (OPERATOR_TURN_STALL_S default). The verifier saw no reply at
  200 s. A shorter default needs the per-call LLM cap (225 s) lowered first.
- **Load-only test reds (pass alone, fail in the 6-way parallel gate):** test_demo_split owner markers, test_launch_final_security CSP
  on "/", test_ux1_onboard (sqlite lock), test_A02, test_honesty1, test_acceptance_a, test_release_prep hydrated store. The
  corrections file says demo_split and the CSP check were red in the verifier's clean env too; they pass alone here at ec11aa21 and
  later. Find the shared state.
- **Environment-only reds (also red at 3bd166dd):** image_includes_evals and p9_item21 (Docker image file list), dr_gaps (11),
  creative_gate, parity_v5 (GHL sandbox id unset, voice consent), readiness_candidate (worktree sha), release_prep runbook migrations,
  watchdog_policy (2), v1 backup roundtrip (Windows file lock), uploads_scan, web_a11y_static bundles.
