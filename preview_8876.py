"""Staging preview for the agent-v1 branch: serves web/dist and proxies /api to :8875. Unlike preview_8872 it streams
text/event-stream responses through chunk by chunk, so the chat's live steps work here exactly as on the real server."""
import http.server, urllib.request, urllib.error, os
DIST = os.environ.get("PREVIEW_DIST", "/workspace/operator-ai-agent/web/dist"); UP = os.environ.get("PREVIEW_UP", "http://127.0.0.1:8875")
PORT = int(os.environ.get("PREVIEW_PORT", "8876"))
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None   # pass 3xx (site form posts) straight to the browser
_OPEN = urllib.request.build_opener(_NoRedirect)
class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def _proxy(self):
        n = int(self.headers.get("Content-Length") or 0); body = self.rfile.read(n) if n else None
        hd = {k: v for k, v in self.headers.items() if k.lower() not in ("host", "content-length", "connection", "accept-encoding")}
        req = urllib.request.Request(UP + self.path, data=body, headers=hd, method=self.command)
        try: r = _OPEN.open(req, timeout=900)
        except urllib.error.HTTPError as e: r = e
        sse = "text/event-stream" in (r.headers.get("Content-Type") or "")
        self.send_response(r.status if hasattr(r, "status") else r.code)
        for k, v in r.headers.items():
            if k.lower() in ("transfer-encoding", "connection", "content-length"): continue
            if k.lower() == "set-cookie": v = v.replace("; Secure", "").replace("; secure", "")
            self.send_header(k, v)
        if sse:
            self.send_header("Connection", "close"); self.end_headers(); self.close_connection = True
            try:
                while True:
                    chunk = r.read1(65536)   # de-chunked by http.client, forwarded as soon as it arrives
                    if not chunk: break
                    self.wfile.write(chunk); self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError): pass
            return
        data = r.read(); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def _static(self):
        p = self.path.split("?")[0]
        if p.startswith("/preview/"): p = p[len("/preview"):]
        f = os.path.join(DIST, p.lstrip("/")) if p not in ("/", "") else ""
        if not f or not os.path.isfile(f): f = os.path.join(DIST, "index.html")
        data = open(f, "rb").read(); self.send_response(200)
        ct = "text/html" if f.endswith(".html") else "application/javascript" if f.endswith(".js") else "text/css" if f.endswith(".css") else "image/svg+xml" if f.endswith(".svg") else "font/woff2" if f.endswith(".woff2") else "image/png" if f.endswith(".png") else "application/octet-stream"
        self.send_header("Content-Type", ct); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
    def do_GET(self): self._proxy() if self.path.startswith(("/api", "/static/creatives", "/media", "/s/")) else self._static()
    def do_POST(self): self._proxy()
    def do_DELETE(self): self._proxy()
    def do_PUT(self): self._proxy()
    def do_PATCH(self): self._proxy()
    def log_message(self, *a): pass
http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
