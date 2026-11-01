#!/usr/bin/env bash
# Free member-facing link via Tailscale Funnel: https://<host>.<tailnet>.ts.net -> locked proxy 127.0.0.1:8860 (same proxy ngrok uses).
# Why not Cloudflare quick tunnels: this box's egress blocks the Cloudflare tunnel edge (*.argotunnel.com / h2.cftunnel.com, ports
# 7844 and 443: TLS EOF, checked 1 Nov 2026), so cloudflared gets a URL but every request 530s. Tailscale's control/DERP on 443 work.
# Funnel: free plan, no interstitial page, no request quota, stable URL (machine name + tailnet name; it does NOT change on restart).
# Needs a one-time sign-in to a free Tailscale account (`login` prints the link) and Funnel allowed in that tailnet's policy.
# The ngrok link (scripts/public_prod.sh) keeps running alongside; nothing here touches it, the proxy, or the app workers.
# Usage: scripts/public_ts.sh login|start|status|url|ensure|make-primary|unprimary|stop
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD; PORT=8860; BIN=/home/box/tools/tailscale; ST=/home/box/.local/share/tailscale; SOCK=$ST/tailscaled.sock
P=$ROOT/data/public_prod; LOG=$P/logs; URLF=$ROOT/data/public_url_ts.txt; mkdir -p "$LOG" "$ST"; chmod 700 "$ST"
TS="$BIN/tailscale --socket=$SOCK"; HOST=${TS_HOSTNAME:-mbang-ai}
ev() { echo "$(date '+%F %T %Z') $*" >>"$LOG/ts_events.log"; }
daemon_up() { $TS status --json >/dev/null 2>&1 || $TS status 2>&1 | grep -qiE 'Logged out|NeedsLogin|stopped'; }
start_daemon() {
  pgrep -f "$BIN/tailscaled .*--socket=$SOCK" >/dev/null && return 0
  setsid nohup "$BIN/tailscaled" --tun=userspace-networking --statedir="$ST" --socket="$SOCK" --port=0 >>"$ST/tailscaled.log" 2>&1 </dev/null 9>&- &
  ev "tailscaled started pid $!"; sleep 4; }
state() { $TS status --json 2>/dev/null | python3 -c 'import sys,json; print(json.load(sys.stdin).get("BackendState",""))' 2>/dev/null; }
dns() { $TS status --json 2>/dev/null | python3 -c 'import sys,json; print((json.load(sys.stdin).get("Self") or {}).get("DNSName","").rstrip("."))' 2>/dev/null; }
pub_url() { local d; d=$(dns); [ -n "$d" ] && echo "https://$d"; }
public_ok() { local U; U=$(pub_url); [ -n "$U" ] && curl -s -m 15 "$U/health" 2>/dev/null | grep -q '"ok": *true'; }
funnel_on() { $TS funnel status 2>/dev/null | grep -q "127.0.0.1:$PORT"; }
enable_funnel() { timeout 30 $TS funnel --bg --yes --https=443 "http://127.0.0.1:$PORT" >>"$LOG/ts_funnel.log" 2>&1; }
record_url() { local U old; U=$(pub_url); [ -n "$U" ] || return; old=$(head -1 "$URLF" 2>/dev/null)
  if [ "$U" != "$old" ]; then { echo "$U"; echo "# since $(date '+%F %T %Z') (Tailscale Funnel; previous: ${old:-none})"; } >"$URLF"; ev "url $U (was ${old:-none})"; fi; }
sync_primary() {   # primary_url = the link the app puts in invite/funnel/webinar links (oauth_connect.public_base); only while healthy
  [ -f "$P/ts_primary" ] || { rm -f "$P/primary_url"; return; }
  if public_ok; then echo 0 >"$P/ts_fails"; pub_url >"$P/primary_url.tmp" && mv "$P/primary_url.tmp" "$P/primary_url"
  else f=$(( $(cat "$P/ts_fails" 2>/dev/null || echo 0) + 1 )); echo $f >"$P/ts_fails"
    [ $f -ge 3 ] && [ -f "$P/primary_url" ] && { rm -f "$P/primary_url"; ev "funnel unhealthy x$f: links fall back to the ngrok URL"; }; fi; }
case "${1:-status}" in
  login) start_daemon; s=$(state); [ "$s" = Running ] && { echo "already signed in: $(pub_url)"; exit 0; }
         timeout 25 $TS up --hostname="$HOST" --timeout=20s 2>&1 | grep -oE 'https://login\.tailscale\.com/[^ ]+' | head -1 ;;
  start|ensure) [ -f "$P/ts_stopped" ] && [ "$1" = ensure ] && exit 0; rm -f "$P/ts_stopped"
         start_daemon; [ "$(state)" = Running ] || { [ "$1" = start ] && echo "not signed in yet: run scripts/public_ts.sh login"; exit 0; }
         funnel_on || { enable_funnel; funnel_on && ev "funnel enabled -> 127.0.0.1:$PORT" || ev "funnel enable FAILED (see ts_funnel.log; tailnet policy may need Funnel allowed)"; }
         record_url; sync_primary; [ "$1" = start ] && { pub_url; public_ok && echo "public /health ok" || echo "public /health FAILING"; } ;;
  make-primary) touch "$P/ts_primary"; sync_primary; cat "$P/primary_url" 2>/dev/null || echo "not healthy yet: links stay on ngrok" ;;
  unprimary) rm -f "$P/ts_primary" "$P/primary_url"; echo "links back on the ngrok URL" ;;
  url) pub_url || echo "no Tailscale URL (not signed in)" ;;
  status) echo "daemon: $(state || echo down)"; echo "url: $(pub_url || echo none)"; funnel_on && echo "funnel -> :$PORT on" || echo "funnel off"
          public_ok && echo "public /health ok" || echo "public /health FAILING"; [ -f "$P/primary_url" ] && echo "member links use it" || echo "member links use ngrok" ;;
  stop) touch "$P/ts_stopped"; timeout 15 $TS funnel --https=443 off >/dev/null 2>&1; rm -f "$P/primary_url"; echo "funnel off (guard paused until next start)" ;;
esac
