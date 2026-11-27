// Launch day P0-09: every write the app makes carries the double-submit token.
// The server hands out the opai_csrf cookie with the session and refuses a signed-in POST / PUT / PATCH / DELETE whose
// X-CSRF-Token header doesn't repeat it (operator_ai/csrf_guard.py). Another site can't read the cookie or set the header.
// This module is the FIRST import of both entries (main.tsx and door/main.tsx), so it is in place before any request starts.
// It wraps fetch and XMLHttpRequest once; only same-origin writes get the header, and a header set by the caller is kept.
const UNSAFE = /^(POST|PUT|PATCH|DELETE)$/i;
const NAME = "opai_csrf";
const HEADER = "X-CSRF-Token";

export function csrfToken(): string {
  if (typeof document === "undefined") return "";
  const m = document.cookie.match(new RegExp("(?:^|;\\s*)" + NAME + "=([^;]+)"));
  return m ? decodeURIComponent(m[1]) : "";
}

function sameOrigin(url: string): boolean {
  try { return new URL(url, location.href).origin === location.origin; } catch { return false; }
}

type Marked = XMLHttpRequest & { __csrf?: boolean };

export function installCsrf(): void {
  if (typeof window === "undefined") return;
  const w = window as Window & { __opaiCsrf?: boolean };
  if (w.__opaiCsrf) return;
  w.__opaiCsrf = true;

  const plainFetch = window.fetch.bind(window);
  window.fetch = (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const isReq = typeof Request !== "undefined" && input instanceof Request;
    const method = init?.method || (isReq ? (input as Request).method : "GET");
    const url = typeof input === "string" ? input : input instanceof URL ? input.href : (input as Request).url;
    if (UNSAFE.test(method) && sameOrigin(url)) {
      const t = csrfToken();
      if (t) {
        const h = new Headers(init?.headers || (isReq ? (input as Request).headers : undefined));
        if (!h.has(HEADER)) h.set(HEADER, t);
        init = { ...(init || {}), headers: h };
      }
    }
    return plainFetch(input, init);
  };

  const open = XMLHttpRequest.prototype.open;
  const send = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (this: Marked, method: string, url: string | URL, ...rest: unknown[]) {
    this.__csrf = UNSAFE.test(method) && sameOrigin(String(url));
    return (open as (...a: unknown[]) => void).call(this, method, url, ...rest);
  } as typeof XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.send = function (this: Marked, body?: Document | XMLHttpRequestBodyInit | null) {
    if (this.__csrf) {
      const t = csrfToken();
      if (t) { try { this.setRequestHeader(HEADER, t); } catch { /* the caller already sent it */ } }
    }
    return send.call(this, body);
  };
}

installCsrf();
