/* What it can do: the whole growth-operator cycle as a gallery, with one-click starter prompts. */
import * as React from "react";
import { BarChart3, Megaphone, Package, Target, Users } from "lucide-react";
import type { Me } from "@/lib/api";
import { askAI, GROUP_ORDER, loadCaps, type Capability } from "@/lib/ask";
import { sym } from "@/lib/currency";
import { Badge, ErrorBox, PageHeader, Skeleton, useBrand } from "@/components/ui";

const GI: Record<string, typeof Target> = { Strategy: Target, "Get clients": Users, Marketing: Megaphone, Deliver: Package, "Run the numbers": BarChart3 };

export default function Capabilities({ go }: { me: Me; go: (k: string) => void }) {
  const brand = useBrand();
  const [caps, setCaps] = React.useState<Capability[] | null>(null);
  const [err, setErr] = React.useState<unknown>();
  React.useEffect(() => { loadCaps().then((c) => setCaps(c.capabilities), setErr); }, []);
  return (
    <div>
      <PageHeader eyebrow="The full cycle" title={`What ${brand} can do`}
        subtitle={`Everything it can do, grouped by stage of the growth-operator cycle. Click a prompt to run it, or type your own in the bar at the top. Every answer is based on the programme's training. Where the training is thin it still answers in the same method.`} />
      {err !== undefined ? <ErrorBox error={err} /> : !caps ? <div className="grid gap-4 md:grid-cols-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-44" />)}</div> :
        <div className="grid gap-14">
          {GROUP_ORDER.filter((g) => caps.some((c) => c.group === g)).map((g) => {
            const I = GI[g] ?? Target;
            return (
              <section key={g} aria-label={g}>
                <h2 className="mb-5 flex items-center gap-2.5 text-[13px] font-medium tracking-[0.1em] text-muted-foreground uppercase"><I size={15} className="text-signal" aria-hidden />{g}</h2>
                <div className="grid gap-x-10 gap-y-2 md:grid-cols-2">
                  {caps.filter((c) => c.group === g).map((c) => (
                    <article key={c.key} className="border-t border-rule py-5">
                      <div className="flex items-start justify-between gap-3">
                        <h3 className="text-[16px] font-semibold tracking-[-0.015em]">{c.title}</h3>
                        <span className="flex gap-1.5">{c.outbound && <Badge tone="warn">Drafts to approve</Badge>}{c.key === "media_buying" && <Badge>Practice account</Badge>}</span>
                      </div>
                      <p className="mt-1 text-[13.5px] leading-[1.5] text-muted-foreground">{c.makes}</p>
                      <div className="mt-3 grid gap-1.5">
                        {c.starters.map((s0) => s0.replace(/£/g, sym())).map((s) => (   /* QA audit 8 Dec: the example prompts carry the workspace's currency, not a fixed pound sign */
                          <button key={s} type="button" onClick={() => askAI(s)} className="group flex items-center justify-between gap-3 rounded-[10px] px-3 py-2 text-left text-[13.5px] ring-1 ring-[color-mix(in_oklab,var(--foreground)_10%,transparent)] transition-colors hover:bg-card hover:ring-[color-mix(in_oklab,var(--signal)_45%,transparent)]">
                            <span>“{s}”</span><span aria-hidden className="text-[12px] text-muted-foreground group-hover:text-signal">Run →</span>
                          </button>))}
                      </div>
                    </article>))}
                </div>
              </section>);
          })}
          <p className="text-[12.5px] text-muted-foreground">Prefer the hands-on tools? <button className="underline underline-offset-2 hover:text-foreground" onClick={() => go("ads")}>Ads ops</button>, <button className="underline underline-offset-2 hover:text-foreground" onClick={() => go("queue")}>Approval queue</button> and <button className="underline underline-offset-2 hover:text-foreground" onClick={() => go("deliverables")}>Deliverables</button> are all in the sidebar.</p>
        </div>}
    </div>
  );
}
