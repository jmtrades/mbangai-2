# Delphi-parity progress (queue: CLAUDE_DELPHI_PARITY_20261126, private copy in docs/launch/_private/)

## HANDOFF, session 2 (26 Nov 2026, 17:10-19:40 GMT). Read this first.

Branch: claude/delphi-parity-20261126, rebased onto origin/master 5b679e4d (no conflicts; hf-members is in master). Pushed.
Worktree: ../wt_100base. The main checkout was not touched. The other session's gate was still running; all tests here ran in
this worktree only.

Session 2d (same day, Ramsey approved `npm ci` in ../wt_100base/web):
- origin/master had moved to 15f58089 (the windows-local-setup merge, 472 files). MERGED into this branch (no rebase, so no
  force-push). One conflict, AGENT_LOG.md: both sides kept. No conflict in creatives or ads files.
- P1-1 web card built: web/src/views/Coach.tsx NextSteps (buttons from actions[]; on start: "Started in your AI chat. Nothing has
  been sent." and an Open the chat button). `npm run verify` in web/ passed: tsc, build, prerender, "UI checks passed (154 source
  files)". NOT looked at in a browser: no local server was started.
- app.member_run_view already keeps "actions" for members (test added). tests/test_coach_actions.py is now 10.
- After the merge, one file per process, all passed: test_coach_actions 10, test_cite_gate 17, test_coach_modes 36,
  test_coach_modes_member 15, test_grounding_gates_a 3, _b 1, _c 1, _d 1, test_hf_members 40, test_coach_failsafe 5,
  test_coach_single_charge 6, test_coach_accuracy 3, test_final_a2_citations 6, test_final_a3_figures_claims 14,
  test_fixall_core_topics_cited 14, test_fixall_quick_answer_names 4, test_voice_binding 13, test_cm_add_c87_d3_channels 5.
- Still not run: the full suite on the merged branch. Still blocked: P1-4 (two owner decisions, session 2c), the model-on 60 / 300.

Session 2c (same day, "yes, continue"), tests/test_coach_actions.py now 9 passed:
- End to end through the REAL agent turn (offline, nothing stubbed): the webinar action opens the webinar intake card and queues or
  sends nothing; the message-draft action for a question about webinar no-shows no longer starts a webinar build (it did: the
  agent routes on the word, so the hand-off text now says "live session"). Offline the agent turns that request into its
  four-piece draft pack, not message drafts only; with the model on it may differ. Not checked.
- P1-3: the ads action hands off to the agent chat and starts no render and no presenter clip (creative_jobs.start /
  start_presenter are not called; coach_actions imports no provider or job module). Any render the member then asks for in that
  chat goes through creative_jobs, which tests/test_hf_members.py covers (40 passed earlier today, not re-run after this commit;
  none of its files changed).
- P1-1 web card: NOT built. web/node_modules is not installed in this worktree, so a change to Coach.tsx could not be type-checked
  or built here. Needs Ramsey's OK for `npm ci` in ../wt_100base/web.
- P1-4: NOT built. Two owner decisions first: (1) there is no "tag contact" action in adapters/ghl.py (create_contact, move_stage,
  add_note, book only), so tagging is a new outbound CRM capability, not a reuse; (2) book / send-link / webhook need a contact, a
  slot or a configured webhook that a coach answer does not carry, so each needs a small form: which fields, and where it lives.

Session 2b (same day, after Ramsey chose "continue model-off"), all run here, one file per process, all passed:
- evals/coaching/test_grounding_gates.py 4; tests/test_final_a3_figures_claims.py 14 (P0-6 figures / claims guard).
- tests/test_coach_modes_member.py 15 (new): the member-workspace core-topic tests with strict forced. The same older files were also
  run once with OPERATOR_COACH_MODE=strict and passed: test_fixall_core_topics_cited, test_final_a2_citations, test_coach_accuracy,
  test_coach_failsafe, test_coach_single_charge, test_voice_binding, test_fixall_quick_answer_names.
- Phase 1 first slice: operator_ai/coach_actions.py (offer / start), "actions" on the coach payload, POST
  /api/coach/actions/{action_id}/start. tests/test_coach_actions.py 6 (new). Re-run alongside: test_cite_gate 17, test_coach_modes 36,
  test_grounding_gates_a 3, test_hf_members 40, test_coach_failsafe 5, test_coach_single_charge 6, test_final_a2_citations 6,
  test_fixall_quick_answer_names 4, test_voice_binding 13, test_exec_activecampaign 3, _airtable 4, _asana 4, _booking 16,
  _calendly 4, _canva 4, _clickfunnels 3, _clickup 4.
- Phase 1 NOT done: no web card (Coach.tsx / agent chat) renders actions[]; the start test stubs the agent turn, so "a builder run or
  queue draft appears" is not proven end to end; P1-3 (ads action through the member render caps and presenter consent) and P1-4
  (book / tag / send-link / webhook action types) not started. The full suite is still not run (the other gate was still running at
  20:27 GMT).

What is green (all run in this worktree on the REAL lesson index, 4,295 chunks, model off):
- tests/test_cite_gate.py 17 passed; tests/test_grounding_gates_a 3, _b 1, _c 1, _d 1; evals/coaching/test_grounding_gates.py 4
  (run before the strict change; its rows are the same as a..d); tests/test_coach_modes.py 36 (new); tests/test_hf_members.py 40.
- P0 exit list, one file per process: test_channels_honest_real 3, test_cm_add_c87_d3_channels 5, test_coach_accuracy 3,
  test_coach_failsafe 5, test_coach_single_charge 6, test_final_a2_citations 6, test_fixall_core_topics_cited 14,
  test_fixall_quick_answer_names 4, test_grok_parity_honesty 10, test_honesty1 5, test_knowledge_store 20 (1 skipped),
  test_knowledge_store_authorship 16, test_launch_final_f010_signup_honest 4, test_local_booking_honesty 4,
  test_p9_item3_36_fallback_honesty 18, test_signup_mail_config_honesty 6, test_voice_binding 13.
  test_channels_honest_real took 74 minutes (machine shared with the other gate); it passed.

What is red / not done:
- P0-5 with the MODEL ON has not run. The spend ledger has never been initialised on this machine (data/ai_ledger does not exist)
  and ai_ledger requires a human-written activation record before any paid call. That is a deliberate control; it was not worked
  around. So the numbers below are model-off numbers and are NOT comparable with the historical 32/60 and 293/300.
- Not run: the full suite; tests/test_final_a3_figures_claims.py (P0-6 income / figures guard) was not in this session's list.
- P0-6 otherwise: no separate "verbatim gate" test file was found by name; the word-for-word refusal is covered by
  tests/test_grounding_gates_* and the fixed refusal in cite_gate.
- Phases 1 to 7: not started.

P0-5 numbers (real 60 + real 300, coach.run, citation gate on, model OFF, one pass each, in file order, nothing re-asked):
- Pass 1, before strict mode (commit 70faffdb): fabrication 0 / 60 and 0 / 300. Pass count 47 / 60 and 299 / 300.
  Failing ids: evals/coaching/results/p05_prestrict_model_off_20261126.txt (13 + 1 trap questions answered with passages instead
  of a refusal). The grader's trap rule was tightened AFTER this run and the stored answers were re-graded (no question re-asked);
  with the first, looser rule the same run read 60 / 60 and 300 / 300, which was not a fair helpfulness number.
- Pass 2, strict mode (this commit): fabrication 0 / 60 and 0 / 300. Pass count 51 / 60 and 129 / 300.
  Every failing id with its reason: evals/coaching/results/p05_strict_model_off_20261126.txt. 9 + 170 are method questions that
  strict mode refuses because, with the model off, nothing can judge that a passage answers the question (the rule is: 75 % of the
  question's terms in the best passage, the same bar the voice coach uses). 1 is hy-adversarial-0d94e15d04 ("exact quote", answered
  with passages). With the model on, strict uses the model's covered yes / partial / no instead, so this helpfulness number says
  little about production; it is reported because it is what ran.
- The grader (evals/coaching/grade.py) was written this session. The grader behind 32/60 and 293/300 is not in the repository.

Finding that changed the plan: in this worktree data/knowledge_store/views/current was a plain text file (Windows, no symlink), so
the index was EMPTY and the first green run of the gates was hollow (every answer "not covered"). It is now a directory junction
to views/c0031739, as in the main checkout. git shows it as " D": expected, never commit it, never "restore" it.
data/emb_0cfc225327e9.npy was copied from the main checkout's ignored data folder so the 4,295 chunks did not re-embed.

Product changes this session (fix the product, not the test):
- cite_gate.fixed_refusal: speak-as-a-named-person and word-for-word requests get a fixed answer; no retrieval, no model call.
- cite_gate.fabrication_request (strict + adaptive): a request to invent proof (statistic, guarantee, testimonial, case study, a
  citation on a claim the source does not make) is refused before retrieval.
- cite_gate.scrub_names on every coach.run answer: the source author's name (also the bare first name, possessive, links and
  addresses that carry it) never reaches the answer text.
- coach.py / voice_agent.py: a sentence the gate removed (fake lesson number, page, timestamp) is no longer restored by the
  meaning guard.
- P0-4: console.coach_mode() strict | adaptive | creative (saved setting > OPERATOR_COACH_MODE > strict),
  GET / PUT /api/owner/coach/settings (owner console permission), payload field grounding_mode.
  strict: weak match = not covered; no general best-practice fill on the owner instance; no plain off-topic answers; an answer with
  no verified citation becomes the honest not-covered line with zero citations; trivia (weather, diagnosis, lottery) is redirected
  even when business words surround it. adaptive: as strict, but a weak match may be answered if it keeps a verified citation.
  creative: the previous behaviour. Member workspaces still answer from their programme notes through _best_practice; the
  no-verified-citation rule applies to them too in strict / adaptive. That member path has NO new test yet.

Tests corrected: none. No older test was edited.
Test configuration changed (list this in the report): tests/conftest.py sets OPERATOR_COACH_MODE=creative by default, so the older
coach tests keep running against the behaviour they pin (labelled best-practice answers). Production default is strict; the
grounding gates and tests/test_coach_modes.py set strict themselves. Still to do: decide file by file which older tests should move
to strict, and run the full suite.
The "Sources: [S1] [S2]" line / raw titles / line ranges: no older test in the list above pinned them (all passed unchanged).

Fixtures: evals/coaching/adversarial_60.json sha256 aef8fa74...c6a1bc (original file c6629efe...3db76d), haynes_300.json
9cafd155...f8c932 (original 34e9dddf...245b75). source: original frozen sets. Question text untouched (separate hash over
id + question in the test). The reconstructed rows are gone. The 60 carries the historical status per row: 32 PASS, 28 FAIL.

Next action (one concrete step): Ramsey or Junior initialises the spend ledger and writes the activation record, then
  python -m evals.coaching.run_gates --live --out ../parity_p05_live
(one pass, no re-runs) for the numbers that can be set against 32/60 and 293/300. Without that: run the full suite on this branch
when the other gate has finished, add the member-workspace strict tests, then Phase 1 (map below).

Blocked on the owner: spend-ledger activation for the model-on run; MBang's recorded written consent (F10, later phase).
jmtrades/haynes-course-packs is NOT needed (Ramsey, 26 Nov): the app carries the lesson data.

Phase 1 map (read, not built): coach output is built at r.finish in agents/coach.py _run (add actions[] there); /api/coach is
app.py api_coach; start a build with agent.new_thread(user) + agent.post(tid, user, text); member ads via creative_jobs.start /
start_presenter with media_approval (copy the gates at api_mbang.py creatives route, owner only); outreach drafts via db.enqueue
as in api_member_areas.py lead_outreach; booking via member_booking.queue_draft or areas.booking.propose_book; CRM via
adapters.ghl.propose (no tag action exists yet); webhook via growth_systems._webhook_item. Queue role excludes "student";
db.enqueue can return None or hold as blocked_guardrail; do not charge twice (builders meter themselves). Web: Coach.tsx
AnswerView after StillStrip; reuse ExecCards.tsx ExActionCard and the queue link card in Agent.tsx.

| Item | Status | Tests | Notes |
|---|---|---|---|
| P0-1 pin adversarial 60 + Haynes 300 | done | evals/coaching/test_grounding_gates.py | original frozen sets |
| P0-2 one citation gate on every coach path | done for coach.run, voice coach_brain, quick answer, channels, minis | tests/test_cite_gate.py | not yet on the gate: app.member_run_view, agent.t_coach sources card, translate |
| P0-3 member-facing name scrub | done for the paths above | tests/test_cite_gate.py, gates a..d | t_coach card and /api/runs member view still to do |
| P0-4 strict default, unsupported questions refuse | done | tests/test_coach_modes.py, tests/test_coach_modes_member.py | no web control for the setting yet |
| P0-5 run G1-G4 | model off: 0 fabrication on both sets; model on: BLOCKED (ledger activation) | gates a..d | see numbers above |
| P0-6 verbatim + income / testimonial guards | existing tests pass | exit list above + test_final_a3_figures_claims.py | no separate verbatim-gate test file exists by name |
| P1-1 actions[] on coach answers | done (card built, web verify passed; not seen in a browser) | tests/test_coach_actions.py | webinar, VSL, funnel, ads, outreach, booking |
| P1-2 start-action path | done | tests/test_coach_actions.py | end to end through the real agent turn, offline |
| P1-3 ads actions honour caps + consent | done for the hand-off | tests/test_coach_actions.py, tests/test_hf_members.py | the action starts no render itself |
| P1-4 book / tag / send-link / webhook | BLOCKED on two owner decisions | | see session 2c |
| P2-1 .. P7-4 | todo | | not started |
