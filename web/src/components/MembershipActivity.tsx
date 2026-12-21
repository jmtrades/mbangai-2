import * as React from "react";
import { Button, Card, CardHeader } from "@/components/ui";

const status = {
  no_session: "Checkout session unavailable",
  not_confirmed: "Payment unconfirmed",
  not_applied: "Paid · activation pending",
  applied: "Access applied",
  ended: "Paid term ended",
  superseded: "Plan replaced",
  review: "Payment needs review",
  reversed: "Payment reversed",
};
const wallet = {
  not_checked: "",
  unavailable: "Wallet check unavailable",
  matched: "Plan, term and allowance match",
  plan_mismatch: "Check plan or allowance",
  term_mismatch: "Check billing interval or end date",
};
type Row = {
  workspace: string; sku: "yearly" | "monthly"; state: keyof typeof status; wallet: keyof typeof wallet;
  created: number; until: number | null; paid_event: boolean; closed: boolean;
};
type Activity = { mode: "production" | "sandbox" | "unconfigured"; rows: Row[]; as_of?: number };
const date = (t: number) => new Date(t * 1000).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "Europe/London" });

export function MembershipActivity() {
  const [data, setData] = React.useState<Activity>();
  const [busy, setBusy] = React.useState(false);
  const [failed, setFailed] = React.useState(false);
  const request = React.useRef<AbortController | null>(null);
  React.useEffect(() => () => { request.current?.abort(); request.current = null; }, []);
  const check = async () => {
    if (request.current) return;
    const abort = new AbortController();
    request.current = abort;
    setBusy(true); setFailed(false);
    const timer = window.setTimeout(() => abort.abort(), 8000);
    try {
      const res = await fetch("/api/owner/billing/commas", { credentials: "same-origin", cache: "no-store", signal: abort.signal });
      if (!res.ok) throw new Error();
      const current: Activity = await res.json();
      if (!Array.isArray(current?.rows)) throw new Error();
      if (request.current === abort) setData(current);
    } catch {
      if (request.current === abort) { setFailed(true); setData(undefined); }
    } finally {
      window.clearTimeout(timer);
      if (request.current === abort) { request.current = null; setBusy(false); }
    }
  };
  return <Card className="min-w-0 sm:col-span-2">
    <CardHeader title="Commas memberships" subtitle="Check the last 12 membership orders against workspace access and monthly credits." />
    <div className="flex flex-wrap items-center gap-3">
      <Button onClick={check} disabled={busy}>{busy ? "Checking…" : failed ? "Try again" : data ? "Refresh" : "Check memberships"}</Button>
      {data?.as_of && <span className="text-xs text-muted-foreground">{data.mode === "production" ? "Production" : "Sandbox"} · {date(data.as_of)} UK time</span>}
    </div>
    <div aria-live="polite" aria-busy={busy}>
      {failed && <p className="mt-3 text-sm">Couldn’t check membership records. Try again shortly.</p>}
      {data && (data.mode === "unconfigured" ? <p className="mt-3 text-sm">Payment mode is unavailable.</p> :
        data.rows.length === 0 ? <p className="mt-3 text-sm">No membership orders recorded.</p> :
        <ul className="mt-4 divide-y divide-border">
          {data.rows.map((row, index) => {
            const review = ["review", "not_applied", "no_session"].includes(row.state) || !["matched", "not_checked"].includes(row.wallet);
            return <li className="grid gap-2 py-4 text-sm sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]" key={index}>
              <div className="min-w-0">
                <p className="font-medium [overflow-wrap:anywhere]">{row.workspace}</p>
                <p className="mt-1 text-xs text-muted-foreground">{row.sku === "yearly" ? "Yearly" : "Monthly"} · {date(row.created)}</p>
                {row.until && <p className="mt-1 text-xs text-muted-foreground">{row.closed ? "Closed for renewal · " : ""}Term ends {date(row.until)}</p>}
              </div>
              <div>
                <p className={review ? "font-semibold" : ""}>{status[row.state]}</p>
                {row.paid_event && <p className="mt-1 text-xs text-muted-foreground">Payment event received</p>}
                {wallet[row.wallet] && <p className="mt-1 text-[13px]">{wallet[row.wallet]}</p>}
              </div>
            </li>;
          })}
        </ul>)}
    </div>
  </Card>;
}
