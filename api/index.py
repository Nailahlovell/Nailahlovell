"""
Vercel serverless entry point.

NOTE: The APScheduler background jobs do NOT run on Vercel (serverless functions
are stateless and short-lived).  This entry point serves the dashboard and
REST API only.

For full automation (news fetching, 5-min signal scanning, outcome checking)
run the app on a persistent server:
    python run.py
"""

import sys
import os

# Add project root to path so imports resolve correctly
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app.database import init_db
from app.main import app  # noqa: F401  (Vercel uses this 'app' object)

init_db()
