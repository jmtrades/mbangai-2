import { ASK_API } from "@/lib/brand";
/* Ask the assistant: client types and helpers for /api/ask (operator_ai/api_ask.py). */
import { api } from "@/lib/api";

export interface Capability { key: string; stage: string; group: string; title: string; makes: string; starters: string[]; screen: string; outbound: boolean }
export interface Caps { brand: string; capabilities: Capability[] }
export interface DelivSource { ref: string; title?: string; method?: string; source_type?: "course" | "library" | "third_party"; source_label?: string; kind?: string; file?: string; lines?: string; quote?: string }
export interface Deliverable {
  id: number; owner: string; skill: string; title: string; request: string; markdown: string; sources: DelivSource[]; created: number; demo: number;
  stage: string; skill_title: string; run_id?: number; site?: import("@/components/SiteCard").Site | null;
  meta: { ai?: boolean; flags?: string[]; queued?: number[]; practice_build?: { campaign: { name: string; status: string }; adsets: { name: string; daily_budget: number; status: string }[]; note: string } };
}
export interface AskOut { request: string; skills: string[]; route: string; queued: number; ai: boolean; deliverables: { id: number; skill: string; stage: string; title: string; flags: string[]; practice_build: boolean; queued: number }[] }

let capsP: Promise<Caps> | null = null;
export const loadCaps = () => (capsP ??= api<Caps>(`${ASK_API}/capabilities`).catch((e) => { capsP = null; throw e; }));

/** Open the Ask screen with a request. The timestamp makes the same request run again when asked twice. */
export function askAI(text: string) {
  const t = text.trim(); if (!t) return;
  location.hash = `/agent?ask=${encodeURIComponent(t)}`;   // one front door: every "ask" lands in the AI chat
}
export const hashParams = () => new URLSearchParams(location.hash.split("?")[1] ?? "");

export const GROUP_ORDER = ["Strategy", "Get clients", "Marketing", "Deliver", "Run the numbers"];
