/* App shell (v3 Apple rebuild): quiet macOS-style sidebar, large titles, ⌘K finder kept. */
import * as React from "react";
import {
  Activity, Building2, CalendarCheck, Clapperboard, Command, Contact, FileCheck2, FlaskConical, Gauge, GraduationCap,
  Handshake, Inbox, LayoutDashboard, ListChecks, LogOut, Megaphone, MessagesSquare, Mic, Monitor, MonitorPlay, Moon, Network,
  PackageCheck, PhoneCall, Presentation, Radio, RadioTower, ScanSearch, ScrollText, Search, Settings, SlidersHorizontal,
  Sun, Sunrise, House, Target, Trophy, UserPlus, Users, Workflow, Zap, Rocket, BookOpen, UsersRound, CreditCard, LifeBuoy, type LucideIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { Demo } from "@/components/ui";

export const ICONS: Record<string, LucideIcon> = {
  home: House, live: Radio, lab: FlaskConical, dayone: Sunrise, command: LayoutDashboard, studio: Clapperboard, builder: Network, scorecard: Trophy,
  chat: MessagesSquare, coach: GraduationCap, profile: Building2, workers: Workflow, reviewer: FileCheck2, coaching: Target, students: Users,
  accountability: ListChecks, onboarding: UserPlus, checkin: CalendarCheck, leads: Contact, sales: Handshake, critique: ScanSearch, calls: PhoneCall,
  deck: Mic, chain: Presentation, webinar: MonitorPlay, ads: Megaphone, fulfilment: PackageCheck, diagnostic: Activity, console: SlidersHorizontal,
  channels: RadioTower, queue: Inbox, actions: Zap, evals: Gauge, audit: ScrollText, settings: Settings,
  setup: Rocket, knowledge: BookOpen, team: UsersRound, billing: CreditCard, help: LifeBuoy,
};

type Theme = "system" | "light" | "dark";
export function applyTheme(t: Theme) {
  const dark = t === "dark" || (t === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.classList.toggle("dark", dark);
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", dark ? "#000000" : "#f5f5f7");
}
export function useTheme() {
  const [t, set] = React.useState<Theme>(() => {
    try { return (localStorage.getItem("theme") as Theme) || "system"; } catch { return "system"; }
  });
  React.useEffect(() => {
    applyTheme(t);
    try { localStorage.setItem("theme", t); } catch { /* private mode */ }
    if (t !== "system") return;
    const q = matchMedia("(prefers-color-scheme: dark)");
    const on = () => applyTheme("system");
    q.addEventListener("change", on);
    return () => q.removeEventListener("change", on);
  }, [t]);
  return [t, set] as const;
}

export function ThemeSwitch() {
  const [t, set] = useTheme();
  const opts: [Theme, LucideIcon, string][] = [
    ["light", Sun, "Light"],
    ["dark", Moon, "Dark"],
    ["system", Monitor, "Match system"],
  ];
  return (
    <div role="radiogroup" aria-label="Colour theme" className="inline-flex rounded-full bg-[var(--color-bg-secondary)] p-0.5 ring-1 ring-border">
      {opts.map(([k, I, l]) => (
        <button
          key={k}
          type="button"
          role="radio"
          aria-checked={t === k}
          title={l}
          aria-label={l}
          onClick={() => set(k)}
          className={cn(
            "grid h-7 w-8 place-items-center rounded-full text-muted-foreground transition-colors hover:text-foreground",
            t === k && "bg-card text-foreground shadow-[var(--shadow-sm)] ring-1 ring-border",
          )}
        >
          <I size={13} strokeWidth={1.75} />
        </button>
      ))}
    </div>
  );
}

export interface NavItem { key: string; label: string; group: string }

export function Sidebar({
  items,
  cur,
  brand,
  footer,
  mobile,
}: {
  items: NavItem[];
  cur?: string;
  brand: React.ReactNode;
  footer: React.ReactNode;
  mobile?: React.ReactNode;
}) {
  return (
    <aside className="border-b border-sidebar-border bg-sidebar lg:border-r lg:border-b-0">
      <div className="lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col">
        <div className="flex items-center justify-between gap-3 px-5 pt-5 pb-4">
          <div className="min-w-0">{brand}</div>
          {mobile && <div className="lg:hidden">{mobile}</div>}
        </div>
        <nav aria-label="Screens" className="flex gap-1 overflow-x-auto px-3 pb-4 lg:grid lg:flex-1 lg:content-start lg:gap-0.5 lg:overflow-y-auto lg:px-3 lg:pb-6">
          {items.map((s, i) => {
            const I = ICONS[s.key] ?? LayoutDashboard;
            const on = s.key === cur;
            return (
              <React.Fragment key={s.key}>
                {(i === 0 || items[i - 1].group !== s.group) && (
                  <p className="hidden px-3 pt-5 pb-1.5 text-[11px] font-semibold tracking-[0.04em] text-muted-foreground first:pt-1 lg:block">
                    {s.group}
                  </p>
                )}
                <a
                  href={`#/${s.key}`}
                  aria-current={on ? "page" : undefined}
                  className={cn(
                    "group flex items-center gap-2.5 rounded-[12px] px-3 py-2 text-[13.5px] whitespace-nowrap outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
                    on
                      ? "bg-[var(--color-bg-secondary)] font-medium text-foreground"
                      : "text-muted-foreground hover:bg-[color-mix(in_oklab,var(--color-bg-secondary)_70%,transparent)] hover:text-foreground",
                  )}
                >
                  <I
                    size={16}
                    strokeWidth={1.7}
                    className={cn("shrink-0", on ? "text-foreground" : "text-muted-foreground group-hover:text-foreground")}
                    aria-hidden
                  />
                  {s.label}
                </a>
              </React.Fragment>
            );
          })}
          {items.length === 0 && (
            <p className="px-3 py-2 text-[13px] text-muted-foreground">No screens for this role yet.</p>
          )}
        </nav>
        <div className="hidden border-t border-sidebar-border px-5 py-5 lg:block">{footer}</div>
      </div>
    </aside>
  );
}

export function UserBlock({ name, demo, onLogout }: { name: string; demo: boolean; onLogout: () => void }) {
  // The public front door (public_proxy answers /api/door) doesn't serve the classic UI, so its link is hidden there.
  const [local, setLocal] = React.useState(false);
  React.useEffect(() => { fetch("/api/door", { credentials: "same-origin" }).then((r) => (r.ok ? r.json() : null)).then((j) => setLocal(!(j && j.public)), () => setLocal(true)); }, []);
  const initials =
    name
      .replace(/\(.*?\)/g, "")
      .trim()
      .split(/\s+/)
      .map((w) => w[0])
      .join("")
      .slice(0, 2)
      .toUpperCase() || "·";
  return (
    <div className="grid gap-4">
      <div className="flex items-center gap-3">
        <span
          aria-hidden
          className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-[var(--color-bg-secondary)] text-[12px] font-semibold text-foreground ring-1 ring-border"
        >
          {initials}
        </span>
        <div className="min-w-0 text-[13px]">
          <p className="truncate font-medium tracking-[-0.01em] text-foreground">{name}</p>
          <p className="mt-0.5 flex items-center gap-1.5 text-muted-foreground">
            {demo ? <Demo>Pitch demo</Demo> : "Your workspace · real data"}
          </p>
        </div>
      </div>
      <div className="flex items-center justify-between gap-2">
        <ThemeSwitch />
        <button
          type="button"
          onClick={onLogout}
          className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1.5 text-[12px] text-muted-foreground hover:bg-[var(--color-bg-secondary)] hover:text-foreground"
        >
          <LogOut size={13} aria-hidden />
          {demo ? "Switch role" : "Sign out"}
        </button>
      </div>
      {local && <a
        className="text-[12px] text-muted-foreground underline-offset-2 hover:text-foreground hover:underline"
        href="/classic/"
      >
        Classic interface
      </a>}
    </div>
  );
}

export function MobileUser({ demo, onLogout }: { demo: boolean; onLogout: () => void }) {
  return (
    <div className="flex items-center gap-1.5">
      <ThemeSwitch />
      <button
        type="button"
        onClick={onLogout}
        aria-label={demo ? "Switch role" : "Sign out"}
        title={demo ? "Switch role" : "Sign out"}
        className="grid h-8 w-8 place-items-center rounded-full text-muted-foreground ring-1 ring-border hover:text-foreground"
      >
        <LogOut size={13} aria-hidden />
      </button>
    </div>
  );
}

export function TopBar({ group, label, onFind }: { group?: string; label?: string; onFind: () => void }) {
  return (
    <div className="sticky top-0 z-20 border-b border-border/70 bg-background/90 backdrop-blur-md">
      <div className="mx-auto flex h-14 w-full max-w-[1180px] items-center justify-between gap-3 px-6 lg:px-10">
        <p className="min-w-0 truncate text-[13px] text-muted-foreground">
          {group && (
            <>
              <span>{group}</span>
              <span aria-hidden className="mx-1.5 opacity-40">
                /
              </span>
            </>
          )}
          <span className="font-medium text-foreground">{label}</span>
        </p>
        <button
          type="button"
          onClick={onFind}
          className="inline-flex h-8 items-center gap-2 rounded-full bg-card px-3 text-[13px] text-muted-foreground shadow-[var(--shadow-sm)] ring-1 ring-border hover:text-foreground"
        >
          <Search size={13} aria-hidden />
          <span className="hidden sm:inline">Find a screen</span>
          <kbd className="hidden items-center gap-0.5 rounded-md bg-[var(--color-bg-secondary)] px-1.5 font-sans text-[11px] ring-1 ring-border sm:inline-flex">
            <Command size={10} aria-hidden />K
          </kbd>
        </button>
      </div>
    </div>
  );
}

export function Finder({
  open,
  onClose,
  items,
  go,
}: {
  open: boolean;
  onClose: () => void;
  items: NavItem[];
  go: (k: string) => void;
}) {
  const [q, setQ] = React.useState("");
  const [i, setI] = React.useState(0);
  const ref = React.useRef<HTMLInputElement>(null);
  React.useEffect(() => {
    if (open) {
      setQ("");
      setI(0);
      setTimeout(() => ref.current?.focus(), 0);
    }
  }, [open]);
  const hits = React.useMemo(() => {
    const t = q.trim().toLowerCase();
    return t ? items.filter((s) => (s.label + " " + s.group + " " + s.key).toLowerCase().includes(t)) : items;
  }, [q, items]);
  if (!open) return null;
  const pick = (k: string) => {
    onClose();
    go(k);
  };
  return (
    <div
      className="fixed inset-0 z-50 grid place-items-start bg-black/40 px-4 pt-[14vh]"
      onMouseDown={onClose}
    >
      <div
        role="dialog"
        aria-modal
        aria-label="Find a screen"
        className="mx-auto w-full max-w-[540px] overflow-hidden rounded-[18px] bg-popover shadow-[var(--shadow-pop)] ring-1 ring-border"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2.5 border-b border-border px-4">
          <Search size={16} className="text-muted-foreground" aria-hidden />
          <input
            ref={ref}
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setI(0);
            }}
            placeholder="Find a screen…"
            aria-label="Find a screen"
            className="h-12 w-full bg-transparent text-[16px] tracking-[-0.01em] outline-none placeholder:text-muted-foreground"
            onKeyDown={(e) => {
              if (e.key === "Escape") onClose();
              else if (e.key === "ArrowDown") {
                e.preventDefault();
                setI((x) => Math.min(x + 1, hits.length - 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setI((x) => Math.max(x - 1, 0));
              } else if (e.key === "Enter" && hits[i]) pick(hits[i].key);
            }}
          />
        </div>
        <ul role="listbox" className="max-h-[50vh] overflow-y-auto p-2">
          {hits.map((s, j) => {
            const I = ICONS[s.key] ?? LayoutDashboard;
            return (
              <li key={s.key} role="option" aria-selected={j === i}>
                <button
                  type="button"
                  onMouseEnter={() => setI(j)}
                  onClick={() => pick(s.key)}
                  className={cn(
                    "flex w-full items-center gap-3 rounded-[12px] px-3 py-2.5 text-left text-[14px]",
                    j === i ? "bg-[var(--color-bg-secondary)] text-foreground" : "text-muted-foreground",
                  )}
                >
                  <I size={16} strokeWidth={1.7} aria-hidden />
                  <span className="flex-1 font-medium tracking-[-0.01em]">{s.label}</span>
                  <span className="text-[12px] text-muted-foreground">{s.group}</span>
                </button>
              </li>
            );
          })}
          {!hits.length && (
            <li className="px-3 py-8 text-center text-[14px] text-muted-foreground">No screen matches “{q}”.</li>
          )}
        </ul>
      </div>
    </div>
  );
}

export function useFinderHotkey(set: (v: boolean) => void) {
  React.useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        set(true);
      }
    };
    addEventListener("keydown", on);
    return () => removeEventListener("keydown", on);
  }, [set]);
}
