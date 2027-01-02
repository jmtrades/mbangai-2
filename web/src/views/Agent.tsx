import { refreshFailed } from "@/components/ActionNotice";
import { ChatLanguage, useChatLanguage } from "@/components/ChatLanguage";
import { QuickTheme } from "@/components/shell";
import { FunnelConnections } from "@/components/FunnelConnections";
import { ov, ASK_API, brandFor, AI_LINE } from "@/lib/brand";
import { AssistantsView, SchedulesView, panelFromHash, type AgentPanel } from "@/components/AgentPanels";
/* MBang AI chat: the chat-first main screen. One composer; the agent picks the tools, streams its steps and hands back finished work inline.
   Threads are private to the signed-in user. Nothing here sends anything: outreach lands in the approval queue as drafts. */
import { SetupReminder } from "@/components/Welcome";
import * as React from "react";
import {
  ArrowUp, Bot, LifeBuoy, Check, ChevronDown, ChevronRight, CircleAlert, Clapperboard, Copy, Download, ExternalLink, FileText, Flame, Gauge, LayoutGrid, Library,
  Loader2, LogOut, Megaphone, Menu, MessageSquarePlus, MonitorPlay, PackageCheck, PenLine, PhoneCall, Presentation, Printer, Search, Settings2,
  ShieldCheck, Sparkles, Target, Users, X, Globe, type LucideIcon,
} from "lucide-react";
import { api, ApiError, timeLimit, newClientId, sendOnce, type Me } from "@/lib/api";
import { BrandMark, ErrorBox, NeutralContext, WorkspaceContext } from "@/components/ui";
import { type Verbatim, assistantProse, renderedWords, progressLine, PRIVATE_NOTE, visibleLabel } from "@/lib/scrub";
import { Md } from "@/components/agent";
import { AdCards } from "@/components/BuildPanel";
import { MetaActionCard, MetaConnectCard, MetaPerfCard } from "@/components/MetaCards";
import { ExActionCard, ExConnectCard, ExTableCard } from "@/components/ExecCards";
import { GoalCard, GoalEngineCard } from "@/components/GoalCard";
import { AdsAnalysisCard, ClientsCard } from "@/components/AnalysisCards";
import { FilmingScriptCard, VideoAdsCard } from "@/components/VideoAdsCard";
import { VideoEditor } from "@/components/VideoEditor";
import { ChatFilters, ChatList, MsgActions, NotificationBell, SharedView, ThreadItem, shareUrl, CutPlanCard, NumbersCard, ScheduleCard, AssistantCard, AssistantChips, Checklist, ScalingForm, ScalingPlanCard, ScalingWelcome, CrmCard, PlanCard, ApprovalsCard, TranscriptCard } from "@/components/AgentPlus";
import { CallDeep, type CallDeepT } from "@/components/DeepReview";
import { AdResearchCard } from "@/components/AdResearchCard";
import { DeckDesign } from "@/components/DeckDesign";
import { BrandKitCard } from "@/components/BrandKitCard";
import { CreativeSet } from "@/components/CreativeSet";
import { HomeMomentum } from "@/components/HomeMomentum";
import { ResearchRun } from "@/components/ResearchRun";
import { StillStrip } from "@/components/sources";
import { DayPlanCard, FilesCard, PlaybookCard, PulseCard } from "@/components/OfficeCards";
import { cn } from "@/lib/utils";
import { takeAsk } from "@/lib/ask";
import { count, plain } from "@/lib/format";
import { BrowserPane, BrowserToggle, useBrowserSession } from "@/components/BrowserPane";
import { TaskProgressFeed, useTaskProgress } from "@/components/TaskProgress";
import { useDialog } from "@/lib/a11y";
import { VslFunnelCard, VslIntakeCard } from "@/components/VslFunnelCard";
import { WebinarIntakeCard, WebinarRunCard } from "@/components/WebinarRunCard";
import { CostConfirmCard } from "@/components/CostConfirmCard";
import { ScreenSearch, SimpleMenu, videoCallOk } from "@/components/SimpleMenu";
import { setSimple, useSimpleLayout } from "@/lib/layout";
import { OutOfCredits, outOfCreditsBody, type OutButton } from "@/components/out-of-credits";
import { creditsChanged, noteCreditEvent, useCredits } from "@/lib/credits";
import { CreditsChip } from "@/components/credits";
import { SiteCard, DomainCard, PageThumb, type Site, type DomainRow } from "@/components/SiteCard";
import { BrowserDictation } from "@/components/BrowserDictation";
import { AttachButton, LinkAttachment, AttachChips, MemoryCard, MemoryClient, MicButton, MsgAttachments, PageCard, SpeakerToggle, Suggest, WebCard, fetchLibrary, speak, stopSpeaking, useAttachments, useMic, useSpeaker, type LibItem } from "@/components/AgentExtras";
import { amount, example, hasSymbol } from "@/lib/currency";

const A = `${ASK_API}/agent`;
type Ev = { t: string; ts?: number; at?: number; i?: number; [k: string]: unknown };
interface Msg { id: number; role: "user" | "assistant"; text: string; created: number; meta: { verbatim_spans?: Verbatim[]; status?: string; events?: Ev[]; ms?: number; first_ms?: number | null; sources?: number; attachments?: { id: string; name: string; kind: string; words?: number; video?: boolean; secs?: number }[]; superseded?: boolean; feedback?: { rating: number } | null; assistant?: string; credits?: number } }
interface ThreadRow { id: number; title: string; updated: number; status?: string; project?: string; shared?: number | boolean }
interface Hello { brand: string; disclosure: string; client: boolean; user: string; role: string; profile: Record<string, string | number>; owner_tools: boolean }

const STARTERS: { icon: LucideIcon; title: string; hint: string; text: string; owner?: boolean }[] = [
  { icon: Copy, title: "Replicate a winning ad", hint: "Paste a Meta Ad Library link or ad screenshot to replicate it for your offer", text: "Replicate a winning ad. Paste a Meta Ad Library link or ad screenshot to replicate it for your offer: " },
  { icon: Clapperboard, title: "Make me a video ad", hint: "Script, then a real rendered vertical video", text: "Create a video ad for my offer" },
  { icon: Flame, title: "Run my whole launch", get hint() { return ov("Offer, webinar, ads, outreach. One go.", "Offer, webinar, ads and outreach in one go"); }, text: "Run my whole launch" },
  { icon: MonitorPlay, title: "Build my webinar", hint: "Full deck, script and follow-ups", text: "Build my webinar" },
  { icon: Globe, title: "Review my landing page", hint: "I open it, screenshot it and score it", text: "Review my landing page: " },
  { icon: PhoneCall, title: "Review my sales call", get hint() { return ov("Drop the recording. I find the leak.", "Attach the recording or paste the transcript"); }, text: "Review my sales call" },
  { icon: Megaphone, title: "Make me ads", hint: "Hooks, scripts and an image ad", text: "Make me ads for my offer" },
  { icon: Gauge, title: "Find my bottleneck", get hint() { return ov("Scan the numbers, then fix the ONE thing", "What to fix first in the business"); }, text: "Scan my site, CRM, calls and numbers and tell me the bottleneck." },
  { icon: PackageCheck, title: "Plan client fulfilment", hint: "Onboarding to results, week by week", text: "Plan my client fulfilment" },
  { icon: Users, title: "Find 20 leads", hint: "Ranked from public sources", text: "Find 20 leads for my offer", owner: true },
];

/** t858u: the four starters the simple home shows as chips (the rest are one question away in the chat). */
const SIMPLE_STARTERS = ["Replicate a winning ad", "Make me ads", "Build my webinar", "Review my sales call", "Find my bottleneck"];

const ago = (t: number) => {
  const s = Date.now() / 1000 - t;
  if (s < 60) return "now"; if (s < 3600) return `${Math.floor(s / 60)}m`; if (s < 86400) return `${Math.floor(s / 3600)}h`;
  return new Date(t * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
};
const secs = (ms?: number) => (ms == null ? "" : ms < 60000 ? `${(ms / 1000).toFixed(ms < 10000 ? 1 : 0)}s` : `${Math.floor(ms / 60000)}m ${Math.round((ms % 60000) / 1000)}s`);
const tid = () => Number(new URLSearchParams(location.hash.split("?")[1] ?? "").get("t")) || null;
const clientFromHash = () => new URLSearchParams(location.hash.split("?")[1] ?? "").get("client") ?? "";
const shareTok = () => new URLSearchParams(location.hash.split("?")[1] ?? "").get("share");
const setTid = (id: number | null) => { const h = id ? `#/agent?t=${id}` : "#/agent"; if (location.hash !== h) history.replaceState(null, "", h); };

/* ---------- live message state: events + text, fed by SSE (or polling when a proxy buffers) ---------- */
function apply(m: Msg, e: Ev): Msg {
  if (e.t === "delta") return { ...m, text: m.text + String(e.text ?? "") };
  if (e.t === "final_text") return { ...m, text: String(e.text ?? m.text), meta: { ...m.meta, verbatim_spans: e.verbatim_spans as Verbatim[] | undefined, events: [...(m.meta.events ?? []), e] } };
  if (e.t === "done") return { ...m, meta: { ...m.meta, status: String(e.status ?? "done"), ms: Number(e.ms ?? m.meta.ms ?? 0) || m.meta.ms, first_ms: (e.first_ms as number | null | undefined) ?? m.meta.first_ms, sources: Number(e.sources ?? m.meta.sources ?? 0), credits: e.credits !== undefined ? Number(e.credits) : m.meta.credits } };
  return { ...m, meta: { ...m.meta, events: [...(m.meta.events ?? []), e] } };
}

function useThread(id: number | null, onTurnDone: () => void) {
  const [scope, setScope] = React.useState<{thread: number; client: string} | null>(null);
  const generation = React.useRef(0);
  const [msgs, setMsgs] = React.useState<Msg[] | null>(id ? null : []);
  const [err, setErr] = React.useState<string | null>(null);
  const created = React.useRef<{thread:number; mid:number; client:string} | null>(null);
  const live = React.useRef<{ es?: EventSource; poll?: number; mid?: number; idle?: number; dispose?: () => void }>({});
  const stop = () => { live.current.dispose?.(); window.clearTimeout(live.current.idle); live.current.es?.close(); if (live.current.poll) clearInterval(live.current.poll); live.current = {}; };
  const patch = (mid: number, f: (m: Msg) => Msg) => setMsgs((ms) => (ms ? ms.map((m) => (m.id === mid ? f(m) : m)) : ms));

  const savedDone = React.useCallback((saved: Msg) => {
    stop(); onTurnDone(); if (!noteCreditEvent({ t: "done", credits: saved.meta.credits })) creditsChanged();
  }, [onTurnDone]);

  // `ended`: the stream already said "done". A saved row that lags behind never puts the reply back to "On it…".
  const poll = React.useCallback((t: number, mid: number, ended = false) => {
    stop(); live.current.mid = mid;
    let reading = false, reads = 0, failures = 0;
    const stale = () => {
      stop();
      patch(mid, m => ({ ...m, meta: { ...m.meta, status: ended ? "done" : "error" } }));
      refreshFailed("Could not refresh this reply. Reopen the chat to retry.");
    };
    const read = async () => {
      if (reading || live.current.poll !== timer) return;
      reading = true;
      try {
        const m = await timeLimit(api<Msg>(`${A}/threads/${t}/messages/${mid}`), 10000, "Chat refresh timed out");
        if (live.current.poll !== timer) return;
        failures = 0;
        if (ended && m.meta.status === "running") { if (++reads >= 20) stale(); return; }
        patch(mid, () => m);
        if (m.meta.status !== "running") savedDone(m);   // B12 / P1-7: every balance refetches after every turn
      } catch { if (live.current.poll === timer && ++failures >= 3) stale(); }
      finally { reading = false; }
    };
    const timer = window.setInterval(read, 900);
    const visible = () => { if (document.visibilityState === "visible") void read(); };
    document.addEventListener("visibilitychange", visible);
    live.current.dispose = () => document.removeEventListener("visibilitychange", visible);
    live.current.poll = timer;
    void read();
  }, [savedDone]);

  const attach = React.useCallback((t: number, mid: number) => {
    if (live.current.mid === mid && (live.current.poll || live.current.es)) return;
    stop(); live.current.mid = mid;
    patch(mid, (m) => ({ ...m, text: "", meta: { ...m.meta, events: [], status: "running" } }));   // the stream replays from the first event
    if (typeof EventSource === "undefined") return poll(t, mid);
    const es = new EventSource(`${A}/threads/${t}/messages/${mid}/stream`);
    live.current.es = es; let ended = false;
    const watch = (ms: number) => {
      window.clearTimeout(live.current.idle);
      live.current.idle = window.setTimeout(() => { if (live.current.es === es) poll(t, mid); }, ms);
    };
    watch(15000);
    let closeTimer: number | undefined;
    const closing = () => ended || closeTimer !== undefined;
    es.addEventListener("heartbeat", () => { if (!closing() && live.current.es === es) watch(15000); });
    // Batch bursts of tokens into one state update and layout pass per frame.
    let queued: Ev[] = [];
    let frame: number | undefined, backup: number | undefined;
    const cancelBatch = () => {
      if (frame !== undefined) window.cancelAnimationFrame(frame);
      window.clearTimeout(backup);
      frame = backup = undefined;
    };
    const flush = () => {
      cancelBatch();
      if (!queued.length || live.current.es !== es) return;
      const batch = queued; queued = [];
      patch(mid, m => batch.reduce(apply, m));
    };
    const request = generation.current;
    let syncing = false;
    const visible = async () => {
      if (live.current.es !== es) return;
      if (document.hidden) {
        if (queued.length && backup === undefined) backup = window.setTimeout(flush, 100);
        return;
      }
      if (document.visibilityState !== "visible") return;
      flush();
      if (closing() || syncing) return;
      syncing = true;
      try {
        const saved = await timeLimit(api<Msg>(A + "/threads/" + t + "/messages/" + mid), 10000, "Chat refresh timed out");
        // A running snapshot may lag the stream. Only a terminal snapshot supersedes it.
        if (closing() || request !== generation.current || live.current.es !== es || saved.meta.status === "running") return;
        patch(mid, m => ({ ...saved, text: saved.text || m.text }));
        savedDone(saved);
      } catch {
        if (!closing() && live.current.es === es) poll(t, mid);
      } finally { syncing = false; }
    };
    // Heartbeats prove connectivity, not delivery of the terminal event.
    const checkSaved = async () => {
      await visible();
      if (!closing() && live.current.es === es) safety = window.setTimeout(checkSaved, 3500);
    };
    let safety = window.setTimeout(checkSaved, 3500);
    document.addEventListener("visibilitychange", visible);
    live.current.dispose = () => {
      window.clearTimeout(safety);
      document.removeEventListener("visibilitychange", visible);
      window.clearTimeout(closeTimer);
      cancelBatch();
    };
    es.onmessage = (x) => {
      if (closing() || live.current.es !== es) return;
      let e: Ev; try { e = JSON.parse(x.data); } catch { return; }
      if (e.t === "done") window.clearTimeout(live.current.idle);
      else watch(15000);
      queued.push(e);
      if (e.t !== "delta") flush();
      else if (queued.length === 1) {
        if (document.hidden) backup = window.setTimeout(flush, 100);
        else frame = window.requestAnimationFrame(flush);
      }
      if (e.t !== "done") return;
      // Give the server a chance to finish its last write before closing.
      // A normal EOF during the grace period must not restart polling.
      es.onerror = () => es.close();
      closeTimer = window.setTimeout(() => {
        if (live.current.es !== es || request !== generation.current) { es.close(); return; }
        live.current.dispose?.();
        if (e.t === "done") {
          ended = true; es.close(); live.current = {}; onTurnDone(); if (!noteCreditEvent(e)) creditsChanged();   // P1-7: a charge refetches the shared balance
          // t936u (A): read the saved row once at the end; if it is somehow still running, keep polling it instead of showing an empty reply
          timeLimit(api<Msg>(`${A}/threads/${t}/messages/${mid}`), 10000, "Chat refresh timed out").then((m) => { if (request !== generation.current || live.current.mid) return; if (m.meta.status === "running") poll(t, mid, true); else patch(mid, (x) => ({ ...x, text: m.text || x.text, meta: { ...x.meta, ...m.meta } })); }).catch(() => { if (request === generation.current && !live.current.mid) poll(t, mid, true); });
        }
      }, 100);
    };
    es.onerror = () => { if (ended || live.current.es !== es) return; es.close(); poll(t, mid); };   // a buffering proxy or a dropped link: fall back to polling the saved state

  }, [poll, onTurnDone, savedDone]);

  const load = React.useCallback(async (t: number) => {
    setErr(null);
    const request = ++generation.current;
    try {
      const r = await api<{ id: number; messages: Msg[]; for_client?: string | null; client_removed?: boolean }>(`${A}/threads/${t}`);
      if (generation.current !== request) return;
      setScope({ thread: t, client: r.for_client || "" });
      if (r.client_removed) setErr("Client removed. Past messages are still available. Start a new chat for other work.");
      setMsgs(r.messages);
      const run = r.messages.find((m) => m.role === "assistant" && m.meta.status === "running");
      if (run) attach(t, run.id);
    } catch (e) { if (generation.current !== request) return; setMsgs([]); setErr(e instanceof ApiError && e.status === 404 ? "That chat isn't in your account." : ov("That chat didn't load. Give it a second and open it again.", "Couldn't open that chat. Try again in a moment.")); }
  }, [attach]);

  React.useEffect(() => {
    stop();
    const first = created.current;
    created.current = null;
    if (first && first.thread === id) {
      // The POST returned both ids. Keep the optimistic pair mounted and start exactly one stream.
      setScope({thread:id, client:first.client}); attach(id, first.mid);
    } else {
      setScope(null);
      if (id) { setMsgs(null); load(id); } else setMsgs([]);
    }
    return () => { generation.current++; stop(); };
  }, [id]);   // eslint-disable-line react-hooks/exhaustive-deps
  return { msgs, setMsgs, err, attach, load, scope, created, running: !!msgs?.some((m) => m.role === "assistant" && m.meta.status === "running") };
}

/* ---------- the screen ---------- */
export default function AgentScreen({ me, logout, can }: { me: Me; go: (k: string) => void; logout?: () => void; can?: (k: string) => boolean }) {
  const language = useChatLanguage();
  const [simple] = useSimpleLayout();   // t858u: one chat, a thin rail and one menu (lib/layout.ts); "Classic layout" in the menu brings the old chrome back
  const metered = !!me.tenant && !me.tenant.sample && me.features.includes("usage");   // the Shell's rule for the header pill
  const credits = useCredits(metered);
  const [hello, setHello] = React.useState<Hello | null>(null);
  const [threads, setThreads] = React.useState<ThreadRow[] | null>(null);
  const [cur, setCur] = React.useState<number | null>(tid);
  const [drawer, setDrawer] = React.useState(false);
  const drawerRef = React.useRef<HTMLDivElement>(null);
  useDialog(drawerRef, () => setDrawer(false), drawer);   // mobile chat drawer: Escape closes, Tab stays inside
  const [draft, setDraft] = React.useState(() => { try { const d = sessionStorage.getItem("agent_draft"); if (d) { sessionStorage.removeItem("agent_draft"); return d; } } catch { /* ignore */ } return ""; });
  const [sending, setSending] = React.useState(false);
  const [newClient, setNewClient] = React.useState(clientFromHash);   // P9 #15: "" = building for your own business
  const [note, setNote] = React.useState<string | null>(null);
  const activeChat = React.useRef(cur);
  React.useLayoutEffect(() => { activeChat.current = cur; }, [cur]);
  const retryKey = React.useRef<{ request: string; id: string } | null>(null);
  React.useEffect(() => { setNote(null); }, [cur]);
  const notice = note ? <div role="status" className="my-1 flex items-center gap-2 rounded-xl bg-muted px-3 py-1 text-[13px]">
    <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{note}</span>
    <button type="button" className="grid size-10 shrink-0 place-items-center rounded-full hover:bg-background" aria-label={language.t("Dismiss notice")}
      onClick={() => setNote(null)}><X size={16}/></button></div> : null;
  const [outCr, setOutCr] = React.useState<{ message?: string; button?: OutButton } | null>(null);   // F-002: 402 out_of_credits
  const [showLib, setShowLib] = React.useState(() => location.hash.startsWith("#/agent?lib"));
  const [panel, setPanel] = React.useState<AgentPanel>(() => panelFromHash(location.hash));   // sweep 15 Dec: Schedules / My assistants are real views
  const openPanel = (k: AgentPanel) => { setPanel(k); setShowLib(false); setShare(null); setDrawer(false); history.replaceState(null, "", `#/agent?${k}=1`); };
  const [share, setShare] = React.useState<string | null>(shareTok);
  const [q, setQ] = React.useState("");
  const [folder, setFolder] = React.useState("");
  const [folders, setFolders] = React.useState<{ name: string; threads: number }[]>([]);
  const [shareNote, setShareNote] = React.useState("");
  const [speakOn, setSpeakOn] = useSpeaker();
  const [handsFree, setHandsFree] = React.useState(false);
  const [edit, setEdit] = React.useState<Job | null>(null);
  const att = useAttachments(!!edit);
  const submitRef = React.useRef<(t: string) => void>(() => undefined);
  const mic = useMic(React.useCallback((t: string, auto: boolean) => { if (auto) submitRef.current(t); else setDraft((d) => (d.trim() ? `${d.trim()} ${t}` : t)); }, []));
  const mine = React.useRef(new Set<number>());   // turns started in this tab: only these get read aloud
  // P39: the member's own browser beside the chat (opened from its toggle, a "#/agent?browser=" notification link, or a sign-in request)
  const [browserOpen, setBrowserOpen] = React.useState(() => location.hash.includes("browser="));
  const browser = useBrowserSession(browserOpen);
  const progress = useTaskProgress(true, cur);   // a goal's live progress stays in the chat that started it
  React.useEffect(() => { const on = () => { if (location.hash.includes("browser=")) setBrowserOpen(true); }; addEventListener("hashchange", on); return () => removeEventListener("hashchange", on); }, []);
  const askedFor = React.useRef("");
  React.useEffect(() => { const b = browser.session; if (b?.state === "login_required" && askedFor.current !== b.id) { askedFor.current = b.id; setBrowserOpen(true); } }, [browser.session]);
  const neutralWs = React.useContext(NeutralContext);
  const brand = brandFor(neutralWs);   // platform chrome: always the product name (addendum section 1)
  const qRef = React.useRef({ q: "", folder: "" }); qRef.current = { q, folder };
  const listVersion = React.useRef(0);
  const selectedClient = React.useRef("");
  const refresh = React.useCallback(() => {
    const request = ++listVersion.current;
    const p = new URLSearchParams(); if (selectedClient.current) p.set("client_id", selectedClient.current); if (qRef.current.q.trim()) p.set("q", qRef.current.q.trim()); if (qRef.current.folder) p.set("project", qRef.current.folder);
    const load = async () => {
      const matches = new Map<number, ThreadRow>();
      if (p.has("q")) p.set("limit", "100");
      for (;;) {
        const page = await api<{ items: ThreadRow[]; next_offset?: number | null }>(A + "/threads?" + p);
        if (request !== listVersion.current) return;
        for (const row of page.items) matches.set(row.id, { ...row, title: visibleLabel(row.title ?? "") });
        setThreads(Array.from(matches.values()));
        if (!page.next_offset) return;
        p.set("offset", String(page.next_offset));
      }
    };
    load().catch(() => {
      if (request !== listVersion.current) return;
      setThreads(t => t ?? []);
      refreshFailed("Could not load all chats. Try the search again.");
    });
    api<{ items: { name: string; threads: number }[] }>(`${A}/projects`).then((r) => { if (request === listVersion.current) setFolders(r.items); }).catch(() => refreshFailed("Folders could not be loaded. Try reopening your chats."));
  }, []);
  React.useEffect(() => { const t = setTimeout(refresh, q ? 220 : 0); return () => clearTimeout(t); }, [q, folder, refresh]);
  // ui-search-fixes (2 Dec live check): the rail spinner kept spinning after a reply finished. The list's "running" comes from the server,
  // which can still say running for a moment after the turn's last event (the refresh fired by "done" raced it), and nothing refreshed
  // the list again. Now: the open chat's row follows this screen's own turn state, a second refresh follows each finished turn, and
  // while any other row says running the list is re-read every 4 seconds (for at most 10 minutes).
  const afterTurn = React.useCallback(() => { refresh(); window.setTimeout(refresh, 1500); }, [refresh]);
  const th = useThread(cur, afterTurn);
  const loadingClient = !!cur && th.scope?.thread !== cur;
  const forClient = cur ? (th.scope?.thread === cur ? th.scope.client : "") : newClient;
  React.useLayoutEffect(() => {
    if (selectedClient.current !== forClient) {
      selectedClient.current = forClient;
      setThreads([]);
      refresh();
    }
  }, [forClient, refresh]);
  const liveRow = React.useCallback((t: ThreadRow): ThreadRow => (t.id === cur && th.msgs ? { ...t, status: th.running ? "running" : "idle" } : t), [cur, th.msgs, th.running]);
  const otherRunning = !!threads?.some((t) => t.status === "running" && t.id !== cur);
  const pollUntil = React.useRef(0);
  React.useEffect(() => {
    if (!otherRunning) { pollUntil.current = 0; return; }
    if (!pollUntil.current) pollUntil.current = Date.now() + 10 * 60_000;
    if (Date.now() > pollUntil.current) return;
    const t = window.setTimeout(refresh, 4000); return () => window.clearTimeout(t);
  }, [otherRunning, threads, refresh]);
  React.useEffect(() => {
    // an approval card settled: pull the rewritten reply text (only the text; cards keep their own live state)
    const on = () => { if (!cur) return; api<{ messages: Msg[] }>(`${A}/threads/${cur}`).then((r) => { const byId = new Map(r.messages.map((m) => [m.id, m.text])); th.setMsgs((ms) => (ms ? ms.map((m) => (byId.has(m.id) && byId.get(m.id) ? { ...m, text: byId.get(m.id) as string } : m)) : ms)); }).catch(() => refreshFailed("The saved reply could not be refreshed. Reopen the chat to try again.")); };
    window.addEventListener("opai:ex-settled", on); return () => window.removeEventListener("opai:ex-settled", on);
  }, [cur]);   // eslint-disable-line react-hooks/exhaustive-deps
  const scroller = React.useRef<HTMLDivElement>(null);
  const pinned = React.useRef(true);
  const transcript = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => { api<Hello>(`${A}/hello`).then(setHello).catch(() => null); }, []);
  React.useEffect(() => { document.title = brand; }, [brand]);
  React.useEffect(() => { const on = (e: Event) => { const t = String((e as CustomEvent).detail ?? ""); if (location.hash !== "#/agent") location.hash = "#/agent"; setCur(null); setNewClient(""); setShowLib(false); setPanel(""); setDraft(t); }; addEventListener("agent:draft", on); return () => removeEventListener("agent:draft", on); }, []);
  React.useEffect(() => { const on = () => { if (location.hash.startsWith("#/agent")) { setCur(tid()); setNewClient(clientFromHash()); setShowLib(location.hash.startsWith("#/agent?lib")); setPanel(panelFromHash(location.hash)); setShare(shareTok()); } }; addEventListener("hashchange", on); return () => removeEventListener("hashchange", on); }, []);
  React.useEffect(() => { const el = scroller.current; if (!el) return; if (!cur || !th.msgs?.length) el.scrollTo({ top: 0 }); else if (pinned.current) el.scrollTo({ top: el.scrollHeight }); }, [th.msgs, cur]);

  React.useLayoutEffect(() => { att.clear(); setEdit(null); }, [cur, newClient, att.clear]);
  const open = (id: number | null) => { att.clear(); setEdit(null); setCur(id); if (!id) setNewClient(forClient); setTid(id); setDrawer(false); setNote(null); setShowLib(false); setPanel(""); setShare(null); pinned.current = true; };
  React.useEffect(() => { if (mic.msg && !mic.listening && !mic.busy) setHandsFree(false); }, [mic.msg,mic.listening,mic.busy]);
  const stopRun = () => { const r = th.msgs?.find((m) => m.role === "assistant" && m.meta.status === "running"); if (r && cur) api(`${A}/threads/${cur}/messages/${r.id}/stop`, {}).catch(() => setNote("Couldn’t confirm that the task stopped. Try Stop again.")); };
  const regen = async (mid: number) => {
    if (!cur || th.running || sending) return;
    setSending(true);
    try {
      const r = await api<{ message_id: number }>(`${A}/threads/${cur}/messages/${mid}/regenerate`, {}); const now = Date.now() / 1000;
      if (activeChat.current !== cur) return;
      th.setMsgs((ms) => [...(ms ?? []).map((m) => (m.id === mid ? { ...m, meta: { ...m.meta, superseded: true } } : m)), { id: r.message_id, role: "assistant", text: "", created: now, meta: { status: "running", events: [] } }]);
      mine.current.add(r.message_id); pinned.current = true; th.attach(cur, r.message_id);
    } catch { if (activeChat.current === cur) setNote("Couldn't redo this reply. Check the attachments and try again."); }
    finally { setSending(false); }
  };
  const shareCur = async () => {
    if (!cur) return;
    try { const r = await api<{ token: string }>(`${A}/threads/${cur}/share`, {}); try { await navigator.clipboard.writeText(shareUrl(r.token)); setShareNote("Read-only link copied. Only people signed in to this workspace can open it."); } catch { setShareNote("The read-only link was created, but copying failed. Check clipboard access."); } refresh(); }
    catch { setShareNote("Couldn't make a link. Try again."); }
    setTimeout(() => setShareNote(""), 4000);
  };
  const submit = async (text: string) => {
    const files = att.ready;
    const t = text.trim() || (edit && files.length ? "Edit this ad with my attachments." : "");
    if (th.running && isStop(t)) { stopRun(); setDraft(""); return; }   // E-04: a typed STOP always goes through, even mid-build
    else if (loadingClient || (!t && !files.length) || sending || th.running || att.blocked) return;
    // Import signed download links before a message can enter history. Ordinary pages stay in the text.
    const links = t.match(/https:\/\/[^\s<>"']+/gi)?.map(url => url.replace(/[).,;!]+$/, "")).filter(url =>
      /\.(?:mp4|mov|m4v|webm|mkv|png|jpe?g|webp|gif|heic|heif|avif|docx|pdf|txt|md|csv|srt|vtt)(?:[?#]|$)/i.test(url)
      || /https:\/\/(?:(?:drive|docs)\.google\.com\/(?:file|open|uc)|(?:www\.)?dropbox\.com\/(?:s|scl)\/)/i.test(url));
    if (links?.length && (edit || links.includes(t) || /\b(?:use|attach|add|cut|edit|make|create|replace|swap|insert|include|put|design|turn|import|watch|review|critique|describe|read|analyze|analyse|summarize|summarise)\b/i.test(t))) {
      if (att.addLinks([...new Set(links)])) {
        setDraft(links.includes(t) ? "" : links.reduce((value, url) => value.replace(url, "the attached file"), t));
        setNote("Attaching your files. Check the selection, then send.");
      }
      return;
    }
    setSending(true); setNote(null); pinned.current = true; stopSpeaking(); setShowLib(false);
    const now = Date.now() / 1000;
    const shown = t || (files.some((f) => f.video) ? "Review this video." : files.some((f) => f.kind === "recording" || f.kind === "transcript") ? "Review this call." : "Review this.");
    const umeta = files.length ? { attachments: files.map((f) => ({ id: f.id, name: f.name, kind: f.kind, words: f.words, label: f.label, ext: f.ext, video: f.video, secs: f.secs })) } : {};
    // hardening3: one id per send. If the server restarts mid-send, the same send goes again with the same id and the server returns
    // the first one, so a message is never posted twice and the member doesn't have to resend it.
    const attachments = files.map((f) => f.id);
    const request = JSON.stringify([cur, forClient, t, attachments, edit?.id]);
    // Keep the same id after an uncertain response. The server may have accepted the first send.
    const client_id = retryKey.current?.request === request ? retryKey.current.id : newClientId();
    retryKey.current = { request, id: client_id };
    const retryNotice = () => {
      if (activeChat.current === cur) setNote("Connection interrupted. Retrying this message…");
    };
    const body = { text: t, attachments, client_id, edit_job: edit?.id, reply_language: language.code, for_client: forClient || null };
    try {
      let id = cur, mid: number;
      if (!id) {
        const r = await sendOnce<{ id: number; message_id: number }>(`${A}/threads`, body, retryNotice); id = r.id; mid = r.message_id;
        if (activeChat.current !== cur) { refresh(); return; }
        th.setMsgs([{ id: mid - 1, role: "user", text: shown, created: now, meta: umeta }, { id: mid, role: "assistant", text: "", created: now, meta: { status: "running", events: [] } }]);
        th.created.current = {thread:id, mid, client:forClient}; setCur(id); setTid(id);
      } else {
        const r = await sendOnce<{ message_id: number }>(`${A}/threads/${id}/messages`, body, retryNotice); mid = r.message_id;
        if (activeChat.current !== cur) { refresh(); return; }
        th.setMsgs((ms) => [...(ms ?? []), { id: mid - 1, role: "user", text: shown, created: now, meta: umeta }, { id: mid, role: "assistant", text: "", created: now, meta: { status: "running", events: [] } }]);
      }
      retryKey.current = null; setNote(null); setOutCr(null); mine.current.add(mid);
      setDraft(current => current.trim() === t ? "" : current); att.clear(); setEdit(null); refresh();
      if (cur) th.attach(cur, mid);
    } catch (e) {
      if (activeChat.current !== cur) return;
      if (e instanceof ApiError && e.status >= 400 && e.status < 500 && e.status !== 409) retryKey.current = null;
      const oc = outOfCreditsBody(e);
      if (oc) { setOutCr(oc); setNote(null); return; }   // F-002: the out-of-credits card replaces the answer; the message stays in the box
      if (e instanceof ApiError && e.status === 409 && e.body && (e.body as { code?: string }).code === "confirm_cost") {   // live-fixes-3: the live-web cost dialog was cancelled or the credits don't cover it
        setNote((e.body as { short_text?: string }).short_text || "Not sent, and nothing was used. Your message is still in the box."); return;
      }
      setNote(e instanceof ApiError && e.status === 409 ? "Still finishing the last request. Give it a moment." : e instanceof ApiError && e.status === 400 && e.message ? e.message
        : e instanceof ApiError && (e.status === 0 || e.status >= 502) ? "We lost the connection. Your draft is safe. Try sending again."
        : "We couldn’t confirm delivery. Try sending again.");
      if (t) setDraft(current => current || t);
    } finally { setSending(false); }
  };
  submitRef.current = (x: string) => { void submit(x); };
  const regenRef = React.useRef(regen);
  regenRef.current = regen;
  const reply = React.useCallback((text: string) => submitRef.current(text), []);
  const redo = React.useCallback((id: number) => regenRef.current(id), []);
  // one front door: the top ask bar, Home's hero and the old #/ask route all land here with ?ask=<text>
  React.useEffect(() => {
    const take = () => {
      if (!location.hash.startsWith("#/agent")) return;
      const a = new URLSearchParams(location.hash.split("?")[1] ?? "").get("ask");
      if (!a) return;
      history.replaceState(null, "", "#/agent"); setCur(null); setShowLib(false); setPanel("");
      if (takeAsk(a)) setTimeout(() => submitRef.current(a), 0);   // started by a click in this app: send it
      else setDraft(a);                                            // arrived in a link: show it, the member decides whether to send
    };
    take(); addEventListener("hashchange", take); return () => removeEventListener("hashchange", take);
  }, []);
  // read finished replies aloud (speaker on, or conversation mode), then listen again in conversation mode
  const last = th.msgs?.[th.msgs.length - 1];
  React.useEffect(() => {
    if (!last || last.role !== "assistant" || last.meta.status === "running" || !mine.current.has(last.id)) return;
    mine.current.delete(last.id);
    if (!(speakOn || handsFree)) return;
    speak(last.text, () => { if (handsFree) mic.start(true); }, !!speech.playback);
  }, [last?.id, last?.meta.status]);   // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => { if (!handsFree) return; setSpeakOn(true); }, [handsFree]);   // eslint-disable-line react-hooks/exhaustive-deps
  const busyAll = sending || th.running || loadingClient;
  // The chat mic uses the chat transcription endpoint. Call sessions have a separate speech worker.
  const [speech, setSpeech] = React.useState<{ transcription?: boolean; playback?: boolean }>({});
  React.useEffect(() => {
    let mounted = true;
    api<typeof speech>(`${A}/voice`).then(v => { if (mounted) setSpeech(v); }, () => {});
    return () => { mounted = false; };
  }, []);
  React.useEffect(() => {
    return () => { mic.stop(true); stopSpeaking(); };
  }, [forClient, mic.stop]);
  // P9 #15: "For: me / <client>". Builds in this chat use the chosen client's offer and audience (My clients); "" = your own business.
  const [myClients, setMyClients] = React.useState<{ id: string; name: string }[]>([]);
  React.useEffect(() => {
    let seq = 0;
    const refreshClients = () => {
      const current = ++seq;
      api<{ clients: { id: string; name: string }[] }>(`${ASK_API}/clients`).then((r) => {
        if (seq === current) setMyClients(r.clients || []);
      }, () => undefined);
    };
    refreshClients();
    window.addEventListener("profile-saved", refreshClients);
    return () => { seq++; window.removeEventListener("profile-saved", refreshClients); };
  }, []);
  React.useEffect(() => {
    const select = (e: Event) => {
      if (!cur || busyAll) { setNote("Finish the current reply before starting an edit."); return; }
      setEdit((e as CustomEvent<Job>).detail);
      setNote(null);
      document.querySelector<HTMLTextAreaElement>("textarea.ask-input")?.focus();
    };
    window.addEventListener("opai:edit-ad", select);
    return () => window.removeEventListener("opai:edit-ad", select);
  }, [cur, busyAll]);
  const tools = (
    <>
      {/* Draft files for the next question while the last reply streams. Submission stays locked. */}
      <AttachButton att={att} disabled={sending || loadingClient} />
      <LinkAttachment key={JSON.stringify([cur, forClient])} att={att} disabled={sending || loadingClient} />
      {mic.msg && <span role="alert" className="text-xs text-warn">{mic.msg}</span>}
      {mic.listening && <span role="status" className="text-xs text-signal">● Listening</span>}
      {speech.transcription && mic.state !== "unsupported"
        ? <MicButton mic={mic} handsFree={handsFree} setHandsFree={setHandsFree} disabled={busyAll} />
        : <BrowserDictation key={JSON.stringify([cur, forClient])} disabled={busyAll}
            append={text => setDraft(value => value.trim() ? `${value.trimEnd()} ${text}` : text)} />}
    </>
  );
  const composerFor = (big?: boolean) => (
    <Composer value={draft} set={(value) => { setDraft(value); if (!sending) setNote(null); }} onSend={() => submit(draft)} busy={busyAll || att.blocked || !!(edit && !att.ready.length)} onStop={th.running ? stopRun : undefined} autoFocus={big && typeof matchMedia !== "undefined" && matchMedia("(min-width: 768px)").matches} big={big} tools={tools} top={<>
      {(myClients.length > 0 || !!forClient) && (
        <select aria-label="Who this chat is for" title="Who this chat is for" value={forClient} onChange={(e) => {
          // Never carry another client's transcript or pending questions into a new brief.
          const selected = e.target.value;
          if (cur) open(null);
          setNewClient(selected);
          history.replaceState(null, "", selected ? `#/agent?client=${encodeURIComponent(selected)}` : "#/agent");
        }} disabled={busyAll}
          className="mx-3 mt-3 h-10 w-[calc(100%-1.5rem)] sm:w-auto sm:max-w-[calc(100%-1.5rem)] truncate rounded-full border bg-transparent px-2 text-[12px] text-muted-foreground">
          <option value="">Your business</option>
          {forClient && !myClients.some((c) => c.id === forClient) && <option value={forClient}>Selected client</option>}
          {myClients.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
      )}
      {edit && <div className="mx-3 mt-3 flex items-center gap-2 rounded-xl border border-border bg-background p-2 text-xs">
        {edit.kind === "image" && <img className="size-12 rounded object-cover" src={edit.url} alt="" />}
        <div className="min-w-0 flex-1"><span className="block truncate font-medium">Editing {edit.copy?.headline || (edit.kind === "video" ? "your video ad" : "your image ad")}</span>
          <span className="text-muted-foreground">Attach your photo, clip or brief. The original stays saved.</span></div>
        <button type="button" disabled={sending} className="p-2 underline" onClick={() => setEdit(null)}>Cancel</button>
      </div>}
      <AttachChips att={att} /></>}
      canEmpty={att.ready.length > 0 && !att.busy} onFiles={(f) => { if (!sending && !loadingClient) att.add(f); else setNote("Wait for the chat to finish loading, then attach your file."); }} status={att.busy ? "Preparing files…" : att.blocked ? "Check your attachments before sending." : mic.listening ? (handsFree ? "Listening… just talk, I'll send when you pause" : "Listening… tap the square to finish") : mic.busy ? "Turning your voice into text…" : (mic.msg ? undefined : (metered && credits.credits?.chat_max ? language.code && language.code!=="en" && !(credits.credits.web_max && credits.credits.web_max>credits.credits.chat_max) ?
        language.t("Up to % credits per reply. Clarifications, pause and stop are free.").replace("%",String(credits.credits.chat_max)) : `Up to ${credits.credits.chat_max} credits per reply${credits.credits.web_max && credits.credits.web_max > credits.credits.chat_max ? `, ${credits.credits.web_max} with web search (I ask first)` : ""}. Clarifications, pause and stop are free.` : undefined))} />
  );
  const empty = !cur || (th.msgs !== null && th.msgs.length === 0 && !th.err);
  React.useLayoutEffect(() => {
    const viewport = scroller.current, body = transcript.current;
    if (!viewport || !body || typeof ResizeObserver === "undefined") return;
    // Media metadata and a growing composer can change layout after a reply
    // settles. Only follow it if the member was already at the bottom.
    const resize = new ResizeObserver(() => {
      if (pinned.current) viewport.scrollTop = viewport.scrollHeight;
    });
    resize.observe(viewport);
    resize.observe(body);
    return () => resize.disconnect();
  }, [cur, empty, share, showLib, panel]);

  const rail = (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex items-center gap-3 px-5 pt-6 pb-5">
        <BrandMark size={30} />
        <div className="min-w-0 flex-1"><p className="truncate text-[15px] font-semibold tracking-[-0.02em]">{brand}</p><p className="text-[11.5px] text-sidebar-muted">AI assistant · drafts only</p></div>
        <button className="rounded-md p-1.5 text-sidebar-muted hover:bg-sidebar-hover lg:hidden" onClick={() => setDrawer(false)} aria-label="Close menu"><X size={18} /></button>
      </div>
      <div className="px-3">
        <button onClick={() => open(null)} className="group flex w-full items-center gap-2.5 rounded-[10px] border border-sidebar-border bg-white/[0.03] px-3 py-2.5 text-[13.5px] font-medium transition hover:border-white/20 hover:bg-white/[0.06]">
          <MessageSquarePlus size={16} className="text-signal" /> {language.t("New chat")} <span className="ml-auto text-[11px] text-sidebar-muted opacity-0 transition group-hover:opacity-100">Start fresh</span>
        </button>
      </div>
      <ChatFilters q={q} setQ={setQ} folder={folder} setFolder={setFolder} folders={folders} reload={refresh} />
      <ChatList threads={threads} heading={q ? "Results (" + (threads?.length ?? 0) + ")" : folder || "Chats"} onChanged={refresh}
        emptyText={q ? `No chats match “${q}”.` : folder ? "Nothing in this folder yet. Use a chat's ⋯ menu to move it here." : "Your chats show up here. Each one keeps its work, so you can come back and say \"make it punchier\"."}
        renderItem={(t) => <ThreadItem t={liveRow(t)} active={t.id === cur} ago={ago(t.updated)} onOpen={() => open(t.id)} onChanged={title => { if (title) setThreads(rows => rows?.map(row => row.id === t.id ? {...row,title} : row) ?? null); refresh(); }} onDeleted={() => { if (t.id === cur) open(null); refresh(); }} folders={folders.map((f) => f.name)} />} />
      <div className="grid gap-px border-t border-sidebar-border px-3 py-3">
        <a href="#/start" className="flex items-center gap-2.5 rounded-[8px] px-3 py-2 text-[13px] text-sidebar-foreground/85 hover:bg-white/[0.05]"><LayoutGrid size={15} className="text-sidebar-muted" /> Quick start <ChevronRight size={14} className="ml-auto text-sidebar-muted" /></a>
        <button onClick={() => { setShowLib(true); setPanel(""); setDrawer(false); history.replaceState(null, "", "#/agent?lib=1"); }} className={cn("flex items-center gap-2.5 rounded-[8px] px-3 py-2 text-left text-[13px] text-sidebar-foreground/85 hover:bg-white/[0.05]", showLib && "bg-sidebar-hover")}><Library size={15} className="text-sidebar-muted" /> Everything I've made</button>
        <button data-testid="open-schedules" onClick={() => openPanel("sched")} className="flex items-center gap-2.5 rounded-[8px] px-3 py-2 text-left text-[13px] text-sidebar-foreground/85 hover:bg-white/[0.05]"><Gauge size={15} className="text-sidebar-muted" /> Schedules &amp; reports</button>
        <button data-testid="open-assistants" onClick={() => openPanel("asst")} className="flex items-center gap-2.5 rounded-[8px] px-3 py-2 text-left text-[13px] text-sidebar-foreground/85 hover:bg-white/[0.05]"><Bot size={15} className="text-sidebar-muted" /> My assistants</button>
        <a href="#/help" onClick={() => setDrawer(false)} className="flex items-center gap-2.5 rounded-[8px] px-3 py-2 text-left text-[13px] text-sidebar-foreground/85 hover:bg-white/[0.05]"><LifeBuoy size={15} className="text-sidebar-muted" /> Help &amp; guides</a>
        <a href="#/settings" className="flex items-center gap-2.5 rounded-[8px] px-3 py-2 text-[13px] text-sidebar-foreground/85 hover:bg-white/[0.05]"><Settings2 size={15} className="text-sidebar-muted" /> Settings</a>
        <ChatLanguage />
        <button type="button" onClick={() => setSimple(true)} className="flex items-center gap-2.5 rounded-[8px] px-3 py-2 text-left text-[13px] text-sidebar-foreground/85 hover:bg-white/[0.05]"><Sparkles size={15} className="text-sidebar-muted" /> Simple layout</button>
        <div className="mt-2 flex items-center gap-2.5 rounded-[8px] px-3 py-2">
          <span className="grid size-7 place-items-center rounded-full bg-white/[0.08] text-[12px] font-medium">{(me.user.display || me.user.username).slice(0, 1).toUpperCase()}</span>
          <span className="min-w-0 flex-1 truncate text-[12.5px] text-sidebar-foreground/85">{me.user.display || me.user.username}</span>
          {logout && <button onClick={logout} className="rounded p-1 text-sidebar-muted hover:text-sidebar-foreground" aria-label="Sign out" title="Sign out"><LogOut size={14} /></button>}
        </div>
      </div>
    </div>
  );

  // QA audit D13: a menu row never sends a message for the member. It opens a new chat with the words in the box; they press send.
  const askFromMenu = (t: string) => { open(null); setQ(""); setFolder(""); setDraft(t); };
  const simpleRail = (
    <div className="flex h-full min-h-0 flex-col" data-testid="simple-rail">
      <div className="flex items-center gap-2.5 px-4 pt-5 pb-4">
        <BrandMark size={26} />
        <p className="min-w-0 flex-1 truncate text-[15px] font-semibold tracking-[-0.02em]">{brand}</p>
        <button className="rounded-md p-1.5 text-muted-foreground hover:bg-muted lg:hidden" onClick={() => setDrawer(false)} aria-label="Close menu"><X size={18} /></button>
      </div>
      <div className="grid gap-1 px-3">
        <ScreenSearch can={can ?? (() => true)} wide />{/* launch 11 Dec: Settings, Connections and every screen, one search away */}
        <button onClick={() => open(null)} className="flex w-full items-center gap-2.5 rounded-[10px] px-3 py-2.5 text-[13.5px] font-medium hover:bg-muted">
          <MessageSquarePlus size={16} className="text-signal" /> {language.t("New chat")}
        </button>
        <label className="flex items-center gap-2.5 rounded-[10px] px-3 py-2 text-[13.5px] text-muted-foreground focus-within:bg-muted hover:bg-muted">
          <Search size={15} aria-hidden /><input value={q} onChange={(e) => setQ(e.target.value)} placeholder={language.t("Search chats")} aria-label={language.t("Search chats")} className="min-w-0 flex-1 bg-transparent text-foreground outline-none placeholder:text-muted-foreground" />
        </label>
      </div>
      <ChatList threads={threads} heading={q ? "Results (" + (threads?.length ?? 0) + ")" : language.t("Recent")} onChanged={refresh}
        emptyText={q ? `No chats match “${q}”.` : "Your chats show up here."}
        renderItem={(t) => <ThreadItem t={liveRow(t)} active={t.id === cur} ago={ago(t.updated)} onOpen={() => open(t.id)} onChanged={title => { if (title) setThreads(rows => rows?.map(row => row.id === t.id ? {...row,title} : row) ?? null); refresh(); }} onDeleted={() => { if (t.id === cur) open(null); refresh(); }} folders={folders.map((f) => f.name)} />} />
      <div className="shrink-0 border-t border-border px-2 py-2">{/* hotfix: always visible at the bottom of the rail; only the chat list above scrolls */}
        <ChatLanguage />
        <SimpleMenu can={can ?? (() => true)} videoCall={videoCallOk(me)} name={me.user.display || me.user.username} onLogout={logout} speak={{ on: speakOn, set: setSpeakOn }}
          onLibrary={() => { setShowLib(true); setPanel(""); setDrawer(false); history.replaceState(null, "", "#/agent?lib=1"); }}
          onSchedules={() => openPanel("sched")} onAssistants={() => openPanel("asst")} />
      </div>
    </div>
  );
  const side = simple ? simpleRail : rail;
  const asideCls = simple ? "rail-light border-r border-border bg-sidebar text-sidebar-foreground" : "dark-surface bg-sidebar text-sidebar-foreground";

  return (
    <MemoryClient.Provider value={loadingClient ? null : forClient}>
    <div className={cn("h-dvh overflow-hidden overscroll-none bg-background lg:grid lg:grid-rows-[minmax(0,1fr)]", browserOpen ? "lg:grid-cols-[272px_minmax(0,1fr)_minmax(380px,42%)]" : "lg:grid-cols-[272px_minmax(0,1fr)]")}>
      <aside className={cn(asideCls, "hidden min-h-0 overflow-hidden lg:block lg:h-dvh")}>{side}</aside>
      {drawer && <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal aria-label="Chats" ref={drawerRef} tabIndex={-1}>
        <button type="button" aria-label="Close chats" className="absolute inset-0 h-full w-full cursor-default bg-black/45 backdrop-blur-[2px]" onClick={() => setDrawer(false)} />
        <aside className={cn(asideCls, "relative h-full w-[86%] max-w-[320px] shadow-2xl")}>{side}</aside></div>}

      <main id="main" className="flex h-dvh min-h-0 min-w-0 flex-col">
        <header className={cn("relative z-30 flex h-14 shrink-0 items-center gap-1 bg-background/85 px-2 sm:gap-3 sm:px-4 backdrop-blur lg:px-8", !simple && "border-b border-border/70")}>
          <button className="-ml-1 rounded-md p-1.5 hover:bg-muted lg:hidden" onClick={() => setDrawer(true)} aria-label="Open chats"><Menu size={19} /></button>
          <p className="min-w-0 flex-1 truncate text-[13.5px] font-medium">{share ? "Shared chat" : showLib ? language.t("Everything I've made") : panel === "sched" ? "Schedules and reports" : panel === "asst" ? "My assistants" : cur ? threads?.find((t) => t.id === cur)?.title ?? "Chat" : <span className="text-muted-foreground">{language.t("New chat")}</span>}</p>
{!simple && <span className="hidden items-center gap-1.5 rounded-full border border-border bg-card px-2.5 py-1 text-[11.5px] text-muted-foreground sm:inline-flex" title={AI_LINE}><ShieldCheck size={13} className="text-ok" /> Drafts only · nothing is sent</span>}
          {shareNote && <span className="hidden max-w-[320px] truncate text-[11.5px] text-ok md:inline" role="status">{shareNote}</span>}
          {cur && !showLib && !panel && !share && <button onClick={shareCur} className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[12.5px] text-muted-foreground hover:bg-muted hover:text-foreground" title="Copy a read-only link for people in this workspace"><ExternalLink size={14} /> <span className="hidden sm:inline">Share</span></button>}
          {(!simple || browserOpen || !!browser.session) && <BrowserToggle session={browser.session} open={browserOpen} onToggle={() => setBrowserOpen((o) => !o)} />}
          <QuickTheme />
          {metered && <CreditsChip credits={credits.credits} onOpen={() => { location.hash = "#/credits"; }} />}{/* P1-7 (A20): the same pill as every other page */}
          {simple && <SimpleMenu can={can ?? (() => true)} videoCall={videoCallOk(me)} name={me.user.display || me.user.username} onLogout={logout} place="down" className="w-auto"
            onLibrary={() => { setShowLib(true); setPanel(""); history.replaceState(null, "", "#/agent?lib=1"); }}
            onSchedules={() => openPanel("sched")} onAssistants={() => openPanel("asst")} />}{/* hotfix: the same menu from the top bar, next to Browser and credits */}
          {!simple && <><NotificationBell />
          <SpeakerToggle on={speakOn} set={setSpeakOn} />
          <a href="#/start" aria-label="Quick start" className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-[12.5px] text-muted-foreground hover:bg-muted hover:text-foreground"><LayoutGrid size={14} aria-hidden /> <span className="hidden sm:inline">Quick start</span></a></>}
        </header>

        <div ref={scroller} onScroll={(e) => { const el = e.currentTarget; pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 140; }} className="min-h-0 flex-1 overflow-y-auto">
          {empty && !share && !showLib && !panel && <div className="px-4 has-[div]:pt-3"><SetupReminder /></div>}
          {share ? <SharedView tok={share} Md={Md} /> : showLib ? <LibraryView open={open} />
            // the chat can also rename and delete: "Manage in chat" puts the words in the box, the member sends (QA audit D13)
            : panel === "sched" ? <SchedulesView open={open} onAsk={askFromMenu} onManage={() => { open(null); setDraft("Show my schedules"); }} />
            : panel === "asst" ? <AssistantsView onAsk={askFromMenu} onManage={() => { open(null); setDraft("Show my assistants"); }} /> : empty ? (
            <>{progress.tasks.length > 0 && <div className="mx-auto w-full max-w-[780px] px-4 pt-4 sm:px-6"><TaskProgressFeed progress={progress} onOpenComputer={() => setBrowserOpen(true)} /></div>}
            <Welcome simple={simple} hello={hello} brand={brand} onPick={(t) => (t.endsWith(": ") || /^@[^ ]+(?: [^ ]+)? $/.test(t) || t.endsWith("\u00a0") ? setDraft(t.replace(/\u00a0$/, " ")) : submit(t))} composer={composerFor(true)} note={notice} outCr={outCr} /></>
          ) : (
            <div ref={transcript} className="mx-auto w-full max-w-[780px] px-4 pt-8 pb-10 sm:px-6">
              {th.err && <div role="alert" className="flex flex-wrap items-center gap-3 rounded-xl border border-border bg-card px-4 py-3 text-[13.5px]">
                <p className="min-w-0 flex-auto">{th.err}</p>
                <button type="button" className="underline" onClick={() => cur && th.load(cur)}>{language.t("Try again")}</button>
                <button type="button" className="underline" onClick={() => open(null)}>New chat</button></div>}
              {th.msgs === null ? <div className="grid gap-4"><div className="ml-auto h-10 w-1/2 animate-pulse rounded-2xl bg-muted" /><div className="h-28 animate-pulse rounded-2xl bg-muted" /></div> :
                th.msgs.filter((m) => !m.meta.superseded).map((m, i, all) => m.role === "user" ? <SavedUserMessage key={m.id} m={m} /> : <SavedReply key={m.id} m={m} planReady={m.meta.events?.some(e => e.kind === "scaling_form") && all.slice(i + 1).some(x => x.meta.events?.some(e => e.kind === "scaling_plan"))} brand={brand} onReply={reply} busy={th.running || sending} last={i === all.length - 1} tid={cur} onRedo={redo} />)}
              <TaskProgressFeed progress={progress} onOpenComputer={() => setBrowserOpen(true)} />
            </div>
          )}
        </div>

        {!empty && !showLib && !panel && !share && (
          <div className="shrink-0 bg-background px-4 pt-2 pb-4 sm:px-6">
            <div className="mx-auto w-full max-w-[780px]">
              {outCr && <OutOfCredits className="mb-2" message={outCr.message} button={outCr.button} />}
              {notice}
              {composerFor(false)}
              <p className="mt-2 text-center text-[11px] text-muted-foreground">{AI_LINE} Outreach is drafted into your approval queue; nothing is sent.</p>
            </div>
          </div>
        )}
      </main>
      <BrowserPane open={browserOpen} onClose={() => setBrowserOpen(false)} bs={browser} />
    </div>
    </MemoryClient.Provider>
  );
}

function Welcome({ hello, brand, onPick, composer, note, outCr, simple }: { hello: Hello | null; brand: string; onPick: (t: string) => void; composer: React.ReactNode; note: React.ReactNode; outCr: { message?: string; button?: OutButton } | null; simple?: boolean }) {
  const {code,t} = useChatLanguage();
  const p = hello?.profile ?? {};
  const bits = [p.business_name && String(p.business_name).replace(/\s*\(DEMO\)$/, ""), p.niche, p.offer, p.price && amount(Number(p.price)), p.tone && `${p.tone} tone`].filter(Boolean) as string[];
  const hour = new Date().getHours();
  const hi = hour < 5 ? "Hello" : hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";   // F-30: the browser's own timezone
  if (simple) return (   // t858u: the whole home screen is one question and one box, like a plain chat app
    <div className="mx-auto flex min-h-full w-full max-w-[720px] flex-col justify-center px-4 py-10 sm:px-6" data-testid="simple-home">
      <div className="page-enter">
        <div className="flex justify-center"><span className="rounded-[14px] p-1.5 ring-1 ring-border"><span className="block rounded-[11px] p-1 ring-1 ring-[color-mix(in_oklab,var(--signal)_35%,transparent)]"><BrandMark size={36} /></span></span></div>
        <h1 className="font-display mt-6 text-center text-[28px] leading-[1.12] sm:text-[36px]" lang={code||"en"} dir="auto">{code && code!=="en" ? t("What can I help with?") : <>{hi}. <span className="text-muted-foreground">What can I help with?</span></>}</h1>
        <div className="mt-8">{composer}</div>
        {outCr && <OutOfCredits className="mt-2" message={outCr.message} button={outCr.button} />}
        {note}
        {hello && <HomeMomentum onPick={onPick} />}
        <div className="mt-4 flex flex-wrap justify-center gap-2">
          {STARTERS.filter((s) => SIMPLE_STARTERS.includes(s.title)).map((s) => (
            <button key={s.title} type="button" data-testid={s.title === "Replicate a winning ad" ? "replicate-winning-ad" : undefined} onClick={() => onPick(s.text)} title={s.hint} className="inline-flex items-center gap-2 rounded-full border border-border bg-card px-3.5 py-2 text-[13px] text-foreground/85 transition hover:border-foreground/25 hover:text-foreground">
              <s.icon size={14} className="text-muted-foreground" aria-hidden /> {t(s.title)}
            </button>
          ))}
        </div>
        {bits.length > 0
          ? <p className="mt-5 text-center text-[12px] text-muted-foreground">Personalised to <span className="text-foreground/80">{bits.join(" · ")}</span> · <a href="#/settings" className="tap-pad underline decoration-rule underline-offset-2 hover:text-foreground">Edit</a> · <a href="#/deliverables" className="tap-pad underline decoration-rule underline-offset-2 hover:text-foreground">See your work</a></p>
          : hello && <p className="mt-5 text-center text-[12.5px] text-muted-foreground"><span className="font-medium text-foreground">First win in 10 minutes.</span> <button type="button" className="underline decoration-rule underline-offset-2 hover:text-foreground" onClick={() => onPick("My business: I sell \u00a0")}>Tell me what you sell</button> and I'll write a post, three hooks and a DM opener. Uses at most 30 credits.</p>}
        <p className="mt-10 text-center text-[11px] leading-[1.5] text-muted-foreground">{AI_LINE} Anything going out waits for your OK.</p>
      </div>
    </div>
  );
  return (
    <div className="mx-auto flex min-h-full w-full max-w-[760px] flex-col justify-center px-4 py-10 sm:px-6">
      <div className="page-enter">
        <p className="flex items-center gap-2 text-[11.5px] font-medium tracking-[0.14em] text-muted-foreground uppercase"><Sparkles size={13} className="text-signal" /> {brand}</p>
        <h1 className="font-display mt-4 text-[34px] leading-[1.06] sm:text-[44px]">{hi}.<br /><span className="text-muted-foreground">{ov("What are we fixing today?", "What are we building?")}</span></h1>
        <p className="mt-5 max-w-[560px] text-[15px] leading-[1.6] text-muted-foreground">{ov("Tell me the finished thing you want. I pick the tools, show you every step and hand it back right here. Then tell me what to change. Simple.", "Ask for the finished thing. I pick the right tools, show you each step, and hand back the deck, script, emails or review right here. Then just tell me what to change.")}</p>
        <div className="mt-8">{composer}</div>
        {outCr && <OutOfCredits className="mt-2" message={outCr.message} button={outCr.button} />}
        {note}
        {bits.length > 0 && (
          <p className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1 text-[12px] text-muted-foreground">
            <span className="inline-flex items-center gap-1.5"><Target size={13} className="text-signal" /> Personalised to</span>
            <span className="text-foreground/80">{bits.join(" · ")}</span>
            <a href="#/settings" className="tap-pad underline decoration-rule underline-offset-2 hover:text-foreground">Edit</a>
          </p>
        )}
        {hello && !(p.business_name && p.offer) && <QuickWin onPick={onPick} />}
        {hello && <HomeMomentum onPick={onPick} />}
        <Checklist onPick={onPick} />
        <AssistantChips onPick={onPick} />
        <ScalingWelcome onPick={onPick} />
        <div className="mt-3 grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
          {STARTERS.filter((s) => !s.owner || hello?.owner_tools).map((s) => (
            <button key={s.title} onClick={() => onPick(s.text)} className="group flex items-start gap-3 rounded-[14px] border border-border bg-card px-4 py-3.5 text-left transition hover:-translate-y-px hover:border-foreground/25 hover:shadow-[0_8px_24px_rgba(23,22,15,0.06)]">
              <span className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-[9px] bg-primary-soft text-foreground/80 transition group-hover:bg-signal group-hover:text-[var(--signal-foreground,white)]"><s.icon size={16} /></span>
              <span className="min-w-0"><span className="block text-[13.5px] font-medium">{s.title}</span><span className="block text-[12px] leading-[1.45] text-muted-foreground">{s.hint}</span></span>
            </button>
          ))}
        </div>
        <p className="mt-10 text-[11.5px] leading-[1.5] text-muted-foreground">{AI_LINE} {ov("No made-up results, ever. Anything going out waits in your approval queue until you say go.", "It never claims results it can't show, and anything outgoing waits in your approval queue.")}</p>
      </div>
    </div>
  );
}

/* First five minutes: three plain fields -> profile saved + a post, hooks and a DM opener written in one go. */
function QuickWin({ onPick }: { onPick: (t: string) => void }) {
  const [f, setF] = React.useState({ offer: "", who: "", price: "", name: "" });
  const ok = f.offer.trim().length > 3 && f.who.trim().length > 2;
  const go = () => { if (!ok) return; const pr = f.price.trim(); onPick(`My business: ${f.name.trim() ? `${f.name.trim()}. ` : ""}I sell ${f.offer.trim()} to ${f.who.trim()}${pr ? ` at ${hasSymbol(pr) ? pr : example(pr)}` : ""}. Save that as my business profile and give me my first win.`); };
  const inp = "h-10 w-full rounded-[10px] border border-border bg-background px-3 text-[13.5px] outline-none focus:border-foreground/40";
  return (
    <form onSubmit={(e) => { e.preventDefault(); go(); }} className="mt-6 rounded-[18px] border border-signal/30 bg-card p-4 sm:p-5" aria-label="Get your first win">
      <p className="text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase">Your first win · 60 seconds</p>
      <p className="mt-1 text-[15px] font-medium">Tell me what you sell. I'll save it and write your first post, three hooks and a DM opener right now.</p>
      <div className="mt-3 grid gap-2 sm:grid-cols-2">
        <label className="text-[12px] text-muted-foreground">What you sell<input className={inp} value={f.offer} onChange={(e) => setF({ ...f, offer: e.target.value })} placeholder="6-week fat loss coaching" /></label>
        <label className="text-[12px] text-muted-foreground">Who it's for<input className={inp} value={f.who} onChange={(e) => setF({ ...f, who: e.target.value })} placeholder="busy dads 35-50" /></label>
        <label className="text-[12px] text-muted-foreground">Price (optional)<input className={inp} inputMode="decimal" value={f.price} onChange={(e) => setF({ ...f, price: e.target.value })} placeholder={example("497")} /></label>
        <label className="text-[12px] text-muted-foreground">Business name (optional)<input className={inp} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Dad Fit" /></label>
      </div>
      <button type="submit" disabled={!ok} className="mt-3 h-10 w-full rounded-full bg-foreground px-5 text-[13.5px] font-medium text-background transition disabled:opacity-40 sm:w-auto">Save it and give me my first win →</button>
    </form>
  );
}

/* E-04: the opt-out words the server honours with "Stopped." at 0 credits (operator_ai/optout.py) */
const STOP_RX = /^\s*(?:stop(?: all| it| now)?|unsubscribe|unsub|opt[ -]?out|end|quit|cancel)\s*[.!]*\s*$/i;
const isStop = (t: string) => STOP_RX.test(t || "");

function Composer({ value, set, onSend, onStop, busy, autoFocus, big, tools, top, canEmpty, onFiles, status }: { value: string; set: (s: string) => void; onSend: () => void; onStop?: () => void; busy: boolean; autoFocus?: boolean; big?: boolean; tools?: React.ReactNode; top?: React.ReactNode; canEmpty?: boolean; onFiles?: (f: File[]) => void; status?: string | null }) {
  const {code,t} = useChatLanguage();
  const ref = React.useRef<HTMLTextAreaElement>(null);
  const [drag, setDrag] = React.useState(false);
  React.useLayoutEffect(() => { const el = ref.current; if (!el) return; el.style.height = "0px"; el.style.height = `${Math.min(el.scrollHeight, 260)}px`; }, [value]);
  const can = (!!value.trim() || !!canEmpty) && (!busy || isStop(value));   // E-04: STOP can be sent while a build runs
  return (
    <form onSubmit={(e) => { e.preventDefault(); if (can) onSend(); }}
      onDragOver={(e) => { if (onFiles && e.dataTransfer.types.includes("Files")) { e.preventDefault(); setDrag(true); } }} onDragLeave={() => setDrag(false)}
      onDrop={(e) => { if (!onFiles) return; e.preventDefault(); setDrag(false); if (e.dataTransfer.files.length) onFiles(Array.from(e.dataTransfer.files)); }}
      className={cn("rounded-[20px] border bg-card shadow-[0_1px_0_rgba(23,22,15,0.03),0_12px_40px_rgba(23,22,15,0.06)] transition focus-within:border-foreground/30 focus-within:shadow-[0_1px_0_rgba(23,22,15,0.03),0_16px_48px_rgba(23,22,15,0.09)]", drag ? "border-signal ring-2 ring-signal/20" : "border-border")}>
      {top}
      <textarea ref={ref} value={value} autoFocus={autoFocus} rows={1} dir={code==="ar"&&!value?"rtl":"auto"} aria-label={t("Message")}
        onChange={(e) => set(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); if (can) onSend(); } }}
        onPaste={(e) => { const f = Array.from(e.clipboardData.files ?? []); if (f.length && onFiles) { e.preventDefault(); onFiles(f); const pasted = e.clipboardData.getData("text/plain");
          if (pasted) set(value.slice(0, e.currentTarget.selectionStart) + pasted + value.slice(e.currentTarget.selectionEnd)); } }}
        placeholder={code && code !== "en" && !drag ? t("What can I help with?") : drag ? "Drop it here: screenshot, PDF, transcript or call recording" : big ? ov("One thing: build my webinar, make a video ad, review this page…", "Make me a video ad, build my webinar, review this page…") : ov("Reply, or tell me what to change: “make the hook punchier”", "Reply, or ask for a change: “make the hook punchier”")}
        className={cn("ask-input block w-full resize-none bg-transparent px-5 pt-4 text-[15px] leading-[1.55] outline-none placeholder:text-muted-foreground/80", big ? "min-h-[64px]" : "min-h-[28px]")} />
      <div className="flex items-center justify-between gap-2 px-3 pt-1 pb-3 pl-3">
        <span className="flex min-w-0 flex-1 flex-wrap items-center gap-1">
          {tools}
          <span className={cn("ml-1 min-w-0 text-[11.5px]", status ? "text-signal leading-[1.35] order-last basis-full break-words sm:basis-0 sm:grow" : "hidden truncate text-muted-foreground sm:inline")} aria-live="polite">
            {status ? status : busy ? null : t("Enter to send · drop files to attach")}</span>
        </span>
        {onStop ? <button type="button" onClick={onStop} aria-label="Stop generating" title="Stop" className="grid size-9 shrink-0 place-items-center rounded-full bg-foreground text-background transition hover:bg-signal"><span className="size-3 rounded-[3px] bg-current" /></button> :
        <button type="submit" disabled={!can} aria-label={t("Send")} className={cn("grid size-9 shrink-0 place-items-center rounded-full transition", can ? "bg-foreground text-background hover:bg-signal" : "bg-muted text-muted-foreground")}><ArrowUp size={17} strokeWidth={2.2} /></button>}
      </div>
    </form>
  );
}

const SavedUserMessage = React.memo(UserMsg);
const SavedReply = React.memo(function SavedReply({onRedo, ...props}: Omit<React.ComponentProps<typeof AssistantMsg>, "onRegen"> & {onRedo:(mid:number)=>void}) {
  return <AssistantMsg {...props} onRegen={() => onRedo(props.m.id)} />;
});

function UserMsg({ m }: { m: Msg }) {
  const [all, setAll] = React.useState(false);
  const long = m.text.length > 700;
  return (
    <div className="mb-7 flex flex-col items-end">
      <MsgAttachments items={m.meta.attachments} />
      <div className="max-w-[85%] [overflow-wrap:anywhere] rounded-[18px] rounded-br-[6px] bg-primary-soft px-4 py-2.5 text-[14.5px] leading-[1.6] whitespace-pre-wrap">
        {long && !all ? m.text.slice(0, 600) + "…" : m.text}
        {long && <button onClick={() => setAll(!all)} className="mt-1 block text-[12px] text-muted-foreground underline">{all ? "Show less" : `Show all (${renderedWords(m.text)} words)`}</button>}
      </div>
    </div>
  );
}

/* ---------- assistant message: prose interleaved with steps and cards in the order they happened ---------- */
function AssistantMsg({ m, planReady, brand, onReply, busy, last, tid: thread, onRegen }: { m: Msg; planReady?: boolean; brand: string; onReply: (t: string) => void; busy: boolean; last?: boolean; tid?: number | null; onRegen?: () => void }) {
  const [folded, fold] = React.useState<boolean | null>(null);
  const failed = m.meta.status === "error" || m.meta.status === "failed";
  const evs = m.meta.events ?? [];
  const running = m.meta.status === "running";
  const final = evs.some((e) => e.t === "final_text");
  const steps = new Map<string, Ev>();
  for (const e of evs) if (e.t === "step") steps.set(String(e.id), { ...(steps.get(String(e.id)) ?? {}), ...e });
  const status = running ? [...evs].reverse().find((e) => e.t === "status") : undefined;
  // anchors: the steps block (at the first step), then each card / deliverable / edit / question, at its text offset
  type Anchor = { at: number; key: string; node: React.ReactNode };
  const anchors: Anchor[] = [];
  const visibleSteps = [...steps.values()].filter(s => !["coach", "quick_answer"].includes(String(s.tool)) && s.label !== "Thinking it through");
  const firstStep = visibleSteps[0];
  const singleDocument = evs.filter(e => e.t === "deliverable").length === 1;
  if (firstStep) anchors.push({ at: Number(firstStep.at ?? 0), key: "steps", node: <Steps steps={visibleSteps} running={running} /> });
  const creatives = new Map<string, Ev>();
  for (const e of evs) if (e.t === "card" && e.kind === "creative") creatives.set(String((e.job as { id?: string })?.id ?? "x"), e);
  const lastQ = [...evs].reverse().find((e) => e.t === "question");
  const plans = new Map<string, Ev>(); const planFirst = new Map<string, Ev>();   // a plan card re-emits as steps tick; show the latest, where it first appeared
  for (const e of evs) if (e.t === "card" && e.kind === "plan") { const id = String(e.id ?? "p"); plans.set(id, e); if (!planFirst.has(id)) planFirst.set(id, e); }
  evs.forEach((e, i) => {
    const k = `${e.t}-${i}`;
    if (e.t === "deliverable") anchors.push({ at: Number(e.at ?? 0), key: k, node: <DeliverableCard d={e} inline={singleDocument && !!m.text && (!!e.inline || m.text.includes("saved in your deliverables"))} /> });
    else if (e.t === "edit") anchors.push({ at: Number(e.at ?? 0), key: k, node: <EditCard e={e} /> });
    else if (e.t === "question" && e === lastQ && (e.options as string[] | undefined)?.length) anchors.push({ at: Number(e.at ?? 0), key: k, node: <QuickReplies options={e.options as string[]} onPick={onReply} disabled={busy || running} /> });
    else if (e.t === "card" && e.kind === "creative") { const j = e.job as { id?: string }; if (creatives.get(String(j?.id ?? "x")) === e) anchors.push({ at: Number(e.at ?? 0), key: `cr-${j?.id}`, node: <CreativeCard job={e.job as Job} card={e} onPreview={() => onReply("Quick preview")} /> }); }
    else if (e.t === "card" && e.kind === "plan") { const id = String(e.id ?? "p"); if (planFirst.get(id) === e) anchors.push({ at: Number(e.at ?? 0), key: `plan-${id}`, node: <InfoCard c={plans.get(id) as Ev} /> }); }
    else if (e.t === "card") anchors.push({ at: Number(e.at ?? 0), key: k, node: <InfoCard c={e} planReady={planReady} onReply={busy || running ? undefined : onReply} /> });
  });
  // Plain-text clients need the caveat too. The plan card already renders it.
  const spans = m.meta.verbatim_spans;
  const prose = assistantProse(m.text, spans);
  const text = evs.some(e => e.t === "card" && e.kind === "scaling_plan")
    ? prose.replace(/ These are estimates, not promises\.$/, "") : prose;
  // after the final safety pass the text can shrink a little: scale each offset, then snap it to the nearest paragraph break
  const fin = evs.find((e) => e.t === "final_text");
  const ratio = fin && Number(fin.orig) > 0 ? text.length / Number(fin.orig) : 1;
  const snap = (at: number) => {
    const x = Math.round(at * ratio); if (x <= 0) return 0; if (x >= text.length) return text.length;
    let best = text.length, d = Infinity;
    for (let i = text.indexOf("\n\n"); i !== -1; i = text.indexOf("\n\n", i + 2)) { const dd = Math.abs(i + 2 - x); if (dd < d) { d = dd; best = i + 2; } }
    return Math.abs(text.length - x) < d ? text.length : best;
  };
  const localQuotes = (start: number, end: number) => {
    if (!spans?.length) return;
    const part = text.slice(start, end);
    let cursor = 0;
    return spans.flatMap(s => {
      const i = part.indexOf(s.text, cursor);
      if (i < 0) return [];
      cursor = i + s.text.length;
      return [{ text: s.text, start: Array.from(part.slice(0, i)).length, end: Array.from(part.slice(0, cursor)).length }];
    });
  };
  const parts: React.ReactNode[] = [];
  let pos = 0;
  for (const a of anchors) {
    const at = Math.min(Math.max(final ? snap(a.at) : a.at, pos), text.length);
    if (at > pos) { parts.push(<Prose key={`p${pos}`} text={text.slice(pos, at)} spans={localQuotes(pos, at)} />); pos = at; }
    parts.push(<div key={a.key} className="my-4">{a.node}</div>);
  }
  if (pos < text.length) parts.push(<Prose key={`p${pos}`} text={text.slice(pos)} spans={localQuotes(pos, text.length)} caret={running} />);
  const nothing = !text && anchors.length === 0;
  // Leave any real results, approvals and cost information visible.
  const plainError = failed && !m.meta.credits && anchors.every(a => a.key === "steps");
  if (plainError && (folded ?? !last)) return <button type="button" onClick={() => fold(false)}
    className="mb-5 flex items-center gap-1 py-2 text-[13px] text-muted-foreground hover:text-foreground"><ChevronRight size={15}/>Show failed reply</button>;
  return (
    <div className="mb-9 flex gap-3.5">
      <div className="hidden shrink-0 pt-0.5 sm:block"><BrandMark size={26} /></div>
      <div className="min-w-0 flex-1">
        <p className="mb-1.5 flex items-center gap-2 text-[12px] font-medium text-muted-foreground">{brand}<span className="rounded-full border border-border px-1.5 py-px text-[10px] font-normal tracking-wide uppercase">AI</span>
          {m.meta.assistant && <span className="rounded-full bg-primary-soft px-2 py-px text-[11px] font-medium text-foreground/80">@{m.meta.assistant}</span>}
</p>
        {nothing && running && <p className="inline-flex items-center gap-2 text-[14px] text-muted-foreground"><Shimmer text={String(status?.text ?? ov("On it", "Thinking"))} /></p>}
        {parts}
        {plainError && <div className="flex flex-wrap items-center gap-2 text-[13px]">
          {nothing && <span role="status">This reply didn’t finish.</span>}
          <button type="button" className="flex min-h-10 items-center gap-1 text-muted-foreground hover:text-foreground" onClick={() => fold(true)}>
            <X size={14}/>Dismiss error</button>
        </div>}
        {!running && (text || anchors.length > 0 || m.meta.status === "stopped") && <div className="mt-2 flex flex-wrap items-center gap-1.5">
          {text && <CopyBtn text={text} />}
          {thread ? <MsgActions tid={thread} mid={m.id} feedback={m.meta.feedback} canRegen={!!last && !busy && !!onRegen} onRegen={() => onRegen?.()} /> : null}
          {m.meta.status === "stopped" && <span className="rounded-full border border-border px-2 py-0.5 text-[11px] text-muted-foreground">Stopped</span>}
          {m.meta.credits ? <span className="text-[11.5px] text-muted-foreground tabular-nums">Used {m.meta.credits.toLocaleString("en-GB", { maximumFractionDigits: 1 })} credits</span> : null}
          {m.meta.ms ? <AnswerChip ms={m.meta.ms} first={m.meta.first_ms} sources={m.meta.sources ?? evs.filter((e) => e.t === "card" && e.kind === "sources").reduce((n, e) => n + ((e.items as unknown[] | undefined)?.length ?? 0), 0)} /> : null}
        </div>}
        {!running && last && !lastQ && (() => { const sg = [...evs].reverse().find((e) => e.t === "suggest"); const it = (sg?.items as string[] | undefined) ?? []; return it.length ? <Suggest items={it} onPick={onReply} disabled={busy} /> : null; })()}
      </div>
    </div>
  );
}

const Shimmer = ({ text }: { text: string }) => <span className="inline-flex items-center gap-2"><span className="relative flex size-2"><span className="absolute inline-flex size-full animate-ping rounded-full bg-signal/60" /><span className="relative inline-flex size-2 rounded-full bg-signal" /></span><span className="animate-pulse">{text}…</span></span>;
const Prose = ({ text, caret, spans }: { text: string; caret?: boolean; spans?: Verbatim[] }) => text.trim() ? <div className="agent-prose text-[15px] leading-[1.7]"><Md text={spans?.length ? text : text.trim()} spans={spans} />{caret && <span className="ml-0.5 inline-block h-[1.05em] w-[2px] translate-y-[3px] animate-pulse bg-signal" />}</div> : null;
function AnswerChip({ ms, first, sources }: { ms: number; first?: number | null; sources: number }) {
  const showSources = false;
  return <span title={first ? `First words in ${secs(first)}` : undefined} className="inline-flex items-center gap-1.5 rounded-full border border-border/80 bg-card px-2.5 py-[3px] text-[11px] text-muted-foreground tabular-nums">
    <span className="size-1.5 rounded-full bg-ok" />Answered in {secs(ms)}{showSources && sources ? <> · {sources} source{sources === 1 ? "" : "s"}</> : null}</span>;
}
function CopyBtn({ text }: { text: string }) {
  const [ok, setOk] = React.useState(false);
  return <button onClick={() => { navigator.clipboard?.writeText(text).then(() => { setOk(true); setTimeout(() => setOk(false), 1400); }); }} className="inline-flex items-center gap-1.5 rounded-md px-1.5 py-1 text-[11.5px] text-muted-foreground hover:bg-muted hover:text-foreground">{ok ? <Check size={12} /> : <Copy size={12} />} {ok ? "Copied" : "Copy"}</button>;
}

const TOOL_ICON: Record<string, LucideIcon> = { browse: Globe, research: Search,  build: FileText, coach: Sparkles, review_work: Search, review_call: PhoneCall, edit: PenLine, creative: Clapperboard, ads_check: Megaphone, find_leads: Users };
const TOOL_NAME: Record<string, string> = { browse: "Browser", research: "Web research", build: "Builder", coach: "Coach", review_work: "Reviewer", review_call: "Call review", edit: "Editor", creative: "Ad studio", ads_check: "Ads check", find_leads: "Lead finder", quick_answer: "Quick answer", answer: "Answer" };
function Steps({ steps, running }: { steps: Ev[]; running: boolean }) {
  const showSources = false;
  const say = (s: string) => (showSources ? s : progressLine(s));
  const [open, setOpen] = React.useState<boolean | null>(null);
  const done = steps.filter((s) => s.status === "done").length;
  // A stopped turn can leave a running step. Never give it a success tick.
  const incomplete = !running && (done < steps.length || steps.some(s =>
    Array.isArray(s.sub) && s.sub.some(x => ["failed", "blocked", "error", "stopped"].includes(x?.status))));
  const shown = open ?? false;
  return (
    <div className="overflow-hidden rounded-[14px] border border-border bg-card">
      <button onClick={() => setOpen(!shown)} className="flex w-full items-center gap-2.5 px-4 py-2.5 text-left text-[13px]">
        {running ? <Loader2 size={15} className="animate-spin text-signal" /> : incomplete ? <CircleAlert size={16} className="shrink-0 text-warn" /> : <span className="grid size-[18px] place-items-center rounded-full bg-ok/12 text-ok"><Check size={12} strokeWidth={2.6} /></span>}
        <span className="font-medium">{running ? "Working" : incomplete ? (done ? "Partly completed" : "Not completed") : `Used ${steps.length} tool${steps.length === 1 ? "" : "s"}`}</span>
        <span className="text-muted-foreground">{running || incomplete ? `${done}/${steps.length} done` : ""}</span>
        <ChevronDown size={15} className={cn("ml-auto text-muted-foreground transition", shown && "rotate-180")} />
      </button>
      {shown && (
        <ol className="grid gap-0 border-t border-border/70 px-4 py-2">
          {steps.map((s) => {
            const I = TOOL_ICON[String(s.tool)] ?? Flame;
            const st = String(s.status);
            const sub = ((s.sub as { label?: string; step?: string; status: string }[] | undefined) ?? []).map((x) => ({ ...x, label: say(x.label ?? x.step ?? "") })).filter((x) => x.label);
            const notes = ((s.notes as string[] | undefined) ?? []).filter((n) => !PRIVATE_NOTE.test(String(n))).map((n) => say(String(n))).filter(Boolean).slice(-2);
            return (
              <li key={String(s.id)} className="py-2">
                <div className="flex items-center gap-2.5 text-[13.5px]">
                  <span className={cn("grid size-6 shrink-0 place-items-center rounded-[7px]", st === "done" ? "bg-primary-soft text-foreground/80" : st === "running" ? "bg-signal-soft text-signal" : "bg-muted text-warn")}><I size={13} /></span>
                  <span className={cn("min-w-0 flex-1 truncate", st === "running" && "font-medium")}>{say(String(s.label ?? ""))}</span>
                  {s.tool && TOOL_NAME[String(s.tool)] ? <span className="shrink-0 rounded-full bg-muted px-2 py-0.5 text-[11px] text-muted-foreground">{TOOL_NAME[String(s.tool)]}</span> : null}
                  {running && st === "running" ? <Loader2 size={13} className="animate-spin text-signal" /> : st === "done" ? <Check size={14} className="text-ok" /> : <CircleAlert size={14} className="text-warn" />}
                </div>
                {(sub.length > 0 || notes.length > 0 || s.detail) ? (
                  <div className="mt-1.5 ml-[34px] grid gap-1 border-l border-border pl-3 text-[12.5px] text-muted-foreground">
                    {sub.slice(0, 8).map((x, i) => <span key={i} className="flex items-center gap-2">{x.status === "done" ? <Check size={11} className="text-ok" /> : x.status === "running" ? <Loader2 size={11} className="animate-spin text-signal" /> : <span className="size-[5px] rounded-full bg-rule" />}{x.label}</span>)}
                    {notes.map((n, i) => <span key={`n${i}`} className="truncate">{n}</span>)}
                    {s.detail ? <span>{say(String(s.detail))}</span> : null}
                  </div>
                ) : null}
              </li>
            );
          })}
        </ol>
      )}
    </div>
  );
}

function DeliverableCard({ d, inline }: { d: Ev; inline?: boolean }) {
  const [open, setOpen] = React.useState(false);
  const [full, setFull] = React.useState<string | null>(null);
  const id = Number(d.id);
  const base = `${ASK_API}/deliverables/${id}`;
  const toggle = async () => {
    if (!open && full === null) { try { const r = await api<{ markdown: string }>(base); setFull(r.markdown ?? ""); } catch { setFull(String(d.preview ?? "")); } }
    setOpen(!open);
  };
  const meta = [d.seconds ? `Built in ${Math.round(Number(d.seconds))}s` : null, d.deck_slides ? `${d.deck_slides} slides` : null, d.chars ? `${Math.max(1, Math.round(Number(d.chars) / 1500))} page${Number(d.chars) > 2250 ? "s" : ""}` : null, Number(d.queued) ? `${d.queued} drafts queued` : null].filter(Boolean);
  return (
    <div className="overflow-hidden rounded-[16px] border border-border bg-card shadow-[0_1px_0_rgba(23,22,15,0.03)]">
      <div className="flex items-start gap-4 px-5 pt-4 pb-3.5">
        <span className="mt-0.5 grid size-10 shrink-0 place-items-center rounded-[11px] bg-foreground text-background">{d.deck ? <Presentation size={18} /> : d.ads ? <Megaphone size={18} /> : <FileText size={18} />}</span>
        <div className="min-w-0 flex-1">
          <p className="text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase">{String(d.skill === "sop" ? "Process guide" : d.skill_title ?? (d.skill && !/_/.test(String(d.skill)) ? d.skill : "Deliverable"))}{d.version ? ` · version ${d.version}` : d.edited_from ? " · edited version" : ""}{d.ai === false ? " · built from your profile" : ""}{d.practice ? " · practice" : ""}</p>
          <p className="font-display mt-0.5 text-[22px] leading-[1.15]">{String(d.title ?? "")}</p>
          {meta.length > 0 && <p className="mt-1 text-[12px] text-muted-foreground">{meta.join(" · ")}</p>}
        </div>
      </div>
      <div className="flex flex-wrap gap-1.5 border-t border-border/70 bg-background/40 px-4 py-2.5">
        {!inline && <Act onClick={toggle} icon={open ? ChevronDown : FileText}>{open ? "Hide document" : "Read it here"}</Act>}
        {d.deck ? <Act href={`${base}/deck.pptx`} icon={Download}>Slides (.pptx)</Act> : null}
        {d.deck_pdf ? <Act href={`${base}/deck.pdf`} icon={Download}>Slides (.pdf)</Act> : null}
        {d.deck_html ? <Act href={`${base}/deck.html`} icon={Presentation} newTab>View slides</Act> : null}
        <Act href={`${base}/md`} icon={Download}>Markdown</Act>
        <Act href={`${base}/docx`} icon={Download}>Word</Act>
        <Act href={`${base}/print`} icon={Printer} newTab>Print / PDF</Act>
        <Act href={`#/deliverables?id=${id}`} icon={Sparkles}>Customise with AI</Act>
        {d.deck && d.deck_design ? <DeckDesign id={String(id)} /> : null}
        <Act href={`#/deliverables?id=${id}`} icon={ExternalLink}>Library</Act>
      </div>
      {open && !inline && (
        <div className="max-h-[560px] overflow-y-auto border-t border-border/70 px-6 py-5 text-[14px] leading-[1.7]">
          {full === null ? <Loader2 size={16} className="animate-spin text-muted-foreground" /> : <Md text={full} />}
        </div>
      )}
      {d.ads ? <div className="border-t border-border/70 px-4 py-4"><AdCards did={id} /></div> : null}
    </div>
  );
}
function Act({ children, icon: I, href, onClick, newTab }: { children: React.ReactNode; icon: LucideIcon; href?: string; onClick?: () => void; newTab?: boolean }) {
  const cls = "inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium text-foreground/85 transition hover:border-foreground/30 hover:text-foreground";
  return href ? <a href={href} className={cls} {...(newTab ? { target: "_blank", rel: "noreferrer" } : {})}><I size={13} />{children}</a> : <button onClick={onClick} className={cls}><I size={13} />{children}</button>;
}

function EditCard({ e }: { e: Ev }) {
  const ch = ((e.changes as { before: string; after: string }[] | undefined) ?? [])
    .filter(c => !/^#{1,6}\s|\n#{1,6}\s|…$/.test(c.before) && !/^#{1,6}\s|\n#{1,6}\s|…$/.test(c.after));
  if (!ch.length) return null;
  return (
    <div className="rounded-[14px] border border-border bg-card px-4 py-3.5">
      <p className="flex items-center gap-2 text-[12px] font-medium text-muted-foreground"><PenLine size={13} className="text-signal" /> What changed{e.summary ? `: ${String(e.summary)}` : ""}</p>
      <div className="mt-2.5 grid gap-2.5">
        {ch.slice(0, 4).map((c, i) => (
          <div key={i} className="grid gap-1 text-[13px] leading-[1.55]">
            <p className="rounded-[8px] bg-bad/[0.06] px-3 py-1.5 text-muted-foreground line-through decoration-bad/40">{String(c.before || "").replace(/\*\*/g, "")}</p>
            <p className="rounded-[8px] bg-ok/[0.08] px-3 py-1.5">{String(c.after || "").replace(/\*\*/g, "")}</p>
          </div>
        ))}
      </div>
    </div>
  );
}

function QuickReplies({ options, onPick, disabled }: { options: string[]; onPick: (t: string) => void; disabled: boolean }) {
  return <div className="flex flex-wrap gap-2">{options.map((o) => <button key={o} disabled={disabled} onClick={() => onPick(o)} className="rounded-full border border-foreground/15 bg-card px-3.5 py-1.5 text-[13px] transition hover:border-signal hover:text-signal disabled:opacity-50">{o}</button>)}</div>;
}

type Variant = { label?: string; file?: string; url?: string; aspect?: string };
type AdCopy = { headline?: string; sub?: string; cta?: string; offer?: string; bullets?: string[]; hook_lines?: string[]; vo?: string };
type Job = { poster?: string; for_client?: string; preview?: boolean; id?: string; status?: string; message?: string; url?: string; kind?: string; progress?: number; stage?: string; aspect?: string; brief?: string; created?: number; updated?: number; file?: string;
  ad_style?: string; style_label?: string; seconds?: number; captions?: boolean; hook?: string; cta?: string; custom_style?: string;
  source?: string; reason?: string; spec?: string; layout?: string; variants?: Variant[]; copy?: AdCopy; queue_position?: number; wait_label?: string;
  choice?: { buy_url?: string | null; preview?: boolean } };
const INHOUSE_WHY: Record<string, string> = { no_credits: "Professional renders are temporarily unavailable", cap: "Today's professional render limit is reached", needs_key: "Professional renders aren't switched on", failed: "The professional render didn't pass the check", timeout: "The professional render took too long" };
import { terminal } from "@/lib/renderPoll";
const LIVE_JOB = ["queued", "generating", "checking"];
function useJob(initial: Job) {
  const [job, setJob] = React.useState<Job>(initial);
  React.useEffect(() => { if (initial?.status && (initial.status !== job.status || initial.url !== job.url) && !(job.status === "done")) setJob(initial); }, [initial?.status, initial?.url]);   // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => {
    if (!job?.id || !LIVE_JOB.includes(String(job.status))) return;
    const started = Date.now(); let fails = 0, stopped = false;
    let timer: number;
    const tick = async () => {
      try {
        if (Date.now()-started > 1800000) throw {status:410};
        const next = await api<Job>(`${ASK_API}/creatives/jobs/${job.id}`);
        if (stopped) return;
        fails = 0;
        setJob(next);
        if (!LIVE_JOB.includes(String(next.status))) {
          window.dispatchEvent(new Event("opai:ex-settled"));
          return;
        }
      } catch (error) {
        if (stopped) return;
        if (terminal(error)) { setJob({...job,status:"failed",message:"Expired. This render is no longer available."}); return; }
        if (++fails >= 2) refreshFailed("Could not check your render. Retrying automatically. You don’t need to start again.");
      }
      timer = window.setTimeout(tick, Math.min(30000, 4000 * (1 + fails)));
    };
    timer = window.setTimeout(tick, 4000);
    return () => { stopped = true; window.clearTimeout(timer); };
  }, [job?.id, job?.status]);
  return [job, setJob] as const;
}
function Elapsed({ from }: { from?: number }) {
  const [, tick] = React.useState(0);
  React.useEffect(() => { const t = setInterval(() => tick((x) => x + 1), 1000); return () => clearInterval(t); }, []);
  if (!from) return null;
  const s = Math.max(0, Math.round(Date.now() / 1000 - from));
  return <span className="tabular-nums">{Math.floor(s / 60)}:{String(s % 60).padStart(2, "0")}</span>;
}
function CreativeCard({ job: j0, card, onPreview }: { job: Job; card?: Ev; onPreview?: () => void }) {
  const [jobs, setJobs] = React.useState<Job[]>([j0]);
  React.useEffect(() => { setJobs((js) => [j0, ...js.slice(1)]); }, [j0?.status, j0?.url]);   // eslint-disable-line react-hooks/exhaustive-deps
  const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<string | null>(null);
  const again = async () => {
    const base = jobs[0]; setBusy(true); setErr(null);
    const last = jobs[jobs.length - 1];
    try { const n = await api<Job>(`${ASK_API}/creatives/generate`, { kind: base.kind, for_client: base.for_client, preview: base.preview, aspect: base.aspect, prompt: base.brief ?? "", copy: last?.copy ?? base.copy, style: base.ad_style, custom_style: base.custom_style, seconds: base.seconds, captions: base.captions, hook: base.hook, cta: base.cta }); setJobs((js) => [...js, n]); }
    catch (e) { setErr(e instanceof ApiError && e.status === 403 ? "Professional renders are owner-only." : ov("That one didn't start. Hit it again in a moment.", "Couldn't start another one just now. Try again in a moment.")); }
    finally { setBusy(false); }
  };
  const anyLive = jobs.some((x) => LIVE_JOB.includes(String(x.status)));
  const cur = jobs[0];
  // Each tile owns one poller. Share its result so the header and retry button settle too.
  const updateJob = React.useCallback((id: string, value: Job) => {
    setJobs(js => js.map(j => j.id === id ? value : j));
  }, []);
  const ownMedia = (cur?.reason ?? j0?.reason) === "attached_media";
  const inh = cur?.source === "inhouse" || j0?.source === "inhouse";
  return (
    <div className="overflow-hidden rounded-[16px] border border-border bg-card">
      <div className="flex items-start gap-3.5 px-5 pt-4 pb-3">
        <span className="mt-0.5 grid size-10 shrink-0 place-items-center rounded-[11px] bg-foreground text-background"><Clapperboard size={18} /></span>
        <div className="min-w-0 flex-1">
          <p className="text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase">
            {inh ? <>{j0?.kind === "video" ? "Motion ad" : "Image ad"} · Made in-house{cur?.aspect ? ` · ${cur.aspect}` : ""} · 0 credits (in-house design)</> : ["xai", "ai"].includes(String(cur?.source ?? j0?.source)) ? <>AI image{j0?.aspect ? ` · ${j0.aspect}` : ""}</> : <>Ad {j0?.kind ?? "creative"} · Professional render{card?.spec && !/^professional render$/i.test(String(card.spec).trim()) ? ` · ${String(card.spec)}` : ""}{j0?.aspect && !String(card?.spec || "").includes(j0.aspect) ? ` · ${j0.aspect}` : ""}</>}
          </p>
          {(inh ? cur?.copy?.headline : null) || card?.headline ? <p className="font-display mt-0.5 text-[20px] leading-[1.2] text-balance">“{String((inh ? cur?.copy?.headline : null) || card?.headline)}”</p> : null}
          {ownMedia ? <p className="mt-1 text-xs text-muted-foreground">Made with your files · 0 render credits</p> : inh ? <p className="mt-1 text-[12.5px] leading-snug text-muted-foreground">{String(cur?.reason ?? j0?.reason) === "inhouse" ? "Designed in-house from your copy with real type, no stock photo needed." : `${INHOUSE_WHY[String(cur?.reason ?? j0?.reason)] ?? "The professional render didn't finish"}, so this one was built in-house from your copy with real type.`}</p>
            : card?.angle ? <p className="mt-0.5 text-[12.5px] text-muted-foreground">Angle: {String(card.angle)}</p> : null}
          {(cur?.style_label || j0?.style_label) ? <p className="mt-0.5 text-[12.5px] text-muted-foreground">{String(cur?.style_label || j0?.style_label)}{cur?.seconds || j0?.seconds ? ` · ${cur?.seconds || j0?.seconds}s` : ""}</p> : null}
        </div>
      </div>
      <div className={cn("grid gap-3 border-t border-border/70 px-5 py-4", jobs.length > 1 && "sm:grid-cols-2")}>
        {jobs.map((j, i) => <CreativeJob key={`${j.id ?? "x"}-${i}`} job={j} onUpdate={updateJob} n={jobs.length > 1 ? i + 1 : 0} />)}
      </div>
      {!ownMedia && (jobs.some((x) => x.status === "done") || jobs.every((x) => !LIVE_JOB.includes(String(x.status)))) && j0?.id && !["needs_key", "cap", "no_credits"].includes(String(cur.status)) ? (
        <div className="flex flex-wrap items-center gap-1.5 border-t border-border/70 bg-background/40 px-4 py-2.5">
          <button onClick={again} disabled={busy || anyLive} className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium text-foreground/85 transition hover:border-foreground/30 disabled:opacity-50">
            {busy ? <Loader2 size={13} className="animate-spin" /> : <Sparkles size={13} />} {inh ? (j0?.kind === "video" ? "Make another cut" : "Try another layout") : "Generate another"}{!inh && card?.credits ? <span className="font-normal text-muted-foreground">· ~{String(card.credits)} credits</span> : null}
          </button>
          {err && <span className="text-[12px] text-warn">{err}</span>}
          {j0?.kind === "video" && onPreview && ["failed", "no_credits", "unavailable"].includes(String(cur.status)) ? (
            <button type="button" onClick={onPreview} className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium">Quick preview · workspace credits may apply</button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}
function CreativeJob({ job: j0, n, onUpdate }: { job: Job; n: number; onUpdate: (id: string, job: Job) => void }) {
  const [j, setJob] = useJob(j0);
  React.useEffect(() => {
    if (j0.id && j?.id && j !== j0 && (j.id !== j0.id || j.status !== j0.status || j.url !== j0.url || j.updated !== j0.updated)) onUpdate(j0.id, j);
  }, [j, onUpdate]); // eslint-disable-line react-hooks/exhaustive-deps
  const [note, setNote] = React.useState("");
  const [editing, setEditing] = React.useState(false);
  const live = LIVE_JOB.includes(String(j?.status));
  const ratio = j.aspect?.match(/^(\d{1,2}):(\d{1,2})$/);
  const dimensions = ratio ? {width: Number(ratio[1]) * 520, height: Number(ratio[2]) * 520} : {};
  const ext = (j.file ?? j.url ?? "").split(".").pop() || (j.kind === "video" ? "mp4" : "png");
  return (
    <div className="min-w-0">
      {n ? <p className="mb-1.5 text-[11.5px] text-muted-foreground">Take {n}</p> : null}
      {j.status === "done" && j.url ? (
        <>
          {j.kind === "video"
            ? <video src={j.url} poster={j.poster} controls playsInline preload={j.poster ? "none" : "metadata"} {...dimensions} className="max-h-[520px] w-auto max-w-full rounded-[10px] bg-black object-contain" />
            : <a href={j.url} target="_blank" rel="noreferrer"><img loading="lazy" decoding="async" src={j.url} alt="Ad creative" {...dimensions} className="max-h-[520px] w-auto max-w-full rounded-[10px] border border-border object-contain" /></a>}
          <div className="mt-2 flex flex-wrap gap-1.5">
            <a href={j.url} download={`ad-${j.kind === "video" ? "video" : "image"}${n ? "-" + n : ""}.${ext}`} className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium hover:border-foreground/30"><Download size={13} /> Download {j.kind === "video" ? "MP4" : ext.toUpperCase()}</a>
            <a href={j.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium hover:border-foreground/30"><ExternalLink size={13} /> Full size</a>
            {j.id && <button type="button" onClick={() => window.dispatchEvent(new CustomEvent("opai:edit-ad", {detail:j}))} className="rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium hover:border-foreground/30">Edit with files</button>}
            {j.kind === "video" && j.id ? <button type="button" onClick={() => setEditing(true)} className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium">Edit Video</button> : null}
            {editing && j.id ? <VideoEditor jobId={j.id} onClose={() => setEditing(false)} /> : null}
            {j.kind === "video" ? (j.variants ?? []).map((v) => <a key={v.file} href={v.url} download className="inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium hover:border-foreground/30"><Download size={13} /> {v.label}</a>) : null}
          </div>
          {j.kind !== "video" && (j.variants ?? []).length ? (
            <div className="mt-3">
              <p className="text-[11px] font-medium tracking-[0.12em] text-muted-foreground uppercase">Other sizes and layouts</p>
              <div className="mt-1.5 flex gap-2 overflow-x-auto pb-1">
                {(j.variants ?? []).map((v) => (
                  <a key={v.file} href={v.url} target="_blank" rel="noreferrer" title={`${v.label} · open full size`} className="group shrink-0">
                    <img src={v.url} alt={v.label} loading="lazy" className="h-[120px] w-auto rounded-[8px] border border-border transition group-hover:border-foreground/40" />
                    <span className="mt-1 block text-[11px] text-muted-foreground">{v.label}</span>
                  </a>
                ))}
              </div>
            </div>
          ) : null}
          {j.source === "inhouse" && j.kind === "video" && j.copy?.vo ? (
            <details className="mt-3 rounded-[10px] border border-border bg-background/50 px-3 py-2 text-[13px]">
              <summary className="cursor-pointer font-medium">Script and on-screen lines</summary>
              <p className="mt-2 text-muted-foreground"><span className="font-medium text-foreground">Voice-over:</span> {j.copy.vo}</p>
              {j.copy.hook_lines?.length ? <ol className="mt-2 list-decimal space-y-0.5 pl-5 text-muted-foreground">{j.copy.hook_lines.map((l, i) => <li key={i}>{l}</li>)}</ol> : null}
            </details>
          ) : null}
        </>
      ) : live ? (
        <div className={cn("grid place-items-center rounded-[12px] border border-dashed border-border bg-background/60 px-4 text-center", j.kind === "video" ? "aspect-[9/12] max-h-[360px]" : "aspect-square max-h-[320px]")}>
          <div>
            <Loader2 size={22} className="mx-auto animate-spin text-signal" />
            <p className="mt-3 text-[13.5px] font-medium">{j.source === "inhouse" ? (j.kind === "video" ? "Building your motion ad in-house" : "Laying out your ad in-house") : j.kind === "video" ? (j.source === "pro" ? "Rendering your professional video" : "Rendering your video") : "Generating your image"} · <Elapsed from={j.created} /></p>
            <p className="mt-1 text-[12px] text-muted-foreground">{j.queue_position ? `Position ${j.queue_position} in queue${j.wait_label ? ` (${j.wait_label})` : ""}` : (j.stage || "Queued")}{j.kind === "video" && !j.queue_position ? (j.source === "inhouse" ? ". About a minute; keep chatting, it lands here." : ". Videos take a few minutes; keep chatting, it lands here.") : ""}</p>
            <div className="mx-auto mt-3 h-1 w-48 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-signal transition-all duration-700" style={{ width: `${Math.max(6, Math.min(100, Number(j.progress ?? 5)))}%` }} /></div>
          </div>
        </div>
      ) : (
        <div className="rounded-[10px] bg-muted/60 px-3 py-2.5 text-[13px] text-muted-foreground">
          <p>{j.message || "Not generated."}</p>
          {(j.status === "needs_choice" || j.status === "needs_credits") && (
            <p className="mt-2 flex flex-wrap gap-2">
              <a className="inline-flex h-8 items-center rounded-md bg-foreground px-3 text-[13px] font-medium text-background" href="#/credits">Buy more credits</a>
              <button type="button" className="inline-flex h-8 items-center rounded-md px-3 text-[13px] font-medium ring-1 ring-border" onClick={() => api<Job>(`${ASK_API}/creatives/generate`, { kind: "video", aspect: j.aspect || "9:16", prompt: j.brief || "", preview: true, for_client: j.for_client, copy: j.copy }).then(setJob).catch(() => setNote("The preview didn't start. Try again in a moment."))}>Quick preview · workspace credits may apply</button>
              {note && <span className="basis-full text-[12.5px]">{note}</span>}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function ScoreRing({ v, max }: { v: number; max: number }) {
  const r = 22, c = 2 * Math.PI * r, f = Math.max(0, Math.min(1, v / max));
  return (
    <div className="relative grid size-[60px] shrink-0 place-items-center">
      <svg viewBox="0 0 52 52" className="absolute inset-0 -rotate-90"><circle cx="26" cy="26" r={r} fill="none" strokeWidth="4" className="stroke-muted" /><circle cx="26" cy="26" r={r} fill="none" strokeWidth="4" strokeLinecap="round" strokeDasharray={`${c * f} ${c}`} className={f >= 0.7 ? "stroke-ok" : f >= 0.45 ? "stroke-warn" : "stroke-bad"} /></svg>
      <span className="font-display text-[20px] tabular-nums">{v}</span>
    </div>
  );
}
const Bar = ({ label, v, max }: { label: string; v: number; max: number }) => (
  <div className="grid grid-cols-[minmax(0,1fr)_110px_32px] items-center gap-3 text-[12.5px]"><span className="truncate">{label}</span><span className="h-1.5 overflow-hidden rounded-full bg-muted"><span className={cn("block h-full rounded-full", v / max >= 0.7 ? "bg-ok" : v / max >= 0.45 ? "bg-warn" : "bg-bad")} style={{ width: `${(v / max) * 100}%` }} /></span><span className="text-right tabular-nums text-muted-foreground">{v}</span></div>
);

/** agentpc-v1: what a job on the member's own computer produced: the real files (download links), live links, sources, approvals and what couldn't be reached. */
function ComputerCard({ c }: { c: Record<string, unknown> }) {
  const files = (c.files as { path: string; bytes: number; url: string }[]) ?? [];
  const links = (c.links as string[]) ?? []; const src = (c.sources as { url: string; title: string }[]) ?? [];
  const fails = (c.web_failures as string[]) ?? []; const blocked = (c.blocked as string[]) ?? [];
  const shown = files.filter((f) => !/^(?:scripts|research|browser)\//.test(f.path) || /\.png$/.test(f.path));
  const extra = files.length - shown.length;
  const size = (n: number) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
  return (
    <div className="rounded-[16px] border border-border bg-card px-5 py-4 text-[13.5px]">
      <div className="mb-2 flex items-center justify-between gap-2"><span className="text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase">Your computer</span>
        <span className="text-[12px] text-muted-foreground">{String(c.steps ?? 0)} steps · {String(c.secs ?? "")}s{c.status && c.status !== "done" ? ` · ${String(c.status)}` : ""}</span></div>
      {links.length > 0 && <div className="mb-2 space-y-1">{links.map((u) => <a key={u} href={u} target="_blank" rel="noreferrer" className="block truncate font-medium text-signal hover:underline">{u}</a>)}</div>}
      {shown.filter((f) => /\.(?:mp4|webm|mov)$/i.test(f.path)).slice(0, 2).map((f) => (
        <video key={"v" + f.path} src={f.url} controls playsInline preload="metadata" data-testid="computer-video" className="mb-2 max-h-[420px] w-auto max-w-full rounded-[10px] bg-black" />))}
      {shown.length > 0 && <ul className="divide-y divide-border">{shown.map((f) => (
        <li key={f.path} className="flex items-center justify-between gap-2 py-1.5"><span className="truncate">{f.path}</span>
          <a href={f.url} target="_blank" rel="noreferrer" className="shrink-0 text-[12.5px] font-medium hover:underline">{size(f.bytes)} · Download</a></li>))}</ul>}
      {extra > 0 && <a href="#/computer" className="mt-1 block text-[12px] text-muted-foreground hover:underline">+ {extra} working file{extra === 1 ? "" : "s"} (scripts, page data) on your computer →</a>}
      {src.length > 0 && <details className="mt-2"><summary className="cursor-pointer text-[12.5px] text-muted-foreground">{src.length} web source{src.length === 1 ? "" : "s"} read</summary>
        <ul className="mt-1 space-y-0.5">{src.map((s) => <li key={s.url}><a href={s.url} target="_blank" rel="noreferrer" className="text-[12.5px] hover:underline">{s.title}</a></li>)}</ul></details>}
      {Number(c.queued ?? 0) > 0 && <a href="#/queue" className="mt-2 block text-[12.5px] font-medium text-ok hover:underline">{count(Number(c.queued), "draft")} waiting for your approval. Nothing was sent →</a>}
      {Number(c.queued ?? 0) === 0 && Array.isArray(c.approvals) && c.approvals.length > 0 && <a href="#/queue" className="mt-2 block text-[12.5px] font-medium text-ok hover:underline">{plain((c.approvals as unknown[])[0])} Nothing was sent →</a>}
      {fails.length > 0 && <p className="mt-2 text-[12px] text-muted-foreground">Couldn't reach: {fails.slice(0, 3).join("; ")}</p>}
      {blocked.length > 0 && <p className="mt-1 text-[12px] text-muted-foreground">Blocked for safety: {blocked.slice(0, 3).join("; ")}</p>}
    </div>);
}

const InlineFilm = React.lazy(() => import("@/components/FilmStudio"));

function FilmReview({ card }: { card: Ev }) {
  const [expanded, setExpanded] = React.useState(false);
  const client = String(card.client || "");
  const film = String(card.film || "new");
  const params = new URLSearchParams({client,film});
  return <div className="my-3 grid min-w-0 gap-3 rounded-xl border border-foreground/20 p-3 text-sm">
    <strong className="break-words">{String(card.title || "Full video ad")}</strong>
    <div className="flex flex-wrap items-center gap-3">
      {!expanded && <button type="button" className="rounded-lg bg-foreground px-3 py-2 text-background" onClick={()=>setExpanded(true)}>
        {card.film ? "Review storyboard" : "Add brief"}</button>}
      <a className="underline" href={"#/ads?" + params.toString()}>Open in Ads ops</a>
    </div>
    {expanded && <React.Suspense fallback={<p role="status">Opening film…</p>}>
      <InlineFilm key={film+client} client={client} initialFilm={film} initialBrief="" />
    </React.Suspense>}
  </div>;
}

function InfoCard({ c, onReply, planReady }: { c: Ev; planReady?: boolean; onReply?: (t: string) => void }) {
  const [more, setMore] = React.useState(false);
  const ownerWs = !React.useContext(WorkspaceContext);
  if (c.kind === "film_plan") return <FilmReview card={c} />;
  if (c.kind === "cut_plan") return <CutPlanCard c={c} owner={ownerWs} onReply={onReply} />;
  if (c.kind === "nav") return <NavCard c={c} />;
  if (c.kind === "video_ads") return <VideoAdsCard c={c} onReply={onReply} />;
  if (c.kind === "filming_script") return <FilmingScriptCard c={c} onReply={onReply} />;
  if (c.kind === "scaling_form") return <ScalingForm key={String(planReady)} submittedBefore={planReady} c={c} onReply={onReply} />;
  if (c.kind === "vsl_intake") return <VslIntakeCard c={c} onReply={onReply} />;
  if (c.kind === "vsl_funnel" && c.funnel) return <VslFunnelCard key={String((c.funnel as { slug?: string }).slug)} c={c} />;
  if (c.kind === "webinar_intake") return <WebinarIntakeCard c={c} onReply={onReply} />;
  if (c.kind === "cost_confirm") return <CostConfirmCard c={c as unknown as Parameters<typeof CostConfirmCard>[0]["c"]} />;
  if (c.kind === "webinar_run" && c.webinar) return <WebinarRunCard key={String((c.webinar as { slug?: string }).slug)} c={c} />;
  if (c.kind === "scaling_plan") return <ScalingPlanCard c={c} />;
  if (c.kind === "schedule") return <ScheduleCard c={c} />;
  if (c.kind === "meta_connect") return <MetaConnectCard c={c} />;
  if (c.kind === "meta_preview" || c.kind === "meta_status") return <MetaActionCard c={c} />;
  if (c.kind === "meta_perf") return <MetaPerfCard c={c} />;
  if (c.kind === "ex_connect") return <ExConnectCard c={c} />;
  if (c.kind === "ex_action") return <ExActionCard c={c} />;
  if (c.kind === "ex_table") return <ExTableCard c={c} />;
  if (c.kind === "goal") return <GoalCard c={c} />;
  if (c.kind === "goal_engine") return <GoalEngineCard c={c} />;
  if (c.kind === "ads_analysis") return <AdsAnalysisCard c={c} />;
  if (c.kind === "clients") return <ClientsCard c={c} />;
  if (c.kind === "brand_kit") return <BrandKitCard c={c} />;
  if (c.kind === "deck_design" && c.id) return <DeckDesign id={String(c.id)} startOpen />;
  if (c.kind === "creative_set" && c.id) return <CreativeSet id={String(c.id)} />;
  if (c.kind === "research_run" && c.id) return <ResearchRun id={String(c.id)} />;
  if (c.kind === "crm") return <CrmCard c={c} />;
  if (c.kind === "plan") return <PlanCard c={c} />;
  if (c.kind === "approvals") return <ApprovalsCard c={c} />;
  if (c.kind === "transcript") return <TranscriptCard c={c} />;
  if (c.kind === "assistant") return <AssistantCard c={c} onReply={onReply} />;
  if (c.kind === "numbers") return <NumbersCard c={c} />;
  if (c.kind === "pulse") return <PulseCard c={c} />;
  if (c.kind === "dayplan") return <DayPlanCard c={c} onReply={onReply} />;
  if (c.kind === "files") return <FilesCard c={c} />;
  if (c.kind === "computer") return <ComputerCard c={c} />;
  if (c.kind === "playbook" || c.kind === "playbooks") return <PlaybookCard c={c} onReply={onReply} />;
  if (c.kind === "ad_research") return <AdResearchCard c={c} />;
  const shell = "rounded-[16px] border border-border bg-card px-5 py-4";
  if (c.kind === "ad_replicate") {
    const hooks = (c.hooks as string[] | undefined) ?? [];
    return (
      <div className={shell} data-testid="ad-replicate-card">
        <p className="text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase">Replicated ad · your offer</p>
        {c.headline ? <p className="mt-1 text-[15px] font-medium">{String(c.headline)}</p> : <p className="mt-1 text-[14px]">Drop a screenshot or paste the ad text and I'll finish it for your offer.</p>}
        {hooks.length > 0 && <ol className="mt-2 grid gap-1.5 text-[13.5px] leading-snug">{hooks.map((h, i) => <li key={i}>{i + 1}. {h}</li>)}</ol>}
        {c.cta ? <p className="mt-2 text-[12.5px] text-muted-foreground">Call to action: {String(c.cta)}</p> : null}
      </div>
    );
  }
  if (c.kind === "page") return <PageCard c={c} />;
  if (c.kind === "web") return <WebCard c={c} />;
  if (c.kind === "memory") return <MemoryCard c={c} />;
  if (c.kind === "lock") return <div className="flex items-start gap-3 rounded-[12px] border border-border bg-card px-4 py-3 text-[13.5px]"><Check size={16} className="mt-0.5 text-ok" /><span><span className="text-muted-foreground">Names locked from your offer, used in every piece: </span>{[c.offer, c.mechanism].filter(Boolean).map((x) => `“${String(x)}”`).join(" · ")}</span></div>;
  if (c.kind === "queue") return <a href="#/queue" className="flex items-center gap-3 rounded-[12px] border border-ok/25 bg-ok/[0.05] px-4 py-3 text-[13.5px] hover:border-ok/50"><ShieldCheck size={16} className="text-ok" /><span className="flex-1">{String(c.text)}</span><span className="text-[12.5px] font-medium text-ok">Review drafts →</span></a>;
  if (c.kind === "fulfilment_board") {   // G27: one row per client asset with its real state and a link to the saved document
    const ts = (c.tasks as { id: string; title: string; state: string; blocked_reason?: string | null; link?: string | null }[] | undefined) ?? [];
    return (
      <div className={shell} data-testid="fulfilment-board">
        <p className="text-[13.5px] font-medium">Client board: {String(c.client ?? "")}</p>
        <ul className="mt-2 grid gap-1.5 text-[13px]">{ts.map((t) => (
          <li key={t.id} className="flex flex-wrap items-baseline gap-2"><span className={t.state === "done" ? "text-ok" : t.state === "blocked" ? "text-bad" : "text-muted-foreground"}>{t.state === "in_progress" ? "in progress" : t.state}</span>
            {t.link ? <a href={t.link} className="underline">{t.title}</a> : <span>{t.title}</span>}{t.blocked_reason ? <span className="text-[12px] text-muted-foreground">({t.blocked_reason})</span> : null}</li>))}</ul>
        <p className="mt-2 text-[12px] text-muted-foreground">{String(c.label ?? "")}</p>
      </div>
    );
  }
  if (c.kind === "stills") return <StillStrip urls={(c.urls as string[] | undefined) ?? []} />;   // P9 #1: stills with no citation card
  if (c.kind === "sources") return null;
  if (c.kind === "review") {
    const all = (c.criteria as { label: string; score: number | null; fix: string; status?: string }[]) ?? [];
    const crit = all.filter((x) => x.score != null) as { label: string; score: number; fix: string }[];
    const notShown = all.filter((x) => x.score == null);   // P1-1: "Not shown" / "Not applicable" rows: listed, never scored
    const max = crit.length && crit.every((x) => x.score <= 10) ? 10 : 100;
    return (
      <div className={shell}>
        <div className="flex items-center gap-4">{c.score == null ? <span className="shrink-0 text-[12px] text-muted-foreground">No score: too little shown to check</span> : <ScoreRing v={Number(c.score)} max={100} />}<div className="min-w-0"><p className="text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase">Review ·{String(c.type_label ?? "asset")}</p><p className="mt-0.5 text-[14px] leading-[1.5]">{String(c.verdict || c.summary || "")}</p></div></div>
        {(c.top_fixes as string[])?.length ? <div className="mt-4"><p className="text-[12px] font-medium text-muted-foreground">Fix these first</p><ol className="mt-1.5 grid gap-1.5">{(c.top_fixes as string[]).map((f, i) => <li key={i} className="flex gap-2.5 text-[13.5px] leading-[1.55]"><span className="font-display text-[16px] text-signal">{i + 1}</span><span>{f}</span></li>)}</ol></div> : null}
        {crit.length > 0 && <div className="mt-4 grid gap-1.5">{crit.map((x) => <Bar key={x.label} label={x.label} v={x.score} max={max} />)}</div>}
        {notShown.length > 0 && <ul className="mt-2 grid gap-1 text-[12.5px] text-muted-foreground">{notShown.map((x) => <li key={x.label} className="flex justify-between gap-3"><span className="min-w-0 truncate">{x.label}</span><span className="shrink-0">{x.status || "Not shown"}</span></li>)}</ul>}
        {(c.deep_rewrite || c.rewrite) ? <div className="mt-4"><button onClick={() => setMore(!more)} className="text-[12.5px] font-medium underline decoration-rule underline-offset-2">{more ? "Hide the rewrite" : "Show the rewrite"}</button>{more && <div className="mt-2 rounded-[10px] bg-background px-4 py-3 text-[13.5px]"><Md text={String(c.deep_rewrite || c.rewrite)} /></div>}</div> : null}
      </div>
    );
  }
  if (c.kind === "call") {
    const st = (c.stages as { label: string; score: number }[]) ?? [];
    const leak = c.leak as { label: string; why: string } | null;
    const moms = (c.moments as { ts?: string; said?: string; better?: string; why?: string }[] | null) ?? [];
    const seen = (c.on_screen as { ts?: string; seen?: string }[] | null) ?? [];
    const rec = c.recording as { title?: string; url?: string } | null | undefined;
    return (
      <div className={shell}>
        <div className="flex items-center gap-4"><ScoreRing v={Number(c.overall ?? 0)} max={10} /><div className="min-w-0"><p className="text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase">Sales call review · out of 10</p>{leak && <p className="mt-0.5 text-[14px] leading-[1.5]"><span className="font-medium">Biggest leak: {leak.label}.</span> {leak.why}</p>}</div></div>
        {st.length > 0 && <div className="mt-4 grid gap-1.5">{st.map((x) => <Bar key={x.label} label={x.label} v={x.score} max={10} />)}</div>}
        {rec?.url ? <p className="mt-3 text-[12px] text-muted-foreground">Reviewed from <a href={rec.url} target="_blank" rel="noreferrer" className="underline decoration-rule underline-offset-2">{rec.title || "the recording"}</a></p> : null}
        {moms.length > 0 && <div className="mt-3 grid gap-2" data-testid="call-moments"><p className="text-[10.5px] font-medium tracking-[0.14em] text-muted-foreground uppercase">Key moments</p>{moms.map((m, i) => (
          <div key={i} className="rounded-[10px] border border-border/70 px-3 py-2 text-[13px] leading-[1.5]">
            {m.ts ? <span className="mr-2 rounded bg-muted px-1.5 py-0.5 font-mono text-[11.5px]">{m.ts}</span> : null}<span className="text-muted-foreground">Said: </span>“{m.said}”
            {m.better ? <p className="mt-1"><span className="font-medium">Say instead: </span>{m.better}</p> : null}
            {m.why ? <p className="mt-0.5 text-[12px] text-muted-foreground">{m.why}</p> : null}
          </div>))}</div>}
        {seen.length > 0 && <div className="mt-3 text-[12.5px]" data-testid="call-on-screen"><p className="text-[10.5px] font-medium tracking-[0.14em] text-muted-foreground uppercase">On screen (from the video)</p><ul className="mt-1 grid gap-1">{seen.map((f, i) => <li key={i}><span className="mr-2 font-mono text-[11.5px] text-muted-foreground">{f.ts}</span>{f.seen}</li>)}</ul></div>}
        <p className="mt-3 flex items-center gap-1.5 text-[11.5px] text-muted-foreground"><ShieldCheck size={12} className="text-ok" /> Consent #{String((c.consent as { id?: number })?.id ?? "")} recorded for {((c.consent as { parties?: string[] })?.parties ?? []).join(", ")}</p>
        {c.deep ? <div className="mt-3"><button onClick={() => setMore(!more)} className="text-[12.5px] font-medium underline decoration-rule underline-offset-2">{more ? "Hide the full breakdown" : "Full breakdown: moments, objections, follow-up"}</button>{more && <div className="mt-3"><CallDeep d={c.deep as CallDeepT} /></div>}</div> : null}
      </div>
    );
  }
  if (c.kind === "domain" && Array.isArray(c.rows)) return <DomainCard rows={c.rows as DomainRow[]} note={typeof c.note === "string" ? c.note : undefined} />;
  if (c.kind === "webapp" && c.app && typeof c.app === "object") {   // t936u: a hosted web app gets a card, not just a text link
    const a = c.app as { name?: string; url?: string; published?: boolean; tables?: string[] };
    const url = typeof a.url === "string" && /^(https:\/\/|\/a\/)/.test(a.url) ? a.url : "";
    return (
      <div className={shell} data-testid="webapp-card">
        <p className="text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase">Web app · Beta · {a.published ? "Published" : "Private draft"}</p>
        <p className="mt-1 text-[15px] font-medium">{String(a.name ?? "Your web app")}</p>
        {a.tables?.length ? <p className="mt-1 text-[12.5px] text-muted-foreground">Tables: {a.tables.join(", ")}</p> : null}
        <p className="mt-1 text-[12px] text-muted-foreground">{a.published ? "Anyone with the link can sign up and use it. Say 'take it offline' to hide it." : "Only you can open it. Say 'publish it' when you're happy, or 'add a field…' to change it."}</p>
        {url ? <a href={url} target="_blank" rel="noreferrer" className="mt-3 inline-flex items-center rounded-full border border-foreground bg-foreground px-3.5 py-1.5 text-[12.5px] font-medium text-background">Open app</a> : null}
      </div>
    );
  }
  if (c.kind === "site" && c.site) return <SiteCard site={c.site as Site} label={typeof c.label === "string" ? c.label : undefined} />;
  if (c.kind === "ads_check") return <div className={shell}><p className="text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase">Ad account check</p><p className="mt-1 text-[11.5px] text-warn">{String(c.label)}</p><div className="mt-2 text-[13.5px]"><Md text={String(c.diagnosis ?? "")} /></div></div>;
  if (c.kind === "leads") {
    const items = (c.items as Record<string, string | number>[]) ?? [];
    return (
      <div className={cn(shell, "px-0 py-0")}>
        <div className="flex items-center justify-between gap-3 px-5 pt-4 pb-3"><p className="text-[10.5px] font-medium tracking-[0.14em] text-signal uppercase">{items.length} {String(c.noun ?? "prospects")}</p><span className="rounded-full bg-warn/10 px-2 py-0.5 text-[11px] font-medium text-warn">{String(c.label)}</span></div>
        <div className="max-h-[420px] overflow-auto border-t border-border/70"><table className="w-full text-left text-[12.5px]"><thead className="sticky top-0 bg-card text-muted-foreground"><tr><th className="px-5 py-2 font-medium">Name</th><th className="px-2 py-2 font-medium">Niche</th><th className="px-2 py-2 font-medium">Platform</th><th className="px-5 py-2 text-right font-medium">Fit</th></tr></thead>
          <tbody>{items.map((r, i) => <tr key={i} className="border-t border-border/60"><td className="px-5 py-2">{r.url ? <a href={String(r.url)} target="_blank" rel="noreferrer" className="underline decoration-rule underline-offset-2">{String(r.name ?? r.handle)}</a> : String(r.name ?? r.handle)}</td><td className="px-2 py-2 text-muted-foreground">{String(r.niche ?? "")}</td><td className="px-2 py-2 text-muted-foreground">{String(r.platform ?? "")}</td><td className="px-5 py-2 text-right tabular-nums">{String(r.fit ?? "")}</td></tr>)}</tbody></table></div>
      </div>
    );
  }
  return null;
}

/* ---------- everything made across chats ---------- */
function LibraryView({ open }: { open: (id: number) => void }) {
  const [items, setItems] = React.useState<LibItem[] | null>(null);
  const [f, setF] = React.useState<"all" | "doc" | "creative" | "site">("all");
  const [err, setErr] = React.useState<unknown>();   // F-099: a failed load says so (it used to read as "Nothing here yet")
  const load = React.useCallback(() => { setErr(undefined); setItems(null); fetchLibrary().then((r) => setItems(r.items)).catch((e) => setErr(e)); }, []);
  React.useEffect(load, [load]);
  const shown = (items ?? []).filter((x) => f === "all" || x.type === f);
  return (
    <div className="mx-auto w-full max-w-[980px] px-4 pt-8 pb-12 sm:px-6">
      <p className="text-[11.5px] font-medium tracking-[0.14em] text-muted-foreground uppercase">Library</p>
      <h1 className="font-display mt-2 text-[28px] leading-[1.1]">Everything I've made for you</h1>
      <div className="mt-5 flex gap-2">{(["all", "site", "doc", "creative"] as const).map((k) => <button key={k} onClick={() => setF(k)} className={cn("rounded-full border px-3 py-1 text-[12.5px]", f === k ? "border-foreground bg-foreground text-background" : "border-border bg-card text-muted-foreground hover:text-foreground")}>{k === "all" ? "All" : k === "doc" ? "Documents" : k === "site" ? "Pages" : "Ad creatives"}</button>)}</div>
      {err !== undefined ? <div className="mt-6 grid gap-3"><ErrorBox error={err} /><div><button type="button" onClick={load} className="rounded-full border border-border bg-card px-3 py-1.5 text-[13px] hover:bg-muted">Try again</button></div></div> :
        items === null ? <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{[0, 1, 2].map((i) => <div key={i} className="h-40 animate-pulse rounded-[14px] bg-muted" />)}</div> :
        shown.length === 0 ? <p className="mt-6 rounded-[12px] border border-border bg-card px-4 py-3 text-[13.5px] text-muted-foreground">Nothing here yet. Ask for a webinar, an ad or a review and it lands here too.</p> :
        <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {shown.map((x) => (
            <div key={`${x.type}-${x.id}`} className="flex flex-col overflow-hidden rounded-[14px] border border-border bg-card">
              {x.type === "creative" ? (
                <div className="grid aspect-[4/3] place-items-center bg-background">
                  {x.status === "done" && x.url ? (x.kind === "video" ? <video src={x.url} poster={x.poster} muted playsInline controls preload={x.poster ? "none" : "metadata"} className="max-h-full max-w-full" /> : <img src={x.url} alt={x.title} className="max-h-full max-w-full object-contain" />)
                    : <span className="px-4 text-center text-[12.5px] text-muted-foreground">{x.status === "no_credits" ? "Not rendered: professional renders are out of credits." : x.status === "failed" ? "This render didn't finish. Ask me for another." : x.status === "blocked" ? "Held back by the quality check." : "Rendering…"}</span>}
                </div>
              ) : x.type === "site" && x.url ? <a href={x.url} target="_blank" rel="noreferrer" aria-label={`Open ${x.title} (new tab)`} className="block"><PageThumb url={x.url} label={x.title} className="aspect-[4/3] rounded-none border-0 border-b" /></a>
                : <div className="grid aspect-[4/3] place-items-center bg-primary-soft/60"><FileText size={30} className="text-foreground/50" /></div>}
              <div className="flex flex-1 flex-col gap-1 px-4 py-3">
                <p className="text-[10.5px] font-medium tracking-[0.12em] text-signal uppercase">{x.type === "creative" ? `${x.kind === "video" ? "Video" : "Image"} ad · ${x.source === "inhouse" ? "made in-house" : ["xai", "ai"].includes(String(x.source)) ? (x.kind === "video" ? "AI video" : "AI image") : "professional render"}` : x.type === "site" ? `${x.kind === "webinar" ? "Webinar funnel" : x.kind === "tool" ? "Mini-app" : x.pages?.some(p => p.url.endsWith("/landing")) ? "Landing page" : "VSL funnel"}` + (x.pages?.length ? " · " + x.pages.length + (x.pages.length === 1 ? " page" : " pages") : "") + (x.submissions ? " · " + x.submissions + (x.submissions === 1 ? " entry" : " entries") : "") : x.skill_title ?? "Document"}</p>
                <p className="line-clamp-2 text-[13.5px] font-medium">{x.title}</p>
                <p className="text-[11.5px] text-muted-foreground">{ago(x.created)} · in “{x.thread_title}”</p>
                <div className="mt-auto flex flex-wrap gap-3 pt-2 text-[12.5px]">
                  <button onClick={() => open(x.thread_id)} className="font-medium underline decoration-rule underline-offset-2 hover:text-signal">Open chat</button>
                  {x.type === "site" ? <><a href={x.url} target="_blank" rel="noreferrer" className="text-muted-foreground hover:text-foreground">Open pages</a>{x.zip ? <a href={x.zip} className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground"><Download size={12} /> HTML</a> : null}</> :
                  x.type === "doc" ? <><a href={`${ASK_API}/deliverables/${x.id}/print`} target="_blank" rel="noreferrer" className="text-muted-foreground hover:text-foreground">Print / PDF</a>{x.deck ? <a href={`${ASK_API}/deliverables/${x.id}/deck.pptx`} className="text-muted-foreground hover:text-foreground">Slides</a> : null}</>
                    : x.status === "done" && x.url ? <a href={x.url} download className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground"><Download size={12} /> Download</a> : null}
                </div>
              </div>
              {x.type === "site" && x.kind !== "tool" && x.id && <FunnelConnections slug={String(x.id)} live={!!x.live} landing={x.pages?.some(p=>p.url.endsWith("/landing") || p.label==="Landing page")} />}
            </div>
          ))}
        </div>}
    </div>
  );
}

/** fix3 #2: "take me to my funnels" in chat. A fresh nav card follows its link once (old cards in history only show the link). */
function NavCard({ c }: { c: Record<string, unknown> }) {
  const href = String(c.href || "#/start"); const label = String(c.label || "that screen");
  React.useEffect(() => {
    const fresh = !!c.auto && typeof c.issued === "number" && Date.now() / 1000 - (c.issued as number) < 30;
    if (!fresh) return;
    const t = setTimeout(() => { if (location.hash !== href) location.hash = href.replace(/^#/, ""); }, 700);
    return () => clearTimeout(t);
  }, [c.auto, c.issued, href]);
  return <a href={href} className="flex items-center gap-3 rounded-[12px] border border-border bg-card px-4 py-3 text-[13.5px] hover:border-foreground/30"><ExternalLink size={15} className="text-muted-foreground" /><span className="flex-1">Open {label}</span><ChevronRight size={15} className="text-muted-foreground" /></a>;
}
