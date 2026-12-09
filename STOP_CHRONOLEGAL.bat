@echo off
REM ==========================================================================
REM  ChronoLegal - safe stop (Windows, Docker Desktop)
REM
REM  Stops the redis, backend and web containers. Containers, images, the
REM  Redis volume, the vector index, uploads and the database are all KEPT:
REM  START_CHRONOLEGAL.bat brings everything back as it was.
REM  (It runs "docker compose stop" - never "down -v", never deletes data.)
REM ==========================================================================
setlocal EnableExtensions
title ChronoLegal - stopping
cd /d "%~dp0"
set "COMPOSE=docker compose -p chronolegal -f docker-compose.deploy.yml"

echo.
echo  ChronoLegal - stopping  (%DATE% %TIME%)
echo  -----------------------------------------------------------
where docker >nul 2>&1
if errorlevel 1 (
  echo  The docker command was not found - nothing to stop.
  goto :end
)
docker info >nul 2>&1
if errorlevel 1 (
  echo  Docker Engine is not running, so ChronoLegal is already stopped.
  goto :end
)

%COMPOSE% stop
if errorlevel 1 (
  echo  [FAIL] docker compose stop reported an error - see above.
  echo         Status:
  %COMPOSE% ps -a
  goto :end_fail
)
echo.
%COMPOSE% ps -a
echo.
echo  [ OK ] ChronoLegal is stopped. All data is kept.
echo         Note: while it is stopped, the public demo site that uses this laptop
echo         as its backend (through Tailscale Funnel) cannot answer either.
:end
echo.
if not "%NOPAUSE%"=="1" pause
endlocal & exit /b 0
:end_fail
echo.
if not "%NOPAUSE%"=="1" pause
endlocal & exit /b 1
