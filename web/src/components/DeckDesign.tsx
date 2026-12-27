import { PhotoPlacement } from "./PhotoPlacement";
/* Customise design (upgrade round B): the same slides in a different look. Three clearly different designs are shown as small
   previews of the deck's own cover and one inside slide; picking one redraws the PowerPoint, the PDF and the browser deck and keeps
   the earlier version, which can be brought back. Nothing is rewritten and no AI is used, so it is instant and costs no credits. */
import * as React from "react";
import { Loader2, Palette, History } from "lucide-react";
import { ASK_API } from "@/lib/brand";
import { api } from "@/lib/api";

interface Opt { style: string; name: string; about: string; cover: string; inside: string }
interface Ver { n: number; name: string; ts: number; current: boolean }
interface View { current: { style: string; name: string; version: number; slides: number }; options: Opt[]; versions: Ver[] }

const svgSrc = (svg: string) => `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;   // drawn as an image: nothing in it can run

export function DeckDesign({ id, onChange, startOpen }: { id: number | string; onChange?: () => void; startOpen?: boolean }) {
  const base = `${ASK_API}/deliverables/${id}/deck/design`;
  const [open, setOpen] = React.useState(false);
  const [v, setV] = React.useState<View | null>(null);
  const [busy, setBusy] = React.useState("");
  const [msg, setMsg] = React.useState("");
  const [err, setErr] = React.useState("");
  const fail = (e: unknown) => setErr(e instanceof Error && e.message ? e.message : "That didn't work. Try again in a few seconds.");
  const load = async () => {
    setOpen(true); if (v) return;
    setBusy("load"); setErr("");
    try { setV(await api<View>(base)); } catch (e) { fail(e); }
    setBusy("");
  };
  React.useEffect(() => { if (startOpen) void load(); /* a card in chat opens straight on the three designs */ }, []);   // eslint-disable-line react-hooks/exhaustive-deps
  const pick = async (o: Opt) => {
    setBusy(o.style); setErr(""); setMsg("");
    try { const r = await api<View & { name: string }>(base, { style: o.style }); setV(r); setMsg(`Now in the ${r.name} design. Your downloads are updated; the earlier version is kept below.`); onChange?.(); } catch (e) { fail(e); }
    setBusy("");
  };
  const back = async (n: number) => {
    setBusy(`v${n}`); setErr(""); setMsg("");
    try { const r = await api<View & { name: string }>(`${base}/restore`, { version: n }); setV(r); setMsg(`Back to version ${n} (${r.name}).`); onChange?.(); } catch (e) { fail(e); }
    setBusy("");
  };
  if (!open) return <button type="button" data-testid="deck-design-open" onClick={load} className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium text-foreground/85 transition hover:border-foreground/30 hover:text-foreground"><Palette size={13} />Customise design</button>;
  return (
    <section data-testid="deck-design" aria-label="Customise design" className="w-full min-w-0 rounded-[12px] border border-border bg-card p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-[14px] font-medium">Customise design{v ? <span className="ml-2 text-[12.5px] font-normal text-muted-foreground">Now: {v.current.name}</span> : null}</p>
        <button type="button" onClick={() => setOpen(false)} className="text-[12.5px] text-muted-foreground underline-offset-2 hover:underline">Close</button>
      </div>
      <p className="mt-1 text-[12.5px] leading-[1.5] text-muted-foreground">Same slides, same words, a different look. Pick one and your PowerPoint, PDF and browser slides are redrawn. No credits used.</p>
      {v && v.current.slides > 0 && <PhotoPlacement key={id} target={`deck:${id}`} slides={v.current.slides} disabled={!!busy}
        onSaved={() => { onChange?.(); void api<View>(base).then(setV).catch(fail); }} />}
      {busy === "load" && <p className="mt-3 inline-flex items-center gap-2 text-[13px] text-muted-foreground"><Loader2 size={14} className="animate-spin" />Drawing three designs…</p>}
      {err && <p role="alert" data-testid="deck-design-error" className="mt-3 rounded-[10px] border border-bad/40 bg-bad/5 p-2.5 text-[13px]">{err}</p>}
      {msg && <p role="status" data-testid="deck-design-note" className="mt-3 rounded-[10px] border border-border bg-background p-2.5 text-[13px]">{msg}</p>}
      {v && <ul data-testid="deck-design-options" className="mt-3 grid min-w-0 gap-3 sm:grid-cols-3">
        {v.options.map((o) => <li key={o.style} className="min-w-0 rounded-[10px] border border-border p-2.5">
          <img src={svgSrc(o.cover)} alt={`${o.name}: cover slide`} className="block aspect-video w-full rounded-[6px] border border-border/60" />
          <img src={svgSrc(o.inside)} alt={`${o.name}: inside slide`} className="mt-1.5 block aspect-video w-full rounded-[6px] border border-border/60" />
          <p className="mt-2 text-[13.5px] font-medium">{o.name}</p>
          <p className="text-[12px] leading-[1.45] text-muted-foreground">{o.about}</p>
          <button type="button" data-testid={`deck-design-use-${o.style}`} disabled={!!busy} onClick={() => pick(o)}
            className="mt-2 inline-flex min-h-[40px] w-full items-center justify-center gap-1.5 rounded-[8px] bg-foreground px-3 py-2 text-[13px] font-medium text-background disabled:opacity-60">
            {busy === o.style ? <><Loader2 size={13} className="animate-spin" />Redrawing…</> : "Use this design"}</button>
        </li>)}
      </ul>}
      {v && v.versions.length > 1 && <div className="mt-4 border-t border-border/70 pt-3">
        <p className="inline-flex items-center gap-1.5 text-[12.5px] font-medium"><History size={13} />Versions</p>
        <ul data-testid="deck-design-versions" className="mt-1.5 grid gap-1.5">
          {v.versions.map((x) => <li key={x.n} className="flex flex-wrap items-center justify-between gap-2 text-[12.5px]">
            <span>Version {x.n} · {x.name}{x.current ? " · in use" : ""}</span>
            {!x.current && <button type="button" disabled={!!busy} onClick={() => back(x.n)} className="rounded-full border border-border px-2.5 py-1 text-[12px] hover:border-foreground/30 disabled:opacity-60">{busy === `v${x.n}` ? "Switching…" : "Use this version"}</button>}
          </li>)}
        </ul>
      </div>}
    </section>
  );
}
