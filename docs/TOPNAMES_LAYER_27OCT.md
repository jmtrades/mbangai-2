# Top-names knowledge layer (internal, 27 Oct 2026)

INTERNAL / OWNER VIEW ONLY. Names below are source metadata. Client-facing output never shows them: answers cite neutral
labels ("Sales-call method", ...), and `runtime.scrub` removes names, brands and speech-to-text spellings of them.

## What it is
The course KB (owner layer) stays the primary layer. It ranks first and sets the method, terms and voice.
Six public, per-person collections are layered on top as **enrichment**. They are tagged `layer: enrichment`,
`licence_status: public_unlicensed`, and are only live while `OPERATOR_KB_THIRD_PARTY_PUBLIC=1` (as before).

| Corpus | Student-facing label | Source (internal) | Routed for |
|---|---|---|---|
| ref_sales_line | Sales-call method | Jordan Belfort: "Sales School" + "The Wolf's Den" podcast audio (public RSS), transcribed locally | sales calls, objections, tonality, closing, sales-team training |
| ref_agency | Agency client-acquisition method | Iman Gadzhi: public podcast feed, transcribed locally | agency, client acquisition, outreach, niche, retainers |
| ref_scale | Scale & content method | Tai Lopez: "The Tai Lopez Show" public RSS, transcribed locally | content, mindset, habits, scaling |
| ref_offers | Offer & lead method | Alex Hormozi: "The Game" podcast's own published transcripts (incl. free audiobook chapters it publishes) | offers, pricing, leads, value equation |
| ref_funnels_story | Funnel & story method | Russell Brunson: "The Russell Brunson Show" public RSS, transcribed locally | funnels, webinars, hooks/story |
| ref_direct_response | Direct-response method | Dan Kennedy: magneticmarketing.com public blog (robots-allowed /blog/ only) + Magnetic Marketing podcast RSS | copy, direct response, follow-up |

## How it blends (`operator_ai/layers.py`)
1. Normal recall (BM25 + dense, RRF) over all live corpora. Owner corpora weigh 1.0+; enrichment 0.72-0.80.
2. `blend`: programme passages first, then other references, then **at most 3** enrichment passages. The question is
   topic-routed (max 2 corpora). If recall missed the routed corpus, up to 2 targeted BM25 passages are added from it.
3. Evidence for enrichment is marked `[ENRICHMENT: <label>]`. Income/result claims are stripped from its quotes
   (`runtime.strip_income_claims`).
4. The coach prompt gets the KNOWLEDGE LAYERS rule: the programme leads; enrichment may only add a technique or drill,
   expressed in the programme's terms. No names, brands, result or income figures. Never claim to be anyone.
5. Output scrub: names (NAME/SOURCE_SCRUB), brands/products (BRAND_SCRUB -> "[source brand]").

## Sales training (existing screens, no redesign)
- **Beyond -> Drills**: 10 new sales-call drill cards (`operator_ai/sales_line.py`), e.g. "I need to think about it",
  "send me info", partner/money/trust/time, opening, tangents, rep training, follow-up. Answers are graded on 6
  principles (acknowledge, question, isolate, certainty, next step, brevity) plus the programme's prospect guardrails
  (no pressure, no guarantees, no fake scarcity, no price in writing; a blocked answer loses 2 points).
  The status line shows "Sales-call score X/6. Next: ...".
- **Call review**: every review now also returns `sales_line` (rep talk share, questions, isolations, clear next step, score /4, tips).

## Rules kept
Free/public only; nothing bought; no bot-check bypass; no Mac pulls. Never impersonate; never fabricate quotes (every
citation points to a stored passage with its source URL). No testimonials or income claims in outputs. Course KB stays
owner-tenant only. Budgets untouched. UI frozen (text-only status line change).

## Counts (snapshot promoted 27 Oct evening, GMT; ok docs)
| Person | Corpus | Docs | Notes |
|---|---|---|---|
| Jordan Belfort | ref_sales_line | 27 | 256 episodes queued (~41.6 h audio); transcription continues in the background |
| Iman Gadzhi | ref_agency | 9 | 28 queued (~14.1 h) |
| Tai Lopez | ref_scale | 6 | 22 queued (~13.9 h) |
| Alex Hormozi | ref_offers | 220 | podcast's own published transcripts |
| Russell Brunson | ref_funnels_story | 7 | 22 queued (~15.8 h) |
| Dan Kennedy | ref_direct_response | 266 | 260 public blog posts + 6 podcast episodes |

Deepening: `scripts/kb_topnames_transcribe.py --worker N` (claims in `data/topnames/claims`, `touch data/topnames/STOP`
to stop), then `scripts/kb_build.py --with-third-party` to promote.

## Not available (listed, not worked around)
- tailopez.com: HTTP 403 to our fetcher. imangadzhi.com: unreachable. jb.online blog: show notes only (skipped).
  acquisition.com: landing pages only.
- YouTube captions for these people: not used (YouTube bot check; not bypassed). No Mac pulls.
- Paid, not bought: Way of the Wolf book / Straight Line course; $100M Offers / $100M Leads books (only the free chapters
  the podcast itself publishes are in); DotCom / Expert / Traffic Secrets; Gadzhi and Tai paid programmes; Kennedy's paid
  books and newsletter.

## Verified demo questions (27 Oct, ~20:35-20:50 GMT; `qa/topnames_demo_q.py`)
1. "How do I use looping and tonality to handle 'I need to think about it' on a sales call?" -> cites ref_sales_line (2/2 runs).
2. "What prospecting methods should my agency use to find new clients?" -> cites ref_agency (2/2 runs).
3. "How do I make my offer more valuable without dropping the price?" -> cites ref_offers (4/4 runs).
Answers carried no names (regex check in the script). Answer wording varies by run.
