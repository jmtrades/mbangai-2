# Master prompt run: checkpoints

Run requested 2026-11-08. Order: member citation paths, 11 controlled scenarios, approval packet, voice and video calls, procedure links if usage allows, final full run, private bundle. Stops early if weekly all-models usage passes 60%.

## 1. Member citation paths (usage at start: 34%)

Searched every exit a citation can take to a member. Evidence level: CONTROLLED.

| Exit | Before | Now |
|---|---|---|
| Client tenant JSON (`app._bind_db`) | Citations rebuilt; only `/workspace/` paths caught in other fields | Any path under this install's roots removed, whatever the folder |
| Student JSON on owner workspace (`_student_json`) | Same filter, same gap | Same fix |
| Agent stream (`api_agent.message_stream`) | Filtered for client tenants only; students had no filter | Students filtered too; JSON-escaped Windows paths covered |
| Source cards in chat (`agent._emit`) | Rebuilt to the member shape | Unchanged |
| `/api/source`, coaching, critique, diagnostic, `/api/runs/{id}`, funnel grounding | Fixed in b61cfc0a and 2cf73ec3 | Unchanged |

Not covered: staff roles on the owner workspace (coach, setter, closer) are not members and don't pass through this filter. Browser stream (`api_browser`) carries screen frames, not citations, and was not changed.

Tests: 182 passed, 1 failed, 4 skipped. The failure is `test_deception::test_live_26_source_lines_cited_in_docs_exist`, "Live #26 breakdown missing", a corpus file check that doesn't touch this code. Whether it predates this change is recorded in the final run section.
