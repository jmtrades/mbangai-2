import { offlineStatus } from "@/lib/scrub";
/* Customise with AI (t208u): on every built piece. Free-text instruction -> a new version (targeted edit), a full custom rewrite, or a rebuild
   on the method (cited sources in the owner workspace; the unnamed method in member workspaces). Versions are kept and switchable. When the AI
   is unavailable nothing changes and it says so; a piece built without AI carries a clear "template fallback" notice. */
import * as React from "react";
import { Loader2, Sparkles, History } from "lucide-react";
import { ASK_API } from "@/lib/brand";
import { api, runAgent } from "@/lib/api";
import type { Deliverable } from "@/lib/ask";
import { Button, NeutralContext, WorkspaceContext } from "@/components/ui";
import { cn } from "@/lib/utils";
import { METHOD_LABEL } from "@/lib/brand";

interface Ver { id: number; title: string; created: number; version: number; mode: string; instruction: string; ai: boolean }
interface Out { deliverables?: { id: number }[]; error?: string; message?: string; fallback?: string; ai?: boolean; summary?: string; changes?: unknown[]; redirect?: string }
const MODE_LABEL: Record<string, string> = { build: "original", edit: "edited", rewrite: "rewritten", method: "method rebuild" };

export function FallbackNotice({ d }: { d: Deliverable }) {
  if (d.meta?.ai !== false) return null;
  return <p role="note" data-testid="fallback-notice" className="rounded-[10px] border border-amber-300 bg-amber-50 p-3 text-[13px] leading-[1.5] text-amber-900">
    <strong>{offlineStatus(d.meta?.fallback_label || "Built-in version · no credits used")}.</strong> The AI writer wasn't available for this build (today's AI allowance is used up, or AI is off for your workspace), so it was put together from the method and your Business profile. Gaps say plainly what to add.
    Use <em>Customise with AI</em> below (Rewrite fully) when AI is available again for a version written from scratch for you.</p>;
}

export function Customise({ d, onNew }: { d: Deliverable; onNew: (nd: Deliverable) => void }) {
  const owner = !React.useContext(WorkspaceContext); const brandOwner = !React.useContext(NeutralContext);
  const [text, setText] = React.useState("");
  const [busy, setBusy] = React.useState<string | null>(null);
  const [msg, setMsg] = React.useState<{ tone: "ok" | "warn"; text: string } | null>(null);
  const [notes, setNotes] = React.useState<string[]>([]);
  const [vers, setVers] = React.useState<Ver[]>([]);
  const [pref, setPref] = React.useState<{ text: string; saved?: boolean } | null>(null);   // P9 #20: "Remember this for next time?" (saved only on tap)
  React.useEffect(() => { setVers([]); api<{ items: Ver[] }>(`${ASK_API}/deliverables/${d.id}/versions`).then((r) => setVers(r.items), () => null); }, [d.id]);
  const go = async (mode: "edit" | "rewrite" | "method") => {
    if (mode === "edit" && !text.trim()) { setMsg({ tone: "warn", text: "Type what to change first, e.g. “make the offer section more direct”." }); return; }
    setBusy(mode); setMsg(null); setNotes([]); setPref(null);
    try {
      const r = await runAgent<Out>(`${ASK_API}/deliverables/${d.id}/revise`, { instruction: text.trim(), mode }, (t) => setNotes(t.trace?.notes ?? []));
      const o = r.output ?? {};
      const nid = o.deliverables?.[0]?.id;
      if (!nid) setMsg({ tone: "warn", text: o.message || "That didn't finish, so nothing changed. Your current version is untouched; try again in a moment." });
      else {
        const nd = await api<Deliverable>(`${ASK_API}/deliverables/${nid}`);
        if (mode === "edit" && !o.fallback && text.trim().length >= 3 && text.trim().length <= 160) setPref({ text: text.trim() });
        setText("");
        setMsg(o.fallback ? { tone: "warn", text: o.fallback } : { tone: "ok", text: `New version saved${o.summary ? `: ${o.summary}` : ""}. The earlier version is kept below.` });
        onNew(nd);
      }
    } catch (e) { setMsg({ tone: "warn", text: e instanceof Error && e.message ? `${e.message}. Nothing changed.` : "Couldn't start. Nothing changed; try again in a moment." }); }
    setBusy(null);
  };
  const methodLabel = brandOwner ? METHOD_LABEL.ownerRebuild : "Rebuild on the proven method";
  return (
    <section aria-label="Customise with AI" data-testid="customise-ai" className="min-w-0 rounded-[14px] p-4 ring-1 ring-[color-mix(in_oklab,var(--signal)_30%,transparent)]">
      <h3 className="mb-1 flex items-center gap-2 text-[14px] font-semibold"><Sparkles size={14} aria-hidden className="text-signal" />Customise with AI</h3>
      <p className="mb-2 text-[12.5px] text-muted-foreground">Tell it what to change in plain words. Each change is saved as a new version; nothing is sent.</p>
      <textarea aria-label="What to change" rows={2} value={text} onChange={(e) => setText(e.target.value)} maxLength={800}
        placeholder="e.g. make the webinar more aggressive on the offer, aim it at dentists, cut it to 45 minutes"
        className="w-full min-w-0 rounded-[10px] bg-card p-2.5 text-[13.5px] ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" />
      <div className="mt-2 flex flex-wrap gap-2">
        <Button size="sm" variant="primary" disabled={!!busy} onClick={() => go("edit")}>{busy === "edit" ? <><Loader2 size={13} className="mr-1 animate-spin" />Applying…</> : "Apply my changes"}</Button>
        <Button size="sm" disabled={!!busy} onClick={() => go("rewrite")} title="A fresh, fully custom version written from scratch with your instructions">{busy === "rewrite" ? <><Loader2 size={13} className="mr-1 animate-spin" />Writing…</> : "Rewrite fully (custom)"}</Button>
        <Button size="sm" disabled={!!busy} onClick={() => go("method")} title={owner ? "Rebuilt step by step on the course SOPs and lessons, with sources cited" : "Rebuilt step by step on the method in your workspace material"}>{busy === "method" ? <><Loader2 size={13} className="mr-1 animate-spin" />Rebuilding…</> : methodLabel}</Button>
      </div>
      {busy && notes.length > 0 && <ul aria-live="polite" className="mt-2 grid gap-1 text-[12px] text-muted-foreground">{notes.slice(-3).map((n, i) => <li key={i}>· {n}</li>)}</ul>}
      {msg && <p role="status" className={cn("mt-2 rounded-md border p-2 text-[13px]", msg.tone === "ok" ? "border-emerald-300 bg-emerald-50 text-emerald-900" : "border-amber-300 bg-amber-50 text-amber-900")}>{msg.text}</p>}
      {pref && <p role="status" className="mt-2 flex flex-wrap items-center gap-2 text-[12.5px] text-muted-foreground">
        {pref.saved ? <>Saved to Memory: “{pref.text}”. You can delete it there.</> : <>Remember “{pref.text}” for next time?
          <Button size="sm" onClick={() => api(`${ASK_API}/preferences`, { text: pref.text }).then(() => setPref({ ...pref, saved: true }), () => setPref(null))}>Remember this</Button>
          <Button size="sm" variant="ghost" onClick={() => setPref(null)}>No thanks</Button></>}
      </p>}
      {vers.length > 1 && <div className="mt-3">
        <p className="mb-1 flex items-center gap-1.5 text-[12px] font-medium text-muted-foreground"><History size={12} aria-hidden />Versions</p>
        <ul className="flex flex-wrap gap-1.5">{vers.map((v) => (
          <li key={v.id}><button type="button" aria-current={v.id === d.id} title={v.instruction || undefined}
            onClick={() => v.id !== d.id && api<Deliverable>(`${ASK_API}/deliverables/${v.id}`).then(onNew, () => null)}
            className={cn("max-w-[260px] truncate rounded-full px-2.5 py-1 text-[12px] ring-1 ring-border", v.id === d.id ? "bg-primary text-primary-foreground" : "hover:bg-[color-mix(in_oklab,var(--foreground)_5%,transparent)]")}>
            v{v.version} · {MODE_LABEL[v.mode] ?? v.mode}{v.ai ? "" : " (template)"}{v.instruction ? `: ${v.instruction}` : ""}</button></li>))}</ul>
      </div>}
    </section>
  );
}
