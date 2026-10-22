/* App shell (22 Oct redesign): grouped icon sidebar, top bar with breadcrumb, theme switch and a ⌘K screen finder.
 * Hand-built; tokens from index.css. Keyboard: ⌘K / Ctrl+K opens the finder, ↑↓ moves, Enter opens, Esc closes. */
import * as React from "react";
import { Activity, Building2, CalendarCheck, Clapperboard, Command, Contact, FileCheck2, FlaskConical, Gauge, GraduationCap, Handshake, Inbox, LayoutDashboard,
  ListChecks, LogOut, Megaphone, MessagesSquare, Mic, Monitor, MonitorPlay, Moon, PackageCheck, PhoneCall, Presentation, Radio, RadioTower, ScanSearch,
  ScrollText, Search, Settings, SlidersHorizontal, Sun, Sunrise, House, Target, Trophy, UserPlus, Users, Workflow, Zap, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { Demo } from "@/components/ui";

export const ICONS: Record<string, LucideIcon> = {
  home: House, live: Radio, lab: FlaskConical, dayone: Sunrise, command: LayoutDashboard, studio: Clapperboard, scorecard: Trophy,
  chat: MessagesSquare, coach: GraduationCap, profile: Building2, workers: Workflow, reviewer: FileCheck2, coaching: Target, students: Users,
  accountability: ListChecks, onboarding: UserPlus, checkin: CalendarCheck, leads: Contact, sales: Handshake, critique: ScanSearch, calls: PhoneCall,
  deck: Mic, chain: Presentation, webinar: MonitorPlay, ads: Megaphone, fulfilment: PackageCheck, diagnostic: Activity, console: SlidersHorizontal,
  channels: RadioTower, queue: Inbox, actions: Zap, evals: Gauge, audit: ScrollText, settings: Settings,
};

type Theme = "system" | "light" | "dark";
export function applyTheme(t: Theme) {
  const dark = t === "dark" || (t === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.classList.toggle("dark", dark);
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", dark ? "#0f1013" : "#f6f5f1");
}
export function useTheme() {
  const [t, set] = React.useState<Theme>(() => { try { return (localStorage.getItem("theme") as Theme) || "system"; } catch { return "system"; } });
  React.useEffect(() => {
    applyTheme(t); try { localStorage.setItem("theme", t); } catch { /* private mode */ }
    if (t !== "system") return;
    const q = matchMedia("(prefers-color-scheme: dark)"); const on = () => applyTheme("system"); q.addEventListener("change", on); return () => q.removeEventListener("change", on);
  }, [t]);
  return [t, set] as const;
}
export function ThemeSwitch() {
  const [t, set] = useTheme();
  const opts: [Theme, LucideIcon, string][] = [["light", Sun, "Light"], ["dark", Moon, "Dark"], ["system", Monitor, "Match system"]];
  return (
    <div role="radiogroup" aria-label="Colour theme" className="inline-flex rounded-[8px] bg-[var(--color-bg-secondary)] p-0.5 ring-1 ring-border">
      {opts.map(([k, I, l]) => (
        <button key={k} type="button" role="radio" aria-checked={t === k} title={l} aria-label={l} onClick={() => set(k)}
          className={cn("grid h-6 w-7 place-items-center rounded-[6px] text-muted-foreground transition-colors hover:text-foreground", t === k && "bg-card text-foreground shadow-[var(--shadow-sm)] ring-1 ring-border")}>
          <I size={13} strokeWidth={1.8} />
        </button>
      ))}
    </div>
  );
}

export interface NavItem { key: string; label: string; group: string }
export function Sidebar({ items, cur, brand, footer, mobile }: { items: NavItem[]; cur?: string; brand: React.ReactNode; footer: React.ReactNode; mobile?: React.ReactNode }) {
  return (
    <aside className="border-b border-sidebar-border bg-sidebar lg:border-r lg:border-b-0">
      <div className="lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col">
        <div className="flex items-center justify-between gap-3 px-4 pt-4 pb-3"><div className="min-w-0">{brand}</div>{mobile && <div className="lg:hidden">{mobile}</div>}</div>
        <nav aria-label="Screens" className="flex gap-1 overflow-x-auto px-2.5 pb-3 lg:grid lg:flex-1 lg:content-start lg:gap-px lg:overflow-y-auto lg:pb-4">
          {items.map((s, i) => {
            const I = ICONS[s.key] ?? LayoutDashboard; const on = s.key === cur;
            return (
              <React.Fragment key={s.key}>
                {(i === 0 || items[i - 1].group !== s.group) && <p className="hidden px-2.5 pt-4 pb-1.5 text-[10.5px] font-semibold tracking-[0.08em] text-muted-foreground/80 uppercase first:pt-1 lg:block">{s.group}</p>}
                <a href={`#/${s.key}`} aria-current={on ? "page" : undefined}
                  className={cn("group relative flex items-center gap-2.5 rounded-[8px] px-2.5 py-[7px] text-[13px] whitespace-nowrap outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
                    on ? "bg-primary-soft font-medium text-foreground" : "text-muted-foreground hover:bg-[var(--color-bg-secondary)] hover:text-foreground")}>
                  {on && <span aria-hidden className="absolute inset-y-1.5 -left-2.5 hidden w-[3px] rounded-r-full bg-primary lg:block" />}
                  <I size={15} strokeWidth={1.75} className={cn("shrink-0", on ? "text-primary" : "text-muted-foreground group-hover:text-foreground")} aria-hidden />
                  {s.label}
                </a>
              </React.Fragment>
            );
          })}
          {items.length === 0 && <p className="px-2.5 py-1.5 text-[12.5px] text-muted-foreground">No screens for this role yet.</p>}
        </nav>
        <div className="hidden border-t border-sidebar-border px-4 py-4 lg:block">{footer}</div>
      </div>
    </aside>
  );
}

export function UserBlock({ name, demo, onLogout }: { name: string; demo: boolean; onLogout: () => void }) {
  const initials = name.replace(/\(.*?\)/g, "").trim().split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase() || "·";
  return (
    <div className="grid gap-3">
      <div className="flex items-center gap-2.5">
        <span aria-hidden className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-primary-soft text-[11.5px] font-semibold text-primary ring-1 ring-border">{initials}</span>
        <div className="min-w-0 text-[12px]">
          <p className="truncate font-medium text-foreground">{name}</p>
          <p className="mt-0.5 flex items-center gap-1.5 text-muted-foreground">{demo ? <Demo>Pitch demo</Demo> : "Your workspace · real data"}</p>
        </div>
      </div>
      <div className="flex items-center justify-between gap-2">
        <ThemeSwitch />
        <button type="button" onClick={onLogout} className="inline-flex items-center gap-1.5 rounded-[7px] px-2 py-1 text-[12px] text-muted-foreground hover:bg-[var(--color-bg-secondary)] hover:text-foreground">
          <LogOut size={13} aria-hidden />{demo ? "Switch role" : "Sign out"}
        </button>
      </div>
      <a className="text-[11.5px] text-muted-foreground underline-offset-2 hover:text-foreground hover:underline" href="/classic/">Classic interface</a>
    </div>
  );
}

export function MobileUser({ demo, onLogout }: { demo: boolean; onLogout: () => void }) {
  return <div className="flex items-center gap-1.5"><ThemeSwitch /><button type="button" onClick={onLogout} aria-label={demo ? "Switch role" : "Sign out"} title={demo ? "Switch role" : "Sign out"} className="grid h-7 w-7 place-items-center rounded-[7px] text-muted-foreground ring-1 ring-border hover:text-foreground"><LogOut size={13} aria-hidden /></button></div>;
}

export function TopBar({ group, label, onFind }: { group?: string; label?: string; onFind: () => void }) {
  return (
    <div className="sticky top-0 z-20 border-b border-border bg-background">
      <div className="mx-auto flex h-12 w-full max-w-[1240px] items-center justify-between gap-3 px-5 lg:px-8">
        <p className="min-w-0 truncate text-[12.5px] text-muted-foreground">{group && <><span>{group}</span><span aria-hidden className="mx-1.5 opacity-50">/</span></>}<span className="font-medium text-foreground">{label}</span></p>
        <button type="button" onClick={onFind} className="inline-flex h-8 items-center gap-2 rounded-[8px] bg-card px-2.5 text-[12.5px] text-muted-foreground shadow-[var(--shadow-sm)] ring-1 ring-border hover:text-foreground">
          <Search size={13} aria-hidden /><span className="hidden sm:inline">Find a screen</span>
          <kbd className="hidden items-center gap-0.5 rounded-[4px] bg-[var(--color-bg-secondary)] px-1 font-sans text-[10.5px] ring-1 ring-border sm:inline-flex"><Command size={10} aria-hidden />K</kbd>
        </button>
      </div>
    </div>
  );
}

export function Finder({ open, onClose, items, go }: { open: boolean; onClose: () => void; items: NavItem[]; go: (k: string) => void }) {
  const [q, setQ] = React.useState(""); const [i, setI] = React.useState(0);
  const ref = React.useRef<HTMLInputElement>(null);
  React.useEffect(() => { if (open) { setQ(""); setI(0); setTimeout(() => ref.current?.focus(), 0); } }, [open]);
  const hits = React.useMemo(() => { const t = q.trim().toLowerCase(); return t ? items.filter((s) => (s.label + " " + s.group + " " + s.key).toLowerCase().includes(t)) : items; }, [q, items]);
  if (!open) return null;
  const pick = (k: string) => { onClose(); go(k); };
  return (
    <div className="fixed inset-0 z-50 grid place-items-start bg-[color-mix(in_oklab,var(--foreground)_28%,transparent)] px-4 pt-[12vh]" onMouseDown={onClose}>
      <div role="dialog" aria-modal aria-label="Find a screen" className="mx-auto w-full max-w-[520px] overflow-hidden rounded-[14px] bg-popover shadow-[var(--shadow-pop)] ring-1 ring-border" onMouseDown={(e) => e.stopPropagation()}>
        <div className="flex items-center gap-2 border-b border-border px-3.5">
          <Search size={15} className="text-muted-foreground" aria-hidden />
          <input ref={ref} value={q} onChange={(e) => { setQ(e.target.value); setI(0); }} placeholder="Find a screen…" aria-label="Find a screen"
            className="h-11 w-full bg-transparent text-[14px] outline-none placeholder:text-muted-foreground"
            onKeyDown={(e) => { if (e.key === "Escape") onClose(); else if (e.key === "ArrowDown") { e.preventDefault(); setI((x) => Math.min(x + 1, hits.length - 1)); } else if (e.key === "ArrowUp") { e.preventDefault(); setI((x) => Math.max(x - 1, 0)); } else if (e.key === "Enter" && hits[i]) pick(hits[i].key); }} />
        </div>
        <ul role="listbox" className="max-h-[50vh] overflow-y-auto p-1.5">
          {hits.map((s, j) => { const I = ICONS[s.key] ?? LayoutDashboard; return (
            <li key={s.key} role="option" aria-selected={j === i}>
              <button type="button" onMouseEnter={() => setI(j)} onClick={() => pick(s.key)} className={cn("flex w-full items-center gap-2.5 rounded-[8px] px-2.5 py-2 text-left text-[13px]", j === i ? "bg-primary-soft text-foreground" : "text-muted-foreground")}>
                <I size={15} strokeWidth={1.75} aria-hidden className={j === i ? "text-primary" : ""} /><span className="flex-1">{s.label}</span><span className="text-[11.5px] text-muted-foreground">{s.group}</span>
              </button>
            </li>); })}
          {!hits.length && <li className="px-3 py-6 text-center text-[13px] text-muted-foreground">No screen matches “{q}”.</li>}
        </ul>
      </div>
    </div>
  );
}
export function useFinderHotkey(set: (v: boolean) => void) {
  React.useEffect(() => {
    const on = (e: KeyboardEvent) => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); set(true); } };
    addEventListener("keydown", on); return () => removeEventListener("keydown", on);
  }, [set]);
}
