# PayPal partner onboarding (t947)

Why: "Log in with PayPal" only tells MBang AI *who* a member is. PayPal refuses anything MBang AI does *for* that member
(checkout orders, refunds, invoices) until the member grants permission through PayPal **partner onboarding**. The code for that
flow is in `operator_ai/paypal_onboard.py`. It stays **off** until `OPERATOR_PAYPAL_PARTNER_ID` is set, and until then Connect
keeps using Log in with PayPal.

Member flow once it's on: Connect on the PayPal card -> PayPal's sign-up/consent page (Partner Referrals v2, THIRD_PARTY:
PAYMENT, REFUND, ACCESS_MERCHANT_INFORMATION, INVOICE_READ_WRITE) -> back to `https://mbangai.com/oauth/paypal/onboarded`.
MBang AI then reads the merchant back from PayPal using its own tracking id (the return URL's query is never trusted) and
checks "can receive payments", "email confirmed" and "permissions granted". If anything is still missing, the member is told
what's left to finish at PayPal.

Tested 5 Dec 2026: against simulated PayPal only. The real sandbox call answers `403 NOT_AUTHORIZED` because MBang AI's
current sandbox app isn't a Platform (partner) app.

## What Junior does: sandbox (to prove it end to end)
1. developer.paypal.com > Apps & Credentials > **Sandbox** > Create App > choose app type **Platform** (not Merchant).
   If Platform isn't offered, open a ticket at https://www.paypal-techsupport.com. Give them the sandbox app's **client ID** and the
   **sandbox business account email** that owns it, and ask them to "enable Partner Referrals / PayPal Commerce Platform scopes
   on this sandbox REST app".
2. Copy that sandbox business account's **Merchant ID** (Sandbox accounts > the business account > View/Edit account, or
   Account settings > Business information in the sandbox site).
3. Send the Platform app's client ID and secret (through the secure form, never in chat) and the Merchant ID.
   We then set `OPERATOR_PAYPAL_CLIENT_ID` / `OPERATOR_PAYPAL_CLIENT_SECRET` (sandbox) and `OPERATOR_PAYPAL_PARTNER_ID`.
   That env change needs your yes. After that, one test merchant runs the full Connect -> order -> refund flow in sandbox.

## What Junior does: live (real members)
1. Apply to become a **PayPal partner** (PayPal Commerce Platform for platforms) at https://www.paypal.com/us/webapps/mpp/partner-program/contact-us.
   Describe MBang AI as a software platform that creates checkout orders, refunds and invoices **on behalf of its members' own
   PayPal business accounts** (third-party permissions). Say that MBang AI never holds or collects the money: it is not a marketplace.
   Ask for these third-party features: PAYMENT, REFUND, ACCESS_MERCHANT_INFORMATION, INVOICE_READ_WRITE.
   (Payouts on behalf of members aren't part of this, so "Pay out to …" stays unavailable for real members.)
2. When approved, PayPal provisions a **live Platform app** and a **BN code** (partner attribution id).
3. Make sure your own live PayPal business account is verified, and copy its **Merchant ID**.
4. Send: live client ID and secret (secure form), the live Merchant ID and the BN code. We then set, with your yes:
   `OPERATOR_PAYPAL_MODE=live`, the live `OPERATOR_PAYPAL_CLIENT_ID` / `OPERATOR_PAYPAL_CLIENT_SECRET`,
   `OPERATOR_PAYPAL_PARTNER_ID`, `OPERATOR_PAYPAL_BN_CODE`.
   Anyone who connected in sandbox has to press Connect again (a sandbox merchant is never used against live PayPal).
5. Redirect: nothing extra to register. The return URL is sent with each sign-up link. Keep the existing Log in with PayPal
   redirect `https://mbangai.com/oauth/paypal/callback` in the app.

Rollback: unset `OPERATOR_PAYPAL_PARTNER_ID`, and Connect goes back to Log in with PayPal (members who connected through partner
onboarding keep their merchant id).
