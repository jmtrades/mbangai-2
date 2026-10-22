import * as React from "react";
import { api, ApiError, type Me } from "@/lib/api";
import { Button, Demo, DemoContext, ErrorBox } from "@/components/ui";
import { cn } from "@/lib/utils";
import { CoachMark, Loop } from "@/components/media";
import CommandCentre from "@/views/CommandCentre";
import Coach from "@/views/Coach";
import Queue from "@/views/Queue";
import Diagnostic from "@/views/Diagnostic";
import ChainView from "@/views/Chain";
import Coaching from "@/views/Coaching";
import Students from "@/views/Students";
import Leads from "@/views/Leads";
import Actions from "@/views/Actions";
import Settings from "@/views/Settings";
import DayOne from "@/views/DayOne";
import Reviewer from "@/views/Reviewer";
import Critique from "@/views/Critique";
import Sales from "@/views/Sales";
import Accountability from "@/views/Accountability";
import Onboarding from "@/views/Onboarding";
import Checkin from "@/views/Checkin";
import WebinarOps from "@/views/WebinarOps";
import AdsOps from "@/views/AdsOps";
import Fulfilment from "@/views/Fulfilment";
import Evals from "@/views/Evals";
import Audit from "@/views/Audit";
import Chat from "@/views/Chat";
import ProfileView from "@/views/Profile";
import Workers from "@/views/Workers";
import Calls from "@/views/Calls";
import Deck from "@/views/Deck";
import Channels from "@/views/Channels";
import Console from "@/views/Console";
import Live from "@/views/Live";
import Beyond from "@/views/Beyond";

export interface Screen { key: string; label: string; feature: string; group: string; el: React.ComponentType<{ me: Me; go: (k: string) => void }> }
export const SCREENS: Screen[] = [
  { key: "live", label: "Live (owner)", feature: "live", group: "Overview", el: Live },
  { key: "lab", label: "Growth lab", feature: "beyond", group: "Overview", el: Beyond },
  { key: "dayone", label: "Day one", feature: "handover", group: "Overview", el: DayOne },
  { key: "command", label: "Command centre", feature: "dashboard", group: "Overview", el: CommandCentre },
  { key: "chat", label: "Chat", feature: "chat", group: "Students", el: Chat },
  { key: "coach", label: "Coach", feature: "coach", group: "Students", el: Coach },
  { key: "profile", label: "Business profile", feature: "profile", group: "Students", el: ProfileView },
  { key: "workers", label: "Skills and workers", feature: "workers", group: "Students", el: Workers },
  { key: "reviewer", label: "Work reviewer", feature: "review", group: "Students", el: Reviewer },
  { key: "coaching", label: "Coaching", feature: "coaching", group: "Students", el: Coaching },
  { key: "students", label: "Students", feature: "students", group: "Students", el: Students },
  { key: "accountability", label: "Accountability", feature: "accountability", group: "Students", el: Accountability },
  { key: "onboarding", label: "Onboarding", feature: "onboarding", group: "Students", el: Onboarding },
  { key: "checkin", label: "Weekly check-in", feature: "checkin", group: "Students", el: Checkin },
  { key: "leads", label: "Leads", feature: "leads", group: "Sales and delivery", el: Leads },
  { key: "sales", label: "Sales", feature: "sales", group: "Sales and delivery", el: Sales },
  { key: "critique", label: "Self-critique", feature: "critique", group: "Sales and delivery", el: Critique },
  { key: "calls", label: "Call review", feature: "calls", group: "Sales and delivery", el: Calls },
  { key: "deck", label: "Voice note to deck", feature: "deck", group: "Sales and delivery", el: Deck },
  { key: "chain", label: "Webinar chain", feature: "chain", group: "Sales and delivery", el: ChainView },
  { key: "webinar", label: "Webinar ops", feature: "webinar", group: "Sales and delivery", el: WebinarOps },
  { key: "ads", label: "Ads ops", feature: "ads", group: "Sales and delivery", el: AdsOps },
  { key: "fulfilment", label: "Client fulfilment", feature: "fulfilment", group: "Sales and delivery", el: Fulfilment },
  { key: "diagnostic", label: "Diagnostic", feature: "diagnostic", group: "Sales and delivery", el: Diagnostic },
  { key: "console", label: "Owner console", feature: "console", group: "Control", el: Console },
  { key: "channels", label: "Channels", feature: "channels", group: "Control", el: Channels },
  { key: "queue", label: "Approval queue", feature: "queue", group: "Control", el: Queue },
  { key: "actions", label: "Actions", feature: "actions", group: "Control", el: Actions },
  { key: "evals", label: "Quality checks", feature: "evals", group: "Control", el: Evals },
  { key: "audit", label: "Audit log", feature: "audit", group: "Control", el: Audit },
  { key: "settings", label: "Settings", feature: "settings", group: "Control", el: Settings },
];
const ROLES = [["owner", "Owner"], ["coach", "Coach"], ["setter", "Setter"], ["closer", "Closer"], ["student", "Student"]] as const;

function useHash() {
  const [h, set] = React.useState(() => location.hash.replace(/^#\/?/, "").split("?")[0]);
  React.useEffect(() => { const on = () => set(location.hash.replace(/^#\/?/, "").split("?")[0]); addEventListener("hashchange", on); return () => removeEventListener("hashchange", on); }, []);
  return h;
}

function SignIn({ onDone }: { onDone: () => void }) {
  const [err, setErr] = React.useState<unknown>(); const [pitch, setPitch] = React.useState(false);
  const pick = async (role: string) => { try { await api("/api/auth/demo", { role }); onDone(); } catch (e) { setErr(e); } };
  return (
    <main className="grid min-h-screen lg:grid-cols-[minmax(0,1fr)_minmax(440px,520px)]">
      <div className="relative hidden overflow-hidden bg-[var(--color-bg-secondary)] lg:block" aria-hidden>
        <Loop name="hero-light" poster="hero-light" className="absolute inset-0 [&_img]:object-[85%_center] object-[85%_center]" />
        <p className="absolute bottom-8 left-8 max-w-[34ch] rounded-[10px] bg-card/90 px-4 py-3 text-[13px] leading-[1.5] text-foreground ring-1 ring-border">Coaching operations in one place: answers from your own lessons, plans, reviews and follow-ups, with every outgoing message waiting for your approval.</p>
      </div>
      <div className="grid place-items-center p-6">
      <div className="w-full max-w-[400px] rounded-[16px] bg-card p-6 ring-1 ring-border">
        <p className="flex items-center gap-2 text-[12px] font-medium text-muted-foreground"><CoachMark size={22} />Operator</p>
        <h1 className="mt-1 text-[18px] font-semibold tracking-[-0.01em]">Sign in</h1>
        <p className="mt-2 text-[13px] text-muted-foreground">Owner account: opens your workspace on your real data.</p>
        <OwnerSignIn onDone={onDone} />
        <div className="mt-6 border-t border-border pt-4">
          <button type="button" aria-expanded={pitch} onClick={() => setPitch((v) => !v)} className="flex w-full items-center justify-between text-left text-[12.5px] font-medium text-muted-foreground hover:text-foreground">
            <span className="flex items-center gap-2">Pitch demo <Demo className="align-middle" /></span><span aria-hidden>{pitch ? "−" : "+"}</span>
          </button>
          {pitch && <>
            <p className="mt-2 text-[12px] text-muted-foreground">A separate workspace with fictional students, leads and numbers, used for the pitch and screenshots. Nothing in it touches your real data.</p>
            <div className="mt-3 grid grid-cols-2 gap-2">{ROLES.map(([k, l]) => <Button key={k} size="sm" onClick={() => pick(k)} className="justify-start">{l}</Button>)}</div>
          </>}
          {err !== undefined && <div className="mt-4"><ErrorBox error={err} /></div>}
        </div>
        <p className="mt-5 text-[12px] text-muted-foreground"><a className="underline underline-offset-2" href="/classic/">Use the classic interface</a></p>
      </div>
      </div>
    </main>
  );
}

function OwnerSignIn({ onDone }: { onDone: () => void }) {
  const [u, setU] = React.useState(""); const [p, setP] = React.useState(""); const [err, setErr] = React.useState<unknown>();
  const go = async (e: React.FormEvent) => { e.preventDefault(); try { await api("/api/auth/login", { username: u, password: p }); onDone(); } catch (x) { setErr(x); } };
  return (
    <form onSubmit={go} className="mt-4 grid gap-2">
      <input aria-label="Username" autoComplete="username" className="h-8 rounded-[8px] px-2 text-[13px] ring-1 ring-border" value={u} onChange={(e) => setU(e.target.value)} placeholder="Username" />
      <input aria-label="Password" type="password" autoComplete="current-password" className="h-8 rounded-[8px] px-2 text-[13px] ring-1 ring-border" value={p} onChange={(e) => setP(e.target.value)} placeholder="Password" />
      <Button type="submit">Sign in</Button>
      {err !== undefined && <ErrorBox error={err} />}
    </form>
  );
}

export default function App() {
  const [me, setMe] = React.useState<Me | null | undefined>(undefined);
  const [err, setErr] = React.useState<unknown>();
  const load = React.useCallback(() => api<Me>("/api/me").then((m) => setMe(m && m.user ? m : null), (e) => (e instanceof ApiError && e.status === 401 ? setMe(null) : setErr(e))), []);
  React.useEffect(() => { load(); }, [load]);
  const hash = useHash();
  if (err) return <main className="p-8"><ErrorBox error={err} /></main>;
  if (me === undefined) return <main className="p-8 text-[13px] text-muted-foreground">Loading…</main>;
  if (me === null) return <SignIn onDone={load} />;
  const allowed = SCREENS.filter((s) => me.features.includes(s.feature));
  const cur = allowed.find((s) => s.key === hash) ?? allowed[0];
  const go = (k: string) => { location.hash = `/${k}`; };
  const logout = async () => { await api("/api/auth/logout", {}).catch(() => null); setMe(null); };
  return (
    <DemoContext.Provider value={!!me.user.demo}>
    <div className="min-h-screen lg:grid lg:grid-cols-[232px_minmax(0,1fr)]">
      <aside className="border-b border-border bg-card lg:border-r lg:border-b-0"><div className="lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col">
        <div className="flex items-center justify-between gap-2 px-5 py-4 lg:block">
          <div className="flex items-center gap-2.5">
            <CoachMark size={30} />
            <div>
            <p className="text-[14px] font-semibold tracking-[-0.01em]">Operator</p>
            <p className="text-[11.5px] text-muted-foreground">Coaching operations</p>
            </div>
          </div>
        </div>
        <nav aria-label="Screens" className="flex gap-1 overflow-x-auto px-3 pb-3 lg:grid lg:gap-0.5 lg:pb-0">
          {allowed.map((s, i) => (
            <React.Fragment key={s.key}>
            {(i === 0 || allowed[i - 1].group !== s.group) && <p className="hidden px-2.5 pt-3 pb-1 text-[11px] font-medium tracking-[0.02em] text-muted-foreground uppercase first:pt-0 lg:block">{s.group}</p>}
            <a href={`#/${s.key}`} aria-current={s === cur ? "page" : undefined}
              className={cn("rounded-[8px] px-2.5 py-1.5 text-[13px] whitespace-nowrap outline-none focus-visible:ring-2 focus-visible:ring-ring",
                s === cur ? "bg-[var(--color-bg-secondary)] font-medium text-foreground ring-1 ring-border" : "text-muted-foreground hover:text-foreground")}>{s.label}</a>
            </React.Fragment>
          ))}
          {allowed.length === 0 && <p className="px-2.5 py-1.5 text-[12.5px] text-muted-foreground">No screens for this role yet.</p>}
        </nav>
        <div className="hidden px-5 pt-6 pb-5 text-[12px] text-muted-foreground lg:mt-auto lg:block">
          <p className="font-medium text-foreground">{me.user.display}</p>
          <p className="mt-0.5 flex items-center gap-1.5">{me.user.demo ? <Demo>Pitch demo</Demo> : <span>Your workspace (real data)</span>}</p>
          <div className="mt-3 grid gap-1"><a className="underline underline-offset-2" href="/classic/">Classic interface</a><button className="text-left underline underline-offset-2" onClick={logout}>{me.user.demo ? "Switch role" : "Sign out"}</button></div>
        </div>
        </div>
      </aside>
      <main className="mx-auto w-full max-w-[1240px] px-5 py-7 lg:px-8">
        {cur ? <cur.el me={me} go={go} /> : <ErrorBox error="No screens for this role yet. Use the classic interface." />}
      </main>
    </div>
    </DemoContext.Provider>
  );
}
