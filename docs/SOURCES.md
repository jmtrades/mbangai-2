# Knowledge-base sources (internal, 21 Oct 2026)

Internal document. It names the real sources. **None of these names may appear in the MBang-facing UI, marketing or student citations** (see SPEC_MBANG_v2.md §5). Students see neutral method names only: "Programme method", "Webinar method", "High-ticket ads method", "High-ticket funnel method".

**Licence flag (read this first).** "Public" means free to watch. It does **not** mean licensed for use inside a paid product. Everything in table (a) that isn't MBang's own is stored as `licence_status=public_unlicensed` and is **switched OFF** in the product (`OPERATOR_KB_THIRD_PARTY_PUBLIC` unset). Switching it on for a paid product is Junior's call, ideally with written permission from the creator. Nothing has been bought.

Counts were checked on 21 Oct 2026 (yt-dlp channel listings, site sitemaps, Apple Podcasts lookup). "Hours" means videos of 3 minutes or longer.

## (0) Owner material (licence_status=owner, author MBang; usable only for MBang himself: "not for resale")

| Source | Where | Size | Status |
|---|---|---|---|
| MGO course transcripts (Training Library + Sales Training) | `/workspace/course/transcripts` (read-only) | 100 lessons, ~528k words | Indexed since v0 |
| MGO SOPs + course PDFs | `/workspace/sops`, `/workspace/course/*.txt` (read-only) | 33 docs, ~174k words | Indexed since v0 |
| **Kajabi library** (david-mbang-elemva.mykajabi.com): 102 lessons / 101 videos (~60-80 h): Training Library (Weekly Group Calls, LIVE TRAININGS), Sales Training, Resources & SOPs. Owner, for MBang only, not for resale. Top retrieval weight (1.35) | `/workspace/refs/mbang_kajabi/` (read-only, written by Grok Bot; portal untouched): `videos/<slug>/transcript.md` (timestamped) + `breakdown.md` + `frames/` (path stored, images not ingested), `learnings.md`, `sops/`, `assets/`, `videos.csv`, `transcripts_status.csv` (only `done` ingested) | 21 Oct 11:10 BST: **35 of 101** videos ingested (transcripts) + 33 breakdowns (71 Kajabi docs, 1,149 live chunks of 8,861 total), 1 new SOP, 1 asset, learnings notes; 29 SOP/asset files skipped as duplicates of `/workspace/sops`. 23,462 words | `kajabi` corpus; cron every 10 min (`scripts/kb_kajabi_cron.sh`, flock, hash-keyed, auto-promote) |
| MBang's YouTube (Mbang) | https://www.youtube.com/channel/UClZxqXDyAqwECYhoupV8OjQ/videos | 55 videos, ~39 h | `owner_public` corpus: 53 ingested (2 have no original English captions) |
| **mbang_all folder** (Grok Bot pass, 21 Oct) | `/workspace/refs/mbang_all/` (read-only) | 2 live docs, 6,723 words | `owner_notes` corpus (owner, live): signed-SOP digest + 243-rule course rulebook. The 4 signed SOPs (Cold Video Pitch, Show Rate, Mastering VSLs, Retention Star) were already live and are now tagged `authorship=signed`; the other library SOPs are tagged `library` |
| mbang_all YouTube copies | `/workspace/refs/mbang_all/yt_*.md`, `public/tx/*.raw.txt` | 9 docs (5 breakdowns + 4 transcripts), 15,074 words | `owner_pending` corpus, **licence_status=pending_junior_decision, never live**: fetched through a public third-party transcript site. The same 5 videos are already live via YouTube's own captions |
| 1-1 call notes (20 Oct) | `/workspace/refs/mbang_all/1to1_call_2026-10-20.md` | 1 doc | **Live, owner only** (`visibility=owner_only`, Junior 21 Oct 10:59): never in student/coach retrieval, citations or UI; read only via the owner endpoint `/api/owner/notes` |
| Omega Marketing site | https://omegamarketing.me/about | a few pages | Not ingested (marketing copy) |

Note: some "owner" SOPs are other authors' work bundled in MBang's portal (Haynes ad SOPs such as Hammer Them, Thunder Dome and Venus Fly Trap, plus book digests: Breakthrough Advertising, Cashvertising, Boron Letters). They're treated as owner material because they come through his programme, but he may not hold resale rights to them either. Ask him.

## (a) Public: ingestible now (third-party = public_unlicensed, OFF by default)

| Creator | Source | URL | Approx. items | Ingested so far |
|---|---|---|---|---|
| Jason Fladlien | YouTube channel | https://www.youtube.com/channel/UCP6_pxA7BZ0h3vn39syGzAQ/videos | 121 videos, ~34 h | **37** (`ref_webinars`, all webinar/sales-topic ranked) |
| Jason Fladlien | The Jason Fladlien Show (podcast) | https://podcasts.apple.com/us/podcast/the-jason-fladlien-show/id1649795547 (RSS https://anchor.fm/s/b397ec54/podcast/rss) | 211 episodes (audio; show notes ~100-170 words each) | `ref_webinars_podcast`: show notes for all episodes; **117 local transcripts** (faster-whisper on the box, timestamped) as of 14:40 UK. The job is still running, `scripts/kb_podcast_job.sh` resumable |
| Jason Fladlien | Interview: "How to Create the Perfect Webinar" (JT Fox) | https://www.youtube.com/watch?v=DQkQ_hoV0xQ | 1 | 0 |
| Jason Fladlien | Interview: One to Many author interview (2000 Books) | https://www.youtube.com/watch?v=bTcpQ-bgRrc | 1 (63 min) | 0 |
| Jason Fladlien | Copywriter Club podcast #432 (full transcript on page) | https://thecopywriterclub.com/webinars-jason-fladlien/ | 1 | **1** (`ref_reading`, 10,870 words, crawl-delay 10 s) |
| Gary Halbert (1-1 study list) | *The Boron Letters*, all 25 chapters, free on the rights holder's own site ("All Rights Reserved": licence_pending) | https://thegaryhalbertletter.com/Boron/BoronLetterCh1.htm (ch. 4-25: `/Boron/TChapterN.htm`) | 25 | **25** (`ref_reading`, ~32,400 words, crawl-delay 10 s) |
| Jason Fladlien | "Webinar GOAT" interview | https://www.youtube.com/watch?v=_2xqFkVF078 | 1 | 0 |
| Jason Fladlien | Own site + Rapid Crush (webinar framework overview) | https://jasonfladlien.com/ , https://rapidcrush.com/ | a few pages | 0 |
| Jeremy Haynes | YouTube @JeremyHaynesTraining | https://www.youtube.com/@JeremyHaynesTraining/videos | 267 videos, ~170 h | **0**: YouTube bot-check block hit before this channel's turn (see below) |
| Jeremy Haynes | YouTube @TheHaynesFeed (clips) | https://www.youtube.com/@TheHaynesFeed/videos | 86 clips | 0 (low priority: repurposed clips) |
| Jeremy Haynes | Blog | https://jeremyhaynes.com/post-sitemap.xml | 575 posts | **412** (`ref_ads_funnels_web`, webinar/funnel posts first, robots.txt crawl-delay 10 s respected; the rest are still to fetch) |
| Jeremy Haynes | Glossary | https://jeremyhaynes.com/glossary-sitemap.xml | 306 entries | 0 |
| Jeremy Haynes | Agent Skills Library (markdown SOPs he publishes "for use with any LLM") | https://jeremyhaynes.com/skills/ | 39 skills | 0 (good fit, still unlicensed for resale) |
| Jeremy Haynes | Free calculators | https://jeremyhaynes.com/webinar-calculator/ , /vsl-calculator/ | 2 | 0 |
| Jeremy Haynes | Podcast guest spots: Masters of Lead Generation ("Copy This $10,000,000 Funnel System"), Max Tornow #293, Robin Bouwman #2, Founder's Playbook #058 | https://www.buzzsprout.com/2467142/episodes/17631690 , https://podcasts.apple.com/us/podcast/the-max-tornow-podcast/id1486345565 , https://robinjohannesbouwman.podbean.com/e/2-jeremy-haynes-working-with-grant-cardone-secrets-to-effective-marketing-and-becoming-top-1-marketer/ , https://open.spotify.com/episode/2Az48RF6tlJfG3BGrXZGbq | 4+ (no own podcast found) | 0 |
| MBang | Guest spot: Lotgenoten Podcast (Dutch) | https://www.youtube.com/watch?v=f-GlpngnaFw | 1 | 0 |

**YouTube status.** At 10:14 UK YouTube answered "Sign in to confirm you're not a bot" (`data/kb/BLOCKED`). The job stopped and I didn't route around it (no cookies, no proxies, no audio downloads). Before that it took 90 caption files without trouble. MBang's videos had no original English auto-captions, so the job used his uploaded en-GB/en-US tracks; machine-translated tracks are never requested. To resume: wait a few hours, delete `data/kb/BLOCKED` and run `scripts/kb_ingest_job.sh`. It's resumable and skips anything already done. Better still, Junior or MBang can get the files from the source: MBang's own video files, or a creator's permission.

## (b) Needs purchase (not bought; Junior's spend decision)

Prices were checked on 21 Oct 2026. "Third-party" means the price comes from a review or reseller page, not the seller's own page.

| Creator | Item | Price | Source checked |
|---|---|---|---|
| Jason Fladlien | **One to Many: The Secret to Webinar Success** (2018, 346 pp) | Kindle **$9.99**; paperback list $19.99; hardcover $178.38 (marketplace) | https://www.amazon.com/dp/1544500645 (Kindle/hardcover); https://www.allbookstores.com/Jason-Fladlien/author (paperback list) |
| Jason Fladlien | **G.O.A.T. Webinars** (14-session course, 32 slide decks, "Big Book of Webinar Closes") | **$1,497** one-time, or 3 × $599 ($1,797). Third-party report of the official page (June 2026); the official checkout loads its price by script, so I couldn't read it directly | https://www.accessnewswire.com/newsroom/en/business-and-professional-services/goat-webinars-review-2026-explores-jason-fladliens-webinar-train-1179360 ; official https://goatwebinars.com/ , https://rapidcrush.kartra.com/checkout/checkout-d2d8c67d10eada5c3cdcaa21 |
| Jason Fladlien | GOAT Webinars Coaching Recordings | price not found (a third-party page mentions $497, unverified) | https://nicksasaki.com/jason-fladlien-goat-webinars-coaching-recordings-review/ |
| Jason Fladlien | Rapid Crush Webinar Assessment (paid service, not a course) | price not found ("paid engagement") | https://rapidcrush.com/ |
| Jason Fladlien | Ethical Internet Marketing (2011) | price not found | https://www.allbookstores.com/Jason-Fladlien/author |
| Jason Fladlien | Practical Productivity and Time Management (2011) | list $12.99 (availability not checked) | https://www.allbookstores.com/Jason-Fladlien/author |
| Jason Fladlien | The Interview Cash Machine (2010) | list $17.95 (availability not checked) | https://www.allbookstores.com/Jason-Fladlien/author |
| Jason Fladlien | 6 Lessons I Will Teach My Newborn Daughter (2010) | list $12.95 (availability not checked) | https://www.allbookstores.com/Jason-Fladlien/author |
| Jason Fladlien | A Busy Doctor's Guide to Writing a Best Seller (2010, co-author) | list $29.99 (availability not checked) | https://www.allbookstores.com/Jason-Fladlien/author |
| Jason Fladlien | Double Your Productivity in 48 Hours; 7 Super Simple List Building Tactics (2014); Your First 100 Subscribers and Your First $100 Online; How to Make a Small Fortune with Tiny Little $7 Products; Affiliate Stardom; 12 Step Autoresponder Sequence; How to Use the Google Display Network; Offline Marketing Secret for Instant $500 Clients | price not found (2010-2014 short Kindle reports; most look out of print, and only "One to Many" is about webinars) | https://www.goodreads.com/author/list/4222838.Jason_Fladlien |
| Jeremy Haynes | Inner Circle (mastermind) | **$10,000/month** (his own blog, Aug 2026) | https://jeremyhaynes.com/two-offers-1k-10k-month/ |
| Jeremy Haynes | Master Internet Marketing (7-week certification) | **$7,000** one-time (third-party review, Sep 2026; the official apply page shows no price) | https://ippei.com/master-internet-marketing/ ; official https://masterinternetmarketing.com/apply |
| Jeremy Haynes | High Ticket Agency | price not found (only reseller listings, which are not legitimate) | https://jeremyhaynes.com/ (Courses menu) |
| Jeremy Haynes | Personal Brand University | price not found (application only) | https://personalbrand.university/home |
| Jeremy Haynes | Digital Marketing Manuscript | price not found | mentioned at https://ippei.com/master-internet-marketing/ |
| Jeremy Haynes | Book: What I Wish I Knew: Getting Started (Kindle, 71 pp, 2021) | price not found (not checked on the page) | https://www.amazon.com/What-Wish-Knew-Getting-Started-ebook/dp/B091P5GYH8 |
| (competitor) | Jeremy AI | $1,000/month (his blog). Listed for context only: it's the product we're competing with, not a source | https://jeremyhaynes.com/two-offers-1k-10k-month/ |
| MBang | High-Ticket Info Agency (Skool community) | $30/month (Skool listing) | https://www.skool.com/ai-ecosystem-academy-5455/about |
| MBang | AI Staffing Agency (Skool community) | $249/month (Skool listing) | https://www3.skool.com/salespremium-3018/about |

MBang is the customer, so for his paid material ask him for exports. Don't buy it. Never use the "course library" reseller sites that come up in searches: they sell pirated copies.

**Minimum spend for "every Fladlien book + all his webinar material":** One to Many on Kindle ($9.99) plus GOAT Webinars ($1,497) covers essentially all of his webinar method, about $1,507. The older books aren't about webinars. A "buy everything Haynes" option is $7,000 (Master Internet Marketing) or $10,000 a month (Inner Circle). Haynes' free YouTube, blog, glossary and Skills Library cover most of his public method. Buying a course still doesn't licence it for use in someone else's paid AI product. Course terms normally forbid that, so the licence question remains.

## Status update, 21 Oct 2026, 14:40 UK

- **YouTube is still blocked.** `data/kb/BLOCKED` was hit again at 13:15 UK, and there has been no bypass attempt (no cookies, proxies or retries). The Haynes and remaining Fladlien videos are still 0 and listed as blocked.
- **1-1 resources** that weren't free: *One to Many* ($9.99 Kindle) and *G.O.A.T. Webinars* ($1,497) are **needs purchase** (no spend). Not ingested.
- The bought-followers warning from the 1-1 ([9:25]) is now a guardrail rule. The owner's SOP library and "thinking time" stay **source_unconfirmed**.

## Status update, 21 Oct 2026, 15:20 UK

- **Reading lane done:** 26 of 26 texts (43,292 words) in `ref_reading`: the Boron Letters, all 25 chapters, plus the Copywriter Club Fladlien transcript. They're live with the licence_pending label.
- **Exclusions:** Kajabi weekly_20 is out in full. Segments of weekly_21 and weekly_24 are cut by timestamp (docs/GUARDRAILS.md). The same rules drop drug promotion, ban-evasion, stereotyping and Base44/$250-per-sign-up passages from every source.
- **Throttled jobs:** every ingest, embedding, transcription and screenshot job now runs under nice 15 with ionice idle and 2 threads (`scripts/throttle.sh`, `operator_ai/throttle.py`). They wait while free memory is under 2 GB or the load is over 12. The podcast batch size is now 4.

### Status 21 Oct 16:35 UK
| Source | Live in the KB | State |
|---|---|---|
| Kajabi portal (owner) | 189 docs (94 videos, 92 breakdowns, SOP, asset, notes); 29 duplicates skipped | done (101/101 studied); weekly_20 excluded whole, segment exclusions in weekly_21/23/24/26/28/29/31/32 |
| Kajabi final summary (owner notes) | 2 docs: lessons + not-adopted (all), open questions (owner only); `source_unconfirmed` | done |
| MBang YouTube (owner_public) | 53 (2 have no English captions) | done |
| Haynes blog, glossary and skills summaries | 880 live / 886 fetched | running (throttled web lane) |
| Haynes YouTube + clips | 0 | **blocked**: YouTube bot check (not bypassed) |
| Fladlien YouTube (ref_webinars) | 37 | partial: the rest is blocked by the same bot check |
| Fladlien podcast | 209 show notes + 43 local transcripts (4 too short) | running (throttled, batches of 4) |
| Reading list (Boron Letters 25 chapters, Copywriter Club) | 26 | done |
| Paid: One to Many, GOAT Webinars, the books | 0 | needs purchase (see above) |
