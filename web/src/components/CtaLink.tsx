/* Working CTA for a generated image / static ad card. The PNG itself cannot carry a click; this control opens the
   configured destination, or lets the member set one. Defaults to the workspace booking / funnel / checkout URL. */
import * as React from "react";
import { ASK_API } from "@/lib/brand";
import { api } from "@/lib/api";

const KEY = "cta.destinationUrl";

function stored(): string {
  try { return localStorage.getItem(KEY) || ""; } catch { return ""; }
}

export function CtaLink({ label, url, compact }: { label?: string; url?: string; compact?: boolean }) {
  const [dest, setDest] = React.useState(url || stored());
  const [edit, setEdit] = React.useState(false);
  const [draft, setDraft] = React.useState(dest);
  React.useEffect(() => {
    if (url) { setDest(url); setDraft(url); return; }
    let live = true;
    api<{ url?: string }>(`${ASK_API}/cta-destination`).then((r) => {
      if (!live) return;
      const next = (r.url || stored() || "").trim();
      if (next) { setDest(next); setDraft(next); }
    }).catch(() => {});
    return () => { live = false; };
  }, [url]);
  const save = () => {
    const next = draft.trim();
    setDest(next); setEdit(false);
    try { if (next) localStorage.setItem(KEY, next); else localStorage.removeItem(KEY); } catch { /* private mode */ }
  };
  const text = (label || "Open destination").trim() || "Open destination";
  const live = dest.trim();
  return (
    <div className={compact ? "mt-2 grid gap-1.5" : "mt-2 grid gap-2"} data-testid="creative-cta">
      <div className="flex flex-wrap items-center gap-2">
        {live
          ? <a href={live} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-[36px] items-center rounded-full bg-foreground px-3 py-1.5 text-[12.5px] font-medium text-background">{text}</a>
          : <button type="button" className="inline-flex min-h-[36px] items-center rounded-full bg-foreground px-3 py-1.5 text-[12.5px] font-medium text-background" onClick={() => setEdit(true)}>{text}</button>}
        <button type="button" className="text-[12px] underline underline-offset-2" onClick={() => { setDraft(live); setEdit((v) => !v); }}>{live ? "Change link" : "Set destination"}</button>
        {live ? <button type="button" className="text-[12px] underline underline-offset-2" onClick={() => navigator.clipboard?.writeText(live)}>Copy link</button> : null}
      </div>
      {edit && (
        <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); save(); }}>
          <input aria-label="CTA destination URL" className="min-w-0 flex-1 rounded border px-2 py-1 text-[12.5px]" placeholder="https://your-booking-or-funnel-link" value={draft} onChange={(e) => setDraft(e.target.value)} />
          <button type="submit" className="rounded-full border px-3 py-1 text-[12.5px]">Save link</button>
        </form>
      )}
      {!live && !edit ? <p className="text-[12px] text-muted-foreground">Add your booking or funnel link so this button opens a real page.</p> : null}
    </div>
  );
}
