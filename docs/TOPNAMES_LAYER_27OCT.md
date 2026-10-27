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
