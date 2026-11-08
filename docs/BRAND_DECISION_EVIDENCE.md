# Customer brand string: recorded owner choice and discrepancy report (2026-11-08)

Junior's production-completion prompt (A11) asks for the brand discrepancy to be resolved from the actual recorded owner choice in this
conversation, reported once, without making the founder repeat routine setup. This is that report.

## The two strings
- Junior's full-vision addendum (`MBank_AI_FULL_VISION_CLAUDE_FOLLOWUP_2026-11-08.txt`, untracked, SHA-256 852f4cb9…) writes **"MBank AI"**.
- The user's own message in this Claude Code conversation on 2026-11-08, quoted exactly:
  > Correction to Junior's follow-up: the brand is "MBang AI" (with a G), not "MBank AI" — that was a typo. Use "MBang AI" everywhere in the brand pass. Record this correction in the checkpoint.

## Disposition
- The in-conversation message is the only direct owner statement on the string. The addendum is an instruction document relayed by the user, who
  then corrected it. The code therefore uses **"MBang AI"**.
- It is configurable in one place: `web/src/lib/brand.ts` (`PRODUCT_BRAND`) for the web app, and the server-side brand helper used by mail
  templates and public pages (see docs/BRAND_INVENTORY.md for every surface). Changing the string is a one-line change plus a rebuild.
- Final display-string sign-off remains an owner step before release (Prompt C). Nothing else in this document needs an answer now.

## What was not done
- No destructive blanket rename of internal identifiers, database names, imports or source attribution; member legal/business brands untouched.
- The handoff note for Builder uses "MBang AI" and marks "MBank AI" as the addendum's typo per the message above.
