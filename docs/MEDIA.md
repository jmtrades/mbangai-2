# Media (Higgsfield visual layer)

Generated 22 Oct 2026 (02:30–03:30 UK) with the Higgsfield connector on Junior's existing **Plus** plan credits.
Nothing bought, no upgrade, no trial; generations private (no project, nothing published to any Higgsfield feed).
No person is depicted anywhere: abstract still life and architecture only. Ad samples are fictional businesses, with copy set in HTML (no baked-in text).

**Where files live:** `web/public/media/` (the React app's static dir). Vite copies it to `web/dist/media/`, served at **`/preview/media/<file>`**
(also reached from `/`), `Cache-Control: public, max-age=604800`, range requests supported. The service worker skips `/preview/media/`.
Components: `web/src/components/media.tsx` (`Still`, `Loop`, `Tour`, `OnboardingSteps`, `CoachMark`, `ExampleCreatives`).
All loops are muted, lazy (IntersectionObserver, `preload="none"`) and fall back to the poster still under `prefers-reduced-motion`.

**Credits:** before 700.7 · used 75.98 · left 624.72 (Plus plan, checked with `balance` after the last generation).

## Manifest (asset → slot)

| Asset (in web/public/media/) | Slot it's meant for | Wired now | Model | Credits |
|---|---|---|---|---|
| `hero-light.{mp4,webm}` + `hero-light.{avif,webp}` (poster) | Sign-in / landing hero, left panel (desktop) | `App.tsx` SignIn | Kling 3.0 Omni Frames (pro, start=end frame = seamless 6 s loop) from Nano Banana Pro still | 7.5 + 2 |
| `onb-profile.*` | Onboarding step 1 "Tell us about the business" | `OnboardingSteps` (Onboarding view, student Business profile) | same loop method | 7.5 + 2 |
| `onb-week.*` | Onboarding step 2 "Get your first week" | same | loop from Soul Cinema still | 7.5 + 0.12 |
| `onb-review.*` | Onboarding step 3 "Send work for review" | same | loop from Nano Banana Pro still | 7.5 + 2 |
| `tour.mp4` + `tour-poster.webp` + `tour.vtt` | Product tour (39.5 s, captions burned in, VTT copy) | Day one view, "Product tour" card | Built locally with ffmpeg from **real screens of the pitch demo workspace** (demo DB only) + the hero loop for title/end cards | 0 |
| `coach-mark.{avif,webp}` | Abstract "presenter"/coach mark (sculpture, not a person): sidebar brand, sign-in card, assistant avatar | `App.tsx` sidebar + sign-in | Nano Banana Pro | 2 |
| `empty-stone.{avif,webp}` | Empty-state illustration | `Empty art` in Onboarding, Reviewer, Coach, Chat | Nano Banana Pro | 2 |
| `ad-fitness.*`, `ad-workshop.*`, `ad-cafe.*` | Student ad-review area, labelled **Example creative** (fictional businesses) | Reviewer → "Example creatives" (+ "Review this example") | Nano Banana Pro | 6 |
| `hero-tall.{mp4,webm}` + `hero-tall.{avif,webp}` (9:16, 720×1280) | Mobile sign-in hero band | `App.tsx` SignIn (`lg:hidden`) | Kling 3.0 Omni Frames loop from Nano Banana Pro still | 7.5 + 2 |
| `banner-room` | Header art: Day one, Growth lab | `ScreenBanner` (App, above every mapped screen; "Hide images" switch, remembered per device) | Nano Banana Pro 21:9 | 2 |
| `banner-tiers` (three vessels, ascending) | Command centre, Leads, Ads ops | same | same | 2 |
| `banner-cards` (clipped index cards on linen) | Chat, Coach, Coaching, Skills and workers | same | same | 2 |
| `banner-draft` (drafting table, blank sheets, ruler) | Work reviewer, Self-critique, Voice note to deck, Webinar chain, Client fulfilment, Diagnostic | same | same | 2 |
| `banner-clock` (plain wall clock, no numerals) | Students, Accountability, Weekly check-in | same | same | 2 |
| `banner-stage` (empty chair, pool of light) | Sales, Call review, Webinar ops | same | same | 2 |
| `banner-inbox` (envelopes in an oak rack) | Approval queue, Actions, Channels | same | same | 2 |
| (no banner) | Live (owner), Owner console, Onboarding (has its own step loops), Business profile, Quality checks, Audit log, Settings | n/a | n/a | n/a |

## Prompts (shared style suffix)
Style suffix on every still: *"Matte 35mm film look, subtle grain, muted off-white, oak/stone and charcoal palette, soft natural daylight. No text, no people, no hands, no logos."*
- hero-light: venetian-blind shadows across a warm off-white plaster wall, small charcoal stone block on a concrete ledge. Loop prompt: shadows drift as a breeze barely moves the blinds; locked-off camera; nothing else moves.
- onb-profile: a blank off-white card on a stack of uncoated paper on pale linen by a window. Loop: daylight shifts as a thin cloud passes.
- onb-week: seven matte ceramic tiles in a row, one charcoal, top-down. Loop: a band of window light travels across the row.
- onb-review: nine paper folders (three charcoal) on an oak table under a window, overhead. Loop: sunlight drifts across the table.
- coach-mark: a matte charcoal sphere balanced on a limestone cube, gallery light.
- empty-stone: a single charcoal river stone on off-white paper, extreme negative space.
- ad-fitness: black hex dumbbells and a folded towel on polished concrete by a window. ad-workshop: open spiral workbook (blank pages), pencil, black coffee on oak. ad-cafe: off-white cup of flat white and a plain paper bag on an oak window counter.

## Rejected (not shipped)
- Blind-shadow still (Soul Cinema): film-gate border baked in, mottled "stone" looked fake.
- Limestone corridor (Soul Cinema): impossible wall geometry.
- Desk lamp at dusk: blue/orange palette off-brand.
- Paper stacks with blue tabs (Soul Cinema): duplicated the folders shot, tabs off-palette.
- Paper texture 21:9: fine but unused (the design rules keep surfaces flat).
- Renovation ad (roller tray): roller and handle disconnected, odd ceiling band: uncanny.
- Tour cut 1: white caption box vanished on white UI; re-rendered with a charcoal caption bar. Tour WebM dropped (MP4 alone, saves 4.8 MB).
- Queue screen showing a held draft with a revenue figure: swapped for the show-up sequence item so no income-style copy appears.

## Rebuilding the product tour (after UI changes)
`.venv/bin/python scripts/media_tour_shots.py` (demo-workspace screenshots into `data/media_tour/`, fails on banned names or a non-demo session), then
`scripts/media_build_tour.sh` (segments with slow push-in + burned captions, crossfades, writes `web/public/media/tour.mp4` + `tour-poster.webp`), then `npm run build` in `web/`. 0 credits.
Last rebuilt 22 Oct 03:37 UK on the final UI v2 (after the Studio, scorecard, funnel and sidebar changes; commit 39f9810).

## Rules kept
Demo-database screens only (every tour capture checked `me.user.demo` and scanned for banned names: none). No real prospect/member data, no likeness of anyone, no names in student-facing copy.
`scripts/live_audit.py` after wiring: 75 owner routes, 0 demo markers. `tests/test_demo_split.py` (incl. the 0-marker guard) passes.

## Credit ledger
| Batch | What | Credits |
|---|---|---|
| 1 | 12 test stills (4 Soul Cinema @ ~0.12, 8 Nano Banana Pro @ 2) | ~16.5 |
| 2 | 4 seamless loops, Kling 3.0 Omni Frames pro, 6 s, no audio (hero + 3 onboarding) | 30 |
| 3 | 3 example-ad stills (1 rejected) | 6 |
| 4 | 7 banners + 1 tall hero still (Nano Banana Pro) | 16 |
| 5 | 1 vertical loop (mobile hero) | 7.5 |
| | **Total** (balance 700.7 → 624.72) | **75.98** |
Product tour, encoding, crops and captions were done locally with ffmpeg/Pillow (0 credits).
