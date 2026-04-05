"""
Entry point for local / VPS deployment.

Starts the APScheduler (background automation) and the FastAPI server together.

Usage:
    python run.py
    # or
    uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload  (dev mode, no scheduler)
"""

import logging
import uvicorn
from app.config import settings
from app.database import init_db
from app.scheduler import start_scheduler, stop_scheduler
from app.main import app

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@app.on_event("startup")
async def on_startup():
    init_db()
    start_scheduler()
    logger.info("=== News Trader App started ===")


@app.on_event("shutdown")
async def on_shutdown():
    stop_scheduler()
    logger.info("=== News Trader App stopped ===")


if __name__ == "__main__":
    uvicorn.run(
        "run:app",
        host="0.0.0.0",
        port=settings.PORT,
        reload=False,
    )
