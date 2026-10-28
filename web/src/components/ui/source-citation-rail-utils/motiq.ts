/* local: hand-written stand-ins for the helpers the 21st "Source Citation Rail" imports (its registry ships them separately and
   they were not part of the retrieval). Same names and behaviour the rail expects. */
import * as React from "react";
import type { Variants } from "motion/react";

export function useReducedMotion(): boolean {
  const q = "(prefers-reduced-motion: reduce)";
  const [reduce, set] = React.useState(() => typeof window !== "undefined" && window.matchMedia?.(q).matches);
  React.useEffect(() => {
    const m = window.matchMedia?.(q); if (!m) return;
    const on = () => set(m.matches); m.addEventListener("change", on); return () => m.removeEventListener("change", on);
  }, []);
  return !!reduce;
}

export function useCopy(timeout = 1600) {
  const [copied, setCopied] = React.useState(false);
  const copy = React.useCallback(async (text: string) => {
    try { await navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), timeout); } catch { setCopied(false); }
  }, [timeout]);
  return { copied, copy };
}

export function useDisclosure({ idPrefix = "disclosure", defaultOpen = false }: { idPrefix?: string; defaultOpen?: boolean } = {}) {
  const uid = React.useId().replace(/:/g, "");
  const [open, setOpen] = React.useState(defaultOpen);
  const triggerId = `${idPrefix}-t-${uid}`, panelId = `${idPrefix}-p-${uid}`;
  return {
    open, setOpen,
    triggerProps: { id: triggerId, "aria-expanded": open, "aria-controls": panelId, onClick: () => setOpen((o) => !o) },
    panelProps: { id: panelId, role: "region" as const, "aria-labelledby": triggerId },
  };
}

/** Scroll an element into view inside its nearest scrollable ancestor only (never the page). */
export function scrollIntoViewWithin(el: HTMLElement | null | undefined, { smooth = true }: { smooth?: boolean } = {}) {
  if (!el) return;
  let p: HTMLElement | null = el.parentElement;
  while (p && p !== document.body) {
    const s = getComputedStyle(p);
    if (/(auto|scroll)/.test(s.overflowY) && p.scrollHeight > p.clientHeight) break;
    p = p.parentElement;
  }
  if (!p || p === document.body) return;
  const er = el.getBoundingClientRect(), pr = p.getBoundingClientRect();
  if (er.top < pr.top || er.bottom > pr.bottom) p.scrollTo({ top: p.scrollTop + (er.top - pr.top) - 8, behavior: smooth ? "smooth" : "auto" });
}

export const streamItemVariants: Variants = {
  initial: { opacity: 0, y: 4 },
  animate: { opacity: 1, y: 0 },
  exit: { opacity: 0, y: -4 },
};
