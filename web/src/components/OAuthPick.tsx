/** t947u: "which business?" after a sign-in that found several (Whop). The server lists the choices it got from the provider for this very
 *  login; the member taps one. Nothing is typed, and a business id is never shown as a thing to paste. */
import * as React from "react";
import { api, ApiError } from "@/lib/api";

export interface PickT { field: string; label: string; endpoint: string; choices: { id: string; title: string }[] }

export function PickChoice<T>({ pick, onDone }: { pick: PickT; onDone: (r: T) => void }) {
  const [busy, setBusy] = React.useState(""); const [err, setErr] = React.useState("");
  const choose = async (id: string) => { setBusy(id); setErr("");
    try { onDone(await api<T>(pick.endpoint, { [pick.field]: id })); } catch (e) { setErr(e instanceof ApiError ? e.message : "Couldn't save that choice. Try again."); } finally { setBusy(""); } };
  return (
    <div className="mt-3 grid gap-2 rounded-[12px] border border-signal/40 bg-signal/5 px-4 py-3" role="group" aria-label={pick.label} data-testid="oauth-pick">
      <span className="text-[13px] font-medium">{pick.label}</span>
      <div className="flex flex-wrap gap-2">
        {pick.choices.map((c) => (
          <button key={c.id} type="button" disabled={!!busy} onClick={() => choose(c.id)} data-testid={`oauth-pick-${c.id}`}
            className="max-w-full break-words rounded-xl border border-border bg-card px-3 py-2.5 text-[12.5px] font-medium hover:border-foreground/30 disabled:opacity-50">{busy === c.id ? "Saving…" : c.title}</button>))}
      </div>
      {err && <span role="alert" className="text-[12px] text-warn">{err}</span>}
    </div>
  );
}
