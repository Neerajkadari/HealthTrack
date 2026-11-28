@echo off
setlocal
cd /d "%~dp0.."
echo ==== Backend tests (pytest) ====
".venv\Scripts\python.exe" -m pytest
set RC=%errorlevel%
echo ==== Frontend tests (vitest) ====
pushd frontend
call npm test
if errorlevel 1 set RC=1
popd
exit /b %RC%
