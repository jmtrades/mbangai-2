import type { Me } from "@/lib/api";
export default function Queue(_: { me: Me; go: (k: string) => void }) { return <p>Coming next.</p>; }
