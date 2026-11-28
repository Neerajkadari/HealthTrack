@echo off
setlocal EnableDelayedExpansion
rem Stops HealthTrack services ONLY. A listener is killed only after it identifies itself as
rem HealthTrack: API ports must answer /api/health with "healthtrack-api", and the web port
rem must serve the HealthTrack page. Any other program on those ports is left running.
set "STOPPED=0"

rem ---- API ports: kill the listener only if it is the HealthTrack API.
for %%P in (8000 8001 8002 8003 8004 8005) do (
  for /f "tokens=5" %%I in ('netstat -ano ^| findstr /R /C:":%%P .*LISTENING"') do (
    set "MATCH="
    for /f %%H in ('powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:%%P/api/health' -TimeoutSec 2; if ($r.Content -match 'healthtrack-api') { 'yes' } } catch { }"') do set "MATCH=%%H"
    if "!MATCH!"=="yes" (
      echo Stopping HealthTrack API ^(PID %%I^) on port %%P
      taskkill /F /T /PID %%I >nul 2>nul
      set "STOPPED=1"
    ) else (
      echo Port %%P is in use, but it is not HealthTrack - leaving it alone.
    )
  )
)

rem ---- Web port 5173: kill the listener only if it serves the HealthTrack app.
for /f "tokens=5" %%I in ('netstat -ano ^| findstr /R /C:":5173 .*LISTENING"') do (
  set "MATCH="
  for /f %%H in ('powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:5173/' -TimeoutSec 2; if ($r.Content -match 'HealthTrack') { 'yes' } } catch { }"') do set "MATCH=%%H"
  if "!MATCH!"=="yes" (
    echo Stopping HealthTrack web app ^(PID %%I^) on port 5173
    taskkill /F /T /PID %%I >nul 2>nul
    set "STOPPED=1"
  ) else (
    echo Port 5173 is in use, but it is not HealthTrack - leaving it alone.
  )
)

if "!STOPPED!"=="0" echo No running HealthTrack services found.
echo Done.
exit /b 0
