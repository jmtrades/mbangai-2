/* D9: who answers the call. A native select (not pill tabs): picking "Appointment setter" or "Student coach" always switches, and the
   chosen mode's description shows underneath. Only the modes this role may use are listed. */
export function ModePicker({ modes, value, onChange }: { modes: Record<string, string>; value: string; onChange: (v: string) => void }) {
  const keys = Object.keys(modes);
  const label = (k: string) => (k === "setter" ? "Appointment setter" : "Student coach");
  if (keys.length < 2) return <p className="text-[13px]"><span className="font-medium">{label(keys[0] ?? "coach")}</span>{modes[keys[0] ?? "coach"] ? <span className="text-muted-foreground"> · {modes[keys[0] ?? "coach"]}</span> : null}</p>;
  return (
    <label className="grid gap-1 text-[13px]"><span className="font-medium">Who answers</span>
      <select data-testid="voice-mode" className="h-9 max-w-full rounded-md bg-card px-2 ring-1 ring-border" value={value} onChange={(e) => onChange(e.target.value)}>
        {keys.map((k) => <option key={k} value={k}>{label(k)}</option>)}
      </select>
      {modes[value] && <span className="text-muted-foreground">{modes[value]}</span>}
    </label>
  );
}
