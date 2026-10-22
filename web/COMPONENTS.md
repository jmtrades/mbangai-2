# Where the preview UI's components come from

Free 21st.dev tier: 2 component retrievals a day. No paid plan, no 21st AI generation (0 credits; off on this plan).

| Date (BST) | 21st component | Author | Catalogue id | File | Used for | Local changes |
|---|---|---|---|---|---|---|
| 21 Oct 2026 11:22 | Charts & KPI Cards | uvain | 33507 | `src/components/ui/revenue-charts-kpi.tsx` | Command centre: KPI cards, student-risk donut, leads-by-tier bars | none; monochrome chart scale set in `index.css` |
| 21 Oct 2026 11:22 | Source Citation Rail | rmahammad | 29355 | `src/components/ui/source-citation-rail.tsx` | Coach answer: inline [n] markers synced with the source rail, excerpts, keyboard navigation | wrapper split so its container query works (marked `local:`); helper hooks it imports written by hand in `source-citation-rail-utils/motiq.ts` |

Everything else is hand-built in the same design language (`src/components/ui.tsx`, `src/views/*`, `src/App.tsx`): neutral palette, system fonts, 1px rings, no gradients, glow or emoji.

Hand-built on 21 Oct: approval queue (filters, grouped list, guardrail hold, edit/approve/reject) and the diagnostic (bottleneck card, stage meters, ad-cost cards). Later on 21 Oct (21st quota used up): webinar chain timeline, coaching line-fixes, students (reuses the 21st Sparkline), leads, actions, settings; shared `src/components/sources.tsx` source list. 21 Oct 12:10-12:40 BST (no 21st retrievals): Day one, work reviewer, self-critique, sales, accountability, onboarding, weekly check-in, webinar ops, ads ops, client fulfilment, quality checks, audit log; shared agent-screen helpers in `src/components/agent.tsx` (latest run, run button, AI-off note, run label, evidence lists).

Day 2 shortlist (not yet retrieved): "Funnel Chart" (28422) for a funnel overview on the diagnostic; a diff view for edited drafts in the queue.

## 22 Oct 2026 redesign (UI v2)
| Date (BST) | 21st item | Author | Catalogue id | File | Used for | Local changes |
|---|---|---|---|---|---|---|
| 22 Oct 2026 03:05 | Morgen Capital Theme (theme, free `get_theme`) | contact_36e39b35 | c1d17ec0 | `src/index.css` | Token structure: light + `.dark` pairs, sidebar tokens | Palette replaced with our own (paper neutrals, ink-blue accent, AA status colours); fonts Inter + Source Serif 4, bundled locally via @fontsource (no external font requests) |
| 22 Oct 2026 03:35 | Funnel Chart (gpt-vis) | 21st | 28422 | `src/components/ui/funnel.tsx` | Diagnostic: outbound funnel with the bottleneck step marked | Same props shape (`config.data[{category,value}]`, `title`); rebuilt by hand without `@antv/gpt-vis` |

Hand-built in v2: app shell (`src/components/shell.tsx`: icon sidebar, top bar, ⌘K finder, theme switch), sign-in landing, Studio, Go-live scorecard, student home ("My week"). Free tier: both of today's retrievals are used.
