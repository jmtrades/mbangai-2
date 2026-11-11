# Competitor-modelled funnel engine (master prompt Appendix F)

Package: `operator_ai/funnel_engine/`. Tests: `tests/funnel_engine/` (browser tests are marked `browser` and skip when no Chromium can launch).

## Switch
The engine is **off** unless `OPERATOR_FUNNEL_ENGINE=1` is set in Render. With it on, `sites.build("webinar", …)` builds through the engine. If the engine raises, the classic builder is used.

## Pipeline
| Step | Module | What it does |
|---|---|---|
| Research | `providers/meta_api.py` | Official `ads_archive` API with `OPERATOR_META_AD_LIBRARY_TOKEN` (UK/EU commercial ads plus political ads; US-only ads aren't covered, and members are told so). 613 backoff; a 190 error gives a clear renewal message. |
| | `providers/member_links.py` | Links the member pastes: `?id=` and `view_all_page_id=` are resolved through the API. Landing URLs are captured. We never open Ad Library pages. |
| | `providers/foreplay.py` | A licensed provider. Off unless the key, `OPERATOR_FUNNEL_PAID_RESEARCH=1` and a monthly budget are all set, and not wired until the owner confirms its API terms. |
| | `providers/house.py` | The house library. R-001 holds structure and tokens only. |
| Rank | `ranking.py` | Groups ads by landing host. Ranks on days active, ad count, still live, niche and type. Social and marketplace hosts are dropped. Falls back to analogous niches. |
| Capture | `capture.py` | The advertiser's own pages only. robots.txt is honoured, the UA is `MBangAI-FunnelResearch/1.0`, there's at most 1 request per second per host, a 60 s budget, and every non-GET request is aborted. The CTA is clicked only to reveal a modal. Stored per tenant. |
| Teardown | `teardown.py` | Typed sections, CTAs, the form, urgency, design tokens and tracking. It stores frameworks, not sentences. |
| Blueprint | `blueprint.py` | Primary reference plus up to 2 secondaries. Structure tokens are kept and identity tokens swapped. A distinctness seed picks variants. Thank-you SOP additions. |
| Generate | `generate.py`, `sections.py` | At least 3 variants per section. Copy is one JSON call per page, with fallback copy when the LLM is off. Sentence scrub. Number provenance. A real-event countdown in two time zones. Google, Outlook and ICS links. Conversion only after the server accepts the registration. |
| Gate | `gate.py` | Structure >= 0.75, originality, distinctness < 0.80, truth, plus vision-rubric plumbing (mean >= 8, no item < 7) and ±15% token checks. |
| Engine | `engine.py` | Ties it together. Re-seeds up to 2 times, regenerates without LLM copy on an originality failure, writes the "Why this layout" card, and marks demo builds unpublishable. |

## Proof vault
`profile_funnel.vault_item / vault_verify / vault_verified / vault_numbers`. An item is verified only when it has evidence (a file or URL) and the member ticks "this is real and I have permission to show it". Testimonials also need the subject's consent.

## Not done yet (honest gaps)
- **Acceptance #9:** vision-rubric scoring against real references. The plumbing is tested, but a live score needs a vision model and captured references.
- **Acceptance #10:** the blind panel review. This is manual and is recorded in `qa/funnel_blind_review.md`.
- **The 5-niche eval:** `evals/funnels/` with screenshots in `qa/funnel_evals/<date>/`. This needs real captures, which need `OPERATOR_META_AD_LIBRARY_TOKEN` (Meta identity confirmation).
- **VSL and opt-in kinds:** these still use the classic builder. The engine supports them structurally, but `sites.build` only routes webinars to it.
