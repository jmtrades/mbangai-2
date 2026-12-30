export function percent(value: number | null, minimum?: number) {
  if (value === null) return null;
  const rounded = Math.round(value * 10) / 10;
  return minimum !== undefined && value < minimum && rounded >= minimum
    ? Math.floor(value * 10) / 10 : rounded;
}

type StageRate = { display_pct?: number | null; rate_pct: number | null; benchmark: string | { min_pct: number } };

export function rateOf(stage: StageRate) {
  return percent(stage.display_pct ?? stage.rate_pct, typeof stage.benchmark === "string" ? undefined : stage.benchmark.min_pct);
}

export function DiagnosticRate({ stage }: { stage: StageRate }) {
  const rate = rateOf(stage);
  return rate === null ? "–" : rate + "%";
}

export function libraryQuery(params: URLSearchParams, skill: string, q: string) {
  const for_client = params.get("client") || params.get("for_client") || "";
  return new URLSearchParams({ collapse: "1", for_client, ...(skill && { skill }), ...(q && { q }) });
}

export function slotPrompt(text: string) {
  return "Before sending, add " + text.trim().replace(/\.$/, "") + ".";
}
