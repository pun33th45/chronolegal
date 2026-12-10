@echo off
REM ==========================================================================
REM  ChronoLegal - one-click start (Windows, Docker Desktop)
REM
REM  Double-click to start. Optional argument:
REM    START_CHRONOLEGAL.bat rebuild    rebuild the images first (after code changes)
REM
REM  Starts redis, backend and web from docker-compose.deploy.yml, waits until
REM  they are healthy, checks the database, Redis and the vector index, then
REM  opens the app. Nothing is deleted; secrets are never printed.
REM ==========================================================================
setlocal EnableExtensions EnableDelayedExpansion
title ChronoLegal - starting
cd /d "%~dp0"

set "SYS=%SystemRoot%\System32"
set "COMPOSE=docker compose -p chronolegal -f docker-compose.deploy.yml"
REM Publish the site on this computer only. Tailscale Funnel must point at this
REM same port ("tailscale funnel --bg <port>"). Default 8180: Windows reserves
REM port ranges at boot (8044-8143 on this laptop, which made 8080 unusable),
REM and the live Funnel targets http://127.0.0.1:8180. Override with APP_PORT.
if not defined APP_PORT set "APP_PORT=127.0.0.1:8180"
set "PORT=%APP_PORT:*:=%"
REM Origins the backend accepts. The local site is same-origin; the public
REM Vercel frontend calls this backend through Tailscale Funnel, so its exact
REM origin must be allowed too (docs/deployment.md). Without it the compose
REM default is localhost only and the public site's requests are refused.
if not defined CORS_ORIGINS set "CORS_ORIGINS=http://localhost:%PORT%,http://127.0.0.1:%PORT%,http://localhost:8080,http://127.0.0.1:8080,https://chronolegal.vercel.app"
set "URL=http://localhost:%PORT%"
set "BUILD="
if /i "%~1"=="rebuild" set "BUILD=--build"

echo.
echo  ChronoLegal - starting  (%DATE% %TIME%)
echo  -----------------------------------------------------------

REM ---- 1. Docker installed? --------------------------------------------------
echo  [1/6] Checking Docker...
where docker >nul 2>&1
if errorlevel 1 (
  echo  [FAIL] The docker command was not found.
  echo         Install Docker Desktop from https://www.docker.com/products/docker-desktop/
  echo         then run this file again.
  goto :fail_nodiag
)

REM ---- 2. Docker engine running? Start Docker Desktop if not. ---------------
docker info >nul 2>&1
if not errorlevel 1 goto :engine_ok
echo         Docker Desktop is not running - starting it. This can take 1-3 minutes...
REM Newer Docker Desktop: "docker desktop start". Otherwise launch the app from
REM its per-user or all-users install folder.
docker desktop start >nul 2>&1
if not errorlevel 1 goto :engine_started
set "DD=%LOCALAPPDATA%\Programs\DockerDesktop\Docker Desktop.exe"
if not exist "%DD%" set "DD=%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
if not exist "%DD%" (
  echo  [FAIL] Docker Desktop is not running, and could not be started or found in
  echo         %LOCALAPPDATA%\Programs\DockerDesktop or %ProgramFiles%\Docker\Docker.
  echo         Start Docker Desktop yourself, wait for "Engine running", then run this file again.
  goto :fail_nodiag
)
start "" "%DD%"
:engine_started
set /a TRIES=0
:wait_engine
"%SYS%\timeout.exe" /t 5 /nobreak >nul
docker info >nul 2>&1
if not errorlevel 1 goto :engine_ok
set /a TRIES+=1
if !TRIES! GEQ 48 (
  echo  [FAIL] Docker Engine did not become ready within 4 minutes.
  echo         Open Docker Desktop, check it says "Engine running" - restart it if it is stuck -
  echo         then run this file again.
  goto :fail_nodiag
)
goto :wait_engine
:engine_ok
echo  [ OK ] Docker Engine is running.

REM ---- 3. Prerequisites (files only; .env is never read or printed) --------
echo  [2/6] Checking configuration files...
if not exist "docker-compose.deploy.yml" (
  echo  [FAIL] docker-compose.deploy.yml is missing from %CD%
  goto :fail_nodiag
)
if not exist "backend\.env" (
  echo  [FAIL] backend\.env is missing. It holds DATABASE_URL, GROQ_API_KEY, SECRET_KEY,
  echo         JWT_SECRET_KEY and REDIS_PASSWORD. See DOCKER_SETUP.md, "First-time setup".
  goto :fail_nodiag
)
REM The backend runs "alembic upgrade head" against DATABASE_URL on every start.
REM The database is known to be at 0003; stop if the code now has more migrations.
set /a MIGRATIONS=0
for %%F in ("backend\db_migrations\versions\0*.py") do set /a MIGRATIONS+=1
if not "!MIGRATIONS!"=="3" (
  echo  [STOP] The code has !MIGRATIONS! database migrations; this launcher is verified for 3 ^(up to 0003^).
  echo         Starting would change the database schema without review.
  echo         Follow docs\demo-deployment.md section 4 before starting.
  goto :fail_nodiag
)
echo  [ OK ] backend\.env present; database migrations unchanged ^(0003^).

REM ---- 3b. Is the website port usable? -------------------------------------
REM Skipped when ChronoLegal's own website container already holds the port.
set "WEB_UP="
for /f %%i in ('%COMPOSE% ps -q --status running web 2^>nul') do set "WEB_UP=1"
if defined WEB_UP goto :port_ok
powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\docker\port_check.ps1" -Port %PORT%
set "PORTRC=!errorlevel!"
if "!PORTRC!"=="0" goto :port_ok
echo  [FAIL] The website cannot use port %PORT%.
if "!PORTRC!"=="2" (
  echo         This is a Windows reservation, not a ChronoLegal fault. To free port %PORT%
  echo         for good, open "Command Prompt" as Administrator and run these three lines:
  echo             net stop winnat
  echo             netsh int ipv4 add excludedportrange protocol=tcp startport=%PORT% numberofports=1
  echo             net start winnat
  echo         then run this file again. See DOCKER_SETUP.md, "Troubleshooting".
)
if "!PORTRC!"=="3" echo         Close that program, then run this file again.
echo         Or use another free port, from a terminal in this folder ^(avoid 8044-8143,
echo         often reserved by Windows; the demo default is 8180^):
echo             set APP_PORT=127.0.0.1:^<other port^>
echo             START_CHRONOLEGAL.bat
echo         ^(The public Vercel site reaches this laptop through Tailscale Funnel, which must
echo         point at the same port. After changing the port, run:  tailscale funnel --bg ^<other port^>
echo         and check with:  tailscale funnel status^)
goto :fail_nodiag
:port_ok

REM ---- 4. Start the stack and wait for health ------------------------------
echo  [3/6] Starting containers (redis, backend, web)...
if defined BUILD echo         Rebuilding images first - this can take several minutes.
echo         The first start after a reboot takes 1-3 minutes while the AI models load.
%COMPOSE% up -d %BUILD% --wait --wait-timeout 900
if errorlevel 1 (
  echo  [FAIL] The containers did not all become healthy.
  goto :fail
)
echo  [ OK ] redis, backend and web are running and healthy.

REM ---- 5. End-to-end checks -------------------------------------------------
echo  [4/6] Checking the website and the backend through it...
set "CODE="
REM No quotes around the curl path here: a leading quote breaks for /f.
for /f %%c in ('%SYS%\curl.exe -s -o nul -m 15 -w "%%{http_code}" http://127.0.0.1:%PORT%/') do set "CODE=%%c"
if not "!CODE!"=="200" (
  echo  [FAIL] The website at http://127.0.0.1:%PORT%/ answered "!CODE!" instead of 200.
  goto :fail
)
echo  [ OK ] Website answers on http://127.0.0.1:%PORT%/
"%SYS%\curl.exe" -s -m 15 http://127.0.0.1:%PORT%/health | "%SYS%\findstr.exe" /c:"\"status\":\"healthy\"" >nul
if errorlevel 1 (
  echo  [FAIL] The website could not reach the backend: /health is not healthy.
  goto :fail
)
echo  [ OK ] Website reaches the backend: /health is healthy.

echo  [5/6] Checking database, Redis and vector index...
%COMPOSE% exec -T -u appuser backend python - < "scripts\docker\stack_check.py"
if errorlevel 1 (
  echo  [FAIL] One or more checks inside the backend failed - see above.
  goto :fail
)

REM ---- 6. Open the browser --------------------------------------------------
echo  [6/6] Opening %URL%
if not "%NO_BROWSER%"=="1" start "" "%URL%"
echo.
echo  ===========================================================
echo   READY: ChronoLegal is running at %URL%
echo   Public site: Tailscale Funnel must point at http://127.0.0.1:%PORT%
echo     check:  tailscale funnel status     set:  tailscale funnel --bg %PORT%
echo   Stop it with STOP_CHRONOLEGAL.bat - your data is kept.
echo  ===========================================================
echo.
if not "%NOPAUSE%"=="1" pause
endlocal & exit /b 0

:fail
echo.
echo  ---------------- Diagnostics ----------------
%COMPOSE% ps -a
echo.
echo  Last backend log lines:
%COMPOSE% logs --no-color --tail 40 backend
echo.
echo  What to try:
echo   - Backend still "starting": the models load slowly after a reboot. Wait a minute
echo     and run this file again; nothing is lost.
echo   - "database not reachable": check the internet connection - the database is hosted
echo     (Neon), not on this laptop.
echo   - "port is already allocated": another program uses port %PORT%. Close it, or set
echo     APP_PORT=127.0.0.1:^<other port^> before running this file ^(then point Tailscale
echo     Funnel at that port too: tailscale funnel --bg ^<other port^>^).
echo   - Full logs:  %COMPOSE% logs backend
echo   - See DOCKER_SETUP.md, "Troubleshooting".
:fail_nodiag
echo.
echo  NOT READY - ChronoLegal did not start. See the messages above.
if not "%NOPAUSE%"=="1" pause
endlocal & exit /b 1
