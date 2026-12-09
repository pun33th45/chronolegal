#!/usr/bin/env bash
# ChronoLegal demo health check — READ-ONLY. Changes nothing, prints no secrets.
#
#   bash scripts/demo/healthcheck.sh            # all checks
#   PUBLIC_BACKEND=https://<host> FRONTEND=https://<site> bash scripts/demo/healthcheck.sh
#
# Checks, in the order a request travels:
#   1. Docker: backend / redis / web containers running (backend healthy)
#   2. Local:  nginx on 127.0.0.1:8080 -> backend /health
#   3. Tunnel: Tailscale Funnel is on and points at 127.0.0.1:8080
#   4. Public: the public backend URL answers /health
#   5. CORS:   the public backend allows the frontend's origin
#   6. Frontend: the deployed site loads and its bundle points at the public backend
# Exit code = number of failed checks (0 = ready).

PUBLIC_BACKEND="${PUBLIC_BACKEND:-https://puneeth.tailf0ac95.ts.net}"
FRONTEND="${FRONTEND:-https://chronolegal.vercel.app}"
LOCAL="${LOCAL:-http://127.0.0.1:8080}"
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
      bad "container chronolegal-${svc}-1 is not running" "docker compose -f docker-compose.deploy.yml up -d"
    elif [ "$svc" = backend ] && ! printf '%s' "$st" | grep -q "(healthy)"; then
      bad "backend is '$st' (not healthy yet)" "wait ~60 s after start (models load), then re-run; else: docker compose -f docker-compose.deploy.yml logs --tail 50 backend"
    else
      ok "chronolegal-${svc}-1: $st"
    fi
  done
fi

echo "2. Local backend through nginx ($LOCAL)"
body=$(curl -s -m 5 "$LOCAL/health")
if printf '%s' "$body" | grep -q '"status":"healthy"'; then ok "/health -> healthy"
else bad "/health did not report healthy (got: ${body:-no response})" "check step 1; the web (nginx) container serves port 8080"; fi

echo "3. Tailscale Funnel"
fs=$("$TAILSCALE" funnel status 2>&1)
if printf '%s' "$fs" | grep -q "Funnel on" && printf '%s' "$fs" | grep -q "127.0.0.1:8080"; then ok "Funnel on -> 127.0.0.1:8080"
else bad "Funnel is off or not pointing at 127.0.0.1:8080" "tailscale funnel --bg 8080   (and keep the laptop awake: power plan 'never sleep' while plugged in)"; fi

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
