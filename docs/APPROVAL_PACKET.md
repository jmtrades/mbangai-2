# Consolidated approval packet

This is one request covering everything Operator AI (brand: MBang AI) still needs from outside the codebase. **Nothing here has been approved, and nothing here has been done.** It contains no secret values. Blank fields marked "you name" are decisions only you can make; I haven't guessed them.

Each gate in section 11 is approved separately. Approving one doesn't approve any other.

## 1. Candidate

| Item | Value |
|---|---|
| Branch | `windows-local-setup` |
| Base | `0bda87a0940f7b7702632eeabfabfdd3184b080a` |
| Candidate SHA | See section 13 |
| Dependencies | `requirements.lock`; `deploy/Dockerfile` is unbuilt |
| Private review evidence | `handoff_private/<sha>/`, rebuilt at the final HEAD |
| Merge target and merge action | You name |
| Merge approver | You name |

Status: controlled evidence only. No row in `docs/BUILD_EVIDENCE_MATRIX.md` is REAL VERIFIED. There has been no Linux run and no independent review.

## 2. Host and runtime

| Need | Detail | Owner | Cost ceiling |
|---|---|---|---|
| Linux server | `docs/DEPLOYMENT_LINUX.md` route A (systemd) or B (Docker Compose). Neither has been run | You name | You name |
| Domain, DNS, TLS | Caddy config prepared and unvalidated | You name | You name |
| Persistent storage and backups | Encrypted offsite target, key holder, restore rehearsal target | You name | You name |
| Member computer runtime | Linux desktop and browser isolation, playwright Chromium | You name | You name |
| Speech engines | `faster-whisper`, `ffmpeg`, plus `piper` or `espeak-ng`, installed on the Linux host | You name | Local, no provider fee |
| Install privileges and access | Sanctioned access method. Never pasted passwords | You name | n/a |
| Local Windows Poppler, Tesseract, Chromium | Only if you still want local PDF and browser checks on this laptop | You | Free |

## 3. Test accounts and people

Owner-controlled test accounts only. No real client or paying customer account is to be used as a test environment.

| Resource | Used by | You name |
|---|---|---|
| Two test tenants, member users and roles | Scenarios 1, 2, 3, 10 | |
| Second, different owned business | Scenario 5 | |
| Consenting recipients (mail, SMS, WhatsApp, Telegram, Slack) | Scenarios 1, 4, 5, 7 | |
| Owned public pages and social accounts | Scenarios 8, 9 | |
| Calendar and CRM location, with provider and scopes | Scenario 4, 7 | |
| HubSpot and GHL source and destination | Scenario 7 migration | |
| Payment account, sandbox and live separately | Scenario 6 | |
| Ad accounts, per platform, with minimum scopes | Scenario 8 | |
| Owned community | Scenario 9 | |

## 4. Mail

Needed: a chosen provider, a verified sender and domain, SPF, DKIM and DMARC, bounce and complaint handling, and one inbox you control. The test is a real signup and reset journey, recording "accepted by provider" and "arrived in inbox" separately. The send path is built and tested only against fakes.

## 5. AI budget

- Budget: **40 US dollars total, with the 15 dollar smoke allowance included.** This packet doesn't change it and asks for no increase.
- A missing ledger is held, not a fresh allowance. No ledger was initialised during this work.
- Needed from you before any paid call: the authoritative ledger identity, prior usage and unknowns, current verified pricing, the remaining proven ceiling, and the exact model and rubric to activate.

## 6. Other costs

No prices are quoted here because none have been verified. For each row you'd set a ceiling, currency, stop switch and who stops it.

| Cost | Recurring? | Ceiling | Stop owner |
|---|---|---|---|
| Hosting and backups | Yes | | |
| Member browser and computer capacity | Yes | | |
| Voice calls | Depends on engine; local engines have no per-minute provider fee | | |
| Video calls, if a provider is ever added | Yes | | |
| PSTN and SMS numbers | Yes | | |
| Media generation | Per use | | |
| Ad spend, including test objects | Per use | | |
| Payment fees and refund costs | Per use | | |
| Load test | One-off | | |

## 7. Rights and legal

- Rights to redistribute the source material and media to members.
- Written consent for any member voice clone or recording, tied to sample, version and identity. No cloning of MBang, Haynes, Fladlien or any other named person.
- Evidence for brand display as "MBang AI".
- Privacy policy and terms.
- Grok embedding rights, API and terms, if that is wanted.
- Host, moderator and support availability for any live event.
- Legal review. The 967 refused-tactic entries are model review only, not legal review.

## 8. Exact external actions

Each row is a bounded test on owner-controlled resources. Before any of them runs, I'd show you the exact payload, recipients or resources and an expiry. Approval would use this wording: "Approve [action] on [resource], payload hash [hash], expiring [time]."

| Scenario | Action | Native readback that proves it |
|---|---|---|
| 1 | Signup and reset mail to your inbox | Provider acceptance, then arrival in the inbox |
| 2 | Two members use real Linux computers; one takes over to log in | Observed screen and control, isolation checks |
| 3 | Real voice call and video call for a nominated member | Heard speech, measured latency, cross-member refusal |
| 3 | Own-voice clone, separately | Provider deletion readback |
| 4 | Enrol one consenting lead; create one calendar booking and CRM update | Provider booking and CRM readback |
| 5 | Publish approved webinar pages; send invitations to named attendees; run a broadcast | Public page hash, attendance from the provider |
| 6 | One small payment, one refund, one deposit | Provider charge, refund and ledger readback |
| 7 | One message per channel; small CRM migration with triggers off | Delivery or reply per channel, field readback, rollback rehearsal |
| 8 | Upload named assets. Create PAUSED objects. Upload audiences. Activate spend. **Four separate approvals** | Objective, placements, budget, currency and exclusions read back from the platform |
| 8 | Remove test objects | Platform readback |
| 9 | Publish one post and one local page; one community action; one support reply | Public readback |
| 10 | Two bounded goals across a worker restart | Provider state compared with task events |
| 11 | Restore into an isolated destination; gradual load test | Hashes, measured RTO and RPO, achieved concurrency |

## 9. Pilot

To agree before a pilot starts: workload, participants, observation period, measurable acceptance thresholds, incident owner, data retention, revocation and rollback. No thresholds are proposed here because voice and video latency haven't been measured on the real host yet.

## 10. Internal work that is still missing

These are gaps in the code. **No account or approval fixes them**, and they shouldn't be read as waiting on you. Each has a strict expected-failure test in `tests/test_acceptance_a.py` or `tests/test_acceptance_b.py`, except where marked.

| Scenario | Not built |
|---|---|
| 1 | Sign out other devices (gap, no test) |
| 4 | Sending an approved offer from the goal engine |
| 4 | Booking from the lead's chosen time |
| 4 | Writing qualified answers to the CRM contact |
| 4 | Permitted browser fallback when no integration exists |
| 5 | A publish step for goal B |
| 5 | Binding publication to a hash of the approved content |
| 5 | Zoom or YouTube broadcast support (gap, not verified, no claim made) |
| 7 | Native send ID and delivery readback |
| 7 | Shared member memory across channels |
| 7 | A real CRM import executor |
| 7 | A real inbound email route (gap, no test) |
| 8 | Ad object cleanup |
| 8 | Native event diagnostics |
| 9 | Stopping use when media rights are revoked |
| 11 | Restore rehearsal that rebuilds a view |
| 11 | Measured RTO and RPO |
| 11 | A harness for the 700-member workload mix |
| All | Support queue caps at 300 items, so older items can hide a new ticket (gap, no test) |

Voice and video call gaps are added in section 12. Procedure links are covered in `docs/MASTER_PROMPT_CHECKPOINTS.md`.

## 11. Separate approval gates

1. Code merge or push
2. Infrastructure provisioning or purchase
3. Production migration
4. Domain, DNS, TLS or public deployment
5. Paid model, media, voice or video activation
6. Each visible send, publication, ad, CRM or payment action
7. PSTN or SMS provisioning
8. Pilot participants and resources
9. Load test and its cost
10. Public release

## 12. Voice and video calls

Built and tested on fakes; see `docs/MASTER_PROMPT_CHECKPOINTS.md` item 4.

Needed from you: a Linux host with `faster-whisper`, `ffmpeg` and `piper` or `espeak-ng`; a nominated member on a real browser with a real microphone and camera; and agreed latency targets after the first real measurements. Local engines have no per-minute provider fee. No paid STT, TTS or video provider is proposed.

Still missing in the code, not waiting on you:

| Gap | Note |
|---|---|
| Chat tools and goals on a call | Calls answer through the voice brains. Actions are drafted for approval only |
| The agent on video | Needs a rendering provider; none is verified or proposed. The screen shows a labelled AI tile |
| The agent seeing the member | Would need a paid vision path. Camera frames stay in the browser |
| Full duplex | Needs a streaming media path. Today it is turn-taking with barge-in |
| Telephone | Separate paid channel, gate 7. A web call doesn't prove it |

## 13. Final candidate

Code commit `84b72843`. The candidate is the final HEAD of the branch, which adds only this evidence on top; the bundle's `MANIFEST.json` gives its full SHA.

Full run at that code commit, Windows only: 5,181 passed, 21 failed, 1 error, 31 skipped, 19 xfailed. All 22 failing ids predate this work and are not cleared. The strict xfails are the not-built lists in sections 10 and 12. Procedure-to-code links remain empty. No independent review has happened.
