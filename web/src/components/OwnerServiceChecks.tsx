import * as React from "react";
import { api } from "@/lib/api";
import { Button, Card, CardHeader } from "@/components/ui";

const url = "/api/owner/launch/checks";
const checks = [
  ["checkout", "Commas checkout", "Check both plans and the active webhook registration."],
  ["delivery", "Signed payment event", "Ask Commas to deliver one synthetic event. This cannot grant a plan or make a purchase."],
  ["crm", "CRM sandbox", "Read the selected test location with its own connection."],
  ["usage", "Media account", "Verify access to the account usage report."],
  ["image", "Ad image", "Check the price for a high-quality 2K portrait."],
  ["video", "Silent motion ad", "Check the price for five seconds of vertical video."],
  ["sound", "Spoken motion ad", "Check the same duration with native sound."],
] as const;
type Key = typeof checks[number][0];
type Report = Partial<Record<Key, { state: string; at: number; stale: boolean }>>;
const results: Record<string, string> = {
  registered: "Plans open and webhook registered. Check signed delivery separately.",
  signed_test_verified: "Signed test received and safely ignored. No purchase was made.",
  read_verified: "The provider confirmed the selected sandbox.",
  usage_verified: "The account returned its usage report.",
  quote_verified: "Account quote within the approved limit. No render started.",
  catalog_verified: "Published price within the approved limit. Account quote unavailable.",
  over_approved_price: "Above the spending limit. Review pricing before generation.",
  missing_price: "No exact price for this configuration. Check the account tariff.",
  missing_key: "The server has no merchant credential.",
  wrong_environment: "This check requires the production merchant.",
  wrong_origin: "The configured return site does not match mbangai.com.",
  provider_not_selected: "Commas is not selected for this service.",
  checkout_paused: "Registration verified. Purchase links are unavailable.",
  signing_unavailable: "The saved webhook signing secret could not be read.",
  check_webhook_subscription: "Check for one active registration at the correct destination.",
  configuration_incomplete: "Check the required events on the existing registration.",
  sandbox_not_selected: "Select an approved test location in the server settings.",
  sandbox_unbound: "Connect the selected sandbox in Connections. No location was contacted.",
  scope_mismatch: "The workspace or location is outside the testing boundary. No request was sent.",
  location_mismatch: "The returned location did not match the selection.",
  forbidden: "The provider refused this operation. Check the permissions for this action.",
  invalid_credentials: "The provider rejected the credential. Reconnect and check again.",
  rate_limited: "The provider is busy. Try again later.",
  not_configured: "This service is not connected.",
  unconfirmed: "Delivery was not confirmed. Check the provider’s event history.",
  body_unverified: "The provider did not return a verifiable receipt.",
  running: "Check in progress. Refresh in a moment.",
  timed_out: "The check did not finish. Check the service before trying again.",
};
const confirmed = new Set(["registered","signed_test_verified","read_verified","usage_verified","quote_verified"]);

export function OwnerServiceChecks() {
  const [report,setReport] = React.useState<Report>({});
  const [pending,setPending] = React.useState<Key | "refresh">();
  const [error,setError] = React.useState("");
  const [confirm,setConfirm] = React.useState(false);
  const [now,setNow] = React.useState(Date.now);
  const task = React.useRef<AbortController | null>(null);

  async function load(key?: Key) {
    if (task.current) return;
    const controller = new AbortController();
    task.current = controller;
    const timer = window.setTimeout(() => controller.abort(), key ? 47000 : 8000);
    setPending(key ?? "refresh");
    setError("");
    setConfirm(false);
    try {
      const body = key === "delivery" ? { check:key, confirm:true } : key ? { check:key } : undefined;
      const data = await api<Report>(url, body, undefined, controller.signal);
      if (task.current === controller) { setReport(data); setNow(Date.now()); }
    } catch {
      if (task.current === controller) {
        setError("No new result. Refresh the saved checks in a minute before trying again.");
      }
    } finally {
      window.clearTimeout(timer);
      if (task.current === controller) { task.current = null; setPending(undefined); }
    }
  }
  React.useEffect(() => {
    void load();
    const tick = window.setInterval(() => setNow(Date.now()),1000);
    return () => { task.current?.abort(); task.current = null; window.clearInterval(tick); };
  }, []);

  return <Card className="min-w-0 sm:col-span-2">
    <CardHeader title="Service checks" subtitle="Only you can run these checks. Refresh reads saved results. No money is spent." />
    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
      <span className="text-sm text-muted-foreground">Results expire after 15 minutes.</span>
      <Button size="sm" disabled={!!pending} onClick={() => void load()}>Refresh results</Button>
    </div>
    {error && <p role="alert" className="mb-3 text-sm">{error}</p>}
    {checks.map(([id,title,description]) => {
      const item = report[id];
      const old = item && (item.stale || now - item.at*1000 > 900000 || (item.state === "running" && now - item.at*1000 > 90000));
      const state = item && item.state;
      const busy = pending === id;
      const wait = item ? Math.max(0, Math.ceil(item.at + (state === "running" ? 90 : id === "delivery" ? 60 : 10) - now/1000)) : 0;
      const label = busy ? "Checking…" : !item ? "No saved check" : old ? "Expired" :
        state === "running" ? "In progress" : confirmed.has(state!) ? "Confirmed" :
          state === "catalog_verified" ? "Catalog only" : "Needs attention";
      return <div key={id} className="flex flex-wrap items-center justify-between gap-3 border-t border-rule py-4">
        <div className="min-w-0 flex-1 basis-[340px] space-y-1">
          <h3 className="text-sm font-semibold">{title}</h3>
          <p className="text-sm text-muted-foreground">{description}</p>
          <p role="status" className="text-sm"><strong>{label}</strong>
            {!busy && item && <> · {new Date(item.at*1000).toLocaleTimeString("en-GB", { hour:"2-digit", minute:"2-digit", timeZone:"UTC" })} UTC
              {!old && <span className="mt-1 block">{results[item.state] ?? "No verified result. Review the connection and check again."}</span>}</>}
          </p>
        </div>
        {id === "delivery" && confirm ? <div className="flex flex-wrap gap-2">
          <Button size="sm" disabled={!!pending} onClick={() => void load(id)}>Confirm signed test</Button>
          <button className="min-h-11 px-2 text-sm underline" onClick={() => setConfirm(false)}>Cancel</button>
        </div> : <Button size="sm" disabled={!!pending || wait > 0} aria-label={"Check " + title}
          onClick={() => id === "delivery" ? setConfirm(true) : void load(id)}>{wait > 0 ? "Wait " + wait + "s" : id === "delivery" ? "Test delivery" : "Check"}</Button>}
      </div>;
    })}
  </Card>;
}
