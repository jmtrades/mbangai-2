/* F-002 / M-1: the one out-of-credits card. Used in AI chat (in place of the answer), under every build button (through ErrorBox)
   and on the Credits page. The words and the button come from the server's 402 body / /api/credits, so every screen says the same.
   Kept free of ui.tsx imports so ErrorBox can render it without a circular import. */
import { ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";

export const OUT_MSG = "You've used this month's credits. You can buy more on the Credits page, or wait for your monthly allowance to refresh. Nothing you've made is lost.";
export interface OutButton { label: string; sub?: string; page?: string }
const CLOSED: OutButton = { label: "Join the paid-plan list", sub: "Paid plans open soon", page: "/credits" };

/** The 402 body when an error is the out-of-credits answer, else null. */
export function outOfCreditsBody(e: unknown): { message?: string; button?: OutButton; resume_token?: string } | null {
  return e instanceof ApiError && e.status === 402 && e.body?.code === "out_of_credits" ? (e.body as { message?: string; button?: OutButton; resume_token?: string }) : null;
}

export function OutOfCredits({ message, button, className }: { message?: string; button?: OutButton; className?: string }) {
  const b = button?.label ? button : CLOSED;
  return (
    <div role="alert" className={cn("grid gap-3 rounded-[10px] px-4 py-3 ring-1 ring-[color-mix(in_oklab,var(--warn)_40%,transparent)] sm:flex sm:items-center sm:justify-between", className)}>
      <p className="max-w-[60ch] text-[14px] leading-[1.5]">{message || OUT_MSG}</p>
      <div className="grid gap-1 sm:shrink-0 sm:text-right">
        <a href={`#${b.page || "/credits"}`}
          className="inline-flex min-h-[44px] w-full items-center justify-center rounded-[8px] bg-foreground px-4 text-[14px] font-medium text-background sm:w-auto">
          {b.label}
        </a>
        {b.sub && <span className="text-[12.5px] text-muted-foreground">{b.sub}</span>}
      </div>
    </div>
  );
}
