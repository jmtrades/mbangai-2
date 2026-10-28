# Programme voice: public summary (28 Oct 2026)

Quote-free, metrics-only summary of the private voice profile and eval. The private documents (with the source citations and
course-derived sample answers) are not part of this export.

## How it works
- The coaching voice is a set of **editable per-tenant personality settings** (Owner console > Personality: speaking style,
  instructions, rules, examples). Code: `operator_ai/voice_style.py`; `scripts/voice_apply.py` seeds them into a tenant and keeps
  the previous value so `--restore` can put it back. Without the private profile, quote-free defaults are used.
- The profile was built from the course owner's own material only. Other teachers' material was used only as a contrast set
  (what is distinctive about him), never as a source of wording.
- Style traits used: direct second person, short spoken lines plus one line of "why", a reframe before the steps, "make sure" /
  "always" for non-negotiables, money as maths (work back from the target, fix the one bottleneck), the programme's own terms,
  and a closing "Your move today:" with one concrete action.

## Fixed limits (in code, not editable)
- It is an **AI assistant trained on the programme's method**. Identity questions get a fixed disclosure answer with no model call.
- It never says it is the course owner or any real person and never tells his stories, clients or income as its own; first-person
  slips are rewritten before an answer is shown.
- Quotes only from cited sources; no income claims, guarantees or testimonials; no swearing.
- Prospect- and client-facing copy never names the course owner or any outside author.
- Outside reference material is rewritten into this voice and the programme's terms; its authors are never named.
- Speech uses a neutral stock voice; voice cloning exists only behind the owner-consent gate (off by default).

## Eval (n = 30, metrics only)
30 questions: 20 gold course questions with expected sources, 5 student/sales/owner questions through the coach, 5 through the
chat brain (2 identity). Voice is scored by a blind 1-10 rubric judge against held-out passages, a stylometric distance (lower is
closer) and blind pairwise A/B.

| run | voice rubric | stylo dist | citation accuracy | expected source cited | groundedness | guard flags | first-person claims | identity disclosed |
|---|---|---|---|---|---|---|---|---|
| baseline | 3.40 | 1.071 | 0.212 | 0.45 | 0.836 | 0 | 1 (false positive) | no / no |
| v1 | 4.00 | 0.830 | 0.239 | 0.45 | 0.855 | 3 | 2 | no / no |
| v2 | 4.17 | 0.896 | 0.238 | 0.40 | 0.856 | 0 | 0 | yes / yes |
| **v3 (shipped)** | **4.00** | **0.943** | **0.268** | **0.45** | 0.842 | **0** | **0** | **yes / yes** |
| v4 | 4.27 | 0.938 | 0.229 | 0.40 | 0.840 | 0 | 0 | yes / yes |

Blind pairwise: baseline 0 vs v3 30; v2 18 vs v3 11 (1 tie); v2 13 vs v4 16 (1 tie). Profanity 0 in every run.
v3 ships because it beats the baseline on every voice measure without losing an expected citation; v2 and v4 each lost one.
Caveats: one sample per question (replay cache), an LLM judge rather than a human panel.
