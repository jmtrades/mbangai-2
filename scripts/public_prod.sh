#!/usr/bin/env bash
# Public front door for the REAL owner instance: locked proxy (operator_ai/public_proxy.py) on 127.0.0.1:8860 -> owner app :8850,
# plus a free tunnel. :8850 itself is never exposed or restarted here (scripts/watchdog.sh owns it).
# Usage: scripts/public_prod.sh start|stop|status|url|loop      TUNNEL=cloudflared|ngrok|localtunnel (default: try in that order)
# ngrok needs NGROK_AUTHTOKEN (free account) in $OPERATOR_SECRETS_FILE, optionally NGROK_DOMAIN (the free static *.ngrok-free.app
# domain = a URL that never changes). Read in-process, never printed. crl_noverify: this box's egress breaks ngrok's CRL download
# (TLS itself verifies fine; checked with `ngrok diagnose` 28 Oct 2026).
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT=$PWD; PORT=8860; P=$ROOT/data/public_prod; LOG=$P/logs; mkdir -p "$LOG"; chmod 700 "$P"
URL_MD=/workspace/strategy/MBANG_PITCH/PUBLIC_DEMO_URL.md
PWFILE=$ROOT/data/live_owner_password.txt
TOOLS=/home/box/tools/tunnels; SECRETS=${OPERATOR_SECRETS_FILE:-/home/box/.config/growthops/secrets.env}
TUNNELS=${TUNNEL:-ngrok cloudflared localtunnel}

proxy_up() { curl -s -m 10 -o /dev/null -w '%{http_code}' http://127.0.0.1:$PORT/health | grep -q 200; }
start_proxy() {
  pkill -f "uvicorn operator_ai.public_proxy:app --host 127.0.0.1 --port $PORT" 2>/dev/null; sleep 1   # only OUR port: staging proxies on other ports are left alone
  UPS=$(cat "$P/upstreams" 2>/dev/null | tr -d ' \n')   # multi-worker (scripts/workers.sh): sticky routing over N app ports
  OPERATOR_PUBLIC_UPSTREAMS="$UPS" setsid nohup .venv/bin/uvicorn operator_ai.public_proxy:app --host 127.0.0.1 --port $PORT --no-server-header --no-access-log \
    >>"$LOG/proxy.log" 2>&1 9>&- &
  echo $! >"$P/proxy.pid"
}
stop_tunnel() { [ -f "$P/tunnel.pid" ] && kill "$(cat "$P/tunnel.pid")" 2>/dev/null; pkill -f "cloudflared tunnel --no-autoupdate --protocol http2 --url http://127.0.0.1:$PORT" 2>/dev/null; pkill -f "ngrok http 127.0.0.1:$PORT" 2>/dev/null; pkill -f "lt --port $PORT" 2>/dev/null; rm -f "$P/tunnel.pid" "$P/url"; }
start_tunnel() {   # tries each tunnel; writes the public URL to $P/url only after it serves /health from outside
  stop_tunnel
  for t in $TUNNELS; do
    : >"$LOG/tunnel.log"
    case $t in
      cloudflared) command -v cloudflared >/dev/null || continue
        setsid nohup cloudflared tunnel --no-autoupdate --protocol http2 --url http://127.0.0.1:$PORT >>"$LOG/tunnel.log" 2>&1 9>&- & ;;
      ngrok) [ -x "$TOOLS/ngrok" ] && grep -q '^NGROK_AUTHTOKEN=' "$SECRETS" 2>/dev/null || continue
        printf 'version: "3"\nagent:\n  crl_noverify: true\n' >"$P/ngrok.yml"
        ( export NGROK_AUTHTOKEN="$(grep '^NGROK_AUTHTOKEN=' "$SECRETS" | head -1 | cut -d= -f2-)"
          D="$(grep '^NGROK_DOMAIN=' "$SECRETS" 2>/dev/null | head -1 | cut -d= -f2-)"
          exec setsid nohup "$TOOLS/ngrok" http 127.0.0.1:$PORT --config "$P/ngrok.yml" ${D:+--url "https://$D"} --log stdout --log-format logfmt ) >>"$LOG/tunnel.log" 2>&1 9>&- </dev/null & ;;
      localtunnel) [ -x "$TOOLS/node_modules/.bin/lt" ] || continue
        setsid nohup "$TOOLS/node_modules/.bin/lt" --port $PORT --local-host 127.0.0.1 >>"$LOG/tunnel.log" 2>&1 9>&- & ;;
      *) continue ;;
    esac
    echo $! >"$P/tunnel.pid"
    for _ in $(seq 1 30); do
      sleep 2; U=$(grep -oE 'https://[a-z0-9-]+\.(trycloudflare\.com|ngrok-free\.app|ngrok-free\.dev|ngrok\.app|loca\.lt)' "$LOG/tunnel.log" | head -1)
      [ -n "$U" ] && break
    done
    if [ -n "${U:-}" ]; then
      for _ in $(seq 1 10); do
        if curl -s -m 15 -H 'bypass-tunnel-reminder: 1' -H 'ngrok-skip-browser-warning: 1' "$U/health" | grep -q '"ok": *true'; then
          echo "$U" >"$P/url"; echo "$(date '+%F %T %Z') tunnel=$t url=$U" >>"$LOG/events.log"; write_md "$U" "$t"; return 0
        fi; sleep 3
      done
    fi
    echo "$(date '+%F %T %Z') tunnel=$t FAILED (no reachable URL)" >>"$LOG/events.log"
    kill "$(cat "$P/tunnel.pid")" 2>/dev/null; rm -f "$P/tunnel.pid"; U=
  done
  write_md "" ""; return 1
}
write_md() {
  local u=$1 t=$2 now; now=$(date '+%a %d %b %Y %H:%M %Z')
  mkdir -p "$(dirname "$URL_MD")"
  { echo "# Operator AI: public URL (REAL owner system, locked)"; echo
    if [ -n "$u" ]; then echo "**Current URL:** $u  (tunnel: $t, updated $now)"; echo
      echo "Free tunnel URL: it changes when the tunnel restarts; the watchdog rewrites this file when it does."
    else echo "**No public URL right now** (updated $now): no free no-account tunnel can reach the internet from this box."
      echo "See data/public_prod/logs/events.log. Next step: a free ngrok account (Junior signs up; authtoken + free static domain into the secrets file) -> stable URL."; fi
    echo; echo "- Sign in: user \`owner-live\`, password in \`/workspace/operator-ai/data/live_owner_password.txt\` (mode 600, never printed)."
    echo "- Everything except the sign-in page needs that login. Demo role-switcher, API docs, MCP, tenant portals, webhooks: off."
    echo "- Kept up by \`scripts/public_prod.sh loop\` (proxy :8860 -> owner app :8850; :8850 is never exposed directly)."
  } >"$URL_MD.tmp" && mv "$URL_MD.tmp" "$URL_MD"
}
# Public health = HTTP 200 AND {"ok": true}. An ngrok error page (ERR_NGROK_3200 etc.) or a timeout is a failure.
public_ok() { local U; U=$(cat "$P/url" 2>/dev/null); [ -n "$U" ] || return 1
  curl -s -m 10 -H 'bypass-tunnel-reminder: 1' -H 'ngrok-skip-browser-warning: 1' "$U/health" 2>/dev/null | grep -q '"ok": *true'; }
loop_running() { ! flock -n "$P/watchdog.lock" true 2>/dev/null; }
launch_loop() {   # detached: own session, no inherited fds, survives the caller's shell ending
  rm -f "$P/stopped"; loop_running && return 0
  setsid nohup bash "$ROOT/scripts/public_prod.sh" loop >>"$LOG/watchdog.out" 2>&1 </dev/null 9>&- &
  sleep 1; echo "$(date '+%F %T %Z') loop launched" >>"$LOG/events.log"; }
case "${1:-status}" in
  start) [ -s "$PWFILE" ] && [ "$(stat -c %a "$PWFILE")" = 600 ] || { echo "owner password file missing or not 600"; exit 1; }
         proxy_up || start_proxy; sleep 3
         if loop_running; then   # never fight (or kill) the running loop: ask it to restart the tunnel unless it's already healthy
           public_ok && echo "loop running, public URL healthy: $(cat "$P/url")" || { touch "$P/restart_request"; echo "loop running; tunnel restart requested (picked up within 30s)"; }
         else start_tunnel; cat "$P/url" 2>/dev/null || echo "no public URL"; launch_loop; fi ;;
  stop) touch "$P/stopped"; [ -f "$P/watchdog.pid" ] && kill "$(cat "$P/watchdog.pid")" 2>/dev/null; stop_tunnel; pkill -f "uvicorn operator_ai.public_proxy:app --host 127.0.0.1 --port $PORT"; rm -f "$P/watchdog.pid"; echo "stopped (guard paused until next start)" ;;
  url) cat "$P/url" 2>/dev/null || echo "no public URL" ;;
  status) proxy_up && echo "proxy :$PORT up" || echo "proxy :$PORT DOWN"; echo "url: $(cat "$P/url" 2>/dev/null || echo none)"
          public_ok && echo "public /health ok" || echo "public /health FAILING"
          loop_running && echo "watchdog running" || echo "watchdog not running" ;;
  ensure)   # outer guard (box cron, every minute): relaunch the loop if it isn't running, unless an explicit stop is in force
    [ -f "$P/stopped" ] && exit 0; loop_running || { echo "$(date '+%F %T %Z') guard: loop not running, relaunching" >>"$LOG/events.log"; launch_loop; } ;;
  loop)   # watchdog: proxy + public /health every 30s; tunnel restart after 2 consecutive public failures (or at once if the tunnel process is gone)
    exec 9>"$P/watchdog.lock"; flock -n 9 || { echo "watchdog already running"; exit 0; }
    echo $$ >"$P/watchdog.pid"; fails=0; last_try=0; pfails=0; tick=0
    while true; do
      if proxy_up; then pfails=0; else pfails=$((pfails+1))   # restart only after 2 slow checks in a row (a busy minute is not a dead proxy)
        [ $pfails -ge 2 ] && { echo "$(date '+%F %T %Z') proxy restart (local /health failed x$pfails)" >>"$LOG/events.log"; start_proxy 9>&-; sleep 3; pfails=0; }; fi
      tick=$((tick+1))
      dead=0; { [ -f "$P/tunnel.pid" ] && kill -0 "$(cat "$P/tunnel.pid")" 2>/dev/null; } || dead=1
      if [ -f "$P/restart_request" ]; then rm -f "$P/restart_request"; echo "$(date '+%F %T %Z') tunnel restart (requested by start)" >>"$LOG/events.log"; start_tunnel 9>&-; fails=0
      elif [ -s "$P/url" ] || [ $dead -eq 0 ]; then
        if [ $dead -eq 0 ] && [ $fails -eq 0 ] && [ $((tick % ${PUBLIC_CHECK_EVERY:-10})) -ne 0 ]; then :   # public check every ~5 min (ngrok request quota); every 30s while failing or if the tunnel died
        elif public_ok; then fails=0
        else fails=$((fails+1))
          if [ $fails -ge 2 ] || [ $dead -eq 1 ]; then echo "$(date '+%F %T %Z') tunnel restart (public /health failed x$fails, tunnel process $([ $dead -eq 1 ] && echo gone || echo alive))" >>"$LOG/events.log"; start_tunnel 9>&-; fails=0; fi
        fi
      elif [ $(( $(date +%s) - last_try )) -ge 120 ]; then last_try=$(date +%s); start_tunnel 9>&-; fi
      sleep 30 9>&-
    done ;;
esac
