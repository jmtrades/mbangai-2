/* P47: one dialog behaviour for every modal in the app and the public door. While `active`:
   - Escape calls onClose;
   - Tab / Shift+Tab stay inside the dialog (focus trap);
   - focus moves to the first focusable control on open (or the dialog itself) and returns to the opener on close.
   Imported by both bundles, so it must not pull in lib/brand or the API client. */
import * as React from "react";

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

export function focusables(root: HTMLElement | null): HTMLElement[] {
  if (!root) return [];
  return Array.from(root.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((el) => el.offsetParent !== null || el === document.activeElement);
}

export function useDialog(ref: React.RefObject<HTMLElement | null>, onClose: () => void, active = true, opts: { autoFocus?: boolean } = {}) {
  const { autoFocus = true } = opts;
  const closeRef = React.useRef(onClose); closeRef.current = onClose;
  React.useEffect(() => {
    if (!active) return;
    const opener = document.activeElement as HTMLElement | null;
    const node = ref.current;
    if (autoFocus) {
      const first = focusables(node)[0];
      if (first) first.focus(); else if (node) { if (!node.hasAttribute("tabindex")) node.setAttribute("tabindex", "-1"); node.focus(); }
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.stopPropagation(); closeRef.current(); return; }
      if (e.key !== "Tab" || !ref.current) return;
      const list = focusables(ref.current);
      if (!list.length) { e.preventDefault(); return; }
      const first = list[0], last = list[list.length - 1], cur = document.activeElement as HTMLElement | null;
      if (e.shiftKey && (cur === first || !ref.current.contains(cur))) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && (cur === last || !ref.current.contains(cur))) { e.preventDefault(); first.focus(); }
    };
    document.addEventListener("keydown", onKey, true);
    return () => {
      document.removeEventListener("keydown", onKey, true);
      if (opener && document.contains(opener)) opener.focus();
    };
  }, [active, autoFocus, ref]);
}
