import { ASK_API } from "@/lib/brand";
/* Ask the assistant: client types and helpers for /api/ask (operator_ai/api_ask.py). */
import { api } from "@/lib/api";

export interface Capability { key: string; stage: string; group: string; title: string; makes: string; starters: string[]; screen: string; outbound: boolean }
export interface Caps { brand: string; capabilities: Capability[] }
export interface DelivSource { ref: string; title?: string; method?: string; source_type?: "course" | "library" | "third_party"; source_label?: string; kind?: string; file?: string; lines?: string; quote?: string }
export interface Deliverable {
  id: number; owner: string; skill: string; title: string; request: string; markdown: string; sources: DelivSource[]; created: number; demo: number;
  stage: string; skill_title: string; run_id?: number; site?: import("@/components/SiteCard").Site | null;
  meta: { version?: number; ai?: boolean; fallback_label?: string; flags?: string[]; queued?: number[]; deck?: { design?: boolean; pptx?: string; pdf?: string; html?: string }; practice_build?: { campaign: { name: string; status: string }; adsets: { name: string; daily_budget: number; status: string }[]; note: string } };
}
export interface AskOut { request: string; skills: string[]; route: string; queued: number; ai: boolean; deliverables: { id: number; skill: string; stage: string; title: string; flags: string[]; practice_build: boolean; queued: number }[] }

let capsP: Promise<Caps> | null = null;
export const loadCaps = () => (capsP ??= api<Caps>(`${ASK_API}/capabilities`).catch((e) => { capsP = null; throw e; }));

/* Audit Dec 2026 (security 3): "#/agent?ask=<text>" used to SEND that text as the signed-in member the moment the page opened, so one
   click on a crafted link (in an email, on another site) spent the member's credits and started work in their name. Now only an ask the
   member started inside this app is sent on arrival: the click marks it in this tab's session storage, which no other site can write.
   Anything else that arrives in the address is put in the message box for the member to read and send themselves. */
const ASK_OK = "opai_ask_ok";
export function allowAsk(text: string) { try { sessionStorage.setItem(ASK_OK, text.trim()); } catch { /* no storage: the ask is prefilled, not sent */ } }
export function takeAsk(text: string) {
  try { const ok = sessionStorage.getItem(ASK_OK) === text.trim(); sessionStorage.removeItem(ASK_OK); return ok; } catch { return false; }
}
if (typeof document !== "undefined") {   // a real click on one of this app's own "#/agent?ask=" links counts as started here
  document.addEventListener("click", (e) => {
    if (!e.isTrusted) return;
    const a = (e.target as Element | null)?.closest?.("a[href]"); const h = a?.getAttribute("href") ?? "";
    if (!h.startsWith("#/agent?")) return;
    const q = new URLSearchParams(h.split("?")[1] ?? "").get("ask"); if (q) allowAsk(q);
  }, true);
}

/** Open the Ask screen with a request. The timestamp makes the same request run again when asked twice. */
export function askAI(text: string) {
  const t = text.trim(); if (!t) return;
  allowAsk(t);
  location.hash = `/agent?ask=${encodeURIComponent(t)}`;   // one front door: every "ask" lands in the AI chat
}
export const hashParams = () => new URLSearchParams(location.hash.split("?")[1] ?? "");

export const GROUP_ORDER = ["Strategy", "Get clients", "Marketing", "Deliver", "Run the numbers"];
