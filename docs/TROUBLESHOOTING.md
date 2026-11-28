# Troubleshooting

## "405 Method Not Allowed" when registering or signing in

The browser app talks to the API through the dev server on port 5173, which forwards `/api/...`
to the API on port 8000. A 405 means the request reached **some other program** that was already
listening on port 8000, not HealthTrack (HealthTrack's register and login endpoints accept POST;
an unrelated server often does not).

The current `scripts\start.bat` prevents this: before reusing port 8000 it checks that the answer
comes from HealthTrack (`GET /api/health` returns `healthtrack-api`). If another program owns
8000, the API starts on the first free port in 8001-8005 and the web app's proxy is pointed at
that port for the session. The start window prints the chosen port.

Manual check, if you want to see it yourself:

```
curl http://127.0.0.1:8000/api/health
```

A healthy HealthTrack answers `{"status":"ok","service":"healthtrack-api"}`. Anything else, or no
answer, means port 8000 is held by another program. Close it, or start again and let `start.bat`
pick a free port. `scripts\stop.bat` only stops listeners that identify as HealthTrack, so it will
not touch that other program.

## "Cannot reach the HealthTrack server" in the app

The app loaded, but the API is not answering. Look at the "HealthTrack API" window:

- A Python traceback explains the crash; fix the cause (for example a broken `.env`) and restart.
- If the window is gone, the API was closed. Run `scripts\start.bat` again.

## "localhost" vs 127.0.0.1 on Windows

Windows can resolve `localhost` to the IPv6 address `::1`. Both servers now bind the IPv4
loopback `127.0.0.1`, and every health probe uses `127.0.0.1`, so the two always match. Browsers
try both addresses, so http://localhost:5173 still opens the app.

## A "HealthTrack API" or "HealthTrack Web" window flashes and closes

Open Command Prompt, `cd` into the project folder and run `scripts\start.bat`. The error stays on
screen. Common causes: setup not finished (run `scripts\setup.bat`), Python or Node not on PATH,
or an antivirus blocking `npm`/`uvicorn`.

## The frontend was built with `npm run build` and served some other way

The built app calls `/api/...` on whatever origin serves it. If you serve the `frontend\dist`
folder from a static server, set the API origin at build time so the app can find the backend:

```
set VITE_API_BASE=http://127.0.0.1:8000
npm run build
```

(CORS already allows the dev-server origins; add your serving origin to `HEALTHTRACK_CORS_ORIGINS`
in `.env` if you serve the build from another port.) The supported way to run the app is
`scripts\start.bat`, which needs none of this.
