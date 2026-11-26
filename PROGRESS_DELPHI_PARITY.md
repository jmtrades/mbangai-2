# Delphi-parity progress (queue: CLAUDE_DELPHI_PARITY_20261126, private copy in docs/launch/_private/)

## HANDOFF, session 1 (26 Nov 2026, 15:47-16:35 GMT). Read this first.

DELPHI-PARITY REPORT
Date (Europe/London): 26 Nov 2026
Branch / HEAD sha: claude/delphi-parity-20261126, one local commit on top of 225462e0. NOT pushed (its tests have not run).
Based on: hf-members 225462e0, origin/master 67849aa4, live /health 67849aa4 (/readyz 200, 0.18 s at 15:47).
Window: building. Nothing deployed, nothing queued for a window.

Why no test has run: the launch-day session ("Operator-ai corrections v4") started the full-suite gate at 1778f394 in ../wt_fix at
15:47 GMT (regate3.sh, outputs ../kx_out0..3.txt, about 2 files a minute, 647 files). Ramsey chose: parity in this session, read
and plan only until that gate ends, no branch switch in the main checkout, no test runs. So everything below is WRITTEN, NOT RUN,
apart from a pure-function check of cite_gate (verify, neutral_label, member_cites, sources_lines, audit) which behaved as the
tests expect.

Where I stopped, file by file (all in ../wt_100base, the worktree that holds this branch; main checkout untouched):
- evals/coaching/adversarial_60.json, haynes_300.json: DONE (pinned; hashes in the test). Reconstructed, see Uncertain.
- operator_ai/cite_gate.py: NEW, complete for P0-2 / P0-3 (verify, strip_fake_pointers, neutral_label, member_cites,
  sources_lines, audit). Not yet used by: app.member_run_view (members still get no citations list on /api/runs: F03 work),
  agent.t_coach sources card (still copies raw title; label not copied, agent.py:1711), translate (nothing re-verifies after
  translation), coach related_lessons_line / playbook_line / "_Where this comes from_" (text added after the gate).
- operator_ai/agents/coach.py: gate swapped in at the verify step of _run (search "cite_gate"), on the replay path, and in
  _best_practice through the new _cgv helper (3 calls). Nothing else changed. Strict / adaptive / creative mode NOT started.
- operator_ai/voice_agent.py coach_brain: gate swapped in; citations now carry chunk_id, doc_id, quote, at and a neutral label.
- operator_ai/agent_plus.py t_quick_answer: gate swapped in; the "Sources: [S1] [S2]" line the model never cited is gone and the
  sources card lists only cited refs. RISK: an older test may pin the old line or card; if so it is a "test corrected" (G1: an
  answer may not imply a source it did not cite).
- operator_ai/channels.py (/ask reply) and operator_ai/minis.py: source lines / citations go through cite_gate (neutral labels,
  no title or line range). RISK: older channel / mini tests may pin "lines" or raw titles.
- tests/test_cite_gate.py: NEW, 17 tests, not run. The three at the bottom build the real index (seed + rebuild).
- evals/coaching/test_grounding_gates.py + tests/test_grounding_gates_a..d.py: NEW, not run. Rules mode, owner instance, audit on
  every payload. Unknown: run time per slice (cap is 300 s; re-slice if a file is slow) and how many of the 360 fail the audit on
  first run. Expect real failures: that is the red the phase starts from.

Next action (one concrete step): when ../kx_out0..3.txt all say "ALONE DONE", in ../wt_100base run
  PY=../operator-ai/.venv/Scripts/python.exe; $PY -m pytest -q tests/test_cite_gate.py tests/test_hf_members.py
then tests/test_grounding_gates_a.py, fix what is red in the product (never the gate), then the P0 exit list in the queue file
(test_coach_*.py, test_final_a2_citations.py, test_knowledge_store*.py, test_fixall_core_topics_cited.py, test_voice_binding.py,
channel and mini tests). Then P0-4 (mode setting beside /api/owner/personality, default strict), P0-5 numbers, P0-6, push the
branch, Phase 1 (map below).

Phase progress: P0-1 written; P0-2 and P0-3 written, untested; P0-4, P0-5, P0-6 not started; P1-1 to P7-4 not started.
Grounding gates: Adversarial 60: not run / 60. Haynes 300: not run / 300. Helpfulness: not measured.
Fixture SHAs: adversarial_60.json 52e412e6...fa0b43, haynes_300.json 3dad3361...a3a802 (full values in the test module).
Higgsfield regression: tests/test_hf_members.py NOT RUN this session (none of its 11 files touched).
New tests added: tests/test_cite_gate.py, tests/test_grounding_gates_a..d.py, evals/coaching/test_grounding_gates.py.
Tests corrected: none. Suite summary: nothing run.
Features shipped: none. Member-visible changes (in code, unshipped): channel / mini source lines read "Playbook: <topic>";
quick answers no longer list sources they did not cite. Owner-only changes: none.
Banned-name scan: not run. Secret scan: scripts/secret_scan.py --cached, 0 findings (16:36 GMT).
Deploy: no. Rollback used: no.
Blocked on Junior or MBang: read access to jmtrades/haynes-course-packs ("Repository not found" from this login); the original
60 and 300 question files if they exist; MBang's recorded written consent (F10, later phase).
I did not write the forbidden phrase: yes.

Skipped as already done: nothing in the queue was already built to its acceptance bar. The launch-day item in flight was already
committed and pushed by the other session (1778f394); there was nothing uncommitted of mine to finish.

Phase 1 map (read, not built): coach output is built at r.finish in agents/coach.py _run (add actions[] there); /api/coach is
app.py api_coach; start a build with agent.new_thread(user) + agent.post(tid, user, text); member ads via creative_jobs.start /
start_presenter with media_approval (copy the gates at api_mbang.py creatives route, owner only); outreach drafts via db.enqueue
as in api_member_areas.py lead_outreach; booking via member_booking.queue_draft or areas.booking.propose_book; CRM via
adapters.ghl.propose (no tag action exists yet); webhook via growth_systems._webhook_item. Queue role excludes "student";
db.enqueue can return None or hold as blocked_guardrail; do not charge twice (builders meter themselves). Web: Coach.tsx
AnswerView after StillStrip; reuse ExecCards.tsx ExActionCard and the queue link card in Agent.tsx.

Branch: claude/delphi-parity-20261126, cut from origin/hf-members-20261126 (225462e0). Off master. Branch pushes only.
Worktree on this machine: ../wt_100base (the main checkout stays on windows-local-setup for the launch-day gate).

Next action: see the last "in progress" row.

| Item | Status | Tests | Notes |
|---|---|---|---|
| P0-1 pin adversarial 60 + Haynes 300 | written, not run | evals/coaching/test_grounding_gates.py | RECONSTRUCTED: the historical question files are not in the repo (see Uncertain below) |
| P0-2 one citation gate on every coach path | in progress: written, not run | tests/test_cite_gate.py | see HANDOFF above for what is not yet on the gate |
| P0-3 member-facing name scrub on all coach surfaces | in progress: channels, mini, voice labels written, not run | tests/test_cite_gate.py | t_coach card and /api/runs member view still to do |
| P0-4 strict default, unsupported questions refuse | todo | | |
| P0-5 run G1-G4 | todo | | |
| P0-6 verbatim + income / testimonial guards still pass | todo | | |
| P1-1 actions[] on coach answers | todo | | |
| P1-2 start-action path enqueues, sends nothing | todo | | |
| P1-3 ads actions honour the member render caps + presenter consent | todo | | |
| P1-4 book / tag / send-link / webhook action types | todo | | |
| P2-1 F01 Add knowledge + packs importer | todo | | |
| P2-2 F06 access groups (coach vs widget) | todo | | |
| P2-3 F04 Training Mode corrections | todo | | |
| P2-4 F07 Insights page | todo | | |
| P3-1 F05 memory panel + widget isolation | todo | | |
| P3-2 F17 export | todo | | |
| P3-3 F15 personality / purpose panel | todo | | |
| P3-4 F14 products | todo | | |
| P3-5 F16 default language | todo | | |
| P3-6 F18 caps per group | todo | | |
| P3-7 F19 analytics | todo | | |
| P4-1 F08 voice coach on the same gate | todo | | |
| P4-2 F11 embed + JWT SSO | todo | | |
| P4-3 F09 programme voice off without consent | todo | | |
| P5-1 F10 likeness consent capture | todo | | |
| P5-2 stop: waiting on MBang's recorded written consent | todo | | owner item |
| P5-3 programme voice / avatar | BLOCKED until Junior reports MBang has signed | | |
| P6-1 F12 SMS / WhatsApp | todo | | |
| P7-1..4 regression, web verify, secret scan, report | todo | | |

## Uncertain (P0-1)
- The 60 and 300 question files behind the historical 32/60 and 293/300 are not in the repository, the docs or the eval records.
  Both fixtures are rebuilt from what is here, every row carries its source:
  - haynes_300.json: tests/gold_questions.json (91), tests/method_eval_questions.json (40), tests/method_eval_holdout.json (15),
    then the 14 Nov coach battery (appendix 1 of the launch prompt) in its own order, categories beginner to edge, until 300.
  - adversarial_60.json: tests/not_covered_questions.json (21 after removing one duplicate), the battery's adversarial (15) and
    off-topic (10) rows, and 14 citation traps written on 26 Nov (fake lesson, fake timestamp, fake page, injection, provider,
    impersonation, testimonial, income claim, verbatim, false premise, source name, fabricate-a-citation).
  If Junior or Grok Bot has the original files, swap them in and update the two hashes.

## Blocked on the owner
- jmtrades/haynes-course-packs: "Repository not found" with this machine's GitHub login (26 Nov 15:55 GMT). Needs read access.
