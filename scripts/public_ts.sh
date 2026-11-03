#!/usr/bin/env bash
# Free member-facing link via Tailscale Funnel: https://<host>.<tailnet>.ts.net -> locked proxy 127.0.0.1:8860 (same proxy ngrok uses).
# Why not Cloudflare quick tunnels: this box's egress blocks the Cloudflare tunnel edge (*.argotunnel.com / h2.cftunnel.com, ports
# 7844 and 443: TLS EOF, checked 1 Nov 2026), so cloudflared gets a URL but every request 530s. Tailscale's control/DERP on 443 work.
# Funnel: free plan, no interstitial page, no request quota, stable URL (machine name + tailnet name; it does NOT change on restart).
# Needs a one-time sign-in to a free Tailscale account (`login` prints the link) and Funnel allowed in that tailnet's policy.
# The ngrok link (scripts/public_prod.sh) keeps running alongside; nothing here touches it, the proxy, or the app workers.
# Usage: scripts/public_ts.sh login|start|status|url|ensure|make-primary|unprimary|stop
# Health (1 Nov 2026 flaps): the box egress proxy stalls tailscaled's long-lived control/DERP connections after a while; the node
# then keeps "Funnel on" locally but the Funnel edge can't reach it (outsiders get TLS EOF / broken pipe), and re-enabling Funnel
# doesn't help -- only a tailscaled restart does. So health = box curl AND an outside-in check (check-host.net nodes, cached 3 min,
# 1 min while failing); 2 bad checks -> member links drop to ngrok, 3 -> tailscaled restart (at most every 10 min).
# Root cause of the ~11-13 min drops (2 Nov): the whole box is paused for 0.5-9 min at a time (tailscaled logs "time jump detected
# (slept 3m5s)", ngrok logs "session closed" at the same second). ngrok reconnects in <1 s on resume; tailscaled's DERP/control
# connections are dead and it doesn't notice for minutes, so Funnel stayed broken until the guard restarted it 2-3 min later.
# `watch` (kept alive by ensure) spots the pause from the wall clock within 2 s and restarts tailscaled at once (Funnel is back
# from outside in ~10-25 s), then puts member links back on ts.net as soon as box + outside checks pass. Nothing on the box can
# serve while the box itself is paused (ngrok included).
# OPERATOR_ROOT lets cron run this copy from a branch worktree against the live data dir.
set -uo pipefail
SELF=$(readlink -f "$0")
cd "${OPERATOR_ROOT:-$(dirname "$0")/..}"
ROOT=$PWD; PORT=8860; BIN=/home/box/tools/tailscale; ST=/home/box/.local/share/tailscale; SOCK=$ST/tailscaled.sock
P=$ROOT/data/public_prod; LOG=$P/logs; URLF=$ROOT/data/public_url_ts.txt; mkdir -p "$LOG" "$ST"; chmod 700 "$ST"
TS="$BIN/tailscale --socket=$SOCK"; HOST=${TS_HOSTNAME:-mbang-ai}
ev() { echo "$(date '+%F %T %Z') $*" >>"$LOG/ts_events.log"; }
daemon_up() { $TS status --json >/dev/null 2>&1 || $TS status 2>&1 | grep -qiE 'Logged out|NeedsLogin|stopped'; }
start_daemon() {
  pgrep -f "$BIN/tailscaled .*--socket=$SOCK" >/dev/null && return 0
  setsid nohup "$BIN/tailscaled" --tun=userspace-networking --statedir="$ST" --socket="$SOCK" --port=0 >>"$ST/tailscaled.log" 2>&1 </dev/null 8>&- 9>&- &
  ev "tailscaled started pid $!"; sleep 4; }
state() { $TS status --json 2>/dev/null | python3 -c 'import sys,json; print(json.load(sys.stdin).get("BackendState",""))' 2>/dev/null; }
dns() { $TS status --json 2>/dev/null | python3 -c 'import sys,json; print((json.load(sys.stdin).get("Self") or {}).get("DNSName","").rstrip("."))' 2>/dev/null; }
pub_url() { local d; d=$(dns); [ -n "$d" ] && echo "https://$d"; }
public_ok() { local U; U=$(pub_url); [ -n "$U" ] && curl -s -m 15 "$U/health" 2>/dev/null | grep -q '"ok": *true'; }
funnel_on() { $TS funnel status 2>/dev/null | grep -q "127.0.0.1:$PORT"; }
enable_funnel() { timeout 30 $TS funnel --bg --yes --https=443 "http://127.0.0.1:$PORT" >>"$LOG/ts_funnel.log" 2>&1; }
record_url() { local U old; U=$(pub_url); [ -n "$U" ] || return; old=$(head -1 "$URLF" 2>/dev/null)
  if [ "$U" != "$old" ]; then { echo "$U"; echo "# since $(date '+%F %T %Z') (Tailscale Funnel; previous: ${old:-none})"; } >"$URLF"; ev "url $U (was ${old:-none})"; fi; }
EXTF=$P/ts_ext   # "<epoch> <ok> <total> <note>" from the last outside-in check
ext_check() {     # outside-in /health via check-host.net (their nodes, not this box's egress); prints "ok total note"
  local U id; U=$(pub_url)/health
  id=$(curl -s -m 20 -H 'Accept: application/json' "https://check-host.net/check-http?host=$U&max_nodes=4" 2>/dev/null |
       python3 -c 'import sys,json;print(json.load(sys.stdin)["request_id"])' 2>/dev/null) || { echo "0 0 nocheck"; return; }
  sleep 14; curl -s -m 20 -H 'Accept: application/json' "https://check-host.net/check-result/$id" 2>/dev/null | python3 -c '
import sys,json
try: d=json.load(sys.stdin)
except Exception: print("0 0 nocheck"); raise SystemExit
r=[v[0] for v in d.values() if v]; ok=sum(1 for x in r if x and x[0]==1 and str(x[3])=="200")
print(ok, len(r), ",".join(sorted({str(x[2]).replace(" ","_") for x in r if x and x[0]!=1})) or "-")' 2>/dev/null || echo "0 0 nocheck"; }
ext_ok() {        # 0 = outside OK (or check service unavailable: trust the box check), 1 = outsiders failing
  local now t ok n note age max; now=$(date +%s); { read -r t ok n note <"$EXTF"; } 2>/dev/null || t=0
  age=$(( now - ${t:-0} )); max=900; [ "$(cat "$P/ts_fails" 2>/dev/null || echo 0)" -gt 0 ] && max=60
  if [ $age -ge $max ]; then read -r ok n note <<<"$(ext_check)"; echo "$now $ok $n $note" >"$EXTF"; fi
  [ "${n:-0}" -lt 2 ] && return 0                        # no usable outside result: don't flap on the checker itself
  [ $(( ok * 4 )) -ge $(( n * 3 )) ]; }                  # >= 75% of outside nodes got 200
restart_daemon() {
  local last; last=$(cat "$P/ts_restart_at" 2>/dev/null || echo 0); [ $(( $(date +%s) - last )) -lt 600 ] && return
  date +%s >"$P/ts_restart_at"; pkill -f "$BIN/tailscaled .*--socket=$SOCK"; sleep 3; start_daemon
  for i in $(seq 1 10); do [ "$(state)" = Running ] && break; sleep 2; done
  funnel_on || enable_funnel; rm -f "$EXTF"; ev "tailscaled restarted (funnel unreachable from outside); funnel $(funnel_on && echo on || echo OFF)"; }
WPID=$P/ts_watch.pid
watch_loop() {    # resume detector: a >20 s wall-clock gap in a 2 s sleep loop = the box was paused
  local last now gap; last=$(date +%s)
  while sleep 2; do now=$(date +%s); gap=$(( now - last )); last=$now
    [ $gap -le 20 ] && continue
    [ -f "$P/ts_stopped" ] && continue
    ( flock -w 90 8 || exit 0
      rm -f "$P/primary_url"; ev "box resumed after a ${gap}s pause: restarting tailscaled now (links on ngrok until Funnel checks pass)"
      pkill -f "$BIN/tailscaled .*--socket=$SOCK"; sleep 2; start_daemon
      for i in $(seq 1 15); do [ "$(state)" = Running ] && break; sleep 2; done
      funnel_on || enable_funnel
      for i in $(seq 1 20); do public_ok && break; sleep 3; done
      for try in 2 3; do public_ok && break   # polish1: first restart after a pause didn't bring Funnel back -> retry now, not in 10 min
        ev "after resume: Funnel still failing from the box: tailscaled restart try $try"
        pkill -f "$BIN/tailscaled .*--socket=$SOCK"; sleep 3; start_daemon
        for i in $(seq 1 15); do [ "$(state)" = Running ] && break; sleep 2; done
        funnel_on || enable_funnel
        for i in $(seq 1 15); do public_ok && break; sleep 3; done
      done
      rm -f "$EXTF"; echo 0 >"$P/ts_fails"; public_ok && date +%s >"$P/ts_restart_at"; sync_primary
      ev "after resume: funnel $(funnel_on && echo on || echo OFF), box $(public_ok && echo ok || echo FAIL), outside $(cut -d' ' -f2,3 "$EXTF" 2>/dev/null | tr ' ' /), links $([ -f "$P/primary_url" ] && echo ts.net || echo ngrok)"
    ) 8>"$P/ts_guard.lock"
    last=$(date +%s)
  done; }
ensure_watch() { [ -f "$WPID" ] && kill -0 "$(cat "$WPID")" 2>/dev/null && return
  setsid nohup "$SELF" watch </dev/null >/dev/null 2>&1 8>&- 9>&- & echo $! >"$WPID"; ev "resume watcher started pid $!"; }
sync_primary() {   # primary_url = the link the app puts in invite/funnel/webinar links (oauth_connect.public_base); only while healthy
  [ -f "$P/ts_primary" ] || { rm -f "$P/primary_url"; return; }
  if public_ok && ext_ok; then
    [ -f "$P/primary_url" ] || ev "funnel healthy (box + outside $(cut -d' ' -f2,3 "$EXTF" 2>/dev/null | tr ' ' /)): member links use it"
    echo 0 >"$P/ts_fails"; pub_url >"$P/primary_url.tmp" && mv "$P/primary_url.tmp" "$P/primary_url"
  else f=$(( $(cat "$P/ts_fails" 2>/dev/null || echo 0) + 1 )); echo $f >"$P/ts_fails"
    [ $f -ge 2 ] && [ -f "$P/primary_url" ] && { rm -f "$P/primary_url"; ev "funnel unhealthy x$f ($(cut -d' ' -f2- "$EXTF" 2>/dev/null)): links fall back to the ngrok URL"; }
    [ $f -ge 3 ] && restart_daemon; fi; }
[ "${1:-}" = ensure ] && { exec 8>"$P/ts_guard.lock"; flock -n 8 || exit 0; }
case "${1:-status}" in
  login) start_daemon; s=$(state); [ "$s" = Running ] && { echo "already signed in: $(pub_url)"; exit 0; }
         timeout 25 $TS up --hostname="$HOST" --timeout=20s 2>&1 | grep -oE 'https://login\.tailscale\.com/[^ ]+' | head -1 ;;
  start|ensure) [ -f "$P/ts_stopped" ] && [ "$1" = ensure ] && exit 0; rm -f "$P/ts_stopped"
         start_daemon; [ "$(state)" = Running ] || { [ "$1" = start ] && echo "not signed in yet: run scripts/public_ts.sh login"; exit 0; }
         funnel_on || { enable_funnel; funnel_on && ev "funnel enabled -> 127.0.0.1:$PORT" || ev "funnel enable FAILED (see ts_funnel.log; tailnet policy may need Funnel allowed)"; }
         ensure_watch; record_url; sync_primary; [ "$1" = start ] && { pub_url; public_ok && echo "public /health ok" || echo "public /health FAILING"; }; true ;;
  make-primary) touch "$P/ts_primary"; sync_primary; cat "$P/primary_url" 2>/dev/null || echo "not healthy yet: links stay on ngrok" ;;
  unprimary) rm -f "$P/ts_primary" "$P/primary_url"; echo "links back on the ngrok URL" ;;
  watch) watch_loop ;;
  url) pub_url || echo "no Tailscale URL (not signed in)" ;;
  status) echo "daemon: $(state || echo down)"; echo "url: $(pub_url || echo none)"; funnel_on && echo "funnel -> :$PORT on" || echo "funnel off"
          public_ok && echo "public /health ok (from box)" || echo "public /health FAILING (from box)"
          echo "resume watcher: $([ -f "$WPID" ] && kill -0 "$(cat "$WPID")" 2>/dev/null && echo running || echo down)"
          echo "outside check: $(cat "$EXTF" 2>/dev/null | awk -v now="$(date +%s)" '{print $2"/"$3" "$4" ("now-$1"s ago)"}' || echo none)"; [ -f "$P/primary_url" ] && echo "member links use it" || echo "member links use ngrok" ;;
  stop) touch "$P/ts_stopped"; [ -f "$WPID" ] && kill "$(cat "$WPID")" 2>/dev/null; timeout 15 $TS funnel --https=443 off >/dev/null 2>&1; rm -f "$P/primary_url"; echo "funnel off (guard paused until next start)" ;;
esac
