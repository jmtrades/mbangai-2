/* D3 (J4): test and QA workspaces ("TEST ... DELETE ME", "QA LIVETEST", "(test 2)") are hidden from the owner's lists by default.
   The server decides what counts as a test or demo workspace (workspace_kind.why, one rule for every owner page); totals and the support queue already leave them out.
   The choice is remembered in this browser only. */
import * as React from "react";

const KEY = "opai-show-test-workspaces";
const EVT = "opai-show-test-workspaces";

/** Server-filtered lists start with real members on each visit. */
export function usePageTestFilter(): [boolean, (v: boolean) => void] {
  return React.useState(false);
}

export function useShowTest(): [boolean, (v: boolean) => void] {
  const read = () => { try { return localStorage.getItem(KEY) === "1"; } catch { return false; } };
  const [on, setOn] = React.useState(read);
  React.useEffect(() => { const h = () => setOn(read()); addEventListener(EVT, h); return () => removeEventListener(EVT, h); }, []);
  const set = (v: boolean) => { try { localStorage.setItem(KEY, v ? "1" : "0"); } catch { /* private mode */ } setOn(v); dispatchEvent(new Event(EVT)); };
  return [on, set];
}

/** Keep real rows; test rows only when the owner chose to show them. */
export function withoutTests<T>(rows: T[], isTest: (r: T) => boolean, show: boolean): T[] {
  return show ? rows : rows.filter((r) => !isTest(r));
}

export function TestToggle({ count, show, onChange }: { count: number; show: boolean; onChange: (v: boolean) => void }) {
  if (!count && !show) return null;
  return (
    <label className="inline-flex items-center gap-2 text-[12.5px] text-muted-foreground" data-testid="show-test-workspaces">
      <input type="checkbox" checked={show} onChange={(e) => onChange(e.target.checked)} />
      Show test and demo workspaces ({count}){show ? "" : ", hidden"}
    </label>
  );
}

export function TestTag() {
  return <span className="rounded-[5px] px-1.5 py-px text-[10.5px] font-medium text-warn ring-1 ring-warn/40">TEST</span>;
}
