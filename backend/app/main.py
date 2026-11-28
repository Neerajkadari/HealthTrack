from __future__ import annotations
import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from .config import settings
from .database import init_db
from .routes import admin, auth, doctor, patients
log = logging.getLogger("healthtrack")
STATIC_DIR = Path(__file__).resolve().parent / "static"
def _warm_model() -> None:
    try:
        from ml.model import get_model
        get_model()
    except Exception:  # noqa: BLE001
        log.exception("ML model failed to load; the rest of the app keeps working.")
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    threading.Thread(target=_warm_model, daemon=True).start()
    yield
app = FastAPI(
    title="HealthTrack API",
    version="1.0.0",
    description="Local assessment/demo API for symptom tracking. Not a certified medical product and not for clinical use. "
                "Use synthetic data only. ML output is educational decision support, not a diagnosis.",
    lifespan=lifespan,
)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])
for r in (auth.router, patients.router, doctor.router, admin.router):
    app.include_router(r)
# Serve React frontend static files in production
if STATIC_DIR.exists():
    app.mount("/assets", StaticFiles(directory=STATIC_DIR / "assets"), name="assets")
    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("docs") or full_path.startswith("openapi.json") or full_path.startswith("redoc"):
            return JSONResponse(status_code=404, content={"detail": "Not found"})
        index_file = STATIC_DIR / "index.html"
        if index_file.exists():
            return FileResponse(index_file)
        return JSONResponse(status_code=404, content={"detail": "Frontend not built"})
def _fmt(errors) -> list[dict]:
    out = []
    for e in errors:
        loc = [str(x) for x in e.get("loc", []) if x not in ("body", "query", "path")]
        msg = e.get("msg", "Invalid value")
        msg = msg.replace("Value error, ", "")
        out.append({"field": ".".join(loc), "message": msg})
    return out
@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    fields = _fmt(exc.errors())
    summary = "; ".join(f"{f['field']}: {f['message']}" if f["field"] else f["message"] for f in fields)
    return JSONResponse(status_code=422, content={"detail": summary or "Invalid request.", "errors": fields})
@app.get("/api/health", tags=["System"])
def health():
    return {"status": "ok", "service": "healthtrack-api"}
