/* Addendum c87a9f85 P1-3: one currency for the signed-in app. /api/me carries the member's profile currency (ISO code); every money
   label, placeholder and example in member chrome reads it from here. No symbol is guessed when the member hasn't said which. */
const SYMBOL: Record<string, string> = { GBP: "£", USD: "$", EUR: "€", AUD: "A$", CAD: "C$", NZD: "NZ$" };
let code = "";

export function setCurrency(c?: string | null) { code = String(c || "").toUpperCase(); }
export const currencyCode = () => code;
/** The member's symbol, or "" when their profile doesn't say (never a guessed £). */
export const sym = () => SYMBOL[code] ?? "";
/** "$3,000" for a USD member, "3,000" when no currency is set. Never converts the number. */
export const amount = (n: number) => `${sym()}${Math.round(n).toLocaleString(code === "GBP" ? "en-GB" : "en-US")}`;
/** An example price for placeholders and prompts ("$3,000", or "3,000" with no currency). */
export const example = (n: string) => `${sym()}${n}`;
/** True when a typed price already starts with a currency symbol or code. */
export const hasSymbol = (s: string) => /^\s*(?:[£$€]|A\$|C\$|NZ\$|US\$|GBP|USD|EUR|AUD|CAD|NZD)/i.test(s);
