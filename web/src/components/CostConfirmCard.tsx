/* Phase 2: the cost card for a build asked for in chat, Start/Ask or a goal (server: operator_ai/paused_builds.py).
   Shows the credits, the balance now and after, and Go ahead / Cancel. Nothing is used until Go ahead. After Go ahead it follows the
   build: done (with a link), paused for credits (resumes by itself after a top-up), or failed (the credits come back). */
import * as React from "react";
import { Coins } from "lucide-react";
import { Button } from "@/components/ui";
import { api } from "@/lib/api";
import { fmt } from "@/lib/credits";

type Row = { id: string; status: string; slug?: string | null; message?: string | null; kind?: string };
type Card = { action?: string; id: string; credits: number; balance: number; balance_after: number; short: boolean; what: string; status: string; label: string; title?: string };

const LINK: Record<string, string> = { webinar: "register", funnel: "watch" };

export function CostConfirmCard({ c }: { c: Card }) {
  const [st, setSt] = React.useState<string>(c.status === "awaiting_confirm" ? "ask" : c.status);
  const [row, setRow] = React.useState<Row | null>(null);
  const [err, setErr] = React.useState("");
  const busy = React.useRef(false);

  // follow the build after Go ahead (and when the thread is reopened with a card that's already past the question)
  React.useEffect(() => {
    if (st !== "running" && st !== "resuming") return;
    let alive = true;
    const tick = async () => {
      try {
        const r = await api<Row>(`/api/assistant/builds/${c.id}`);
        if (!alive) return;
        setRow(r);
        if (r.status === "done" || r.status === "failed" || r.status === "paused_for_credits" || r.status === "cancelled" || r.status === "superseded") { setSt(r.status); return; }
      } catch { /* keep polling quietly */ }
      if (alive) setTimeout(tick, 3000);
    };
    tick();
    return () => { alive = false; };
  }, [st, c.id]);

  const act = async (what: "confirm" | "cancel") => {
    if (busy.current) return; busy.current = true; setErr("");
    try {
      const r = await api<Row>(`/api/assistant/builds/${c.id}/${what}`, {});
      setRow(r);
      setSt(what === "cancel" ? "cancelled" : r.status === "awaiting_confirm" ? "ask" : r.status === "paused_for_credits" ? "paused_for_credits" : r.status === "done" ? "done" : r.status === "superseded" ? "superseded" : "running");   // t984u: a replaced card never spins forever
    } catch (e) { setErr(e instanceof Error ? e.message : "That didn't go through. Try again."); }
    finally { busy.current = false; }
  };

  const after = c.balance_after;
  return (
    <div className="rounded-[16px] border border-border bg-card px-5 py-4 text-[13.5px]" role="group" aria-label={`Cost of your ${c.label}`}>
      <p className="flex items-center gap-2 font-medium"><Coins size={15} aria-hidden />Your {c.title || c.label} uses about {fmt(c.credits)} credits</p>
      {c.what && <p className="mt-1 text-muted-foreground">{c.what} If it fails for a technical reason, the credits come back.</p>}
      <dl className="mt-3 grid max-w-xs grid-cols-2 gap-x-4 gap-y-1 tabular-nums">
        <dt className="text-muted-foreground">Your balance</dt><dd className="text-right">{fmt(c.balance)}</dd>
        {after < 0 ? <><dt className="text-muted-foreground">You need</dt><dd className="text-right text-warn">{fmt(-after)} more</dd></>
          : <><dt className="text-muted-foreground">Balance after</dt><dd className="text-right">{fmt(after)}</dd></>}
      </dl>
      {st === "ask" && after < 0 && <p className="mt-2 text-[13px] text-warn">You need {fmt(-after)} more credits for this. <a href="#/credits" className="font-medium hover:underline">Top up →</a>{c.label === "webinar" ? " Or ask for the script and slides only: that's a much smaller build." : ""}</p>}
      {st === "ask" && (
        <div className="mt-3 flex gap-2">
          <Button size="sm" variant="primary" disabled={after < 0} onClick={() => act("confirm")}>Go ahead</Button>
          <Button size="sm" variant="ghost" onClick={() => act("cancel")}>Cancel</Button>
        </div>)}
      {(st === "running" || st === "resuming") && <p className="mt-3 text-muted-foreground" role="status">{c.action === "film_render" ? "Preparing your creative for this chat and Library…" : c.label === "ad set" ? "Rendering your ad set… each creative lands in Deliverables as it finishes." : <>Building your {c.label}… it also appears under {c.label === "webinar" ? "Webinars" : "Funnels"} when it's ready.</>}</p>}
      {st === "done" && c.action === "film_render" && <p className="mt-3" role="status">Track your render on the creative card in this chat.</p>}
      {st === "done" && c.label === "ad set" && <p className="mt-3" role="status">Rendered. <a className="font-medium hover:underline" href="#/deliverables">See your creatives in Deliverables →</a></p>}
      {st === "done" && row?.slug && <p className="mt-3" role="status">Built. <a className="font-medium hover:underline" href={`/s/${row.slug}/${LINK[c.label] ?? ""}`} target="_blank" rel="noreferrer">Open the private preview →</a></p>}
      {st === "paused_for_credits" && <p className="mt-3 text-warn" role="status">{row?.message || "Paused, nothing lost. It builds by itself after a top-up."} <a href="#/credits" className="font-medium hover:underline">Top up →</a></p>}
      {st === "failed" && <p className="mt-3 text-bad" role="status">The build didn't finish. Nothing was charged; ask again to retry.</p>}
      {st === "cancelled" && <p className="mt-3 text-muted-foreground" role="status">Cancelled. Nothing was used.</p>}
      {st === "superseded" && <p className="mt-3 text-muted-foreground" role="status">A newer request for this replaced this card, so nothing was used here. Use the latest card, or ask again.</p>}
      {err && <p className="mt-2 text-bad" role="alert">{err}</p>}
    </div>
  );
}
