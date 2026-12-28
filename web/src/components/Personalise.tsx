/* Per-user personalisation: business name, niche, offer, price, tone. Saved to the signed-in user's own business profile
   (PUT /api/profile, keyed by their username inside their own workspace) and fed into every build (mbang._context). */
import * as React from "react";
import { api, send } from "@/lib/api";
import { Button, Card, CardHeader, ErrorBox } from "@/components/ui";

export const PERSONAL: [string, string, string][] = [
  ["business_name", "Business name", "e.g. Northside Fitness Coaching"],
  ["niche", "Niche", "e.g. busy dads who want to get fit at home"],
  ["offer", "Main offer", "e.g. 12-week coaching"],
  ["price", "Price point (number)", "e.g. 3000"],
  ["tone", "Tone of voice", "e.g. direct and blunt, warm, playful"],
];
interface Prof { subject: string; data: Record<string, string | number> }

export function PersonaliseCard({ onSaved }: { onSaved?: () => void }) {
  const [p, setP] = React.useState<Prof | null>(null); const [f, setF] = React.useState<Record<string, string>>({});
  const [msg, setMsg] = React.useState<string | null>(null); const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState(false);
  React.useEffect(() => { api<Prof>("/api/profile").then((r) => { setP(r); setF(Object.fromEntries(PERSONAL.map(([k]) => [k, r.data[k] == null ? "" : String(r.data[k])]))); }).catch(setErr); }, []);
  const badPrice = !!f.price?.trim() && !/^(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?$/.test(f.price.trim());
  const changed = p ? PERSONAL.filter(([k]) => (f[k] ?? "") !== (p.data[k] == null ? "" : String(p.data[k]))) : [];
  const save = async () => {
    if (badPrice) return;
    setBusy(true); setErr(undefined); setMsg(null);
    try { const r = await send<Prof>("PUT", "/api/profile", { data: Object.fromEntries(changed.map(([k]) => [k, f[k]])) }); setP(r); setMsg("Saved. Every build from now on (webinar, ads, reviews, plans) is written for this business in this tone."); onSaved?.(); }
    catch (e) { setErr(e); } finally { setBusy(false); }
  };
  return (
    <Card>
      <CardHeader title="Personalise your builds" subtitle="Only you see these. They go into every webinar, ad package, review and plan you build." />
      {err !== undefined && <div className="mb-3"><ErrorBox error={err} /></div>}
      <div className="grid gap-3 sm:grid-cols-2">
        {PERSONAL.map(([k, label, ph]) => (
          <label key={k} className="grid gap-1 text-[12.5px]"><span className="font-medium">{label}</span>
            <input value={f[k] ?? ""} placeholder={ph} onChange={(e) => { setF({ ...f, [k]: e.target.value }); setMsg(null); }}
              className="h-9 rounded-[8px] bg-card px-2.5 text-[13.5px] ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" /></label>))}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        {badPrice && <p role="alert">Enter a numeric price.</p>}
        <Button variant="primary" size="sm" disabled={busy || badPrice || !changed.length} onClick={save}>{busy ? "Saving…" : "Save"}</Button>
        {msg && <span role="status" className="text-[12.5px] text-muted-foreground">{msg}</span>}
      </div>
    </Card>
  );
}
