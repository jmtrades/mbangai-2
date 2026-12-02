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

## Complete book list (21 Oct 2026; nothing bought)

Prices are public US listings checked on 21 Oct 2026 unless marked "typical". A book is a purchase decision for Junior. Buying a copy still doesn't license its text for use in a paid AI product, so every book stays out of the KB until there's a licence. Free and official is marked **free**.

### 1. Books MBang named (1-1 on 20 Oct, plus his YouTube and SOP library)
| Book | Author | Where he named it | Price |
|---|---|---|---|
| *One to Many: The Secret to Webinar Success* (2018, 346 pp), the main one in "every single book from Jason Fladlien… in terms of webinars" | Jason Fladlien | 1-1 [27:57] | Kindle $9.99; paperback $19.99 (B&N, Walmart, Harvard Book Store); $19.79 Half Price Books |
| Fladlien's other books (see section 2) | Jason Fladlien | 1-1 [27:57] ("every single book") | see section 2 |
| *Using Your Brain for a Change* | Richard Bandler | YouTube VGz28Wr_kUk ("all of them") | typical $12-18 paperback (not checked per edition) |
| *The Structure of Magic* (vol. I and II) | Richard Bandler and John Grinder | YouTube VGz28Wr_kUk | typical $15-25 per volume (not checked) |
| *Sleight of Mouth* | Robert Dilts | YouTube VGz28Wr_kUk | list $29.95; new about $24-25 |
| Tony Robbins (no title given) | Tony Robbins | YouTube VGz28Wr_kUk | can't price without a title. Ask MBang |
| "At least 20 books" on NLP, conversational hypnosis, objection handling and presentation building | various | YouTube VGz28Wr_kUk | no list given. Ask MBang |
| *The Boron Letters* | Gary Halbert | SOP library | **free** on the official site (thegaryhalbertletter.com); all 25 chapters are already in `ref_reading` (licence_pending) |
| *Cashvertising* | Drew Eric Whitman | SOP library (digest) | list $17.95 (Red Wheel/Weiser) |
| *Breakthrough Advertising* | Eugene Schwartz | SOP library (digest) | $125 official hardcover; $199 "Mastery" bundle |
| *Tested Advertising Methods* | John Caples | SOP library (digest) | typical $15-20 paperback (not checked) |
| *Copywriting Secrets* | Jim Edwards | SOP library (digest) | typical $10-20; often offered "free + shipping" through an opt-in funnel, which we don't use |

### 2. Books by Haynes and Fladlien
| Book | Author | Price |
|---|---|---|
| *One to Many: The Secret to Webinar Success* (2018) | Fladlien | Kindle $9.99; paperback $19.99 |
| *Ethical Internet Marketing* (2011) | Fladlien | price not found |
| *Practical Productivity and Time Management* (2011) | Fladlien | list $12.99 |
| *The Interview Cash Machine* (2010) | Fladlien | list $17.95 |
| *6 Lessons I Will Teach My Newborn Daughter* (2010) | Fladlien | list $12.95 |
| *A Busy Doctor's Guide to Writing a Best Seller* (2010, co-author) | Fladlien | list $29.99 |
| 2010-2014 short Kindle reports (8 titles, listed in section (b) above) | Fladlien | price not found; most look out of print |
| Second book (announced on his Substack, "as I start my second book"; not yet published) | Fladlien | not out |
| *What I Wish I Knew: Getting Started* (2021, 71 pp) | Haynes | Kindle $9.99 |
| *7-Figure Online Marketing Agency At 23 Years Old* (Project EGG, 2018, 58 pp; an interview book) | Ben Gothard with Haynes | paperback $14.99 (Amazon); $13.22-17.51 elsewhere |

No free chapters are posted by either author or their publisher. theonetomanybook.com links only to Amazon. The PDF copies that searches turn up (pdfdrive, Scribd, z-lib, bookey) are unofficial or pirated and were not touched.

### 3. Books Haynes and Fladlien recommend (from their own public material)
| Book | Author | Recommended by | Where | Price |
|---|---|---|---|---|
| *Thinking, Fast and Slow* | Daniel Kahneman | Fladlien ("made me more money than any marketing hack"; read a dozen times) | LinkedIn post, 4 Jan 2026; Substack "If you want to write a book…" | paperback $14.10 |
| *Secrets of Closing the Sale* | Zig Ziglar | Fladlien ("the most helpful"; memorised the closes) | Substack "The Single Greatest Sales Secret" (3 Jul 2022) | paperback $10.49-12.99 |
| *Magnetic Marketing* (the presentation recording) | Dan Kennedy | Fladlien (learned his webinar delivery from it) | same Substack post | the book is typically $20-25 (not checked); the recording isn't sold separately |
| *The Cult of Done Manifesto* | Bre Pettis and Kio Stark | Fladlien ("some of the best advice for productivity") | Substack "The Cult of Done" (3 Feb 2024) | **free** (Creative Commons BY-NC); quoted in full in his post, which we've ingested |
| *Scientific Advertising* and *My Life in Advertising* | Claude Hopkins | Fladlien ("read that book… My Life in Advertising even more") | his podcast (transcribed locally) | *Scientific Advertising* paperback $13.38; both are US public domain (published 1923 and 1927), but neither is on Project Gutenberg and we found no official free copy, so neither is ingested |
| Malcolm Gladwell's books | Malcolm Gladwell | Fladlien ("I love Malcolm Gladwell's books", while disagreeing with the 10,000-hour rule) | Substack "How to Become Truly Great…" | typical $12-20 each |
| *Trillion Dollar Coach* | Eric Schmidt, Jonathan Rosenberg and Alan Eagle | Fladlien (changed his view on small talk) | his podcast | typical $20-30 hardcover (not checked) |
| *Guerrilla Marketing for Musicians* | Bob Baker (the transcript says "Bob Barker") | Fladlien (how his first article came about) | his podcast | typical $15-20 (not checked) |
| *$100M Offers* | Alex Hormozi | Fladlien says *One to Many* influenced it; Haynes cites Hormozi's value equation on his blog | Substack; Haynes blog | free-to-read promotions run sometimes; Kindle typically about $0.99-9.99 (not checked) |
| *Expert Secrets* and *DotCom Secrets* | Russell Brunson | Haynes (as book funnels); Fladlien (says *Expert Secrets* drew on his training) | Haynes blog; Substack | usually "free + shipping" through an opt-in funnel (not used); typical retail $15-25 |
| Richard Bandler's books | Richard Bandler | Haynes ("I read a lot of books from a guy named Richard Bandler") | Manos Accelerator podcast | see section 1 |
| *Good Profit* | Charles Koch | Haynes | his blog (self-sabotage at revenue milestones) | typical $15-30 (not checked) |
| *Elon Musk* (2023) | Walter Isaacson | Haynes ("a thick book… how intensely involved he is") | his blog (stuck at the same income level) | typical $20-35 (not checked) |
| "4 of my favorite marketing books" | Haynes | Haynes | a post title is referenced but wasn't found in the 576-post sitemap, so titles are unknown | n/a |

Rows marked "typical" weren't checked against a retailer today. Re-check before buying.

## Status 21 Oct 17:40 UK: full public data ("no sample data")
Every third-party item is labelled `licence_pending` (legacy manifests saying `public_unlicensed` are read as the same thing) and `source_unconfirmed`.

| Source | Done / total | Missing | State |
|---|---|---|---|
| Haynes blog: posts, glossary, skills summaries | **921 / 921** sitemap pages, all live (post 577 incl. 30 untyped, glossary 306, skills 38) | 0 | done. The full SKILL.md files sit behind an email gate (not taken) |
| Fladlien newsletter (jasonfladlien.substack.com, public archive) | **100 ok + 3 too short / 103** public posts | 0 (no paid or subscriber-only posts exist; any would be skipped, not fetched) | done (new corpus `ref_webinars_newsletter`) |
| Fladlien podcast: show notes | 209 ok + 2 too short / 211 | 0 | done |
| Fladlien podcast: full transcripts (public RSS audio, local faster-whisper small.en, one job, nice 19) | about 88 / 211 | about 123 | **running**: about 3.4 min per episode, so ETA about 01:00-02:00 UK on 22 Oct (`scripts/kb_podcast_until_done.sh`, log `data/logs/kb_podcast.log`; each batch promotes) |
| Kajabi (owner) | 189 | 0 | done |
| MBang YouTube (owner) | 53 | 0 | done |
| Reading list (Boron Letters, Copywriter Club) | 26 / 26 | 0 | done |
| Haynes YouTube @JeremyHaynesTraining | catalogue **273** videos (268 long-form) | text for 250 (creator's own blog write-ups of the embedded video; written versions, not verbatim); **23 without text** | catalogue done; captions blocked by the bot check |
| Haynes clips @TheHaynesFeed | catalogue **273** | **273** without text | catalogue done; captions blocked |
| Fladlien YouTube | catalogue **1,391** (123 long-form, 1,268 Shorts) | text for 49 (37 captions from before the block, 12 via the matching podcast audio, 7 more matched episodes in the transcription queue); **1,342 without text** (74 long-form) | catalogue done; captions blocked |

The YouTube catalogue comes from the public channel tabs and RSS in a plain headless browser: no cookies, proxy or login, and it stops at a bot check (`scripts/yt_catalog.py`, `scripts/yt_tally.py`, `data/kb/youtube_catalog/summary.json`).

**Not taken (gated, paid or pirated):**
- Haynes DAP on Kajabi (opt-in)
- dmmguide.com ($2,000)
- the Skills SKILL.md files (email gate)
- Fladlien's Notion "Persuasive Patterns" (access-restricted)
- LinkedIn and X posts (login wall; third-party unroll mirrors not used)
- One to Many: no free chapter is posted by the author or publisher; the PDF copies online are pirated

jasonfladlien.com is a single-page app with no sitemap and no articles beyond the book page.

## YouTube captions from Junior's Mac (lane added 21 Oct 17:40 UK)
Junior approved pulling the captions on his own Mac. This box still never contacts YouTube.

**How the files arrive:** a routine copies tarballs into `/workspace/refs/youtube_mac/` (read-only to us) at 19:30, 21:30 and 23:30 UK on 21 and 22 Oct. Each tarball holds .vtt/.srt captions plus yt-dlp `.info.json` files for @JeremyHaynesTraining, @TheHaynesFeed and @JasonFladlien.

**Lane:** `operator_ai/youtube_mac.py`, `scripts/kb_youtube_mac.py`, and the cron job `scripts/kb_youtube_mac_cron.sh`.
- **Schedule:** cron runs every 10 minutes (`# operator-ai youtube mac ingest`) with a lock, nice 15, ionice idle and 2 threads, and skips a tick while free memory is under 2 GB. Log: `data/logs/kb_youtube_mac.log` (counts and short hashes only).
- **Pick-up:**
  - A tar is taken only once its size and mtime are stable across two checks 20 s apart and it is at least 20 s old.
  - It is keyed on its sha256, so re-runs are idempotent.
  - A tar that is partial, still growing or fails to extract is not recorded, so the next tick retries it.
  - Only regular .vtt/.srt/.json members are extracted, with unsafe paths skipped, into `data/kb/youtube_mac/extract/<sha12>/`.
- **Parsing:**
  - Timing and styling tags are stripped, and the rolling auto-caption repeats are removed.
  - Manual English is preferred over auto-generated.
  - Text is packed into about 45-word lines with a start-time sidecar, so citations show title + mm:ss.
- **Docs and labels:**
  - Each video becomes one doc, `ytm-<video id>`, in its channel's corpus (ref_ads_funnels, ref_ads_funnels_clips, ref_webinars).
  - Each carries licence_pending, source_unconfirmed, author by channel and the watch URL, plus upload date, duration and Short/live flags.
  - Shorts are tagged and weighted ×0.6 at retrieval.
  - A later tar replaces a video's row instead of duplicating it.
- **Dedupe:** when a video's captions land, the older YouTube-derived text for that id is listed in `data/kb/superseded.json` and left out of the next snapshot. That covers the pre-block caption doc and, for Fladlien, the podcast-audio transcript with a matching title. Haynes' blog write-ups are a separate source and are kept.
- **Guardrails:** caption phrases, then packed lines, that trip the content guardrails (drugs, evasion, stereotyping, slurs, Base44) are dropped before storage. The index build filters chunks again.
- **Promotion:** a new KB snapshot is promoted after each tar under the shared KB lock, and `data/kb/youtube_catalog/summary.json` is refreshed (per channel: total, with captions, still missing).
- **Tests:** `tests/test_youtube_mac.py` (synthetic tar).

## Top-names enrichment layer (27 Oct 2026, internal)
Public, free sources only; tagged `layer: enrichment`, `licence_status: public_unlicensed`; live only with
`OPERATOR_KB_THIRD_PARTY_PUBLIC=1`; names never shown to students (neutral labels + scrub). Full detail, per-person
counts and the unavailable list: `docs/TOPNAMES_LAYER_27OCT.md`.
- ref_sales_line (Belfort, podcast audio, local transcription): 27 docs
- ref_agency (Gadzhi, podcast audio): 9 docs
- ref_scale (Tai Lopez, podcast audio): 6 docs
- ref_offers (Hormozi, podcast's published transcripts): 220 docs
- ref_funnels_story (Brunson, podcast audio): 7 docs
- ref_direct_response (Kennedy, public blog + podcast audio): 266 docs

## Packed Haynes lessons (ads_packs, 29 Nov 2026)

Junior's visually watched / packed library at `/workspace/haynes-course-packs` (private, read-only to Operator AI) is ingested as the distinct `ads_packs` corpus — the same enrichment layer as `ads_library`, but with 1× timestamped transcripts and lesson page/document text from complete packs. After each new pack:

```
scripts/ingest_haynes.sh
```

Student-facing citations use the course name, lesson number, title and timestamp (no author name). The internal source label is `Jeremy Haynes – <Course> – Lesson NN: <Title>`. A packed lesson supersedes the older crawler copy of the same Kajabi post in `ads_library`. Audio and frames are not copied in. The private repo path is never stored as a URL.

**In the shipped store (2 Dec 2026, store commits c0032477 and c0032482).** The 427 ads_packs documents from the 310 recorded packs (286 lesson videos, each with a `.times.json`, plus 116 lesson pages and 25 documents; 1,203,698 words) are committed into `data/knowledge_store` and active in `kb/ACTIVE.json`, so the image seeds them and live hydrates them on boot (`ks_promote_seed.py` appends them to an existing `/data` store). On a checkout without the packs directory, stage the corpus with `scripts/ingest_haynes.sh --no-promote` (or `python -m operator_ai.ingest_haynes --no-promote`) and feed it with `python scripts/ks_feed_kb.py --staging <kb dir> --corpus ads_packs`. That script is append-only: one store commit, a new view, nothing pruned.

The same commit promotes four better MBang Kajabi transcripts (Weekly #8 `q0yjiw5kxd`, #13 `abuktn4plz`, #27 `s2bssb0env`, #31 `zpym3px9df`, each with timestamps and a breakdown) into the `kajabi` corpus. Retrieval uses the new transcripts: an active kajabi doc with the same wistia id supersedes the `/course` copy. The old transcripts are archived at `course/transcripts_archive/<id>.txt`, and the originals stay at `course/transcripts/` because the method data and the pinned procedure ledger cite their exact lines. (Store commit c0032477 withdrew them; c0032482 restored them in place.) Nothing was deleted. Weekly #20 stays excluded (`content_policy`). Live #5 and Live #33 were not swapped because the new transcripts have untranscribed gaps.

