/* Where the checkout sends the buyer back (parity T1). Display only: the address can say status=succeeded for anyone, so the
   line shown comes from the server, which answers from the payment event it verified. This page never grants access. */
import * as React from "react";

type Answer = { status: "succeeded" | "failed" | "pending"; message: string };

export function BillingReturn() {
  const [a, setA] = React.useState<Answer | null>(null);
  const [failed, setFailed] = React.useState(false);
  React.useEffect(() => {
    const q = new URLSearchParams(window.location.search);
    const p = new URLSearchParams();
    for (const k of ["order", "status", "payment"]) { const v = q.get(k); if (v) p.set(k, v); }
    fetch(`/api/billing/whop/return?${p.toString()}`).then((r) => r.json()).then(setA).catch(() => setFailed(true));
  }, []);
  if (failed) return <p role="alert">We couldn't check the payment just now. Refresh this page in a moment.</p>;
  if (!a) return <p role="status">Checking your payment…</p>;
  return (
    <main>
      <h1>Payment</h1>
      <p role="status">{a.message}</p>
    </main>
  );
}

export default BillingReturn;
