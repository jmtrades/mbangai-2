/* Embedded membership checkout (parity T1). The card form is the payment provider's own element, shown inside this page.
   Rules: the price, the cancellation terms and the test-mode banner come from the server config; paying is confirmed by the
   provider's signed webhook on the server, so nothing here grants access. onComplete records a count only. */
import * as React from "react";
import { Checkout, CheckoutElement, WhopElements } from "@whop/elements-react";
import { loadWhop } from "@whop/elements";

type Config = { environment: "sandbox" | "production"; plan: string; price_label: string; terms: string; banner: string };
type State = { kind: "loading" } | { kind: "off"; why: string } | { kind: "ready"; config: Config; order: string };

async function json(url: string, init?: RequestInit) {
  const r = await fetch(url, { credentials: "same-origin", ...init });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Checkout isn't available right now.");
  return body;
}

export function WhopCheckout({ tenant }: { tenant?: string }) {
  const [state, setState] = React.useState<State>({ kind: "loading" });
  React.useEffect(() => {
    let live = true;
    (async () => {
      try {
        const config = (await json("/api/billing/whop/config")) as Config;
        const { order } = await json("/api/billing/whop/order", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
        if (live) setState({ kind: "ready", config, order });
      } catch (e) {
        if (live) setState({ kind: "off", why: e instanceof Error ? e.message : "Checkout isn't available right now." });
      }
    })();
    return () => { live = false; };
  }, []);

  if (state.kind === "loading") return <p role="status">Loading checkout…</p>;
  if (state.kind === "off") return <p role="alert">{state.why}</p>;
  const { config, order } = state;
  const metadata: Record<string, string> = tenant ? { order, tenant } : { order };
  const returnUrl = `${window.location.origin}/billing/return?order=${encodeURIComponent(order)}`;
  return (
    <section aria-label="Membership checkout">
      {config.banner ? <p role="status" className="checkout-banner">{config.banner}</p> : null}
      <p className="checkout-price">{config.price_label}</p>
      <p className="checkout-terms">{config.terms}</p>
      <WhopElements elements={loadWhop()} environment={config.environment}>
        <Checkout
          plan={config.plan}
          metadata={metadata}
          returnUrl={returnUrl}
          onComplete={() => {
            /* A count for analytics. Access comes from the server's verified payment event, never from here. */
            void fetch("/api/billing/whop/analytics", { method: "POST" }).catch(() => undefined);
          }}
        >
          <CheckoutElement />
        </Checkout>
      </WhopElements>
    </section>
  );
}

export default WhopCheckout;
