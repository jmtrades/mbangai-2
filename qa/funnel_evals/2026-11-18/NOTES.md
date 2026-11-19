# 5-niche funnel eval, 18 Nov 2026 (offline)

How it was run: `python scripts/funnel_eval.py`, with no Ad Library token, no AI (deterministic copy), demo drafts only, nothing published.
Screenshots come from a local headless Chrome with reduced motion on, so the reveal animation doesn't hide sections.

| Niche | Reference | Gate |
|---|---|---|
| business coaching | R-001 webinar | pass |
| fitness for busy mums | R-004 challenge | pass |
| b2b saas | R-008 B2B webinar | pass |
| dental clinic | R-001 webinar (local niche, webinar asked: falls back to a webinar shape) | pass |
| online language tutoring | R-004 challenge | pass |

The 5 niches used 3 distinct references. Distinctness was compared on structure only (no words), the same way it is across workspaces.

## Findings (offline copy, AI off; not fixed in this batch)
- The hero headline is the member's outcome in lower case ("build a workout habit that sticks").
- "For you if" is empty when only `audience` is given.
- "How it works" uses generic steps (Diagnose / Fix / Repeat) when no mechanism steps are given.

## Not done by the agent
- The blind review of the screenshots (Appendix F) is Junior's.
- Form type (inline / multi-step / checkout link) is stored per reference, but the generator still always renders the two-step modal.
