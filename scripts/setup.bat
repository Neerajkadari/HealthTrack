@echo off
setlocal
rem HealthTrack setup: creates the Python virtual environment, installs dependencies, prepares the database.
cd /d "%~dp0.."
echo ==== HealthTrack setup ====

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY ( where python >nul 2>nul && set "PY=python" )
if not defined PY (
  echo [ERROR] Python 3.10 or newer was not found. Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  goto :fail
)
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3,10) else 1)"
if errorlevel 1 (
  echo [ERROR] Python 3.10 or newer is required.
  %PY% --version
  goto :fail
)
where node >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Node.js 18 or newer was not found. Install the LTS version from https://nodejs.org/
  goto :fail
)
where npm >nul 2>nul
if errorlevel 1 (
  echo [ERROR] npm was not found. Reinstall Node.js.
  goto :fail
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment in .venv ...
  %PY% -m venv .venv
  if errorlevel 1 goto :fail
)
echo Installing backend dependencies ...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -r backend\requirements.txt
if errorlevel 1 goto :fail

echo Installing frontend dependencies (this can take a few minutes) ...
pushd frontend
call npm install
if errorlevel 1 ( popd & goto :fail )
popd

echo Preparing database and synthetic demo accounts ...
".venv\Scripts\python.exe" -m backend.app.seed
if errorlevel 1 goto :fail

echo Training the ML model artifact (ml\model_artifacts\random_forest.joblib) ...
".venv\Scripts\python.exe" -m ml.train_model
if errorlevel 1 goto :fail

echo.
echo Setup complete. Run scripts\start.bat to launch HealthTrack.
exit /b 0

:fail
echo.
echo Setup did not finish. Fix the error above and run scripts\setup.bat again.
exit /b 1
