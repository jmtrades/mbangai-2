# MBang AI pricing (price book `pb-2026-11-11`, 11 Nov 2026)

Source: `operator_ai/price_book.py` `DEFAULT_BOOK`, which implements Junior's billing prompt (section 1). Provider costs come from `operator_ai/ai_pricing.json`. Every entry there is still `verified: false`, so the margins below are **projections** until Junior confirms the provider prices.

## Credit actions

| Action | Credits | Per |
|---|---:|---|
| Quick chat reply | 6 | reply |
| Coaching answer | 25 | answer |
| VSL script | 150 | script |
| Ad review | 100 | review |
| Funnel review | 150 | page audit |
| Video review | 25 | minute of video |
| Funnel build | 1,000 | build |
| Webinar build | 1,500 | build |
| Image | 100 | image |
| Video 1080p | 80 | second (5 s = 400) |
| Video 4K | 300 | second (5 s = 1,500) |
| Voice | 40 | minute |
| Voice realtime | 100 | minute |
| Browser agent | 50 | minute |
| Follow-up message | 8 | message |
| Weekly report | 50 | report |
| Human call participant | 1 | participant-minute |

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

The automated 4x check (`tests/test_price_book.py`) compares every action's credit price against its worst-case provider cost at the cheapest credit price. The open finding is that eight actions fall below 4x at the Agency founding annual price. This is listed in `REPORT.md` for Junior to decide; nothing was repriced.
