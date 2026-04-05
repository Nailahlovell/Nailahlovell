"""
FastAPI application — dashboard + REST API.
"""

import logging
import os
from datetime import datetime, timezone
from typing import Optional

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

from fastapi import FastAPI, Request, Form, HTTPException, Depends
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from app.config import settings
from app import database as db
from app.auth import (
    check_password,
    create_session_cookie,
    clear_session_cookie,
    get_current_user,
    require_auth,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

app = FastAPI(title="Day Trader News App", docs_url=None, redoc_url=None)

# Session middleware (used for flash messages)
app.add_middleware(SessionMiddleware, secret_key=settings.SECRET_KEY)

# Static files and templates (absolute paths so Vercel can find them)
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))


# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------

@app.on_event("startup")
async def startup_event():
    db.init_db()
    logger.info("Database initialised")


# ---------------------------------------------------------------------------
# Auth routes
# ---------------------------------------------------------------------------

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    if get_current_user(request):
        return RedirectResponse("/", status_code=302)
    error = request.session.pop("login_error", None)
    return templates.TemplateResponse("login.html", {"request": request, "error": error})


@app.post("/login")
async def login_submit(request: Request, password: str = Form(...)):
    if check_password(password):
        response = RedirectResponse("/", status_code=302)
        create_session_cookie(response)
        return response
    request.session["login_error"] = "Incorrect password. Please try again."
    return RedirectResponse("/login", status_code=302)


@app.get("/logout")
async def logout(request: Request):
    response = RedirectResponse("/login", status_code=302)
    clear_session_cookie(response)
    return response


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    user = get_current_user(request)
    if not user:
        return RedirectResponse("/login", status_code=302)

    signals  = db.get_all_signals(limit=200)
    events   = db.get_todays_events()
    stats    = db.get_stats()

    return templates.TemplateResponse("dashboard.html", {
        "request":  request,
        "signals":  signals,
        "events":   events,
        "stats":    stats,
        "now":      datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    })


# ---------------------------------------------------------------------------
# REST API (called by dashboard JS for live refresh)
# ---------------------------------------------------------------------------

@app.get("/api/signals")
async def api_signals(request: Request, limit: int = 200):
    require_auth(request)
    return db.get_all_signals(limit=limit)


@app.get("/api/events")
async def api_events(request: Request):
    require_auth(request)
    return db.get_todays_events()


@app.get("/api/stats")
async def api_stats(request: Request):
    require_auth(request)
    return db.get_stats()


@app.get("/api/levels")
async def api_levels(request: Request, event_id: Optional[int] = None):
    require_auth(request)
    if event_id:
        return db.get_levels_for_event(event_id)
    # Return all levels for today's events
    events = db.get_todays_events()
    levels = []
    for ev in events:
        levels.extend(db.get_levels_for_event(ev["id"]))
    return levels


@app.post("/api/refresh-news")
async def api_refresh_news(request: Request):
    """Manually trigger a news fetch (for testing / manual override)."""
    require_auth(request)
    try:
        from app.news_scraper import fetch_todays_events
        events = fetch_todays_events()
        db.upsert_news_events(events)
        return {"status": "ok", "fetched": len(events)}
    except Exception as exc:
        logger.error("Manual news refresh failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/api/check-outcomes")
async def api_check_outcomes(request: Request):
    """Manually trigger outcome checking for open signals."""
    require_auth(request)
    try:
        from app.scheduler import check_open_signal_outcomes
        updated = check_open_signal_outcomes()
        return {"status": "ok", "updated": updated}
    except Exception as exc:
        logger.error("Manual outcome check failed: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/api/sessions")
async def api_sessions(request: Request):
    """Monitor session log (active, signal_fired, expired / NO SETUP)."""
    require_auth(request)
    return db.get_all_sessions(limit=300)


@app.get("/api/health")
async def health():
    return {"status": "ok", "ts": datetime.now(timezone.utc).isoformat()}
