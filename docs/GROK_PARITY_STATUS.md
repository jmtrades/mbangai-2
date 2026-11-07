# Grok parity status (Package 44, 7 Nov 2026)

**Short version:** this app uses xAI's documented API under its own key. It does **not** embed the Grok Bot product, has no
product embedding API or SDK for it, and holds no verified rights or commercial terms to do so. Member-facing copy therefore
describes the native assistant only: **"Operator AI assistant powered by the xAI API"**. Machine-readable form:
`operator_ai.grok_parity.status()`; guard test: `tests/test_grok_parity_honesty.py`. No network research was done for this
package; everything below is read from the repository.

## 1. Existing xAI use is NOT product embedding rights

`operator_ai/llm.py` is an OpenAI-compatible client for `https://api.x.ai/v1/chat/completions` (llm.py:7, :248, :274;
streaming :305/:329; image input :369/:381). `media_providers.py`, `media_video.py` and `voice.py` call xAI image, video,
transcription and TTS endpoints, all owner-gated and spend-capped. That is pay-per-token / per-output use of an API under our
key. It establishes nothing about a right to embed, white-label or resell the Grok Bot product, and the coverage matrix says so
(`CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md:96`: "xAI API use and similar features do not establish a supported Grok Bot embedding
API, rights or whole-product parity"; handoff: "Actual embedding of the Grok Bot product, its APIs and commercial rights is
UNVERIFIED").

## 2. Inventory

Flags: `available` (built, evidenced in code and tests), `unsupported` (deliberately not built / not claimed),
`access_blocked` (no path to it exists in this app), `unverified` (would need evidence Builder does not yet hold).

### What the product actually has (kind = have)

| id | capability | flag | evidence |
|---|---|---|---|
| xai_chat_completions | text generation via xAI chat completions, own key, budget-gated | available | operator_ai/llm.py:7, :248, :274; model operator_ai/config.py:44 |
| xai_streaming | token streaming | available | operator_ai/llm.py:305, :329 |
| xai_vision_input | image INPUT (analysis only) | available | operator_ai/llm.py:369, :381 |
| xai_image_generation | AI images (grok-imagine-image), owner-gated, off by default, daily caps | available | operator_ai/media_providers.py:26, :108; tests/test_grokparity.py:35, :41 |
| xai_video_generation | AI video, owner-gated, off by default, dollar + clip caps | available | operator_ai/media_video.py:1, :15, :103; tests/test_grokparity2.py:80 |
| xai_voice_stt_tts | STT + TTS through xAI, stock voices only | available | operator_ai/voice.py:1, :10, :56, :98 |
| general_chat | general chat on any topic, native voice | available | operator_ai/agent_general.py:1, :38 |
| member_computer_files_code | real files/code on the isolated member computer | available | operator_ai/agentpc/chat.py:13, :48; tests/test_grokparity.py:118 |
| member_web_apps | sandboxed member web apps with a live link | available | operator_ai/agentpc/apps.py:1; operator_ai/api_agentpc.py:104; tests/test_grokparity2.py:136 |
| reminders_schedules | one-off reminders and schedules | available | operator_ai/agent_schedules.py:28; tests/test_grokparity2.py:113 |
| web_fetch_browse | read-only fetch/browse from the member computer | available | operator_ai/agentpc/tools.py:179, :189 |

`tests/test_grokparity.py`, `test_grokparity2.py`, `test_grokparity4.py` cover these **selected local features**. They do not
test, and were never evidence for, product embedding.

### What embedding the Grok Bot product would require (kind = embedding)

| id | requirement | flag | evidence |
|---|---|---|---|
| grok_bot_embedding_rights | rights to embed the Grok Bot product | unverified | no evidence in repo |
| grok_bot_product_api_sdk | a supported product embedding API / SDK | unverified | no evidence in repo (no such endpoint anywhere in code) |
| grok_bot_commercial_terms | commercial terms for resale / embedding | unverified | no evidence in repo |
| grok_bot_whole_product_parity | feature-for-feature parity with the product | unsupported | CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md:96; docs/BUILD_EVIDENCE_MATRIX.md:57 |
| xai_api_use_as_embedding_rights | treating API use as embedding rights | unsupported | CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md:96; operator_ai/llm.py:1 |
| grok_bot_ui_embed | embedding the product's interface in member screens | unsupported | no evidence in repo (not built) |
| grok_custom_voices | custom / cloned voices | unsupported | operator_ai/voice.py:10 (never used) |
| grok_bot_account_access | a member's own third-party chatbot account / history | access_blocked | no evidence in repo (no connector exists) |

### xAI endpoints the code actually calls

Listed by `grok_parity.endpoints_in_use()`, which re-reads the source and marks each one `verified` only if the URL-building
literal is still there: `/v1/chat/completions` (llm.py), `/v1/images/generations` and `/v1/images/edits` (media_providers.py,
owner-gated), `/v1/videos/generations` and `/v1/videos/{id}` (media_video.py, owner-gated), `/v1/stt` and `/v1/tts` (voice.py).
Nothing else. No "embed", "bot", "widget" or product endpoint exists in the code and none may be added without Builder evidence.

## 3. Member-facing capability statement

`grok_parity.capability_statement()` returns one paragraph that names the native equivalent, says the assistant is native and
not an embedded third-party chatbot product, claims no feature-for-feature parity with any other product, and says it will state
its limits plainly. It never names a third-party product and never lists an endpoint.

## 4. Claims scan (what the test enforces)

`grok_parity.claims_scan()` greps `web/src`, `operator_ai/static` (member-facing) and `README.md`, `docs/PITCH*.md`
(historical) for: embedded Grok, embeds/embedding the Grok, Grok Bot inside, Grok inside, same as Grok, just like Grok,
full Grok parity, Grok parity, powered by Grok Bot, Grok Bot. Result on 7 Nov 2026: **0 member-facing hits, 0 historical
hits** in those paths. The test fails only on member-facing UI strings; historical hits are reported as `claims_to_review`.
(Other docs such as `docs/SOURCES.md`, `docs/SPEC_MBANG_v2.md`, `docs/GUARDRAILS.md` mention "Grok Bot" as the name of a
research worker that wrote reference folders; those are provenance notes, not product claims, and are outside the scan.)

## 5. Mandatory-citation promises (old policy) found in member-facing UI

Current policy: visible citations / source pointers are **not** mandatory. Plain-text UI strings that promised them were edited
(text only, no component logic):

- `web/src/App.tsx:192` sign-in value prop: "Every coaching answer cites the lesson and line it came from..." -> "Coaching answers
  are built from your lessons and SOPs, show where they come from when a passage backs them, and fill the thin spots in the same method."
- `web/src/views/Coach.tsx:157` page subtitle (both variants): "...with every claim linked to the passage behind it" -> "...linked to
  the passages behind them where one applies".
- `web/src/views/Coach.tsx:187` empty state: "Ask a question to see a cited answer" -> "Ask a question to see an answer".
- `web/src/views/Home.tsx:31` tile blurb: "A straight, cited answer..." -> "A straight answer from your programme's material." /
  "A straight answer in the method, linked to the lesson behind it where one applies."
- `web/src/views/DayOne.tsx:61` lane copy: "with the exact line cited" -> "showing the line behind them where one applies";
  `:63` "every answer shows its source" -> "answers show their source where a passage backs them".
- `web/src/views/Capabilities.tsx:18` subtitle: "...SOPs and lessons and cited." -> "...SOPs and lessons, with the source shown
  where a passage backs it."

Left as is in web/src (descriptive of output that does carry citations, or owner/staff-only; not a promise that every answer is
cited): Calls.tsx:101/108, Reviewer.tsx:83/99, Chain.tsx:107, Diagnostic.tsx:122, Chat.tsx:147, Beyond.tsx:293 (owner only),
CommandCentre.tsx:22 and Evals.tsx:12/14 (metric labels).

Reported, **not edited** (outside this package's file list; for the integrator / UI owner):

- `operator_ai/static/index.html:263` classic UI `PAGE_SUB.coach` "every claim cited to the line", `PAGE_SUB.review` "suggests
  cited fixes", `PAGE_SUB.coaching` "each tied to the lesson or SOP behind it"; `:273` "with the exact line cited"; `:300`
  "every answer shows its source"; `:456` "every benchmark cited to the line". (Classic fallback UI at /classic/, not in this
  package's file list; `citation_promises_scan()` prints these four lines.)
- `web/src/components/Customise.tsx:60` owner-only tooltip "with sources cited" (owner workspace, where citations are still shown;
  left as is).
- `docs/PITCH.md:33` describes passage-level citations and citation precision numbers as of 17-18 Oct 2026 (historical record).

`grok_parity.citation_promises_scan()` lists whatever remains so the next pass can see it.

## 6. What Builder must verify before any embedding claim

1. Written rights (licence / partnership) to embed the Grok Bot product, if that is still wanted at all.
2. A documented, supported product embedding API or SDK from the vendor, with its current terms of use.
3. Commercial terms: resale / white-label / per-seat or per-call pricing for embedding, distinct from xAI API token pricing.
4. That the xAI API terms we operate under allow the current owner-gated image, video and voice use for members.
5. Until all of the above are recorded here with dates and documents, member-facing copy describes the native assistant only.

Evidence level for this package: **CONTROLLED** (static inventory + repo scan tests; no live verification of rights or terms is
possible from the repository, and none was attempted).
