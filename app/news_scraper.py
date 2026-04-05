"""
Forex Factory calendar scraper.

Uses the community-maintained JSON feed at nfs.faireconomy.media which mirrors
Forex Factory calendar data.  Falls back to HTML scraping of the FF calendar
page if the JSON feed is unavailable.

Impact mapping:
  "High"   → red folder   (tracked)
  "Medium" → orange folder (tracked)
  "Low"    → yellow folder (ignored)
"""

import logging
from datetime import datetime, date
import pytz
import requests

from app.config import settings

logger = logging.getLogger(__name__)

FF_JSON_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
FF_CALENDAR_URL = "https://www.forexfactory.com/calendar"

TRACKED_CURRENCIES = {"AUD", "USD"}


def _get_local_today() -> str:
    """Return today's date string (YYYY-MM-DD) in the configured timezone."""
    tz = pytz.timezone(settings.FF_TIMEZONE)
    return datetime.now(tz).strftime("%Y-%m-%d")


def _parse_json_feed(data: list) -> list[dict]:
    """Parse the faireconomy.media JSON feed into normalised event dicts."""
    events = []
    today = _get_local_today()

    for item in data:
        # date field: "01-13-2025" or ISO
        raw_date = item.get("date", "")
        try:
            if "-" in raw_date and len(raw_date) == 10:
                # Try YYYY-MM-DD first, then MM-DD-YYYY
                try:
                    dt = datetime.strptime(raw_date, "%Y-%m-%d")
                except ValueError:
                    dt = datetime.strptime(raw_date, "%m-%d-%Y")
            else:
                dt = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
            event_date = dt.strftime("%Y-%m-%d")
        except Exception:
            continue

        if event_date != today:
            continue

        currency = item.get("country", "").upper()
        if currency not in TRACKED_CURRENCIES:
            continue

        impact = item.get("impact", "")
        # Normalize to High / Medium
        if impact in ("High", "high", "3"):
            impact = "High"
        elif impact in ("Medium", "medium", "2"):
            impact = "Medium"
        else:
            continue  # Low / Holiday — skip

        if impact not in settings.TRACKED_IMPACTS:
            continue

        event_time = item.get("time", "").strip()
        # Some feeds return "All Day" or empty for non-timed events
        if not event_time or event_time.lower() in ("all day", "tentative", ""):
            continue

        events.append({
            "date":     event_date,
            "time":     event_time,
            "currency": currency,
            "title":    item.get("title", "Unknown Event").strip(),
            "impact":   impact,
        })

    return events


def _scrape_html_fallback() -> list[dict]:
    """
    HTML scraper fallback for the FF calendar page.
    Returns same dict format as _parse_json_feed.
    NOTE: FF's HTML structure changes occasionally.
    """
    try:
        from bs4 import BeautifulSoup
    except ImportError:
        logger.error("beautifulsoup4 not installed — cannot use HTML fallback")
        return []

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.forexfactory.com/",
    }

    today = _get_local_today()
    events = []

    try:
        resp = requests.get(FF_CALENDAR_URL, headers=headers, timeout=15)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")

        current_date = today
        for row in soup.select("tr.calendar__row"):
            # Date cell (sometimes spans multiple rows)
            date_cell = row.select_one("td.calendar__date span.date")
            if date_cell and date_cell.text.strip():
                # FF shows dates like "Mon Jan 13"
                try:
                    tz = pytz.timezone(settings.FF_TIMEZONE)
                    year = datetime.now(tz).year
                    parsed = datetime.strptime(
                        f"{date_cell.text.strip()} {year}", "%a %b %d %Y"
                    )
                    current_date = parsed.strftime("%Y-%m-%d")
                except Exception:
                    pass

            if current_date != today:
                continue

            # Impact
            impact_el = row.select_one("td.calendar__impact span")
            if not impact_el:
                continue
            cls = " ".join(impact_el.get("class", []))
            if "high" in cls.lower():
                impact = "High"
            elif "medium" in cls.lower() or "orange" in cls.lower():
                impact = "Medium"
            else:
                continue

            # Currency
            currency_el = row.select_one("td.calendar__currency")
            if not currency_el:
                continue
            currency = currency_el.text.strip().upper()
            if currency not in TRACKED_CURRENCIES:
                continue

            # Time
            time_el = row.select_one("td.calendar__time")
            event_time = (time_el.text.strip() if time_el else "").strip()
            if not event_time or event_time.lower() in ("all day", "tentative"):
                continue

            # Event name
            title_el = row.select_one("td.calendar__event span.calendar__eventname")
            if not title_el:
                title_el = row.select_one("td.calendar__event")
            title = (title_el.text.strip() if title_el else "Unknown").strip()

            events.append({
                "date":     current_date,
                "time":     event_time,
                "currency": currency,
                "title":    title,
                "impact":   impact,
            })
    except Exception as exc:
        logger.error("FF HTML scrape failed: %s", exc)

    return events


def fetch_todays_events() -> list[dict]:
    """
    Main entry point.  Returns a list of today's red/orange-folder news events
    for tracked currencies, sorted by time.
    """
    events = []

    # --- Try JSON feed first ---
    try:
        resp = requests.get(FF_JSON_URL, timeout=10)
        resp.raise_for_status()
        events = _parse_json_feed(resp.json())
        logger.info("FF JSON feed: fetched %d events for today", len(events))
    except Exception as exc:
        logger.warning("FF JSON feed unavailable (%s), trying HTML fallback", exc)
        events = _scrape_html_fallback()
        logger.info("FF HTML fallback: fetched %d events for today", len(events))

    # Deduplicate and sort by time
    seen = set()
    unique = []
    for ev in events:
        key = (ev["date"], ev["time"], ev["currency"], ev["title"])
        if key not in seen:
            seen.add(key)
            unique.append(ev)

    unique.sort(key=lambda e: e["time"])
    return unique
