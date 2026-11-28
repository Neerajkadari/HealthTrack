@echo off
setlocal EnableDelayedExpansion
rem Starts the HealthTrack API (default port 8000) and web app (port 5173) in their own windows.
rem Robust against the two classic Windows failures:
rem   1. Another program already occupies port 8000 (the frontend then talks to the wrong
rem      server, which shows up as odd errors such as "405 Method Not Allowed").
rem      We now verify that whatever answers on 8000 is really HealthTrack, and otherwise
rem      start the API on a nearby free port and point the frontend proxy at it.
rem   2. "localhost" resolving to IPv6 ::1 while a server listens only on IPv4 127.0.0.1.
rem      Both servers bind 127.0.0.1 and every probe uses 127.0.0.1.
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
  echo [ERROR] Not set up yet. Run scripts\setup.bat first.
  exit /b 1
)
if not exist "frontend\node_modules" (
  echo [ERROR] Frontend dependencies missing. Run scripts\setup.bat first.
  exit /b 1
)

rem ---- 1. API port: reuse a healthy HealthTrack on 8000, else start on a free port.
set "APIPORT="
set "HEALTHY=no"
for /f %%H in ('powershell -NoProfile -Command "try { if ((Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8000/api/health' -TimeoutSec 2).Content -match 'healthtrack-api') { 'yes' } else { 'no' } } catch { 'no' }"') do set "HEALTHY=%%H"
if "!HEALTHY!"=="yes" (
  echo HealthTrack API already running on port 8000 - reusing it.
  set "APIPORT=8000"
) else (
  netstat -ano | findstr /R /C:":8000 .*LISTENING" >nul
  if !errorlevel!==0 (
    echo [NOTE] Port 8000 is used by another program, not HealthTrack.
  )
  for %%P in (8000 8001 8002 8003 8004 8005) do (
    if not defined APIPORT (
      netstat -ano | findstr /R /C:":%%P .*LISTENING" >nul
      if !errorlevel!==1 set "APIPORT=%%P"
    )
  )
)
if not defined APIPORT (
  echo [ERROR] Ports 8000-8005 are all in use and none of them is HealthTrack.
  echo Close whatever uses those ports, or run scripts\stop.bat if it is an old HealthTrack copy.
  exit /b 1
)
if not "!APIPORT!"=="8000" echo The API will run on port !APIPORT! for this session, and the web app will proxy to it.

rem Hand the chosen API port to the web app's dev proxy.
set "VITE_API_PROXY=http://127.0.0.1:!APIPORT!"

if not "!HEALTHY!"=="yes" (
  start "HealthTrack API" /D "%CD%" cmd /k ".venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port !APIPORT!"
)

echo Waiting for the API on port !APIPORT! ...
set "APIOK=no"
for /f %%H in ('powershell -NoProfile -Command "$ok='no'; for($i=0;$i -lt 30;$i++){ try { if ((Invoke-WebRequest -UseBasicParsing ('http://127.0.0.1:' + $env:APIPORT + '/api/health') -TimeoutSec 2).Content -match 'healthtrack-api') { $ok='yes'; break } } catch { Start-Sleep -Seconds 1 } }; $ok"') do set "APIOK=%%H"
if not "!APIOK!"=="yes" (
  echo [ERROR] The API did not answer on port !APIPORT!. Look at the "HealthTrack API" window for the error.
  exit /b 1
)

rem ---- 2. Web app on 5173: reuse only if it is really HealthTrack proxying to this API.
set "WEBOK=no"
for /f %%H in ('powershell -NoProfile -Command "try { if ((Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:5173/api/health' -TimeoutSec 2).Content -match 'healthtrack-api') { 'yes' } else { 'no' } } catch { 'no' }"') do set "WEBOK=%%H"
if "!WEBOK!"=="yes" (
  echo HealthTrack web app already running on port 5173 - reusing it.
) else (
  netstat -ano | findstr /R /C:":5173 .*LISTENING" >nul
  if !errorlevel!==0 (
    echo [ERROR] Port 5173 is used by another program, so the web app cannot start there.
    echo Close that program, or run scripts\stop.bat if it is an old HealthTrack copy, then run scripts\start.bat again.
    exit /b 1
  )
  start "HealthTrack Web" /D "%CD%\frontend" cmd /k "npm run dev"
  echo Waiting for the web app on port 5173 ...
  for /f %%H in ('powershell -NoProfile -Command "$ok='no'; for($i=0;$i -lt 40;$i++){ try { if ((Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:5173/api/health' -TimeoutSec 2).Content -match 'healthtrack-api') { $ok='yes'; break } } catch { Start-Sleep -Seconds 1 } }; $ok"') do set "WEBOK=%%H"
)
if not "!WEBOK!"=="yes" (
  echo [ERROR] The web app did not come up or is not reaching the API. Look at the "HealthTrack Web" window for the error.
  exit /b 1
)

echo.
echo HealthTrack is running:
echo   App:      http://127.0.0.1:5173  ^(http://localhost:5173 works too^)
echo   API docs: http://127.0.0.1:!APIPORT!/docs
start "" http://127.0.0.1:5173
echo Use scripts\stop.bat to stop both services.
exit /b 0
