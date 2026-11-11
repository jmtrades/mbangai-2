# Funnel standards (funnelpro lane): what an acceptable funnel looks like

**Internal only.** Member-facing output never names either source. It uses the MBang AI voice, and the library material is a neutral "Programme library" playbook. Haynes material is paraphrased here; no quote is longer than 15 words.

**Sources (read only):**
- `METHOD_CATALOG.json` ids, built by the methodgap lane and not duplicated here: `MB-*` = MBang programme, `HY-*` = high-ticket ads library.
- Knowledge-store records: `sops:<file>` = `views/current/sops/<file>`.

Every check has an id (`S-*`) and a weight. The funnelpro visual QA (`operator_ai/funnel_qa.py`) scores pages against these ids. The gate is **95/100** before a member sees anything. Checks marked **[auto]** are measured from the rendered DOM and screenshot; **[vision]** checks are added when an AI-vision critique runs.

---
## 0. Principles that apply everywhere

| id | Rule | Basis |
|---|---|---|
| S-P1 | **One consistent promise** from the ad to the page, the email and the call: the same words for who, outcome and mechanism. [auto: the registration/watch headline and the ad headlines share the member's outcome + audience terms] | HY-Dnels_web_build_sales_funnel_converts_high_ticket_clients_txt-1, MB-CPY-0074 |
| S-P2 | **One primary action per page.** Every button on a page goes to the same next step. [auto: ≤ 2 distinct hrefs for CTAs] | HY-Dnels_web_build_sales_funnel_converts_high_ticket_clients_txt-0, vslfunnel QA chk4 |
| S-P3 | **Built from this member.** The niche, avatar, pain, result, mechanism, offer, price band and tone come from the onboarding profile. Generic filler ("business owners", "Your business", "the programme") fails. [auto] | MB-WEB-0303 (one ICP only), MB-FNL-0045 |
| S-P4 | **Believable and compliant:** no income or health guarantees, invented testimonials, fake scarcity, value anchors or hype words; results-vary disclaimer present. [auto: guardrail regexes] | HY-L16366389-0 (credibility bias), HY-L16366068-0 (compliance on simplicity claims), house rules |
| S-P5 | **Mobile first:** single column at 390px, tap targets ≥ 44px, body ≥ 16px, no horizontal scroll, first CTA visible without scrolling on mobile. [auto] | MB-WEB-0103, HY-Dkb_ref_ads_funnels_web_s_three_commitments_to_scale_txt-2 |
| S-P6 | **Fast:** page weight under 250 KB before video, no blocking third-party scripts, system font stack or one self-hosted family. [auto] | HY-Dhaynes_doc_0bbc1e6fd1d6-1 (page speed), MB-WEB-0103 (under 3 s) |
| S-P7 | **Professional design:** a real type scale, consistent spacing rhythm, one accent colour beyond ink and paper, WCAG AA contrast for text, a visual hierarchy where the eye lands on the headline first. [auto contrast/scale; vision hierarchy] | MB-CPY-0059 (one accent), MB-FNL-0045 (eye-landing test), MB-WEB-0075, HY-Dhaynes_doc_0bbc1e6fd1d6-0 (CRO barriers: design/trust) |
| S-P8 | **Scan test:** reading only the headings and bold lines still tells the whole story. [auto: ≥ 4 section headings, each ≤ 12 words] | HY-L16366112-1 |
| S-P9 | **Tracking ready:** a thank-you/confirm URL distinct from the form page, so a conversion trigger can key off it; the pixel only fires on qualified conversions where routing exists. | HY-Dhaynes_doc_8108a06af32c-1, MB-ADS-0061 |
| S-P10 | **No visible scaffolding on live pages:** no "[placeholder]", "plays here", director notes or instructions to the member. Preview-only placeholders must be marked and hidden once live. [auto] | vslfunnel FAKE_PROOF / placeholder rules |

## 1. Headline formulas

| id | Rule | Basis |
|---|---|---|
| S-H1 | Above the fold must say **who it's for + what they get + time frame (or mechanism)**. [auto: niche/avatar term + result term present; time frame or mechanism present] | MB-WEB-0303, MB-CPY-0084, MB-FNL-0045 |
| S-H2 | Match the market's awareness and sophistication: early awareness names the desire directly; a crowded market leads with the **named mechanism**. [rule: mechanism in headline or sub when the profile has one] | HY-L16366056-0, HY-L16366060-0 |
| S-H3 | Self-interest first. Pure curiosity or a problem-only headline is rewritten toward the positive benefit. | HY-L16366068-0, HY-L16366068-1 |
| S-H4 | Approved shapes: "How [avatar] [result] in [time] without [pain]"; question call-out ("[Avatar]: still [pain]?"); "The [mechanism]: [result] for [avatar]"; who/what/when. Generate ≥ 5 options, then pick by fit. | HY-Dhaynes_doc_36a97d1ba3c2-0/-1, HY-Dhaynes_doc_43f12726d4cc-1/-2, MB-CPY-0070 |
| S-H5 | Length 6–16 words; the sub-headline explains the mechanism or the process. [auto] | MB-WEB-0100 |

## 2. Webinar registration page (opt-in)

| id | Rule | Basis |
|---|---|---|
| S-W1 | Above the fold: eyebrow (format + audience), outcome headline (S-H1), mechanism sub, **date/time or "watch now" line**, form or CTA, and 3 learn-points. [auto] | MB-WEB-0100, MB-CRE-0035 |
| S-W2 | Position the webinar as **a promised transformation in exchange for time**, not a disguised call funnel. | MB-FNL-0089 |
| S-W3 | The form is short (name, email, optional mobile for a text reminder). For high-ticket offers, add 1–2 **intent qualifiers** (biggest challenge; how soon), with typed answers preferred. [auto: 2–5 fields, ≤ 2 qualifiers] | MB-WEB-0101, MB-WEB-0215, MB-WEB-0248, HY-Dkb_ref_ads_funnels_web_s_partner_webinar_system_txt-1 |
| S-W4 | Credibility near the top: who's hosting and why to trust them (real facts only), or a credibility image when there's no video. [auto: host block present] | MB-WEB-0205, MB-WEB-0309, MB-FNL-0086 |
| S-W5 | An optional registration video **sells attending** (what's inside, why live), not the service. | MB-WEB-0305, MB-FNL-0086, MB-WEB-0267 |
| S-W6 | Prefer a detailed page over a bare squeeze for cold traffic, because informed registrants show up more. [auto: ≥ 4 sections below the fold] | HY-Dhaynes_doc_f31b6c2ad42b-1 |
| S-W7 | Who it's for / not for, what you'll learn (3–5 specific shifts), FAQ that handles time/replay/cost. [auto] | MB-WEB-0118 |

## 3. VSL / call-funnel watch page

| id | Rule | Basis |
|---|---|---|
| S-V1 | Video first, with the page designed to focus attention on it: headline above, player, CTA directly below, then 3–6 chapter bullets. [auto] | sops:mastering_vsls.txt (page focus/thumbnail), MB-CRE-0128 |
| S-V2 | Script order: hook/trailer (who + what they'll learn in ~30 s), promise, credibility, problem, mechanism, proof, offer, objections, close. | HY-Dels_web_offer_math_and_vsl_crafting_for_1m_month_funnels_txt-1, MB-FW-vsl, MB-CRE-0128 |
| S-V3 | Assume most visitors **won't press play**: the page carries the full argument in text (letter or sections), and key answers aren't buried late. [auto: text body ≥ 250 words when there's no video] | MB-VSL-0013, HY-L2189498670-1, HY-L2190511788-2 |
| S-V4 | The table of contents and FAQ come from the real objections (from calls, or onboarding pain/objections). | HY-Dhaynes_doc_6d8f2dd33b09-1, MB-VSL-0014 |
| S-V5 | The price is shown or banded honestly for high ticket; no value anchors. | house rules |

## 4. Application (qualification) page

| id | Rule | Basis |
|---|---|---|
| S-A1 | Qualify **before** the calendar: application → (qualified) calendar → confirmation. | HY-D_funnels_web_application_gate_fixes_sales_call_show_rate_txt-0, HY-Dnels_web_build_sales_funnel_converts_high_ticket_clients_txt-2 |
| S-A2 | 4–6 questions covering current situation/revenue, what they've tried, timeline, decision makers, and investment readiness. Drop any question whose answer wouldn't change how the call is run. [auto: 4–6 questions incl. timeline + investment] | HY-D_funnels_web_application_gate_fixes_sales_call_show_rate_txt-1 |
| S-A3 | Typed answers for at least 2 questions (higher intent signal); multiple choice for budget and timeline so routing works. [auto] | HY-L2190511788-2 |
| S-A4 | Low friction: one question per screen or a progress bar, the form on the page not behind extra clicks, and the scheduler embedded on the same page once qualified. [auto: progress indicator OR ≤ 6 fields visible] | HY-L2189498670-1, HY-L2190511787-0, MB-R-funnels.17 |
| S-A5 | Route by answers: qualified → calendar; soft fail → nurture or lower-tier; unqualified → polite "received" page. | MB-FNL-0049, vslfunnel routing |
| S-A6 | No email opt-in step in front of a high-intent call funnel. | HY-L2191216356-1 |

## 5. Booking + confirmation page (the show-rate engine)

| id | Rule | Basis |
|---|---|---|
| S-C1 | **Not** a bare "Thanks, see you soon" or "Congratulations!" page. Lead with the next action ("your spot isn't fully confirmed until…"). [auto: next-step checklist present, banned phrases absent] | sops:confirmation_page.txt §1, MB-CPY-0068, HY-Dhaynes_doc_a2274c93120a-2 |
| S-C2 | A main confirmation video (or text block) that pre-frames what happens next: emails/texts to expect, how to prepare, who they'll speak to. Not a hard sell. [auto: "what happens next" block] | HY-Dhaynes_doc_a2274c93120a-0, MB-WEB-0241, MB-FNL-0096 |
| S-C3 | **Breakout modules** (short Q&A videos or cards) answering the real due-diligence questions: legitimacy, price, risk, timeline/logistics, realistic outcomes. Minimum 3. [auto: ≥ 3 breakouts with answers] | sops:confirmation_page.txt §2/§4, HY-Dhaynes_doc_a2274c93120a-1, HY-Dhaynes_doc_bf4a797600fd-1 |
| S-C4 | Real proof only: testimonials with permission, including a less-than-ideal case if available. When there's no proof, nothing is invented and the slot is hidden on live pages. [auto] | sops:confirmation_page.txt §5, MB-WEB-0216 |
| S-C5 | Logistics: date/time in the visitor's time zone, add-to-calendar (.ics/Google), and **"save our number / check spam"** guidance for unknown senders. [auto: calendar link + sender guidance] | HY-Died_sales_calls_per_day_using_paid_ads_and_a_call_funnel_txt-1, MB-WEB-0112 |
| S-C6 | Homework / what to bring (1–3 items) so they arrive invested. [auto] | MB-ADS-0157 |
| S-C7 | Wire the same messages into the backend: reminder emails/SMS (drafts, approval-gated), setter notes, and retargeting "hammer them" creative for registrants. [auto: reminder drafts queued] | HY-D_80_show_rate_for_sales_calls_using_four_backend_systems_txt-0/-1, HY-Dhaynes_doc_822553b0c18b-0, MB-ADS-0123, MB-WEB-0264 |
| S-C8 | Webinar confirmation: live-only incentive, a reason to show up live (the honest version: live Q&A, workbook), and a link to the room for registrants only. | HY-Dhaynes_doc_1f958d94efa6-1 (live-only bonuses; no fake urgency), MB-WEB-0288 |

## 6. Ads: creative and copy

| id | Rule | Basis |
|---|---|---|
| S-AD1 | **Volume + diversity:** at least 5 genuinely different concepts or angles (pain call-out, mechanism, old way vs new way, objection, proof/process, qualifier), not one idea reworded. A launch set loads ~10 creatives × 5 headlines × 5 primary texts. [auto: ≥ 5 angles, ≥ 5 headlines, ≥ 5 primary texts, pairwise text similarity < 0.6] | HY-Dhaynes_doc_3e556d364e7c-0, HY-Dhaynes_doc_42102927a6fd-0, MB-CRE-0152, MB-CRE-0138, MB-CRE-0001 |
| S-AD2 | Key message in the first two sentences of the primary text; Hook → Reasons/Story → CTA. | MB-CRE-0152, HY-Dhaynes_doc_cdef8411487b-1 |
| S-AD3 | Image ads: a clear, direct headline readable in 5 seconds (all-caps style is allowed for the headline line); the visual supports the headline instead of distracting; looks native to the feed, not like a template. [auto: text-to-area ratio, contrast, headline ≤ 10 words; vision: native look] | HY-Dhaynes_doc_c0c3806781d4-2, MB-ADS-0034, MB-ADS-0001 |
| S-AD4 | Call out the qualifier (who it's for, and readiness/budget for high ticket) to repel bad leads. | HY-Dhaynes_doc_23d791e4f68f-2, HY-Dhaynes_doc_7a62702e8c11-2 |
| S-AD5 | Video scripts 60–90 s (cap 5 min) with majority/minority hooks: a fixed core flow with varied openers. | HY-Dhaynes_doc_724ffa2457a4-1, HY-Dhaynes_doc_dc8b613e7780-0 |
| S-AD6 | Retargeting set (registrants/bookers): objection-handling shorts for the first 72 h. | HY-Dhaynes_doc_822553b0c18b-0, HY-Dhaynes_doc_db93fb60f601-1 |
| S-AD7 | Brand-consistent: the member's palette and name, legible at feed size, all three placements (1:1, 4:5, 9:16). [auto] | MB-CRE-0126 (professional cold creative) |
| S-AD8 | Never auto-publish: ads are drafts; launching, pausing, resuming or changing spend needs the owner's exact approval (spend_guard). | house rule t239u |

## 7. NOT acceptable (automatic fail, score capped at 60)
- Same layout/colour/headline skeleton for every member (identical accent, identical section order and copy shape). (S-P3, S-X1)
- A confirmation page that only says thanks or congratulations, with no next steps, breakouts or logistics. (S-C1)
- A visible "Your VSL plays here" / "Replay plays here" box or any placeholder on a page marked live. (S-P10)
- A calendar shown before any qualification on a high-ticket call funnel. (S-A1)
- Invented proof, income or weight-loss promises, an evergreen or fake countdown, fake scarcity, or "guaranteed" without a real, configured guarantee. (S-P4; truthful-use rules in section 9)
- Generic copy: "business owners", "Your business", "get results", "take your business to the next level". (S-P3)
- Ads that are one idea in five wordings. (S-AD1)
- Text failing AA contrast, a desktop-only layout, or a CTA below the fold on mobile. (S-P5, S-P7)
- Naming MBang or Haynes, or any third party, in a member's funnel. (house rule)

## 8. Personalisation (cross-member)
| id | Rule |
|---|---|
| S-X1 | Two members with different profiles get **materially different** output: palette (accent ΔE > 20), type pairing or layout variant, headline (token Jaccard < 0.35), learn-points, application questions, breakout topics and ad angles. Tested in `tests/test_funnelpro_personal.py`. |
| S-X2 | The same member regenerating gets a stable brand (same palette and type), so the funnel looks like *their* business every time. |

## 9. Competitor-modelled engine (master prompt Appendix F; `operator_ai/funnel_engine/`)
| id | Rule |
|---|---|
| S-E1 | **Reference fidelity:** the section sequence matches the primary reference with normalised Levenshtein similarity >= 0.75. Proof the member doesn't have yet and SOP additions are allowed deviations. CTAs stay within ±1 and the form step count matches. [auto: `gate.structure`] |
| S-E2 | **Originality (blocking):** no 8-word run (5 in H1/H2) shared with captured reference text, no competitor brand, domain or mechanism name, and no reused reference image (perceptual hash). Structure and layout matching is expected. [auto: `gate.originality`] |
| S-E3 | **Distinctness:** composite similarity (section variants + identity tokens + copy) is < 0.80 against every other funnel with the same reference or niche. The engine re-seeds up to 2 times, then flags. [auto: `gate.distinctness`] |
| S-E4 | **Truthful use instead of blanket bans:** proof renders only from verified proof-vault items (evidence + the member's tick, and the subject's consent for testimonials), with "Results vary" next to figures. Every number traces to the event, the vault or the profile. A countdown only targets the real event or a configured deadline. Replay text matches the member's setting. [auto: `gate.truth`] |
| S-E5 | **Conversion events:** `Lead`/`CompleteRegistration` fire only after the server accepts the registration, never on visiting the thank-you page. [auto] |
| S-E6 | **Live chrome:** no nav bar and no "Page drafted with AI" on live pages (`OPERATOR_SITE_AI_FOOTER=0` by default). The AI disclosure lives in page metadata and the member's dashboard. |

## How this maps to the build
- `operator_ai/funnel_design.py`: design system (palette from brand colour or niche, type pairings, spacing scale, layout variants).
- `operator_ai/funnelpro.py`: page blueprints per section 2–5 and the ad set per section 6.
- `operator_ai/funnel_qa.py`: S-* checks [auto], optional vision critique, auto-fix loop and a 95 gate.
- `operator_ai/builders/`: ClickFunnels / GoHighLevel / Kajabi / HubSpot / Systeme adapters (mock-tested; real writes go through the approval gate).
