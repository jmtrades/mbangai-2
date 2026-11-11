# Billing v2 launch checklist (Junior, by hand)

None of these steps were done by the build agent. Everything shipped runs in Stripe TEST mode.

1. [ ] **Verify the Stripe account** (business details, bank account, identity) in the Stripe dashboard.
2. [ ] **TEST first:** in Render, set `OPERATOR_STRIPE_PLATFORM_SECRET_KEY` to a `sk_test_...` key. Run `python scripts/stripe_bootstrap.py --apply` (dry run without `--apply`).
3. [ ] **TEST webhook:** add the endpoint `https://mbangai.com/api/billing/stripe/webhook` in Stripe (TEST). Subscribe it to `checkout.session.completed`, `customer.subscription.*`, `invoice.paid`, `invoice.payment_succeeded`, `invoice.payment_failed`, `invoice.payment_action_required`, `charge.refunded` and `charge.dispute.*`. Put its signing secret in `OPERATOR_STRIPE_PLATFORM_WEBHOOK_SECRET` in Render.
4. [ ] **Stripe Billing settings (TEST):** Smart Retries at 4 attempts over 14 days. Radar default rules on.
5. [ ] **Owner flags (box only, `scripts/tenant_admin.py`):** `billing_v2_enabled`, then as wanted `auto_refill_enabled`, `stripe_tax_enabled`, `founding_enabled` (with the founding window), `welcome_grant_enabled`, `dunning_enabled`, `revshare_reports_enabled`. Leave `billing_mail_preapproved` off unless you want specific categories marked.
6. [ ] **Run the migration:** `python scripts/migrate_billing_v2.py` (dry run), check the output, then `--apply`. The backup location is printed. Rollback: `--rollback <dir>`.
7. [ ] **End-to-end TEST purchases** with cards 4242 4242 4242 4242, 4000 0025 0000 3155 (SCA) and 4000 0000 0000 0341 (decline after attach).
8. [ ] **Live catalogue:** run the bootstrap against live yourself. The script refuses live keys by design, so this is a deliberate manual change.
9. [ ] **Live webhook secret** in Render.
10. [ ] **Stripe Tax registrations** for each country you must register in.
11. [ ] **Accountant sign-off** on VAT handling and on breakage (expired credits).
12. [ ] **Solicitor sign-off** on `TERMS_DRAFT.md`.
13. [ ] Only then: set `OPERATOR_CREDITS_STRIPE_LIVE=1` yourself.
