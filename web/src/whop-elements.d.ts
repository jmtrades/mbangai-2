/* Type shim for the Whop checkout packages until they are installed (npm install @whop/elements-react @whop/elements).
   Shapes follow https://docs.whop.com/developer/guides/embed-checkout as read on 25 Nov 2026. */
declare module "@whop/elements-react" {
  import * as React from "react";
  export type Completion = { result: string; paymentId?: string };
  export const WhopElements: React.FC<{ elements: unknown; environment?: "sandbox" | "production"; children?: React.ReactNode }>;
  export const Checkout: React.FC<{ plan: string; metadata?: Record<string, string>; returnUrl: string; onComplete?: (c: Completion) => void; children?: React.ReactNode }>;
  export const CheckoutElement: React.FC;
}
declare module "@whop/elements" {
  export function loadWhop(): unknown;
}
