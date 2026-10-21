# Where the preview UI's components come from

Free 21st.dev tier: 2 component retrievals a day. No paid plan, no 21st AI generation (0 credits; off on this plan).

| Date (BST) | 21st component | Author | Catalogue id | File | Used for | Local changes |
|---|---|---|---|---|---|---|
| 21 Oct 2026 11:22 | Charts & KPI Cards | uvain | 33507 | `src/components/ui/revenue-charts-kpi.tsx` | Command centre: KPI cards, student-risk donut, leads-by-tier bars (also the diagnostic charts) | none; monochrome chart scale set in `index.css` |
| 21 Oct 2026 11:22 | Source Citation Rail | rmahammad | 29355 | `src/components/ui/source-citation-rail.tsx` | Coach answer: inline [n] markers synced with the source rail, excerpts, keyboard navigation | wrapper split so its container query works (marked `local:`); helper hooks it imports written by hand in `source-citation-rail-utils/motiq.ts` |

Everything else is hand-built in the same design language (`src/components/ui.tsx`, `src/views/*`, `src/App.tsx`): neutral palette, system fonts, 1px rings, no gradients, glow or emoji.

Day 2 shortlist (not yet retrieved): a data table / diff view for the approval queue, and "Funnel Chart" (28422) for the diagnostic.
