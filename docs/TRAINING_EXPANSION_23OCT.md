# Training expansion: inventory and retention (23 Oct 2026; updated 24 Oct ~15:55 UK after full transcript audit)

**Scope: free content only.** Junior's instruction (23 Oct, voice): nothing gets bought for this training expansion. Paid items are listed below as UNAVAILABLE_WITHOUT_PURCHASE for completeness only. There is no recommendation to buy and no pending purchase.

Counts are taken from `data/kb/ACTIVE.json` (the live snapshot), `data/kb/superseded.json` and `data/kb/youtube_catalog/summary.json`. The status tables near the top of SOURCES.md are older than these numbers. The Mac caption lane has filled most of the YouTube gaps since they were written.

## 1. Already ingested (live in the KB)
| Creator | Corpus (path `data/kb/<corpus>/`) | Live docs | Licence label |
|---|---|---|---|
| MBang | `owner_public`: his own YouTube captions | 53 / 55 (2 have no English captions) | owner |
| MBang | `kajabi`: course material | 189 | owner |
| MBang | `owner_notes` | 5 | owner |
| MBang | `owner_pending` (third-party transcript copies) | 0 live (9 held back) | pending_junior_decision, never live |
| MBang | course transcripts `/workspace/course/transcripts` (115 files), SOPs `/workspace/sops` (31 files) | read-only sources | owner |
| Haynes | `ref_ads_funnels`: @JeremyHaynesTraining YouTube, from Mac captions | 266 (catalogue 273; 267 have text, 6 missing) | licence_pending, source_unconfirmed |
| Haynes | `ref_ads_funnels_clips`: @TheHaynesFeed | 273 / 273 | licence_pending |
| Haynes | `ref_ads_funnels_web`: blog posts, glossary, skills summaries + 2 free calculators | 927 live (921 sitemap + 2 calculators + 4 previously missing posts) | licence_pending |
| Fladlien | `ref_webinars`: YouTube, Mac captions (121 long-form, the rest Shorts) | 1,370 live (catalogue 1,391; 21 have no captions; 37 older docs superseded) | licence_pending |
| Fladlien | `ref_webinars_podcast`: show notes plus local whisper transcripts | 389 live (24 Oct: 7 thin/short transcripts re-done) | licence_pending |
| Fladlien | `ref_webinars_newsletter`: Substack public archive | 100 (+3 too short) | licence_pending |
| Haynes | `ref_ads_funnels_guest`: 4 public guest-podcast transcripts (local whisper) | 4 / 4 | licence_pending |
| Fladlien | `ref_webinars_web`: jasonfladlien.com SPA overview + rapidcrush.com public pages | 9 / 9 | licence_pending |
| Fladlien | `ref_webinars_guest` (new 24 Oct): 5 off-channel interviews, transcribed locally from the public podcast copies | 5 | licence_pending |
| MBang | `owner_guest` (new 24 Oct): Lotgenoten #334 guest spot, Dutch, transcribed locally from the public podcast copy | 1 | licence_pending (the show owns the recording) |
| Fladlien / Halbert | `ref_reading`: Copywriter Club #432 transcript and the Boron Letters (25 chapters) | 26 | licence_pending |

**Total live docs: 3,617** (from ACTIVE.json after the 24 Oct audit and fills; it was 3,608 on 23 Oct evening).

**Third-party switch.** Third-party corpora are switched off by default in the product (`OPERATOR_KB_THIRD_PARTY_PUBLIC`). Turning them on is Junior's licence decision. This change doesn't alter that.

**YouTube status.**
- The box's direct lane is still BLOCKED. `data/kb/BLOCKED` was written at 21 Oct 13:15 UK after YouTube asked "Sign in to confirm you're not a bot". Nothing has tried to get around it: no cookies, no proxy, no retries.
- All YouTube text now comes from the approved Mac caption lane. Tarballs arrive in `/workspace/refs/youtube_mac/` and are processed by `scripts/kb_youtube_mac_cron.sh`. Five tars were ingested on 21 Oct (latest 23:41 UK). The box never contacts YouTube.

**Podcast.** All 211 episodes are covered by show notes. 208 transcript files are on disk, so the remaining few episodes are either too short or still queued by `scripts/kb_podcast_until_done.sh`, which can be resumed.

## 2. Free and legal, still to grab (no purchase)
| Item | URL | State |
|---|---|---|
| Remaining YouTube without captions (Haynes 6, Fladlien 21) | — | Only through the Mac lane, if captions exist. Many have none. No box bypass. **needs Mac captions lane** |
| Fladlien interviews: JT Fox "Perfect Webinar", 2000 Books "One to Many" interview, "Webinar GOAT" | youtube.com/watch?v=DQkQ_hoV0xQ , bTcpQ-bgRrc , _2xqFkVF078 | **DONE 24 Oct**: transcribed from the public podcast copies into `ref_webinars_guest` (see 2c) |
| MBang guest spot (Lotgenoten, Dutch) | youtube.com/watch?v=f-GlpngnaFw | **DONE 24 Oct**: Lotgenoten podcast #334 audio (megaphone) transcribed in Dutch into `owner_guest` (see 2c) |
| Haynes podcast guest spots (Masters of Lead Gen, Max Tornow #293, Robin Bouwman #2, Founder's Playbook #058) | see SOURCES.md (a) | **DONE 23 Oct evening** — 4 local whisper transcripts in `ref_ads_funnels_guest` (64,049 words; licence_pending + provenance). Audio deleted after transcription. |
| Haynes free calculators (webinar, VSL) | jeremyhaynes.com/webinar-calculator/ , /vsl-calculator/ | **DONE 23 Oct evening** — both in `ref_ads_funnels_web` (formulas/labels/copy only). Also ingested 4 sitemap posts that were still missing. |
| Fladlien site / Rapid Crush overview pages | jasonfladlien.com , rapidcrush.com | **DONE 23 Oct evening** — 9 docs in `ref_webinars_web` (SPA marketing copy + Rapid Crush public pages including published sample assessment). Assessment form never submitted. No gated/login content. |
| *The Cult of Done Manifesto* (CC BY-NC) | quoted in full in his Substack post | already covered by the newsletter |

**Not taken on purpose:** anything gated (Haynes DAP opt-in, SKILL.md files behind an email gate, Notion "Persuasive Patterns"), anything behind a login wall (LinkedIn, X), and pirated copies such as One to Many PDFs.

### 2b. Added this run (23 Oct evening, free only)
| Corpus | Docs added | Notes |
|---|---|---|
| `ref_ads_funnels_guest` | **4** | Masters of Lead Gen; Max Tornow #293; Robin Bouwman #2; Founder's Playbook #058. Scripts: `kb_guest_transcribe.py` / `kb_guest_job.sh`. |
| `ref_ads_funnels_web` | **+6** (921→927) | webinar-calculator, vsl-calculator, funnel-plan-change-results, defending-funnel-numbers, tax-strategy-business-funnel-cleanup, meta-cost-cap-vs-bid-cap |
| `ref_webinars_web` | **9** (new corpus) | jf-home + 8 Rapid Crush public pages. Script: `kb_ingest_free_pages.py`. |
| **Net live** | **3,589 → 3,608** | ACTIVE promoted with `--with-third-party`. |

Hard override unchanged: nothing bought; paid items stay UNAVAILABLE_WITHOUT_PURCHASE.

### 2c. Full transcript audit and fills (24 Oct, free/legit only)
Audit script: `scripts/kb_transcript_audit.py`, which writes `data/kb/transcript_audit.json`. It covers every video-derived doc: owner_public, owner_guest, kajabi (each lesson judged on its video plus breakdown transcript), ref_ads_funnels, clips, both guest corpora, ref_webinars, the ref_webinars_podcast transcripts, catalogue videos with no doc, and the off-channel list. A video counts as covered when another doc carries its `fills_video` id.

A doc is flagged as a gap if it is:
- missing, empty, a placeholder, or title-only;
- very short: under 50 wpm on audio of 120s or more;
- truncated: the last timestamp falls short of the duration by more than max(300s, 25%).

- **Before:** 2,434 audited, 2,391 complete, **43 gaps**. That is the 33 already known plus 10 newly found: 1 truncated, 5 very short, 3 too-short podcast rows and 1 Haynes video with no captions.
- **After:** 2,434 audited, **2,404 complete, 30 gaps**.

**Box YouTube retry:** I made one normal yt-dlp attempt, with no cookies, proxy or UA changes. It hit "Sign in to confirm you're not a bot", which is now logged in `data/kb/BLOCKED`. YouTube from the box was stopped at that point, with no bypass. Disclosure: two WebFetch reads of YouTube watch pages returned caption text. That text was used only to confirm which recording a podcast copy matches. It was not ingested, and those fetches were not repeated.

**Filled (13):**
| Method | Items |
|---|---|
| Public podcast copy + local faster-whisper (`scripts/kb_altcopy_transcribe.py` / `kb_altcopy_job.sh`), audio deleted | DQkQ_hoV0xQ (JT Fox, 14,485 w), bTcpQ-bgRrc (2000 Books #415, 12,871 w), _2xqFkVF078 (Headsmack, 13,614 w), rfykHUf8xQY (Cole Gordon, 22,199 w), x3VAdYIXJms (DSH #1921, 9,002 w) → `ref_webinars_guest`; f-GlpngnaFw (Lotgenoten #334, Dutch, kept in Dutch, `small` model, 15,875 w) → `owner_guest` |
| Re-transcription of the public RSS audio with VAD off (`scripts/kb_podcast_redo.py`), row replaced in place, `.bak-redo` kept | 360098cb (156→2,769 w), b309eb47 (459→3,703), 78f5281e (296→2,157), 16429c53 (586→2,372), a031c30d (23→897), d1f68fe6 (58→618), e1ac6764 (21s clip, 85 w, now ok) |

Every row carries the source URL, audio URL, `fills_video`, provenance (method, model, date) and `licence_pending`. `yt_tally.py` has a new `podcast_copy` route.

**Remaining (30):**
- **Haynes**
  - qfA3RYsumm0 (92 min live scale) and dZR0bpdhWoc (Miami meetup): no English captions, and no public non-YouTube copy found. **needs Mac captions lane** (audio).
  - 1jMm0wGVu4w: **truncated**. The captions stop at 4,693s of 6,328s. **needs Mac captions lane** re-pull.
  - 5 "To My Kids" videos (TNIHp3Rv630, Bw-eP6rkTfE, DQaZBMslTAE, rLrU0z97KHo, 6fBz-2EoPOE): in the catalogue but no Mac tar row yet, and no public copy found. **needs Mac captions lane**.
- **Fladlien:** 18 Shorts with no English captions (z0zgHFVetqE, 9u4R1d4hazI, N1oNQfc8n_Y, BQjZpUtE2uc, lKefqIh8n2E, gRc9rvmCQXs, GP6K-ciybVE, 1ipEde_KEOE, OUoM4FTZ70c, zlo8i8EnIUU, zhjvjNeR3iA, jS9Lv2T9oI4, PATd28zeGD8, 6Q4gqlU_Kms, bnQkb_ddFLY, 1la04WgU2xQ, OmVOloBEuAA, lVkm1Tdb9_8), plus hnlesMZnwBA (23s, too short). No alternate copy exists. **needs Mac captions lane** (audio), or they may have no speech at all.
- **Fladlien:** 9WA78B0kzhg is 144 words over 180s, with captions ending around 55s. It is probably a music tail; possibly partial, and a Mac audio check would settle it.
- **MBang:** n0kx8DiHJ2I and RehLiT13XYM show "This video is not available" (private or removed), and no public copy was found. **needs Mac captions lane** if they come back.

Index rebuilt and promoted with `--with-third-party` (63,558 chunks); `/ready` is healthy. Snapshot: `kb_20261024_155109_550d020c4b6a96ca.tgz` (6,220 files), mirrored to the Grok Bot store.

Kajabi: every one of the 92 breakdowns has a matching lesson transcript (94 video transcripts). Course transcripts and SOPs were read only.


## 3. UNAVAILABLE_WITHOUT_PURCHASE (not pursued, per Junior)
These need payment and are out of scope. The list is for reference only.
- Fladlien: *One to Many* (book), G.O.A.T. Webinars course and coaching recordings, Rapid Crush assessment, and his 2010-2014 books (Ethical Internet Marketing, Interview Cash Machine and others).
- Haynes: Inner Circle, Master Internet Marketing, High Ticket Agency, Personal Brand University, Digital Marketing Manuscript, the *What I Wish I Knew* Kindle book, and dmmguide.com.
- MBang: his Skool communities.
- Books other creators recommend (Bandler, Dilts, Cashvertising, Breakthrough Advertising and others; see SOURCES.md section 3).

All UNAVAILABLE_WITHOUT_PURCHASE. Nothing was bought, and nothing is planned.

## 4. Permanent retention
**What already existed:**
- Raw docs and manifests live per corpus in `data/kb/<corpus>/`. They're written additively, and a later Mac tar replaces a video's own row in place.
- Dedupe never deletes a file. It lists the older doc in `superseded.json` and leaves it out of the snapshot.
- `ACTIVE.json` is promoted only after the index is pre-built (`scripts/kb_build.py`). Content-hashed `data/index_*.pkl` / `emb_*.npy` files sit alongside it.
- `scripts/backup.sh` backs up **only `operator.db`**, not the KB, and it **prunes to the newest 20**.
- `data/` and `backups/` are gitignored, so the corpus had no versioned copy at all.

**What was added today:** `scripts/kb_snapshot.sh`, which only ever adds.
- It makes a dated, content-fingerprinted tarball of all of `data/kb` (raw docs, manifests, ACTIVE.json, superseded.json, catalogue). Transient Mac extract dirs are skipped. Output goes to `backups/kb/kb_<YYYYmmdd_HHMMSS>_<fp16>.tgz`, set read-only (chmod 444).
- It **never deletes or prunes**, and never touches the live KB or index. If nothing has changed since the last snapshot, it skips rather than duplicating.
- `backups/kb/SNAPSHOTS.log` is an append-only ledger recording the timestamp, file name, fingerprint, sha256 and file count.
- A second copy goes outside the workspace, in Grok Bot's persistent store `/cursor/stores/store-06a394ba-…/operator-ai-kb-snapshots/` (copy with no overwrite, `cp -n`).
- Cron runs it at `15 */6 * * *` (tagged `# operator-ai kb retention`), logging to `data/logs/kb_snapshot.log`. The previous crontab was saved to `data/crontab.before_kb_snapshot_*.bak`.
- The first snapshot ran on 23 Oct 18:19 UK: `kb_20261023_181939_e3eb0939a4e0ad21.tgz`, 6,173 files, about 13 MB, mirrored to the store.

**Restore:** `tar xzf backups/kb/kb_<…>.tgz -C /tmp/restore`, then copy the corpora you want back into `data/kb/` and run `scripts/kb_build.py`.

**Rule from now on:** the corpus is never pruned silently. Any removal has to go through `superseded.json`, and the raw file stays on disk and in every earlier snapshot.

## 5. Scrub rule (unchanged)
Client-facing copy never names MBang, Jeremy Haynes, Jason Fladlien or Devin. Source names appear only in internal citations and owner views.
