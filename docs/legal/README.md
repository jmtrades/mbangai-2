# Legal pages: DRAFT, needs solicitor review

Every page below is **draft wording written to match what the code does**. None of it is legal advice. A solicitor must review it,
and Junior records that review on the box, before production:

```
python scripts/tenant_admin.py signoff legal_reviewed_at "<firm, date, where the letter is kept>" --juniors-yes "<when/where Junior confirmed>"
```

| Page | Route | Source | Numbers come from |
|---|---|---|---|
| Terms of Service | `/terms` | `operator_ai/legal.py` `terms()` | — |
| Privacy Policy | `/privacy` | `privacy()`, `_processors()` | retention: `billing_state.DATA_KEEP_DAYS` (90) |
| Refunds and Credits | `/refunds` | `refunds()` | `billing_ops.REFUND_DAYS` (14), `price_book` `topup_expiry_days` (365 → 12 months), `plan_features.rollover_pct` (50), `billing_state` timings, `auto_refill.CONSENT` |
| Acceptable Use Policy | `/acceptable-use` | `acceptable_use()` | — |
| Cookie Policy | `/cookies` | `cookies()`, `COOKIES` | scan of `set_cookie` in `operator_ai/` and `localStorage` keys in `web/src` |
| Data Deletion | `/data-deletion` (+ Meta callback `POST /meta/data-deletion`) | unchanged | — |
| Support | `/support` | unchanged | — |

## Business details (env var names; values are never invented)
- `OPERATOR_LEGAL_ENTITY`: required. Until it is set, every page shows `[[LEGAL_ENTITY_NAME — REQUIRED BEFORE LAUNCH]]` and the DRAFT banner.
- `OPERATOR_LEGAL_ADDRESS`: required. Until it is set, every page shows `[[REGISTERED_ADDRESS — REQUIRED BEFORE LAUNCH]]`.
- `OPERATOR_PUBLIC_URL`: required, and must be `https://`.
- `OPERATOR_SUPPORT_EMAIL`: has a fallback (`legal.SUPPORT_EMAIL_DEFAULT`, the support address). It should still be set in Render. It is a **receiving** address, and the app never mails it.
- `OPERATOR_LEGAL_COMPANY_NO` and `OPERATOR_LEGAL_VAT_NO`: optional. They are shown only when set.
- `OPERATOR_LEGAL_COUNTRY`: defaults to England and Wales. Confirm it with the solicitor.

## Readiness
- `GET /api/legal/readiness` (owner) returns:
  - `missing` / `missing_env`;
  - `optional_missing`;
  - `solicitor_reviewed`;
  - `launch_ready`;
  - the page list and the version.
- The production readiness check (`/api/owner/launch/readiness`, `scripts/prod_readiness.py`) fails while any required field is missing or `solicitor_reviewed` is false.

## Versions and acceptance
- `legal.VERSION` is stamped on every page.
- The sha256 of each page body is stored once per version in the owner-DB table `legal_versions`.
- Sign-up (invite path and email path) records `terms_accepted` with the version in the owner audit log. The box is unticked by default.

## Cookie consent
- The app itself sets only strictly necessary cookies and storage.
- Members' published pages load the Meta pixel or Google Tag Manager **only after the visitor clicks Allow**:
  - VSL and webinar pages: `vslfunnel.tracking_consent`, a first-party cookie;
  - funnel-engine pages: `funnel_engine.generate._consented`, localStorage `mbai_trk`.
- "No thanks" is the same size and effort as "Allow", and the choice can be changed from the page.
