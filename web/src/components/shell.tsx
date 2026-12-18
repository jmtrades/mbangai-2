/* App shell (v5 precision, 3 Dec 2026): hairline sidebar with a signal marker, compact top bar with mono breadcrumbs, ⌘K finder kept. */
import * as React from "react";
import { MessageSquareText, Plug,
  Activity, Building2, CalendarCheck, Clapperboard, Command, Contact, FileCheck2, FlaskConical, Gauge, GraduationCap,
  Handshake, Inbox, LayoutDashboard, ListChecks, LogOut, Megaphone, MessagesSquare, Mic, Monitor, MonitorPlay, Moon, Network,
  PackageCheck, PhoneCall, Presentation, Radio, RadioTower, ScanSearch, ScrollText, Search, Settings, SlidersHorizontal,
  Sun, Sunrise, House, Sparkles, LayoutGrid, Library, Target, Trophy, UserPlus, Users, Workflow, Zap, Rocket, BookOpen, UsersRound, CreditCard, LifeBuoy, Menu, X, type LucideIcon,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useDialog } from "@/lib/a11y";
import { Demo } from "@/components/ui";
import { AskBarTop } from "@/components/askbar";

export const ICONS: Record<string, LucideIcon> = {
  agent: MessageSquareText, start: House, watch: Radio, ask: Sparkles, capabilities: LayoutGrid, deliverables: Library, home: House, live: Radio, lab: FlaskConical, dayone: Sunrise, command: LayoutDashboard, studio: Clapperboard, builder: Network, scorecard: Trophy,
  chat: MessagesSquare, coach: GraduationCap, profile: Building2, workers: Workflow, reviewer: FileCheck2, coaching: Target, students: Users,
  accountability: ListChecks, onboarding: UserPlus, checkin: CalendarCheck, leads: Contact, sales: Handshake, critique: ScanSearch, calls: PhoneCall,
  deck: Mic, chain: Presentation, webinar: MonitorPlay, ads: Megaphone, fulfilment: PackageCheck, diagnostic: Activity, console: SlidersHorizontal,
  channels: RadioTower, queue: Inbox, actions: Zap, evals: Gauge, audit: ScrollText, settings: Settings, connections: Plug,
  setup: Rocket, knowledge: BookOpen, team: UsersRound, billing: CreditCard, help: LifeBuoy,
};

type Theme = "system" | "light" | "dark";
export function applyTheme(t: Theme) {
  const dark = t === "dark" || (t === "system" && matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.classList.toggle("dark", dark);
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", dark ? "#030303" : "#fafafa");
}
function readTheme(): Theme {
  try {
    const value = localStorage.getItem("mb-theme");
    if (value === "light" || value === "system") return value;
  } catch { /* storage may be disabled */ }
  return "dark";
}
let preference = readTheme();
function changeTheme(t: Theme) {
  preference = t;
  try { localStorage.setItem("mb-theme", t); } catch { /* keep the selection in memory */ }
  window.dispatchEvent(new Event("mb-theme-change"));
}
function subscribeTheme(update: () => void) {
  const synced = (event: StorageEvent) => {
    if (event.key === "mb-theme" || event.key === null) { preference = readTheme(); update(); }
  };
  const query = matchMedia("(prefers-color-scheme: dark)");
  query.addEventListener("change", update);
  window.addEventListener("storage", synced);
  window.addEventListener("mb-theme-change", update);
  return () => {
    query.removeEventListener("change", update);
    window.removeEventListener("storage", synced);
    window.removeEventListener("mb-theme-change", update);
  };
}
function themeSnapshot() {
  if (preference !== "system") return preference;
  return matchMedia("(prefers-color-scheme: dark)").matches ? "system-dark" : "system-light";
}
export function useTheme() {
  const value = React.useSyncExternalStore(subscribeTheme, themeSnapshot, () => "dark");
  const t: Theme = value === "dark" || value === "light" ? value : "system";
  React.useEffect(() => { applyTheme(t); }, [t, value]);
  return [t, changeTheme, value.endsWith("dark")] as const;
}

export function QuickTheme() {
  const [, set, dark] = useTheme();
  const label = dark ? "Switch to light mode" : "Switch to dark mode";
  return <button type="button" title={label} aria-label={label} onClick={() => set(dark ? "light" : "dark")}
    className="inline-grid size-10 shrink-0 place-items-center rounded-full text-foreground hover:bg-muted">
    {dark ? <Sun size={18} aria-hidden /> : <Moon size={18} aria-hidden />}
  </button>;
}

export function ThemeSwitch({ onDark }: { onDark?: boolean }) {
  const [t, set] = useTheme();
  const opts: [Theme, LucideIcon, string][] = [
    ["light", Sun, "Light"],
    ["dark", Moon, "Dark"],
    ["system", Monitor, "Match system"],
  ];
  return (
    <div role="radiogroup" aria-label="Colour theme" className={cn("inline-flex rounded-full p-0.5", onDark ? "bg-white/[0.06]" : "bg-[color-mix(in_oklab,var(--foreground)_6%,transparent)]")}>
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
            "grid h-7 w-8 place-items-center rounded-full transition-colors",
            onDark ? "text-sidebar-muted hover:text-sidebar-foreground" : "text-muted-foreground hover:text-foreground",
            t === k && (onDark ? "bg-white/[0.12] text-sidebar-foreground" : "bg-background text-foreground shadow-[0_1px_2px_rgba(0,0,0,0.08)]"),
          )}
        >
          <I size={13} strokeWidth={1.75} />
        </button>
      ))}
    </div>
  );
}

export interface NavItem { key: string; label: string; group: string; kw?: string }

const PRIMARY = ["Start", "Ask"];
const PINNED = ["connections", "settings", "billing", "credits", "help"];   // launch 11 Dec: Settings is always visible too   // K-1: Connections is always in the sidebar (owner and member), not behind "More tools"
export function Sidebar({
  items,
  cur,
  brand,
  footer,
  mobile,
  onFind,
}: {
  items: NavItem[];
  cur?: string;
  brand: React.ReactNode;
  footer: React.ReactNode;
  mobile?: React.ReactNode;
  onFind?: () => void;
}) {
  const [more, setMore] = React.useState(() => localStorage.getItem("nav-more") === "1");
  React.useEffect(() => { localStorage.setItem("nav-more", more ? "1" : "0"); }, [more]);
  // G35: on a phone the screen list is a Menu that opens as a vertical list (it was a sideways-scrolling strip); it closes on navigation
  const [menu, setMenu] = React.useState(false);
  React.useEffect(() => { setMenu(false); }, [cur]);
  return (
    <aside className="dark-surface relative z-10 min-w-0 border-r border-sidebar-border bg-sidebar text-sidebar-foreground lg:overflow-hidden">
      <div className="lg:sticky lg:top-0 lg:flex lg:h-screen lg:min-w-0 lg:flex-col">
        <div className="flex items-center justify-between gap-3 px-5 pt-6 pb-5">
          <div className="min-w-0">{brand}</div>
          <div className="flex shrink-0 items-center gap-2 lg:hidden">
            {mobile}
            <button type="button" onClick={() => setMenu((v) => !v)} aria-expanded={menu} aria-controls="app-screens" data-testid="nav-menu"
              className="inline-flex h-9 items-center gap-1.5 rounded-[8px] border border-sidebar-border px-3 text-[13px] text-sidebar-foreground hover:bg-[var(--sidebar-hover)] focus-visible:ring-2 focus-visible:ring-ring">
              {menu ? <X size={15} aria-hidden /> : <Menu size={15} aria-hidden />}{menu ? "Close" : "Menu"}
            </button>
          </div>
        </div>
        {onFind && <div className="px-3 pb-2"><button type="button" onClick={onFind} data-testid="sidebar-search" aria-label="Search screens, settings and connectors"
          className="flex w-full items-center gap-2.5 rounded-[8px] border border-sidebar-border px-3 py-2 text-left text-[13px] text-sidebar-muted hover:bg-[var(--sidebar-hover)] hover:text-sidebar-foreground">
          <Search size={14} aria-hidden /><span className="min-w-0 flex-1 truncate">Search screens, settings and connectors</span></button></div>}
        <nav id="app-screens" aria-label="Screens" className={cn("gap-px px-3 pb-3 lg:grid lg:flex-1 lg:content-start lg:overflow-y-auto lg:px-3 lg:pb-6", menu ? "grid max-h-[70vh] overflow-y-auto" : "hidden")}>
          {items.filter((s) => more || PRIMARY.includes(s.group) || PINNED.includes(s.key) || s.key === cur).map((s, i, items) => {
            const I = ICONS[s.key] ?? LayoutDashboard;
            const on = s.key === cur;
            return (
              <React.Fragment key={s.key}>
                {(i === 0 || items[i - 1].group !== s.group) && (
                  <p className="hidden px-3 pt-5 pb-1.5 font-mono text-[10px] font-medium tracking-[0.08em] text-sidebar-muted uppercase first:pt-1 lg:block">
                    {s.group}
                  </p>
                )}
                <a
                  href={`#/${s.key}`}
                  aria-current={on ? "page" : undefined}
                  className={cn(
                    "group relative flex items-center gap-2.5 rounded-[8px] px-3 py-[7px] text-[13.5px] whitespace-nowrap outline-none transition-colors focus-visible:ring-2 focus-visible:ring-ring",
                    on
                      ? "bg-[var(--sidebar-hover)] font-medium text-sidebar-foreground before:absolute before:top-2 before:bottom-2 before:-left-3 before:w-[3px] before:rounded-r-full before:bg-signal lg:before:block before:hidden"
                      : "text-sidebar-muted hover:bg-[var(--sidebar-hover)] hover:text-sidebar-foreground",
                  )}
                >
                  <I
                    size={16}
                    strokeWidth={1.7}
                    className={cn("shrink-0", on ? "text-signal" : "text-sidebar-muted group-hover:text-sidebar-foreground")}
                    aria-hidden
                  />
                  {s.label}
                </a>
              </React.Fragment>
            );
          })}
          {items.some((s) => !PRIMARY.includes(s.group) && !PINNED.includes(s.key)) && <button type="button" onClick={() => setMore((v) => !v)} className="mt-4 rounded-[8px] px-3 py-[7px] text-left text-[12.5px] whitespace-nowrap text-sidebar-muted hover:bg-[var(--sidebar-hover)] hover:text-sidebar-foreground">{more ? "Fewer tools" : "More tools"}</button>}
          {items.length === 0 && (
            <p className="px-3 py-2 text-[13px] text-sidebar-muted">No screens for this role yet.</p>
          )}
        </nav>
        <div className="hidden min-w-0 overflow-hidden border-t border-sidebar-border px-5 py-5 lg:block">{footer}</div>
      </div>
    </aside>
  );
}

export function UserBlock({ name, demo, onLogout }: { name: string; demo: boolean; onLogout: () => void }) {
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
          className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-white/[0.08] text-[12px] font-semibold text-sidebar-foreground"
        >
          {initials}
        </span>
        <div className="min-w-0 text-[13px]">
          <p className="truncate font-medium tracking-[-0.01em] text-sidebar-foreground">{name}</p>
          <p className="mt-0.5 flex items-center gap-1.5 text-sidebar-muted">
            {demo ? <Demo>Practice workspace</Demo> : "Your workspace · real data"}
          </p>
        </div>
      </div>
      <div className="flex items-center justify-between gap-2">
        <ThemeSwitch onDark />
        <button
          type="button"
          onClick={onLogout}
          className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1.5 text-[12px] text-sidebar-muted hover:bg-white/[0.06] hover:text-sidebar-foreground"
        >
          <LogOut size={13} aria-hidden />
          {demo ? "Switch role" : "Sign out"}
        </button>
      </div>
      {!demo && <SignOutOthers />}
    </div>
  );
}

export function MobileUser({ demo, onLogout }: { demo: boolean; onLogout: () => void }) {
  return (
    <div className="flex items-center gap-1.5">
      <ThemeSwitch onDark />
      <button
        type="button"
        onClick={onLogout}
        aria-label={demo ? "Switch role" : "Sign out"}
        title={demo ? "Switch role" : "Sign out"}
        className="grid h-8 w-8 place-items-center rounded-full text-sidebar-muted ring-1 ring-white/15 hover:text-sidebar-foreground"
      >
        <LogOut size={13} aria-hidden />
      </button>
    </div>
  );
}

export function TopBar({ group, label, onFind, ask, extra }: { group?: string; label?: string; onFind: () => void; ask?: boolean; extra?: React.ReactNode }) {
  return (
    <div className="sticky top-0 z-20 border-b border-border bg-background/90 backdrop-blur-md supports-[backdrop-filter]:bg-background/75">
      <div className="mx-auto flex h-12 w-full max-w-[1200px] items-center justify-between gap-3 px-6 lg:px-14">
        <p className={cn("min-w-0 truncate font-mono text-[11.5px] tracking-[0.02em] text-muted-foreground", ask && "hidden xl:block xl:max-w-[260px]")}>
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
        {ask && <AskBarTop />}
        <div className="flex shrink-0 items-center gap-2">
        {extra}
        <button
          type="button"
          onClick={onFind}
          aria-label="Find a screen"
          title="Find a screen"
          className="inline-flex h-8 shrink-0 items-center gap-2 rounded-[8px] bg-[color-mix(in_oklab,var(--foreground)_3%,transparent)] px-2.5 text-[12.5px] text-muted-foreground ring-1 ring-inset ring-[color-mix(in_oklab,var(--foreground)_11%,transparent)] transition-colors hover:text-foreground hover:ring-[color-mix(in_oklab,var(--foreground)_22%,transparent)]"
        >
          <Search size={13} aria-hidden />
          <span className="hidden xl:inline">Find a screen</span>
          <kbd className="hidden items-center gap-0.5 rounded-[4px] border border-border bg-muted px-1.5 font-mono text-[10.5px] sm:inline-flex">
            <Command size={10} aria-hidden />K
          </kbd>
        </button>
        </div>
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
  const box = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    if (open) {
      setQ("");
      setI(0);
      setTimeout(() => ref.current?.focus(), 0);
    }
  }, [open]);
  useDialog(box, onClose, open, { autoFocus: false });   // Escape closes; Tab stays inside; focus returns to the opener
  const hits = React.useMemo(() => {
    const t = q.trim().toLowerCase();
    return t ? items.filter((s) => (s.label + " " + s.group + " " + s.key + " " + (s.kw ?? "")).toLowerCase().includes(t)) : items;
  }, [q, items]);
  if (!open) return null;
  const pick = (k: string) => {
    onClose();
    go(k);
  };
  return (
    <div
      className="fixed inset-0 z-50 grid place-items-start bg-[rgba(0,0,0,0.55)] px-4 pt-[14vh]"
      onMouseDown={onClose}
    >
      <div
        ref={box}
        role="dialog"
        aria-modal
        aria-label="Find a screen"
        tabIndex={-1}
        className="page-enter mx-auto w-full max-w-[560px] overflow-hidden rounded-[12px] border border-border bg-popover shadow-[var(--shadow-pop)]"
        onMouseDown={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2.5 border-b border-border px-4 focus-within:border-ring">
          <Search size={16} className="text-muted-foreground" aria-hidden />
          <input
            ref={ref}
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setI(0);
            }}
            placeholder="Search screens, settings, connectors…"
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
                {(j === 0 || hits[j-1].group !== s.group) && <div className="px-3 pb-1 pt-3 text-xs font-semibold text-muted-foreground">{s.group}</div>}
                <button
                  type="button"
                  onMouseEnter={() => setI(j)}
                  onClick={() => pick(s.key)}
                  className={cn(
                    "flex w-full items-center gap-3 rounded-[8px] px-3 py-2.5 text-left text-[14px]",
                    j === i ? "bg-[color-mix(in_oklab,var(--foreground)_6%,transparent)] text-foreground [&_svg]:text-signal" : "text-muted-foreground",
                  )}
                >
                  <I size={16} strokeWidth={1.7} aria-hidden />
                  <span className="flex-1 font-medium tracking-[-0.01em]">{s.label}</span>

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

function SignOutOthers() {
  const [note, setNote] = React.useState("");
  return (
    <button
      type="button"
      className="self-start text-[12px] text-sidebar-muted underline-offset-2 hover:text-sidebar-foreground hover:underline"
      onClick={async () => {
        const r = await fetch("/api/auth/sessions/revoke-others", { method: "POST", credentials: "same-origin" }).then((x) => (x.ok ? x.json() : null)).catch(() => null);
        setNote(r ? `Signed out ${r.ended} other device${r.ended === 1 ? "" : "s"}` : "That didn't work. Try again.");
      }}
    >
      {note || "Sign out other devices"}
    </button>
  );
}

