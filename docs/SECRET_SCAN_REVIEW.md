# Historical secret scan review

The release scan for 8926e861 reported 149 matches. The original scan for 24a3dd03 and the release scan had the same set of 69 distinct fingerprints. Gitleaks groups matches on a single revision, file, rule and line under one fingerprint. The 149 matches span 17 historical commits.

The root `.gitleaksignore` records only those precise historical locations. It does not exempt a detector, path, branch, token pattern or future revision. The CI job continues to scan full history, redact values and fail on findings. Keep secrets out of this document and the exception file.

| Reviewed material | Matches | Fingerprints | Evidence |
| --- | ---: | ---: | --- |
| Generated course views | 69 | 5 | Each flagged entry pairs a .txt or .json filename containing a detector keyword with a hexadecimal content digest in a single-line index. |
| Application source | 3 | 3 | A Whop plan setting name and two cookie configuration arguments in view_as.py. |
| Test and QA fixtures | 13 | 13 | Synthetic account credentials created in test databases, example Figma file IDs and mock strings used for redaction, billing and mode tests. Includes four synthetic Stripe-shaped examples. |
| Research snapshots | 3 | 3 | Three pagination cursors removed from the current snapshots. Their research records and counts were preserved. |
| Archived public pages and Lighthouse reports | 61 | 45 | Third-party browser settings in the removed prospects/audit tree at ea9709c25. Includes public page identifiers, payment configuration IDs and a publishable checkout key, reCAPTCHA site keys, public browser analytics and widget settings. Eleven matches are the same browser banner script parameter. Other repeated URLs load the Zendesk snippet. |

The last group includes four sites serving a storage setting in their public Nuxt client configuration. Those settings were already distributed by the third-party pages. Treat any client-distributed value as public. The review establishes its origin and does not establish that the third-party design is safe, or that a third party has rotated a value. No third-party credential was exercised. Do not reimport raw page dumps, reports or API replies. Keep only the non-sensitive observations needed for research.

For a new alert, check its context privately. If a real credential was exposed, revoke or rotate it, investigate usage and remove the exposed material. Never update the exception list just to make a build green. New occurrences of any material above require fresh review.
