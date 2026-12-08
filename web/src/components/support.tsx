/* attribution-v1: member help (operator_ai/support.py). The "I'm stuck" button opens a small panel: ask for help, talk to a person or
   report something broken, and read the replies the team approved. Known issues show as a status banner so nobody has to ask. */
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, ErrorBox } from "@/components/ui";
import { TextArea } from "@/components/form";
import { useDialog } from "@/lib/a11y";
import { LifeBuoy, X } from "lucide-react";

type Mine = { items: { id: number; at: number; kind: string; label: string; text: string; status: string; reply: string | null }[]; unseen: number };
type Issue = { id: number; title: string; body: string };
const KINDS = [["stuck", "I'm stuck"], ["human", "Talk to a person"], ["bug", "Something's broken"]] as const;

export function showsSupport(me: Me) { return me.features.includes("support") && (!!me.tenant || me.user.role !== "owner"); }

export function StatusBanner({ floating }: { floating?: boolean }) {
  const [issues, set] = React.useState<Issue[]>([]);
  React.useEffect(() => { api<{ issues: Issue[] }>("/api/support/status").then((r) => set(r.issues), () => set([])); }, []);
  if (!issues.length) return null;
  return (
    <div role="status" data-status-banner className={floating ? "fixed inset-x-3 top-3 z-40 mx-auto max-w-[640px] rounded-[12px] border border-warn bg-background px-4 py-2 text-[13px] shadow"
      : "mb-8 border-l-2 border-warn py-1 pl-4 text-[13px]"}>
      {issues.map((i) => <p key={i.id}><span className="font-medium text-warn">Known issue: {i.title}.</span> <span className="text-muted-foreground">{i.body}</span></p>)}
    </div>
  );
}

export function SupportDock({ page }: { page?: string }) {
  const [open, setOpen] = React.useState(false); const [kind, setKind] = React.useState<string>("stuck");
  const [text, setText] = React.useState(""); const [mine, setMine] = React.useState<Mine>(); const [err, setErr] = React.useState<unknown>();
  const [sent, setSent] = React.useState(""); const [busy, setBusy] = React.useState(false);
  const load = React.useCallback(() => api<Mine>("/api/support/mine").then(setMine, () => undefined), []);
  React.useEffect(() => { load(); }, [load]);
  React.useEffect(() => { if (open && mine?.unseen) api("/api/support/seen", {}).catch(() => null); }, [open, mine?.unseen]);
  const panel = React.useRef<HTMLDivElement>(null);
  useDialog(panel, () => setOpen(false), open);   // Escape closes, Tab stays in the panel, focus returns to the "I'm stuck" button
  const send = async () => {
    setBusy(true); setErr(undefined);
    const thread = /[?&]t=(\d+)/.exec(location.hash)?.[1];
    try { const r = await api<{ message: string }>("/api/support/ticket", { kind, text, page, thread_id: thread }); setSent(r.message); setText(""); load(); }
    catch (e) { setErr(e); } finally { setBusy(false); }
  };
  return (
    <>
      {/* QA audit D27: on a phone the button is the icon alone (the words stay for screen readers), so it covers a 44px corner, not a strip of the page */}
      <button type="button" data-stuck-button onClick={() => setOpen((o) => !o)} aria-expanded={open}
        className="fixed right-3 bottom-3 z-40 flex items-center justify-center gap-2 rounded-full border border-rule bg-background px-3 py-1.5 text-[13px] font-medium shadow hover:bg-muted sm:right-4 sm:bottom-4 sm:px-4 sm:py-2">
        <LifeBuoy size={16} aria-hidden /> <span className="max-sm:sr-only">I'm stuck</span>{mine?.unseen ? <Badge tone="ok">{mine.unseen} new</Badge> : null}
      </button>
      {open && (
        <div ref={panel} role="dialog" aria-modal="true" aria-label="Get help" tabIndex={-1} className="fixed bottom-16 right-4 z-40 grid max-h-[70vh] w-[min(380px,calc(100vw-2rem))] gap-3 overflow-auto rounded-[16px] border border-rule bg-background p-4 shadow-lg">
          <div className="flex items-center justify-between"><p className="text-[15px] font-semibold">Get help from the team</p>
            <button type="button" aria-label="Close" onClick={() => setOpen(false)}><X size={16} /></button></div>
          <div className="flex flex-wrap gap-1.5">{KINDS.map(([k, l]) => <Button key={k} size="sm" variant={kind === k ? "primary" : "ghost"} onClick={() => setKind(k)}>{l}</Button>)}</div>
          <TextArea rows={3} value={text} onChange={(e) => setText(e.target.value)} aria-label="What's happening"
            placeholder={kind === "bug" ? "What did you click, and what happened?" : "What are you trying to do, and where are you stuck?"} />
          <Button variant="primary" disabled={busy || text.trim().length < 3} onClick={send}>Send to the team</Button>
          {sent && <p role="status" className="text-[13px] text-ok">{sent}</p>}
          {err !== undefined && <ErrorBox error={err} />}
          {!!mine?.items.length && <div className="grid gap-2 border-t border-rule pt-3">
            <p className="text-[12px] font-medium text-muted-foreground">Your requests</p>
            {mine.items.slice(0, 8).map((i) => (
              <div key={i.id} className="text-[13px]" data-support-reply={i.reply ? "yes" : "no"}>
                <p className="text-muted-foreground">{i.label} · {i.text}</p>
                {i.reply ? <p className="mt-1 rounded-[10px] bg-muted px-3 py-2">{i.reply}</p> : <p className="mt-1 text-[12px] text-muted-foreground">Waiting for a reply</p>}
              </div>))}
          </div>}
        </div>
      )}
    </>
  );
}
