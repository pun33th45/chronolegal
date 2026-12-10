#!/usr/bin/env bash
# ChronoLegal demo health check — READ-ONLY. Changes nothing, prints no secrets.
#
#   bash scripts/demo/healthcheck.sh            # all checks
#   PUBLIC_BACKEND=https://<host> FRONTEND=https://<site> bash scripts/demo/healthcheck.sh
#   APP_PORT=127.0.0.1:8180 bash scripts/demo/healthcheck.sh   # same form as START_CHRONOLEGAL.bat
#
# Port: ONE setting. APP_PORT (as given to START_CHRONOLEGAL.bat: "127.0.0.1:8180"
# or "8180"), or CHRONOLEGAL_PORT (just the number). Default 8180, the port the
# demo stack is published on. LOCAL and the Funnel-target check both derive from it.
#
# Checks, in the order a request travels:
#   1. Docker: backend / redis / web containers running (backend healthy)
#   2. Local:  nginx on 127.0.0.1:<port> -> backend /health
#   3. Tunnel: Tailscale Funnel is on and points at 127.0.0.1:<port>
#   4. Public: the public backend URL answers /health
#   5. CORS:   the public backend allows the frontend's origin
#   6. Frontend: the deployed site loads and its bundle points at the public backend
# Exit code = number of failed checks (0 = ready).

PUBLIC_BACKEND="${PUBLIC_BACKEND:-https://puneeth.tailf0ac95.ts.net}"
FRONTEND="${FRONTEND:-https://chronolegal.vercel.app}"
APP_PORT="${APP_PORT:-127.0.0.1:${CHRONOLEGAL_PORT:-8180}}"
PORT="${APP_PORT##*:}"          # "127.0.0.1:8180" -> "8180"; "8180" -> "8180"
case "$PORT" in ''|*[!0-9]*) echo "APP_PORT='$APP_PORT' has no valid port number" >&2; exit 99 ;; esac
LOCAL="${LOCAL:-http://127.0.0.1:${PORT}}"
PORT_NOTE="Windows (Hyper-V/WSL) can reserve port ranges after a reboot (on this laptop 8044-8143 was reserved, so 8080 could not be bound); check: netsh interface ipv4 show excludedportrange protocol=tcp"
TAILSCALE="${TAILSCALE:-tailscale}"
command -v "$TAILSCALE" >/dev/null 2>&1 || TAILSCALE="/c/Program Files/Tailscale/tailscale"

fails=0
ok()   { printf '  [ OK ] %s\n' "$1"; }
bad()  { printf '  [FAIL] %s\n         fix: %s\n' "$1" "$2"; fails=$((fails + 1)); }

echo "ChronoLegal demo health check — $(date '+%Y-%m-%d %H:%M:%S')"

echo "1. Docker containers"
if ! docker info >/dev/null 2>&1; then
  bad "Docker is not running" "start Docker Desktop and wait until it says 'Engine running'"
else
  for svc in backend redis web; do
    st=$(docker ps --filter "name=chronolegal-${svc}-1" --format '{{.Status}}' | head -1)
    if [ -z "$st" ]; then
      bad "container chronolegal-${svc}-1 is not running" "run START_CHRONOLEGAL.bat with APP_PORT=127.0.0.1:${PORT} (or, in Git Bash: APP_PORT=127.0.0.1:${PORT} docker compose -p chronolegal -f docker-compose.deploy.yml up -d)"
    elif [ "$svc" = backend ] && ! printf '%s' "$st" | grep -q "(healthy)"; then
      bad "backend is '$st' (not healthy yet)" "wait ~60 s after start (models load), then re-run; else: docker compose -p chronolegal -f docker-compose.deploy.yml logs --tail 50 backend"
    else
      ok "chronolegal-${svc}-1: $st"
    fi
  done
fi

echo "2. Local backend through nginx ($LOCAL)"
body=$(curl -s -m 5 "$LOCAL/health")
if printf '%s' "$body" | grep -q '"status":"healthy"'; then ok "/health -> healthy"
else body=$(printf "%s" "$body" | tr -s "\r\n\t " " " | cut -c1-120); bad "/health did not report healthy (got: ${body:-no response})" "check step 1; the web (nginx) container must be published on 127.0.0.1:${PORT} (run START_CHRONOLEGAL.bat with APP_PORT=127.0.0.1:${PORT}). $PORT_NOTE"; fi

echo "3. Tailscale Funnel"
fs=$("$TAILSCALE" funnel status 2>&1)
target=$(printf '%s' "$fs" | grep -o 'proxy http://[^ ]*' | head -1 | cut -d' ' -f2)
if printf '%s' "$fs" | grep -q "Funnel on" && printf '%s' "$fs" | grep -Eq "http://(127\.0\.0\.1|localhost):${PORT}/?([^0-9]|\$)"; then ok "Funnel on -> 127.0.0.1:${PORT}"
else bad "Funnel is off or not pointing at 127.0.0.1:${PORT} (currently: ${target:-none})" "first make sure step 2 passes on port ${PORT}, then: tailscale funnel --bg ${PORT}   (Funnel must target the port the stack is published on; never 8080 unless the stack really runs there. $PORT_NOTE. Keep the laptop awake: power plan 'never sleep' while plugged in)"; fi

echo "4. Public backend ($PUBLIC_BACKEND)"
code=$(curl -s -m 10 -o /dev/null -w '%{http_code}' "$PUBLIC_BACKEND/health")
if [ "$code" = 200 ]; then ok "/health -> 200"
else bad "public /health -> ${code:-timeout}" "steps 2-3 must pass first; check the laptop's internet connection"; fi

echo "5. CORS for $FRONTEND"
acao=$(curl -s -m 10 -o /dev/null -D - -X OPTIONS -H "Origin: $FRONTEND" \
  -H "Access-Control-Request-Method: POST" -H "Access-Control-Request-Headers: content-type" \
  "$PUBLIC_BACKEND/api/v1/auth/login" | tr -d '\r' | grep -i '^access-control-allow-origin:' | cut -d' ' -f2)
if [ "$acao" = "$FRONTEND" ]; then ok "preflight allows $FRONTEND"
else bad "preflight did not allow $FRONTEND (got: ${acao:-none})" "the backend's CORS origins setting must include $FRONTEND (needs an approved config change)"; fi

echo "6. Frontend ($FRONTEND)"
html=$(curl -s -m 10 "$FRONTEND/")
if [ -z "$html" ]; then
  bad "frontend did not load" "check the Vercel deployment status"
else
  ok "page loads"
  js=$(printf '%s' "$html" | grep -o '/assets/index-[^"]*\.js' | head -1)
  host=${PUBLIC_BACKEND#https://}
  if [ -n "$js" ] && curl -s -m 15 "$FRONTEND$js" | grep -q "$host"; then ok "bundle calls $host"
  else bad "could not confirm the bundle calls $host" "the Vercel Production env VITE_API_URL must be $PUBLIC_BACKEND (needs approval to change)"; fi
fi

echo
if [ "$fails" -eq 0 ]; then echo "READY: all checks passed."; else echo "NOT READY: $fails check(s) failed — see fixes above."; fi
exit "$fails"
