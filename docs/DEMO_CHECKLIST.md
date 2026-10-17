# Demo checklist (Loom recording)

Click path for LOOM_SCRIPT.md, in the same order with the same timestamps. Everything on screen is fictional DEMO data.

## Before you hit record (5 min)
- [ ] `curl -s localhost:8850/ready` returns `ready`. Do **not** restart anything during the take.
- [ ] Header pill (top right) reads **AI connected** (green). If it reads **AI paused: xAI credits used up**, top up credits first, or record anyway: every agent output then carries a yellow "Rules-only output" banner, and the Demo run offers the last cached full-AI run, if one exists.
- [ ] Do one warm-up **▶ Demo run** with AI connected. That fills the cache, so later takes still have an AI run even if credits run out mid-recording.
- [ ] Browser at 100% zoom, window about 1440×900, no other tabs. Fill in `~$X` in your script (only the figure, $10k-$100k, hedged).
- [ ] Approval Queue: optionally clear old items (reject or archive), so the queue shows only this take's items.

## Take (matches LOOM_SCRIPT.md)
| Time | Click path | What must be visible |
|---|---|---|
| 0:00 | Camera, no screen | Opener line, figure in the first clause |
| 0:20 | **Command Centre** → **▶ Demo run** | Step progress, then a summary: lead scored → routed to a closer; ads objects created **PAUSED**, changes waiting for approval; webinar forecast; trace buttons |
| 1:00 | Click **Sales trace** → click a citation chip (blue) | Transcript or SOP opens at the cited line. Outside research shows as a **green** chip tagged "not course material" |
| 1:40 | **Student Coach** → type `What are the rules for a Thunder Dome test?` → **Ask** | Cited answer from the SOP |
| 1:55 | Same box: `How do I set up TikTok Shop?` → **Ask** | "Not covered by your material", no guessing |
| 2:20 | **Approval Queue** → pick a type in the type filter dropdown → edit a text item → **Approve With Edits** (or **Reject**); point at a held item's reason | Blocked items show the rule that held them |
| 2:40 | **Actions** → point at a *Waiting for owner* change (**Approve Change**) → **Roll Back** on an executed one | Owner-only one-tap approval; rollback |
| 3:00 | **Command Centre** → burst size 500 → **Run burst** | Live progress bar, tiers, setter/closer/nurture split (takes about 4 min; keep talking or cut) |
| 3:40 | **Accountability** → **Run weekly sweep** | 2,000 DEMO students; high/medium/low risk; per-coach lists; drafted nudges (queued, not sent) |
| 4:20 | Role switcher (top right) → **setter**, then **coach**, then **student**, then back to **owner** | Each role sees only its tabs |
| 4:40 | Camera | Close line + one small ask |

## Wording to keep straight on camera
- Ads: the DEMO account's **existing** campaigns are ACTIVE (they are the "current account"). Anything the **agent creates** starts **PAUSED**. Say "everything it creates is paused", not "the account is paused".
- **Diagnose (read-only)** writes nothing. **Propose Changes** only queues approvals. Don't call Diagnose "fixing".
- Never say a price, fee or any $ other than ~$X. Never name the prospect on screen.

## If something goes wrong mid-take
- A yellow "Reconnecting to the server…" bar: the server restarted. Wait about 25 s for the watchdog, then re-click. Nothing is lost (job queue).
- An agent shows the yellow "Rules-only output" banner: AI is out of credits. Carry on; for the Demo run, click the cached **(AI)** trace buttons.
- Burst too slow for the take: start it before the take, or cut and come back.
