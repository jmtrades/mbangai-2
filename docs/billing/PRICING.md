# MBang AI pricing (price book `pb-2026-11-11c`, 11 Nov 2026)

Source: `operator_ai/price_book.py` `DEFAULT_BOOK`, which implements Junior's billing prompt (section 1). Provider costs come from `operator_ai/ai_pricing.json`. Every entry there is still `verified: false`, so the margins below are **projections** until Junior confirms the provider prices.

## Credit actions

| Action | Credits | Per | Was | Worst-case cost (USD) | Sells for at cheapest credit (USD) | Multiple |
|---|---:|---|---:|---:|---:|---:|
| Quick chat reply | 12 | reply | 6 | 0.0080 | 0.0399 | 4.98x |
| Coaching answer | 45 | answer | 25 | 0.0300 | 0.1495 | 4.99x |
| VSL script | 175 | script | 150 | 0.1200 | 0.5815 | 4.85x |
| Ad review | 100 | review | 100 | 0.0600 | 0.3323 | 5.54x |
| Funnel review | 150 | page audit | 150 | 0.1000 | 0.4985 | 4.99x |
| Video review | 45 | minute of video | 25 | 0.0300 | 0.1495 | 4.99x |
| Ad from your own video (Phase 1B) | 40 | finished ad | new | 0.0250 | 0.1329 | 5.32x |
| Funnel build | 1,100 | build | 1,000 | 0.8000 | 3.6553 | 4.57x |
| Webinar build | 1,650 | build | 1,500 | 1.2000 | 5.4829 | 4.57x |
| Image | 140 | image | 100 | 0.1000 | 0.4652 | 4.65x |
| Video 1080p | 100 | second (5 s = 500) | 80 | 0.0714 | 0.3323 | 4.65x |
| Video 4K | 450 | second (5 s = 2,250) | 300 | 0.3151 | 1.4953 | 4.75x |
| Voice | 45 | minute | 40 | 0.0300 | 0.1495 | 4.99x |
| Voice realtime | 110 | minute | 100 | 0.0800 | 0.3655 | 4.57x |
| Browser agent | 70 | minute | 50 | 0.0500 | 0.2326 | 4.65x |
| Follow-up message | 10 | message | 8 | 0.0060 | 0.0332 | 5.54x |
| Weekly report | 70 | report | 50 | 0.0500 | 0.2326 | 4.65x |
| Human call participant | 1 | participant-minute | 1 | 0.0005 | 0.0033 | 6.65x |

## Plans (monthly / annual; founding monthly)

| Plan | Credits a month | USD | GBP | Founding USD | Founding GBP |
|---|---:|---|---|---|---|
| Free (programme) | 500 (open sign-up: 200) | 0 | 0 | | |
| Starter | 12,000 | $97 / $970 | £79 / £790 | $67 | £55 |
| Growth (highlighted) | 40,000 | $297 / $2,970 | £239 / £2,390 | $197 | £159 |
| Scale | 90,000 | $597 / $5,970 | £479 / £4,790 | $397 | £319 |
| Agency | 250,000 | $1,497 / $14,970 | £1,199 / £11,990 | $997 | £799 |

Founding annual = 10 × founding monthly. Prices exclude tax (`tax_behavior=exclusive`).

## Packs (one-time; plan members get 15% off with coupon `PLAN_MEMBER_15`)

| Pack | Credits | USD | GBP | On Free |
|---|---:|---:|---:|---|
| pack_1k | 1,000 | $19 | £15 | yes |
| pack_5k | 5,000 | $85 | £65 | yes |
| pack_20k | 20,000 | $310 | £240 | no |
| pack_50k | 50,000 | $720 | £560 | no |

Top-ups expire 12 months after purchase. Unused allowance rolls over once, capped at 50% of the plan allowance, and expires at the end of the next cycle. Free has no rollover.

## Welcome and automatic top-up

- Welcome credits: 2,000, valid 30 days, once per person, programme invites only (see `abuse.py`).
- Automatic top-up defaults: threshold 15% of the allowance (Free: 1,000 credits), at most 3 refills a month (maximum 10). Opt-in only.

## Floor check (projection)

Rule (Junior, 11 Nov 2026): every action sells for **at least 4.5x** its worst-case provider cost, measured at the cheapest credit price we sell: Agency founding annual, $9,970 / 12 / 250,000 = $0.003323 a credit. The table above shows the result: the lowest multiple is 4.57x (funnel build, webinar build, realtime voice).

- **Metered work with no fixed price** (mostly AI tokens) is charged at cost x 9 / $0.006 per credit, which is 4.99x at the cheapest credit price. `pb-2026-11-11c` raised the multiplier from 8, which gave 4.43x. The floor check includes it as `metered_fallback`.
- **Funnel and webinar builds** now charge their fixed price (1,100 / 1,650), held before the build starts. Before this they were billed by tokens.
- `pb-2026-11-11b` raised 14 of 17 actions; ad review, funnel review and human call participant were already above 4.5x (the "Was" column). Plans and packs are unchanged.
- `price_book.validate()` refuses to publish any book with an action under 4.5x (`FLOOR_MULTIPLE`).
- `tests/test_price_book.py::test_floor_check_four_x` fails if any action is under 4.5x. `test_publishing_a_below_floor_book_is_refused` checks the refusal.
- Provider costs are still `verified: false` in `ai_pricing.json`. If a provider raises a price, the test fails until the action is repriced.
- A price book already published on the live disk (`DATA_DIR/price_book.json`) wins over these defaults. The readiness check flags a below-floor live book; publish `pb-2026-11-11c` (or newer) from the owner page to apply it. Readiness item: `price_floor`.
