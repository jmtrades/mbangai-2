# Customer-facing brand inventory (addendum section 1)

Product name on every customer-facing surface: exactly **MBang AI** (capital M, capital B, "ang", space, "AI"). The addendum
spells it with a k; that is a typo corrected by the user on 8 Nov 2026 and the misspelling must not appear anywhere.

Single sources of truth:
- UI: `web/src/lib/brand.ts` (`PRODUCT_BRAND`; `OWNER_BRAND`, `NEUTRAL_BRAND`, `brandFor`, `useBrand` now all resolve to it).
- Python: `operator_ai/config.py` (`PRODUCT_BRAND`, `BRAND`, `NEUTRAL_BRAND`, `brand()`), owner settings default `settings.DEFAULTS["brand"]`.

Platform chrome vs member brand: platform chrome (navigation, titles, door, manifest, mail from the platform, disclosures,
download-pack README) says MBang AI. A member's own business name (tenant name, workspace `brand` setting, the white-label pages
they publish: hosted VSL, webinar rooms, sites, booking emails, setter voice greeting) stays theirs. The platform name never
replaces a member's legal contracting identity, and the legal pages keep the operator's legal entity (`OPERATOR_LEGAL_ENTITY`).

Disposition key: **changed** / **kept: historical attribution** / **kept: member brand** / **kept: internal identifier** /
**kept: generic noun** / **pending: other stream's file** (exact change listed at the end).

Candidate: windows-local-setup at 3a3d1815 (working tree). Counted on the files in this stream.

## 1. UI (web/)

| Surface | file:line | Text before | Text now | Disposition |
|---|---|---|---|---|
| Product constant | web/src/lib/brand.ts:6-9 | `OWNER_BRAND = "MBang AI"`, `NEUTRAL_BRAND = "Operator"` | `PRODUCT_BRAND = "MBang AI"`; both aliases = PRODUCT_BRAND | changed |
| Brand per workspace | web/src/lib/brand.ts:11 | `brandFor(ws)`: "Operator" in buyer workspaces | always PRODUCT_BRAND | changed |
| Review disclosure | web/src/lib/brand.ts:13 | "Written by Operator, an AI assistant. Not a person." / "Written by MBang AI, on MBang's method." | "Written by MBang AI, an AI assistant. Not a person." | changed |
| Chat disclosure | web/src/lib/brand.ts:15 (used Agent.tsx:292,320,362) | server `hello.disclosure` ("Operator, an AI assistant..." for buyers; "the official AI of MBang's programme" for owner) | `AI_LINE` "MBang AI is an AI assistant, not a person." | changed |
| Owner door panel kicker | web/src/lib/brand.ts:17 | "MBang AI · built on MBang's method" | "MBang AI · AI for coaching businesses" | changed |
| Owner door headline | web/src/lib/brand.ts:18-20 | "Ask it like you'd ask *him.* Get the method, cited." | "Ask it what you'd ask *your coach.* Get a straight answer." | changed (no teacher identity, no citation promise) |
| Owner door foot | web/src/lib/brand.ts:21 | "Answers in his voice, from his lessons, with the lesson named. Drafts, never sends." | "Answers from the programme's material in a direct coaching style. It's an AI assistant, not a person. Drafts, never sends." | changed |
| Method labels | web/src/lib/brand.ts:33 | "MBang's method", "Rebuild on MBang's method (cited)", "...with citations." | "The programme's method", "Rebuild on the programme's method", "...step by step." | changed |
| Public door brand | web/src/door/Door.tsx:6,112 | local `NEUTRAL_BRAND = "Operator"`, overridable by `/api/door` name | imports `PRODUCT_BRAND`; `/api/door` name no longer used for chrome | changed |
| Public door headline | web/src/door/Door.tsx:154 | "with an *operator* behind it." | "with *MBang AI* behind it." | changed |
| Public door titles / logo alt / footer / legal | web/src/door/Door.tsx:102,117,252,267 | `{brand}` = "Operator" | `{brand}` = "MBang AI" ("MBang AI home", "Sign in · MBang AI", footer, "Draft for early access · MBang AI") | changed |
| Sign-in door title | web/src/App.tsx:232 | "Sign in" (public) / "Sign in · MBang AI" (local) | "Sign in · MBang AI" | changed |
| Sign-in door mark + name | web/src/App.tsx:243 | letter "O" + "Operator" on the public door | "M" + "MBang AI" | changed |
| Sign-in door panel (buyer) | web/src/App.tsx:276 | "Operator · AI for coaching businesses"; "...with the source named." | "MBang AI · AI for coaching businesses"; "Answers from your own material. It's an AI assistant, not a person." | changed |
| App shell brand + document.title | web/src/App.tsx:379,382 | "Operator" in buyer workspaces | "MBang AI"; subtitle keeps `me.tenant.name` (member's business) | changed / kept: member brand (subtitle) |
| Brand mark letter | web/src/components/ui.tsx:80 | "O" in buyer workspaces | "M" | changed |
| useBrand | web/src/components/ui.tsx:77 | Operator for buyers | MBang AI everywhere (via aliases) | changed |
| Chat page title/brand | web/src/views/Agent.tsx:146,164 | server `hello.brand` ("Operator" for buyers) | `brandFor()` = MBang AI | changed |
| Member computer title | web/src/views/Computer.tsx:59 | `${st.brand}'s computer for you` (server value) | "MBang AI's computer for you" | changed |
| Day one screen | web/src/views/DayOne.tsx:43,46 | `neutral(d.brand)` (settings brand; scrubbed to "the programme AI"), "the operator works through..." | "Day one with MBang AI", "MBang AI works through..." | changed |
| CRM booking label | web/src/views/Crm.tsx:73 | "Booking from Operator" | "Booking from MBang AI" | changed |
| Name scrub | web/src/lib/scrub.ts:3-4,36-37 | NAME scrub turned "MBang AI" into "the programme AI" | lookahead keeps "MBang AI"; the person/"MBang's" still scrubbed | changed |
| Citation prefix trim | web/src/lib/scrub.ts (`PROGRAMME_PREFIX`) | "MBang programme, " | unchanged | kept: historical attribution |
| Ask feature key | web/src/lib/brand.ts:24 | `ASK_FEATURE = "mbang"`, `/api/assistant` | unchanged | kept: internal identifier |
| "growth-operator cycle", "operator best practice" | web/src/views/Ask.tsx:94, Capabilities.tsx:18, components/askbar.tsx:170 | generic job noun | unchanged | kept: generic noun |
| Browser title (app) | web/index.html:11-14 | `<title>Sign in</title>` | `<title>MBang AI</title>` + application-name, apple-mobile-web-app-title, description | changed |
| Browser title (door) | web/door.html:9-11 | `<title>Welcome</title>` | `<title>MBang AI</title>` + application-name, description | changed |
| PWA manifest | web/public/manifest.webmanifest:2-4 | name "Operator coach (DEMO)", short_name "Coach" | name/short_name "MBang AI", description starts "MBang AI:" | changed |
| Tour captions | web/public/media/tour.vtt:4,10 | "Operator. A short tour...", "what the operator handles" | "MBang AI. A short tour...", "what MBang AI handles" | changed (the tour video frames themselves were not re-captured) |
| Public door bundle check | web/scripts/door-assets.mjs:26-28 | banned `/MBang|Haynes/` (door had to be nameless) | bans `/Haynes|<typo>|M-?Bang(?! AI\b)/`: product name allowed, person/typo still fail the build | changed (outside web/src; needed for `npm run build`) |

## 2. Python surfaces (operator_ai/)

| Surface | file:line | Text before | Text now | Disposition |
|---|---|---|---|---|
| Brand helper | operator_ai/config.py:14-23 | `NEUTRAL_BRAND = "Operator"`; `brand()` = Operator for buyers | `PRODUCT_BRAND = "MBang AI"`; `BRAND`/`NEUTRAL_BRAND` = it; `brand()` = MBang AI everywhere | changed |
| Owner settings default | operator_ai/settings.py:4 | `config.BRAND` ("MBang AI") | unchanged (already correct) | kept (correct) |
| Buyer JSON name net | operator_ai/app.py:131 | `\bM[\s-]?Bang(?:'s)?\b` -> "the programme" (mangled "MBang AI") | lookahead `(?!\s+AI\b)`: product name passes, person still scrubbed | changed |
| Classic UI chrome | operator_ai/app.py:495 | `{{BRAND}}` = editable business-brand setting | `{{BRAND}}` = `config.brand()` | changed |
| App docstring | operator_ai/app.py:1 | "Operator AI web app" | "MBang AI web app (...internal package name operator_ai)" | changed (internal doc) |
| Classic UI title/header/sign-in | operator_ai/static/index.html:2,201,203 | `{{BRAND}}`, then JS overwrote with `CFG.brand` | `{{BRAND}}` only (JS no longer overwrites, line 442) | changed |
| Classic CSS comment | operator_ai/static/index.html:3 | "Operator AI design system" | "MBang AI design system (classic interface)" | changed |
| Classic nav labels ("Coach", "Student Coach") | operator_ai/static/index.html:208+ | feature tabs | unchanged | kept: generic noun |
| Sign-up / reset mail | operator_ai/signup_mail.py:52-71 | no template (token only) | `compose()`: "Finish creating your MBang AI account" / "Reset your MBang AI password", from_name MBang AI; dev outbox line carries subject/text | changed (added) |
| Identity rules | operator_ai/voice_style.py:46-52 | "the official AI of MBang's programme ... exactly how he would. Speak in the first person, in his voice ... No caveats, no doubt." | "the AI assistant for members of MBang's programme ... not MBang or any other named person and you never speak for him"; honest who-are-you line | changed |
| Programme guard | operator_ai/voice_style.py:79-90 | "...exactly how he would ... in his voice ... never volunteer doubt ... answer the way he would" | method-based, "not a person", "say plainly what is uncertain", "answer from the programme's frameworks" | changed |
| Neutral guard | operator_ai/voice_style.py:72-78 | "write like he types ... the way he would from his frameworks" | "write like a coach types ... from the programme's frameworks and say what is uncertain" | changed |
| Disclosure / identity answer | operator_ai/voice_style.py:58,91-93,190-192,213-215 | "I'm MBang AI, built on MBang's method to run your growth exactly how he would." / buyer: "an AI assistant trained on the programme's method ... with the lesson cited" | `PROGRAMME_DISCLOSURE` "I'm MBang AI, an AI assistant built on the programme's method. I'm not a person and I don't speak for anyone."; buyer: "I'm MBang AI, an AI assistant trained on this workspace's material ... not a person" (no citation promise) | changed |
| Programme attribution in rules | operator_ai/voice_style.py:50 | "members of MBang's programme" | unchanged | kept: historical attribution |
| Build kit README | operator_ai/build_kit.py:303 | "Built in your workspace." | "Built with MBang AI in your workspace. The pages carry your business name, not ours." | changed |
| Build kit PDF label fallback | operator_ai/build_kit.py:92-101 | `"Operator AI"` | `config.PRODUCT_BRAND` | changed |
| Webinar calendar file | operator_ai/webinar_system.py:416 | `PRODID:-//Operator AI//Webinar//EN` | `PRODID:-//MBang AI//Webinar//EN` | changed |
| Webinar calendar UID | operator_ai/webinar_system.py:417 | `UID:...@operator-ai` | unchanged | kept: internal identifier |
| Buyer docstring | operator_ai/buyer.py:1 | neutral "Operator" branding | platform chrome "MBang AI"; business name brands the workspace and published pages | changed (internal doc) |
| Buyer workspace brand setting | operator_ai/buyer.py:183,488 | `brand=business` | unchanged | kept: member brand |
| Hosted VSL page chrome | operator_ai/vslfunnel.py:661-666 | title/nav/footer `{c["brand"]}` | unchanged | kept: member brand (white-label) |
| VSL emails / ICS / signature | operator_ai/vslfunnel.py:1072,1263,1877 | member brand | unchanged | kept: member brand |
| Webinar registration/room/replay | operator_ai/webinarrun.py:924-1043,1240 | member brand ("Questions in the chat go to the {brand} team") | unchanged | kept: member brand |
| Sites pages chrome | operator_ai/sites.py:271-274,351 | member brand | unchanged | kept: member brand |
| Real-person guards | operator_ai/vslfunnel.py:65, webinar_system.py:26 | name regexes | unchanged | kept (they keep people's names off member pages) |
| Legal pages | operator_ai/legal.py:48-54,67-107 | "MBang AI, operated by {OPERATOR_LEGAL_ENTITY or 'the operator of MBang AI'}" | unchanged | kept (already correct; legal entity is never replaced by the product name) |
| Voice setter greeting | operator_ai/voice_agent.py:97 | "the assistant for {business brand}" | unchanged | kept: member brand |
| Routes, packages, env vars | `/api/mbang/*`, `operator_ai`, `OPERATOR_*`, cookie `opai_session`, events `opai:*` | - | unchanged | kept: internal identifier |
| Teaching corpus, citation labels | data/knowledge_store, attribution.py:23 `PROGRAMME = "MBang programme"`, kb_sources.py:31,36 | - | unchanged | kept: historical attribution / immutable corpus |

## 3. Chat, document and leftover Python paths (second brand pass, 8 Nov 2026): done

These were outside the first stream's files; the second pass changed them. Checked by `tests/test_brand_surfaces.py` section (d)
and the updated persona tests.

| Surface | file | Text before | Text now | Disposition |
|---|---|---|---|---|
| Chat brand (feeds `/api/mbang/agent/hello`, thread `brand`, agent computer prompt) | operator_ai/agent.py `brand()` | "Operator" for buyers | `config.brand()` = "MBang AI" in every workspace | changed |
| Chat disclosure (hello, thread) | operator_ai/agent.py `disclosure()` | "MBang AI, the official AI of MBang's programme." / "Operator, an AI assistant trained on this workspace's material. Not a person." | `voice_style.PROGRAMME_DISCLOSURE` ("I'm MBang AI, an AI assistant built on the programme's method. I'm not a person and I don't speak for anyone.") / `BUYER_DISCLOSURE` ("I'm MBang AI, an AI assistant trained on this workspace's material. I'm not a person and I don't speak for anyone.") | changed |
| "Who are you?" chat reply | operator_ai/agent.py `run_turn` | "I'm MBang AI, built on MBang's method to run your growth exactly how he would..." | programme: `voice_style.identity_answer()`; buyer: buyer disclosure + "Nothing I write goes out without your approval..." | changed |
| Planner identity prompt | operator_ai/agent.py `_ident()` | "the official AI of MBang's programme ... exactly how he would ... in his voice ... no caveats" | "the AI assistant for members of MBang's programme ... not MBang or any other named person, and you never speak for him ... plain about what is uncertain" | changed |
| Buyer chat name nets | operator_ai/agent.py `_NET[0]`, `NAMES_CLIENT` | `\bM[\s-]?Bang(?:'s)?\b` turned "MBang AI" into "the programme AI" | `(?!\s+AI\b)` lookahead: product name passes, the person and "MBang's" still go | changed |
| Runtime name scrub | operator_ai/runtime.py `NAME_SCRUB` | turned "MBang AI" into "[course author] AI" | same lookahead; docstring no longer says buyers see "Operator" | changed |
| Coaching persona | operator_ai/tools.py `persona()` | "You are Operator, ..." / "official AI of MBang's programme ... exactly how he would ... in his voice" | `config.brand()` in both; method-based, honest identity | changed |
| Build prompt voice | operator_ai/mbang.py `VOICE` | "You are MBang AI, the official AI of MBang's programme: first person, his voice, full confidence" | "an AI assistant working from the programme's method, not MBang or any named person ... never speaking for him" | changed (found by the new string scan) |
| Review persona + disclosure | operator_ai/deep_review.py `STYLE`, `_style()`, disclosures | "official AI of MBang ... in his voice"; "Written by MBang AI, on MBang's method." / "Written by Operator, an AI assistant. Not a person."; "You are Operator" | `PERSONA_LINE` (method-based); "Written by MBang AI, an AI assistant. Not a person." in every workspace; "You are MBang AI, an AI assistant" for buyers | changed |
| Deliverable byline | operator_ai/mbang.py `render()`, `BYLINE` | "built by MBang AI, on MBang's method"; buyer swap to "built by Operator, an AI assistant" / "by Operator." | "built by MBang AI on the programme's method" and "AI-generated draft by MBang AI." in every workspace | changed |
| Source group notes (buyer) | operator_ai/attribution.py `group_note()` | "MBang AI" replaced with "the assistant" | "MBang AI" kept; "MBang programme" still becomes "Programme" for buyers | changed / kept: historical attribution (owner/member) |
| Buyer PDF label, PDF metadata | operator_ai/pdfout.py `Doc`, `bytes()` | label "Operator AI" when it mentioned MBang; `/Producer (Operator AI)` | product-name labels kept, any other mention of the person becomes `config.brand()`; `/Producer (MBang AI)` | changed |
| Brand fallback | operator_ai/money.py `_brand()` | "Operator AI" | "MBang AI" | changed |
| Report sheet title | operator_ai/reporting.py, operator_ai/areas/sheets.py | "Operator AI report[: client]" | "MBang AI report[: client]" | changed |
| CRM contact source | operator_ai/areas/ghl_full.py | `source: "Operator AI"` | `source: "MBang AI"` | changed |
| Capability statement | operator_ai/grok_parity.py `NATIVE_NAME` | "Operator AI assistant powered by the xAI API" | "MBang AI assistant powered by the xAI API" | changed |
| Arithmetic correction label | operator_ai/cohort_economics.py | "Operator AI correction of the source's arithmetic" | "MBang AI correction ..." | changed |
| Public door name | operator_ai/public_proxy.py `/api/door` | "Operator" when neutral | "MBang AI" (the `brand` key stays as an internal flag) | changed |
| Sample offer name | operator_ai/roles/extras.py | "Operator 30" | "Booked in 30 (DEMO sample name)" | changed |
| Persona tests | tests/test_persona_t217.py, test_outcomes_and_plan.py, test_deep_review.py, test_mbang_ai.py, test_grok_parity_honesty.py | asserted the old "exactly how he would" answer, the no-caveat disclosure, "Operator" for buyers, the old bylines | assert the honest identity (AI assistant, names MBang AI, not a person, never speaks for anyone), the product name for buyers with the person still scrubbed, the new bylines | changed (old policy assertions replaced, not weakened) |

Still outside this pass (not in its files; string-only follow-ups):

| file:line | Current | Note |
|---|---|---|
| operator_ai/roles/core.py:18 `PROGRAMME_DISCLOSURE` | "_Drafted by MBang AI from your profile and MBang's method. ..._" | could read "...from your profile and the programme's method..." |
| operator_ai/name_scrub.py:17 `PROTECTED` | `\bM[\s-]?Bang(?:'s|s)?\b` would turn "MBang AI" into "the author AI" | used on course/SOP excerpts (autofunnel, member_method), which do not carry the product name; add `(?!\s+AI\b)` if that changes |
| operator_ai/tenancy.py:57, voice_gate.py:4 | docstrings say "official AI of MBang's programme" / "in his voice" | internal docstrings only, not customer-facing |

## 4. Counts (this stream's files)

- Changed customer-facing occurrences: 46 (UI 30: brand.ts 9, Door.tsx 6, App.tsx 5, ui.tsx 2, Agent.tsx 4, Computer.tsx 1, DayOne.tsx 2, Crm.tsx 1; index.html/door.html titles+meta 7 counted with UI; manifest 3, tour.vtt 2, door-assets check 1. Python 16: config 3, app.py 2, classic index.html 3, signup_mail 2 templates, voice_style 6 identity strings, build_kit 2, webinar_system 1).
- Deliberately kept: 21 (historical attribution 4: attribution.PROGRAMME, kb_sources labels x2, "members of MBang's programme"; member brand 9: buyer brand setting x2, VSL chrome, VSL emails/ICS, webinar pages, sites chrome, voice setter greeting, shell tenant subtitle, legal entity; internal identifiers 5: routes /api/mbang, ASK_FEATURE, package/env/cookie names, ICS UID, `opai:` events; generic nouns 3: "growth-operator cycle" x2, "operator best practice").
- Pending in other streams' files: none of the 19 original section 3 rows; 3 minor follow-ups listed at the end of section 3.

## 5. Rendered inspection (8 Nov 2026)

Local server on 127.0.0.1:8881 (temp data dir under the scratchpad, `OPERATOR_DISABLE_LLM=1`, no secrets file, mail transport `dev`),
web app built with `npm run build`. Playwright with Microsoft Edge (`channel="msedge"`, headless), every request outside
127.0.0.1:8881 aborted. Accounts: owner (created locally), one programme member ("Northside Fitness Coaching (DEMO)") and one
white-label buyer ("Acme Sourdough School (DEMO)"). Screenshots: `brand_shots\` in the session scratchpad, `<page>_desktop.png`
(1366x860) and `<page>_m360.png` (360x780). "Stale" counts "Operator" as a product name, "Operator AI", "Operator coach" and the
misspelling; "person" counts "MBang" not followed by " AI".

| Page | URL | document.title | "MBang AI" in title+text | stale | person |
|---|---|---|---|---|---|
| Public door home | /preview/door.html#/ | MBang AI | 5 | 0 | 0 |
| Public door sign-in | /preview/door.html#/signin | Sign in · MBang AI | 3 | 0 | 0 |
| Public door sign-up | /preview/door.html#/signup | Create your account · MBang AI | 3 | 0 | 0 |
| Signed-out app door | / | Sign in · MBang AI | 2 | 0 | 0 |
| Owner home | /#/start | Home · MBang AI | 2 | 0 | 0 |
| Owner chat home | /#/agent | MBang AI | 3 | 0 | 0 |
| Owner command centre | /#/command | Command centre · MBang AI | 2 | 0 | 0 |
| Member home | /#/start | Home · MBang AI | 2 | 0 | 0 |
| Member chat home | /#/agent | MBang AI | 3 | 0 | 0 |
| Member computer | /#/computer | Your computer · MBang AI | 3 | 0 | 0 |
| Buyer home | /#/start | Home · MBang AI | 2 | 0 | 0 |
| Buyer chat home | /#/agent | MBang AI | 3 | 0 | 0 |
| Webinar registration | /s/<slug>/register | "...· Northside Fitness Coaching (DEMO)" | 0 (member brand, by design) | 0 | 0 |
| Hosted VSL | /s/<slug>/ | "...· Northside Fitness Coaching (DEMO)" | 0 (member brand, by design) | 0 | 0 |
| Classic UI | /classic/ | MBang AI | 2 | 0 | 0 |

Also observed: logo aria-label "MBang AI home" on the public door; the ask bar labels "Ask MBang AI" / "Ask MBang AI to do something"
in owner, member and buyer workspaces; every app page head carries `application-name` and `apple-mobile-web-app-title` "MBang AI"
and the manifest link. Served manifest: name "MBang AI", short_name "MBang AI". Downloaded build pack README (owner funnel,
template fallback): "Built with MBang AI in your workspace. The pages carry your business name, not ours." (1 occurrence, 0 stale).
At 360px the buyer chat home opens on the first-run business form (member's business name), with the product name in the page title.

Known limits: the screenshots were taken with AI off (template copy). The chat identity reply and the buyer name nets (section 3) are
exercised by tests through the real routes with AI off; no live-model chat was run.
