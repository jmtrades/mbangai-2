/* t858u (Junior, 2 Dec 2026): "extremely simple: one chat screen". The SIMPLE layout is the default: one chat is home, with a
   thin rail (new chat, chat history, one menu). Every other screen still exists at its own #/route and opens from that one menu.
   "Classic layout" in the menu brings back the old rail and top bar for this browser only (localStorage), and can be switched back. */
import * as React from "react";

const KEY = "opai-layout";
const EV = "opai-layout-change";
export function isSimple(): boolean { return true; }   // launch 11 Dec (Junior, t1050u): the classic layout is gone; everyone gets the one layout
export function setSimple(v: boolean) {
  try { localStorage.setItem(KEY, v ? "simple" : "classic"); } catch { /* private mode: stays simple */ }
  window.dispatchEvent(new Event(EV));
}
export function useSimpleLayout(): [boolean, (v: boolean) => void] {
  const [on, setOn] = React.useState(isSimple);
  React.useEffect(() => { const f = () => setOn(isSimple()); addEventListener(EV, f); addEventListener("storage", f); return () => { removeEventListener(EV, f); removeEventListener("storage", f); }; }, []);
  return [on, setSimple];
}

