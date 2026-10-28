# Demo checklist (Loom, about 7 minutes)

Exact click path for LOOM_SCRIPT.md, same sections, same timings. Everything on screen is fictional DEMO data.

## 10 minutes before recording
- [ ] **Settings → Demo workspace → Reset demo to clean story.** Backs up the DB (`data/backups/pre_reset_*.db`), then puts the fictional DEMO data back to a believable cohort: 24 students with six weeks of check-ins, 37 leads, about 18 drafts waiting (incl. the latest webinar chain), 13 realistic student questions answered by replaying saved answers, practice ad account restored. The 2,000-student load test is kept only as a labelled 'Scale test' note. No AI is used; old DEMO drafts are archived. Do this before every take (a burst adds 500 leads).
- [ ] `curl -s localhost:8850/ready` returns ready. Don't restart anything during the take (the watchdog only restarts it if it goes down).
- [ ] Since 21 Oct 12:53 BST, `/` opens the new interface. The Loom script was written for the classic interface: record it at `localhost:8850/classic/`, or follow the same steps in the new one.
- [ ] Header pill (top right). Either is fine for the take:
      - Green **AI connected**: outputs are fresh.
      - Grey **AI offline: saved AI runs replay (labelled)** (no credits, or AI switched off): the take still works start to finish. The Demo run shows a blue "The AI is offline right now" panel with **Sales (AI)**, **Onboarding (AI)** … buttons that open the last full-AI run; the Coach replays its saved AI answer to the same question under a blue **Replayed AI answer** label; Ads Ops replays the saved AI diagnosis and creatives (labelled) while the practice-account objects and approvals are created fresh.
      - To record with zero AI spend on purpose, start the app with `OPERATOR_DISABLE_LLM=1`.
- [ ] Optional, only if Junior has OK'd AI spend: one warm-up **▶ Demo run** with AI connected refreshes the saved run.
- [ ] Settings → **Brand**: set the name the viewer should see (white-label). The Day One page and header use it.
- [ ] **Start a 500 burst now** (Command Centre → burst size `500` → **Run burst**). **AI-written drafts** is off by default: drafts come from your templates and cost no AI credits. Only tick it if Junior has OK'd spend. It takes about 4 minutes; by section 7 it will be finished or nearly finished on screen.
- [ ] Browser at 100% zoom, window about 1440×900, single tab, signed in as **owner** (login screen → **owner**).
- [ ] Line 1 uses the fixed range "$50k-$100k a month" (the only $ you say). Don't read on-screen DEMO figures aloud.

## The take
| # | Time | Click path | What must be on screen |
|---|---|---|---|
| 1 | 0:00 | Camera | Opener line: figure in the first clause |
| 2 | 0:45 | **Day One** (scroll slowly once) | "Day one with [Brand]"; six outcome cards with live DEMO counts and a "You control" line each; the fictional-data note; "The handover" and "Waiting for you now" |
| 3 | 1:30 | **▶ Demo run** | "Step k of N" progress, then a summary: lead scored → routed to a closer; ads objects created **PAUSED** + changes waiting for approval; webinar forecast; trace buttons |
| 4 | 2:30 | **Sales (AI)** (or **Sales trace** when AI is connected) → reply draft is at the top → click a blue citation chip in the setter script → close the modal | Reply starts "Let me make … $50k-$100k a month through …, starting with …"; transcript or SOP opens at the cited line; green "not course material" chip for outside research |
| 5 | 3:15 | **Student Coach** → type `What are the rules for a Thunder Dome test?` → **Ask**; then `How do I set up TikTok Shop?` → **Ask** | Cited SOP answer; then "Not in the course material" / "The course material doesn't cover this". AI offline: each answer carries the blue "Replayed AI answer" label (type the questions exactly as written so the saved answers match) |
| 6 | 4:00 | **Approval Queue** → status **Held by copy rules** (an earlier AI-written draft that used the banned word 'proven'; shows the held reason) → back to open → edit a text item → **Approve With Edits**. Then **Actions** → point at *Waiting for you* (**Approve change**) under Ad changes, and **Roll back**. Then **Ads Ops** → **Build New Test (PAUSED, zero budget)** → the 4-step go-live flow → **Approve go-live** → **Roll back** | Practice-account banner; step 2 "objects PAUSED, every ad set at zero budget"; step 4 turns "Live (practice)" then "Back to PAUSED, zero budget"; history in Actions + Audit Log |
| 7 | 4:45 | **Command Centre** (burst panel) → **Accountability** → **Run weekly sweep** | Burst progress / tiers / setter-closer-nurture split; 2,000 DEMO students, high/medium/low risk, per-coach lists, drafted nudges (queued, not sent) |
| 8 | 5:45 | **Command Centre** Quality cards → **Evals** | Metric cards with targets, pass/fail and trend lines; 113-question set |
| 9 | 6:30 | Role switcher (top right): **setter** → **closer** → **coach** → **student** → **owner** | Each role sees only its own tabs |
| 10 | 6:50 | Camera | Close line + one small ask |

## Wording to keep straight
- Ads: before recording, open **Ads Ops** → **Reset practice account** so the table is clean. It's the practice (mock) account only, with fictional data and no real money; real ad accounts are not connected.
- Ads: the DEMO account's **existing** campaigns are ACTIVE (they're the "current account"). Anything the **agent creates** starts **PAUSED**. Say "anything it creates starts paused".
- **Diagnose (read-only)** writes nothing. **Propose Changes** only queues approvals. **Build New Test** creates PAUSED objects on the mock account.
- The only money you say is the $50k-$100k a month range. No pricing, no client names, no results claims.

## If something goes wrong mid-take
- Yellow "Reconnecting to the server…" bar: the server restarted. Wait about 25 s and click again; nothing is lost (job queue).
- Blue "Replayed AI output" label: expected with the AI offline; carry on. Yellow "Rules-only output" banner: no saved AI run matched (e.g. a question typed differently). Carry on, or re-type the exact question; for the Demo run, click the **(AI)** buttons.
- A card shows an error with **Retry**: click Retry once; if it persists, switch tab and come back.
- Burst still running at section 7: fine, the progress bar is the point. Cut if needed.
