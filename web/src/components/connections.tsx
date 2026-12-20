/* Connections (owner and client-workspace owner). K-1: its own page (#/connections, #/connectors, #/integrations).
   Each card: one status badge from the server (K-2), grouped (K-7), the live/practice switch for the areas that act through it (K-6),
   write-only fields (saved values are never shown again) and a read-only connection test that always answers (K-4). */
import * as React from "react";
import { SocialPageChoice } from "@/components/SocialPageChoice";
import { Search } from "lucide-react";
import { rememberOAuthReturn } from "@/components/OAuthReturn";
import { api, send, ApiError } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, LoadingBlock, useAsync } from "@/components/ui";
import { Field, Input } from "@/components/form";
import { ASK_API } from "@/lib/brand";
import { PickChoice, type PickT } from "@/components/OAuthPick";
const EX = `${ASK_API}/exec`;

interface CField { id: string; label: string; display_label?: string; secret: boolean; required: boolean; set: boolean; hidden?: boolean }
interface BadgeT { state: "not_connected" | "untested" | "connected" | "error" | "reconnect"; tone: "ok" | "warn" | "neutral"; text: string }
interface AreaT { id: string; label: string; mode: "live" | "practice" | "setup"; live_on: boolean; practice_on: boolean }
interface ConnectT { kind: "oauth" | "key"; guided?: boolean; provider?: string; provider_label?: string; area?: string | null; available?: boolean;
  button?: string; connected?: boolean; start?: "oauth" | "meta"; access?: string; status_text?: string; missing_env?: string[]; alt_key?: string;
  reason?: string; rolling_out?: boolean; alternative?: string }
function unavailable(c: Conn, k: ConnectT) {
  if (c.ready) return false;
  if (k.available === false && k.status_text === "Coming soon") return true;
  if (k.kind === "key") return k.available === false;
  return !k.available && !c.private && !k.alt_key;
}
interface Conn { private?: { label: string; help: string } | null; id: string; label: string; title?: string; group?: string; login: string; how: string; needs: string; preview?: string; fields: CField[]; ready: boolean;
  last_test: { ok: boolean; at: string; message: string } | null; badge?: BadgeT; health?: { state: string; label: string; text: string; ok: boolean; fix?: { action: string; label: string } | null } | null; areas?: AreaT[]; connect?: ConnectT; setup_note?: string; pick?: PickT }
/* ui-search-fixes: one row per provider. A provider with several areas (Google, Microsoft 365, Meta, Pinterest, LinkedIn) is listed once,
   with what it unlocks; each area keeps its own Connect (its own OAuth scopes), shown as a line inside that one row. */
interface ProviderT { key: string; group: string; title: string; ids: string[]; unlocks: string[] }
type List = { connections: Conn[]; providers?: ProviderT[]; groups?: string[]; storage: string; tests: string };

function badgeOf(c: Conn): BadgeT {
  if (c.badge) return c.badge;
  return c.last_test ? (c.last_test.ok ? { state: "connected", tone: "ok", text: "Connected" } : { state: "error", tone: "warn", text: `Error: ${c.last_test.message}` })
    : c.ready ? { state: "untested", tone: "neutral", text: "Saved, not tested yet" } : { state: "not_connected", tone: "warn", text: `Not connected: ${c.needs}` };
}

const filters = { all: "All", attention: "Needs attention", working: "Working", available: "Available", later: "Coming soon" };
type Filter = keyof typeof filters;
function groupFor(c: Conn): Filter {
  const k = c.connect ?? {kind: "key" as const};
  const state = badgeOf(c).state;
  if (unavailable(c, k)) return "later";
  if (c.ready && state === "connected") return "working";
  if (c.ready || c.pick || c.setup_note || state === "reconnect" || state === "error") return "attention";
  return c.fields.some(f => f.set) ? "attention" : "available";
}

export function Connections({ page = false }: { page?: boolean }) {
  // Retry one elapsed inventory read. Tests, OAuth, credential saves and removals
  // have their own explicit actions and must never be replayed by a page load.
  const c = useAsync(signal => api<List>("/api/owner/connections", undefined, undefined, signal), [], undefined, { retryReadTimeout: true });
  const [q, setQ] = React.useState(() => new URLSearchParams(location.hash.split("?")[1] ?? "").get("q") ?? "");
  const [filter, setFilter] = React.useState<Filter>("all");
  const [report, setReport] = React.useState("");
  const [testing, setTesting] = React.useState(false);
  const stop = React.useRef(false);
  const mounted = React.useRef(false);
  React.useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; stop.current = true; };
  }, []);
  React.useEffect(() => {
    if (!c.data || new URLSearchParams(location.hash.split("?")[1] ?? "").get("q") !== "ghl") return;
    const frame = requestAnimationFrame(() => document.querySelector('[data-testid="conn-ghl"]')?.scrollIntoView({ block: "center" }));
    return () => cancelAnimationFrame(frame);
  }, [c.data]);
  if (c.error instanceof ApiError && c.error.status === 403) return <ErrorBox error="Connections are for the workspace owner." />;
  const all = c.data?.connections ?? []; const ready = all.filter((x) => groupFor(x) === "working").length;
  const order = c.data?.groups?.length ? c.data.groups : Array.from(new Set(all.map((x) => x.group || "Other")));
  const byId = new Map(all.map((x) => [x.id, x] as const));
  const provs: ProviderT[] = c.data?.providers?.length ? c.data.providers
    : all.map((x) => ({ key: `card:${x.id}`, group: x.group || "Other", title: x.title || x.label, ids: [x.id], unlocks: [] }));
  const t = q.trim().toLowerCase().replace(/^(?:go\s*)?high\s*level$/, "crm");
  const hit = (p: ProviderT) => !t || [p.title, p.group, ...p.unlocks, ...p.ids, ...p.ids.map((i) => { const x = byId.get(i) as Conn | undefined; return x ? `${x.label} ${x.title ?? ""}` : ""; })].join(" ").toLowerCase().includes(t);
  const checkable = all.filter(x => x.ready && badgeOf(x).state !== "reconnect");
  async function checkSaved() {
    if (testing || !checkable.length) return;
    stop.current = false;
    setTesting(true);
    const retry: string[] = [];
    let count = 0;
    for (const item of checkable) {
      if (stop.current) break;
      setReport(`Checking ${item.title || item.label} · ${count + 1} of ${checkable.length}`);
      let ok = false;
      try {
        const result = await api<{ok: boolean; badge?: BadgeT}>(`/api/owner/connections/${item.id}/test`, {});
        ok = result.ok && result.badge?.state === "connected";
      } catch { /* Keep the other checks running. A failed request does not prove the account is offline. */ }
      if (!ok) retry.push(item.title || item.label);
      count++;
    }
    if (!mounted.current) return;
    setReport(`${stop.current ? "Stopped. " : ""}${count - retry.length} of ${count} checks passed.${retry.length ? " Review or retry " + retry.join(", ") + "." : ""}`);
    setTesting(false);
    c.reload();
  }
  const visible = provs.map(p => {
    const ids = p.ids.filter(id => {
      const card = byId.get(id);
      return card && (filter === "all" ? groupFor(card) !== "later" || !!t : groupFor(card) === filter);
    });
    return {...p, ids, unlocks: ids.map(id => p.unlocks[p.ids.indexOf(id)] || byId.get(id)!.label)};
  }).filter(p => p.ids.length);
  const groups = order.map((g) => [g, visible.filter((x) => (x.group || "Other") === g && hit(x))] as const).filter(([, xs]) => xs.length);
  return (
    <Card data-testid="connections">
      <CardHeader title={page ? "Your connected tools" : "Connections"} subtitle={c.data && !c.error
        ? `${ready} of ${all.length} connected and tested. ${c.data.storage} ${c.data.tests}`
        : "Find a tool by name or category."} />
      {all.some(x => x.id === "social_meta" && groupFor(x) !== "later") && <SocialPageChoice onDone={c.reload} />}
      <label className="mt-1 mb-3 flex min-h-11 items-center gap-2 rounded-[10px] border border-border bg-background px-3 py-2 text-[13.5px] focus-within:border-ring" data-testid={c.data ? "conn-search" : "conn-search-loading"}>
        <Search size={15} className="shrink-0 text-muted-foreground" aria-hidden />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search connectors (CRM, Google…)" aria-label="Search connectors" autoFocus={page && !q && window.matchMedia("(min-width: 768px)").matches}
          className="min-w-0 flex-1 text-base md:text-sm bg-transparent text-foreground outline-none placeholder:text-muted-foreground" />
        {q && <button type="button" onClick={() => setQ("")} className="text-[12px] text-muted-foreground underline">Clear</button>}
      </label>
      {c.error !== undefined ? <ErrorBox error={c.error} onRetry={c.reload} />
        : !c.data ? <LoadingBlock label="Loading your connections…" className="h-64" /> : <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        {!!checkable.length && (testing ?
          <Button size="sm" onClick={() => { stop.current = true; setReport("Stopping after the current check…"); }}>Stop checks</Button>
          : <Button size="sm" onClick={checkSaved}>Test saved connections ({checkable.length})</Button>)}
        <span role="status" className="min-w-0 break-words text-xs text-muted-foreground">{report}</span>
      </div>
      <div className="mb-3 flex flex-wrap gap-1.5" role="group" aria-label="Filter by connection status">
        {(Object.keys(filters) as Filter[]).map(key => {
          const number = key === "all" ? all.length : all.filter(x => groupFor(x) === key).length;
          if (!number && key !== filter && key !== "all") return null;
          return <button type="button" key={key} aria-pressed={filter===key} onClick={() => setFilter(key)}
            className="min-h-11 rounded-lg border border-border px-3 text-[13px] hover:border-foreground/50 aria-pressed:bg-foreground aria-pressed:text-background">
            {filters[key]} <span className="tabular-nums">{number}</span>
          </button>;
        })}
      </div>
      {!groups.length && <p className="break-words py-6 text-center text-[13px] text-muted-foreground" data-testid="conn-search-empty">{q ? <>No connector matches “{q}”.</> : "No connections in this group."} <button className="underline" type="button" onClick={() => { setFilter("all"); setQ(""); }}>Show all connections</button></p>}
      {groups.map(([g, xs]) => (
        <section key={g} className="mt-2" data-testid={`conn-group-${g}`}>
          <h3 className="text-[11.5px] font-semibold tracking-wide text-muted-foreground uppercase">{g}</h3>
          <ul className="grid grid-cols-[minmax(0,1fr)]">{xs.map((p) => <ProviderRow key={p.key} p={p} cards={p.ids.map((i) => byId.get(i)).filter((x): x is Conn => !!x)} onDone={c.reload} />)}</ul>
        </section>))}
      {filter === "all" && !t && all.some(x => groupFor(x) === "later") && (
        <details className="mt-4 border-t border-border pt-3">
          <summary className="cursor-pointer py-2 text-sm font-medium">Connector roadmap</summary>
          <ul>{all.filter(x => groupFor(x) === "later").map(x => <Row key={x.id} c={x} onDone={c.reload} />)}</ul>
        </details>
      )}
      </>}
    </Card>
  );
}

function ProviderRow({ p, cards, onDone }: { p: ProviderT; cards: Conn[]; onDone: () => void }) {
  if (!cards.length) return null;
  if (cards.length === 1) return <Row c={cards[0]} onDone={onDone} />;
  return (
    <li className="min-w-0 border-t border-rule py-3" data-testid={`conn-provider-${p.key.replace(/^\w+:/, "")}`}>
      <span className="text-[13px] font-medium">{p.title}</span>
      <p className="mt-0.5 text-[12px] text-muted-foreground" data-testid="conn-unlocks">Unlocks: {p.unlocks.join(" · ")}</p>
      
      <ul className="mt-1 grid grid-cols-[minmax(0,1fr)] pl-3">{cards.map((x, i) => <Row key={x.id} c={x} onDone={onDone} sub={p.unlocks[i] || x.title || x.label} />)}</ul>
    </li>);
}

function Row({ c, onDone, sub }: { c: Conn; onDone: () => void; sub?: string }) {
  const [open, setOpen] = React.useState(false);
  const [vals, setVals] = React.useState<Record<string, string>>({});
  const [msg, setMsg] = React.useState<{ ok: boolean; text: string } | null>(null); const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState("");
  const [b, setB] = React.useState<BadgeT>(badgeOf(c)); React.useEffect(() => setB(badgeOf(c)), [c]);
  const k = c.connect ?? { kind: "key" as const, guided: true };
  const oauth = k.kind === "oauth";
  const toggle = () => { setOpen(!open); setVals({}); setErr(undefined); setMsg(null); };
  const verify = async () => {
    setErr(undefined); setMsg(null); setBusy("verify");
    try {
      const result = await api<{ badge: BadgeT }>(`/api/owner/connections/${c.id}/verify`, { values: vals });
      setB(result.badge); setVals({}); setOpen(false);
      setMsg({ ok: true, text: "Account verified and saved for this workspace." }); onDone();
    } catch (e) { setErr(e); } finally { setBusy(""); }
  };
  const save = async () => { setErr(undefined); setBusy("save");
    try { await api(`/api/owner/connections/${c.id}`, { values: vals }); setVals({}); setMsg({ ok: true, text: "Saved. The value is stored encrypted and won't be shown again. Press Test connection to check it." }); onDone(); } catch (e) { setErr(e); } finally { setBusy(""); } };
  const test = async () => { setErr(undefined); setBusy("test");
    try { const r = await api<{ ok: boolean; ran: boolean; message: string; badge?: BadgeT }>(`/api/owner/connections/${c.id}/test`, {});
      if (r.badge) setB(r.badge); setMsg({ ok: r.ok, text: r.message }); } catch (e) { setErr(e); } finally { setBusy(""); onDone(); } };   // K-4: always re-list
  const clear = async () => { if (!confirm(`Remove the saved ${c.title || c.label} key from this app?`)) return; setBusy("remove"); setErr(undefined); try { await send("DELETE", `/api/owner/connections/${c.id}`); setVals({}); setOpen(false); setMsg({ok:true,text:"Connection removed."}); onDone(); } catch (e) { setErr(e); } finally { setBusy(""); } };
  const connect = async (agency = false) => { setErr(undefined); setBusy(agency ? "agency" : "connect");   // the provider's own login page, then back here, connected
    if (!agency && c.id === "ghl" && k.available && k.area === "ghl_full") {
      window.location.assign("/oauth/crm/start?area=ghl_full");
      return;
    }
    try { const r = k.start === "meta" ? await api<{ url: string }>(`${EX.replace("/exec", "/meta")}/oauth/start${k.access ? `?access=${encodeURIComponent(k.access)}` : ""}`, {}) : await api<{ url: string }>(`/api/oauth/${k.provider}/start`, { area: k.area ?? "", ...(agency ? { access: "agency" } : {}) });
      rememberOAuthReturn(); window.location.assign(r.url); } catch (e) { setErr(e); setBusy(""); } };
  const disconnect = async () => { if (!confirm(`Disconnect ${k.provider_label ?? c.label}? Chat stops using it until you connect again.`)) return; setErr(undefined); setBusy("disc");
    try { if (k.start === "meta" || !k.area) await send("DELETE", `/api/owner/connections/${c.id}`); else await api(`/api/oauth/${k.provider}/disconnect`, { area: k.area });
      setMsg({ ok: true, text: "Disconnected." }); } catch (e) { setErr(e); } finally { setBusy(""); onDone(); } };
  const name = sub ?? (c.title || c.label);
  const steps = (c.how || "").split(/(?<=[.!?])\s+(?=[A-Z])/).filter((x) => x.trim());
  const keyForm = (
    <div className="grid gap-3" data-testid={`conn-keyform-${c.id}`}>
      <ol className="grid list-decimal gap-1 pl-5 text-[12.5px] text-muted-foreground"><li>Sign in as: {c.login}.</li>{steps.map((x, i) => <li key={i}>{x}</li>)}<li>Paste the values below, press Save, then Test connection.</li></ol>
      <div className="grid gap-2.5 sm:grid-cols-2">{c.fields.filter((f) => !f.hidden).map((f) => (
        <Field key={f.id} label={f.display_label ?? (f.required || /\(optional\)/i.test(f.label) ? f.label : `${f.label} (optional)`)} hint={f.set ? "Saved. Type a new value to replace it." : undefined}>
          <Input type={f.secret ? "password" : "text"} autoComplete="off" spellCheck={false} value={vals[f.id] ?? ""} placeholder={f.set ? "••••••••" : ""}
            onChange={(e) => setVals({ ...vals, [f.id]: e.target.value })} />
        </Field>))}</div>
      {c.fields.some((f) => f.hidden) && (
        <details className="text-[12.5px]" data-testid={`conn-advanced-${c.id}`}><summary className="cursor-pointer text-muted-foreground">Advanced: type it in by hand</summary>
          <div className="mt-2 grid gap-2.5 sm:grid-cols-2">{c.fields.filter((f) => f.hidden).map((f) => (
            <Field key={f.id} label={f.display_label ?? f.label} hint={f.set ? "Saved. Type a new value to replace it." : undefined}>
              <Input type={f.secret ? "password" : "text"} autoComplete="off" spellCheck={false} value={vals[f.id] ?? ""} placeholder={f.set ? "••••••••" : ""}
                onChange={(e) => setVals({ ...vals, [f.id]: e.target.value })} />
            </Field>))}</div>
        </details>)}
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" variant="primary" onClick={save} disabled={!!busy || !Object.values(vals).some((v) => v.trim())}>{busy === "save" ? "Saving…" : "Save"}</Button>
        <Button size="sm" onClick={test} disabled={!!busy || !c.ready} title={c.ready ? "One read-only call" : c.needs}>{busy === "test" ? "Testing…" : "Test connection"}</Button>
        {c.ready && <Button size="sm" variant="danger" onClick={clear} disabled={!!busy}>Remove</Button>}
      </div>
    </div>);
  let action: React.ReactNode;
  const soon = unavailable(c, k);
  if (soon) action = <span data-testid={`conn-soon-${c.id}`} className="max-w-full min-w-0"><Badge tone="neutral" className="h-auto min-h-[22px] max-w-full whitespace-normal py-0.5 text-left leading-snug">Coming soon</Badge></span>;
  else if (oauth && !k.available && !c.ready && (c.private || k.alt_key)) action = <Button size="sm" aria-expanded={open} onClick={toggle} disabled={!!busy} data-testid={`conn-open-${c.id}`}>{open ? "Close" : c.private ? "Use a private key" : k.alt_key}</Button>;
  else if (oauth && k.available && c.ready && b.state === "reconnect") action = <><Button size="sm" variant="primary" onClick={() => connect()} disabled={!!busy} data-testid={`conn-reconnect-${c.id}`}>{busy === "connect" ? "Opening sign-in…" : (c.health?.fix?.action === "reconnect" && c.health.fix.label) || "Reconnect"}</Button><Button size="sm" variant="danger" onClick={disconnect} disabled={!!busy} data-testid={`conn-disconnect-${c.id}`}>{busy === "disc" ? "Disconnecting…" : "Disconnect"}</Button></>;
  else if (oauth && c.ready) action = <><Button size="sm" onClick={test} disabled={!!busy}>{busy === "test" ? "Testing…" : "Test connection"}</Button><Button size="sm" variant="danger" onClick={disconnect} disabled={!!busy} data-testid={`conn-disconnect-${c.id}`}>{busy === "disc" ? "Disconnecting…" : "Disconnect"}</Button></>;
  else if (oauth && k.available) action = <span className="grid justify-items-end gap-1"><Button size="sm" variant="primary" onClick={() => connect()} disabled={!!busy} data-testid={`conn-connect-${c.id}`} aria-label={k.button} title={k.button}>{busy === "connect" ? "Opening sign-in…" : "Connect"}</Button></span>;
  else action = <Button size="sm" aria-expanded={open} disabled={!!busy} onClick={toggle} data-testid={`conn-open-${c.id}`}>{open ? "Close" : c.ready ? "Manage" : "Connect"}</Button>;
  return (
    <li className={sub ? "min-w-0 py-1.5" : "min-w-0 border-t border-rule py-3"} data-testid={`conn-${c.id}`}>
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
        <span className="min-w-0"><span className={sub ? "text-[12.5px]" : "text-[13px] font-medium"}>{name}</span></span>
        <span className="flex min-w-0 max-w-full flex-wrap items-center gap-2">
          {(c.areas ?? []).filter(a => !soon && (c.ready || a.mode === "practice")).map((a) => <ModeChip key={a.id} a={a} onDone={onDone} />)}
          {!soon && <span className="min-w-0 max-w-full" title={b.text} data-testid={`conn-badge-${c.id}`}><Badge tone={b.tone} className="h-auto min-h-[22px] max-w-full whitespace-normal py-0.5 leading-snug">{oauth && !c.ready ? "Not connected" : /not set up/i.test(b.text) ? "Not connected" : b.text}</Badge></span>}
          {!soon && c.id === "ghl" && k.available && c.pick && !c.ready ? <Button size="sm" disabled={!!busy} onClick={() => connect()}>Restart sign-in</Button> : action}
        </span>
      </div>
      {oauth && !k.available && !soon && !c.ready && <p className="mt-1 text-[12.5px] text-muted-foreground">One-click sign-in · Coming soon. You can still verify your own credentials.</p>}
      {soon && <p className="mt-1 text-[12.5px] leading-snug text-muted-foreground" data-testid={`conn-preview-${c.id}`}>{k.reason || c.preview}</p>}
      {oauth && !c.ready && !soon && c.setup_note && <p className="mt-1 text-[12.5px] font-medium text-warn" data-testid={`conn-setup-note-${c.id}`}>{c.setup_note}</p>}
      {oauth && k.available && (!c.ready || c.id === "ghl") && !soon && c.pick && <PickChoice<unknown> pick={c.pick} onDone={() => { setMsg({ ok: true, text: c.id === "ghl" ? "CRM sub-account verified and connected." : "Saved. Chat will use that business." }); onDone(); }} />}
      {oauth && !c.ready && !soon && k.rolling_out && k.alternative && !sub && <p className="mt-0.5 text-[12px] text-muted-foreground">{k.alternative}</p>}
      {oauth && !c.ready && c.id === "ghl" && k.available && !c.pick && (
        <div className="mt-2 grid justify-items-start gap-2">
          <p className="text-[13px] text-muted-foreground">Connect one sub-account. If you sign in as an agency, authorize access to the sub-accounts you manage, then choose one for this workspace.</p>
          <Button size="sm" onClick={() => connect(true)} disabled={!!busy} data-testid="conn-agency-ghl">
            {busy === "agency" ? "Opening sign-in…" : "Connect an agency"}
          </Button>
        </div>)}
      {oauth && !c.ready && c.private && k.available && <button type="button" className="mt-2 text-[13px] underline underline-offset-2" disabled={!!busy} aria-expanded={open} onClick={toggle} data-testid={`conn-private-${c.id}`}>{open ? "Hide details" : `Use ${/^[aeiou]/i.test(c.private.label) ? "an" : "a"} ${c.private.label.toLowerCase()} instead`}</button>}
      {!soon && oauth && !c.ready && c.private && open && (
        <div className="mt-3 grid min-w-0 gap-3 rounded-xl border border-border bg-muted/30 p-3" data-testid={`conn-verify-${c.id}`}>
          <p className="text-[13px] leading-relaxed">{c.private.help}</p>
          <div className="grid min-w-0 gap-2.5 sm:grid-cols-2">{c.fields.filter(f => f.required || c.id === "ghl").map(f => (
            <Field key={f.id} label={f.secret ? (c.id === "ghl" ? "Private integration token" : c.private?.label || f.label) : f.label.replace(/\s*\(filled in by Connect\)/i, "").replace(/\bid\b/gi, "ID")}>
              <Input type={f.secret ? "password" : "text"} spellCheck={false} autoComplete="off" disabled={!!busy}
                value={vals[f.id] ?? ""} onChange={e => setVals({ ...vals, [f.id]: e.target.value })} />
            </Field>
          ))}</div>
          <p className="text-[12.5px] text-muted-foreground">We check the account with one read-only request before saving your details.</p>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="primary" onClick={verify} disabled={!!busy || c.fields.some(f => f.required && !vals[f.id]?.trim())}>{busy === "verify" ? "Checking…" : "Verify and connect"}</Button>
            <Button size="sm" onClick={toggle} disabled={!!busy}>Cancel</Button>
          </div>
        </div>)}
      {oauth && k.alt_key && k.available && !c.ready && !soon && <button type="button" className="mt-2 text-[12px] text-muted-foreground underline" onClick={toggle}>{open ? "Hide" : k.alt_key}</button>}
      {open && !soon && (!oauth || k.alt_key) && <div className="mt-3 border-t border-border pt-3">{keyForm}</div>}
      {msg && <p role="status" className={msg.ok ? "mt-2 text-[12.5px] text-ok" : "mt-2 text-[12.5px] text-warn"}>{msg.text}</p>}
      {err !== undefined && <div className="mt-2"><ErrorBox error={err} /></div>}
    </li>
  );
}

/* K-6: what chat will do through this connection right now, with the same switch the chat card has (live only after a passing test). */
function ModeChip({ a, onDone }: { a: AreaT; onDone: () => void }) {
  const [err, setErr] = React.useState(""); const [busy, setBusy] = React.useState(false);
  const label = a.mode === "live" ? "Live" : a.mode === "practice" ? "Practice" : "Not connected";
  const flip = async () => { setErr(""); setBusy(true);
    try { if (a.mode === "live") { await api(`${EX}/areas/${a.id}/live`, { on: false }); await api(`${EX}/areas/${a.id}/practice`, { on: true }); }
          else { await api(`${EX}/areas/${a.id}/live`, { on: true }); }
    } catch (e) { setErr(e instanceof ApiError ? e.message : String(e)); } finally { setBusy(false); onDone(); } };
  return (
    <span className="flex items-center gap-1" data-testid={`area-${a.id}`}>
      <Badge tone={a.mode === "live" ? "ok" : "neutral"}>{a.label}: {label}</Badge>
      {a.mode !== "setup" && <Button size="sm" variant="ghost" disabled={busy} onClick={flip} title="Live acts for real (sends and spends still wait for your approval). Practice is simulated.">{a.mode === "live" ? "Switch to Practice" : "Switch to Live"}</Button>}
      {err && <span role="alert" className="max-w-64 text-[12px] text-warn">{err}</span>}
    </span>
  );
}

