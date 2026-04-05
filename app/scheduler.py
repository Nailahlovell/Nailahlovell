"""
APScheduler background jobs — News Candle strategy automation.

Session window per news event:
  T+0    → News release time (FF event fires)
  T+30   → 30-min candle closes → capture News High / News Low
  T+32   → Job fires (candle close + 2min buffer) → start monitoring
  T+152  → Monitoring window expires (T+32 + 120min)
  Total from release → auto-deactivate = 152 min (≈2h 32m)

If NO valid setup fires within the 2-hour window the monitor is closed and
"NO SETUP — window expired" is logged to the monitor_sessions table and sent
via Telegram.
"""

import logging
from datetime import datetime, timedelta
from typing import Optional

import pytz
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger
from apscheduler.triggers.interval import IntervalTrigger

from app.config import settings
from app import database as db
from app.news_scraper import fetch_todays_events
from app.price_monitor import get_30min_candle_at, get_5min_candles_since, get_latest_price
from app.signal_engine import detect_signal, evaluate_outcome, calc_pnl_r
from app import telegram_bot as tg

logger = logging.getLogger(__name__)
ET = pytz.timezone("US/Eastern")

# MONITORING WINDOW — 2 hours (120 min) after the 30-min candle closes
MONITOR_WINDOW_MINUTES = 120

# In-memory active monitors
# key = "{event_id}_{instrument}"
# value = {event_id, level_id, session_id, instrument, ticker, event_name,
#           impact, news_high, news_low, start_dt, expiry_dt, signal_fired}
_active_monitors: dict[str, dict] = {}

scheduler = BackgroundScheduler(timezone=ET)


# ---------------------------------------------------------------------------
# Job: fetch today's news
# ---------------------------------------------------------------------------

def fetch_news_job():
    """Pull today's FF calendar and persist to DB.  Schedule per-event jobs."""
    logger.info("=== Fetching today's Forex Factory news ===")
    try:
        events = fetch_todays_events()
        db.upsert_news_events(events)
        logger.info("Stored %d news events for today", len(events))

        for ev in events:
            _schedule_event_job(ev)

    except Exception as exc:
        logger.error("fetch_news_job error: %s", exc)
        tg.send_error_alert(f"Failed to fetch news calendar: {exc}")


def _parse_event_time(raw_time: str, today) -> Optional[datetime]:
    """Parse a FF time string ('8:30am', '08:30', etc.) into a timezone-aware datetime."""
    raw = raw_time.strip().upper()
    for fmt in ("%I:%M%p", "%I%p", "%H:%M", "%I:%M %p"):
        try:
            t = datetime.strptime(raw, fmt).time()
            return ET.localize(datetime.combine(today, t))
        except ValueError:
            continue
    logger.warning("Cannot parse event time '%s'", raw_time)
    return None


def _schedule_event_job(event: dict):
    """
    Schedule a job to fire 32 min after the news event (30-min candle close + 2min buffer).
    """
    try:
        today = datetime.now(ET).date()
        event_dt = _parse_event_time(event["time"], today)
        if event_dt is None:
            return

        # Candle processing fires at T+32
        fire_at = event_dt + timedelta(minutes=32)

        if fire_at <= datetime.now(ET):
            logger.info(
                "Event '%s' at %s has already passed — processing immediately",
                event["title"], event["time"],
            )
            _process_news_event_now(event, event_dt)
            return

        job_id = (
            f"event_{event['date']}_{event['time'].replace(':','')}"
            f"_{event['currency']}_{event['title'][:15].replace(' ','_')}"
        )
        scheduler.add_job(
            _process_news_event_now,
            trigger=DateTrigger(run_date=fire_at),
            args=[event, event_dt],
            id=job_id,
            replace_existing=True,
        )
        logger.info(
            "Scheduled candle-processing job '%s' at %s ET",
            job_id, fire_at.strftime("%H:%M"),
        )

    except Exception as exc:
        logger.error("_schedule_event_job error for '%s': %s", event.get("title"), exc)


# ---------------------------------------------------------------------------
# Job: process a single news event at candle-close time (T+32)
# ---------------------------------------------------------------------------

def _process_news_event_now(event: dict, event_dt: datetime):
    """
    Activated at T+32 (30-min candle close + 2min buffer).

    1. Fetches the 30-min news candle.
    2. Stores News High / News Low in news_levels.
    3. Creates a monitor_session (status = 'active').
    4. Sends Telegram: levels set, monitoring starts.
    5. Registers the monitor in _active_monitors.
    6. Schedules an expiry job at T+32+120 = T+152.
    """
    logger.info(
        "Candle-close processing: %s %s %s",
        event["currency"], event["time"], event["title"],
    )

    triggered_instruments = [
        inst for inst, currencies in settings.INSTRUMENT_CURRENCIES.items()
        if event["currency"] in currencies
    ]
    if not triggered_instruments:
        return

    # Fetch event DB row
    events_db = db.get_todays_events()
    event_row = next(
        (e for e in events_db
         if e["event_name"] == event["title"] and e["event_time"] == event["time"]),
        None,
    )
    if not event_row:
        logger.warning("Event '%s' not found in DB", event["title"])
        return

    event_id = event_row["id"]

    for instrument in triggered_instruments:
        ticker = settings.INSTRUMENTS[instrument]
        try:
            candle = get_30min_candle_at(ticker, event_dt)
            if not candle:
                logger.warning("No 30-min candle returned for %s at %s", ticker, event_dt)
                continue

            news_high    = candle["high"]
            news_low     = candle["low"]
            candle_time  = candle["timestamp"]
            monitor_start = datetime.now(ET)
            expiry_dt     = monitor_start + timedelta(minutes=MONITOR_WINDOW_MINUTES)

            # Persist candle levels
            level_id = db.save_news_level(
                event_id=event_id,
                instrument=instrument,
                ticker=ticker,
                news_high=news_high,
                news_low=news_low,
                candle_open=candle["open"],
                candle_close=candle["close"],
                candle_time=candle_time,
            )

            # Create monitor session record
            session_id = db.create_monitor_session(
                event_id=event_id,
                instrument=instrument,
                ticker=ticker,
                news_high=news_high,
                news_low=news_low,
                monitor_start=monitor_start.isoformat(),
            )

            logger.info(
                "%s | NH=%.5f NL=%.5f | level_id=%d session_id=%d | expires at %s",
                instrument, news_high, news_low, level_id, session_id,
                expiry_dt.strftime("%H:%M ET"),
            )

            # Telegram: levels set + monitoring begins
            tg.send_news_level_alert(
                event_name=event["title"],
                currency=event["currency"],
                impact=event["impact"],
                event_time=event["time"],
                instrument=instrument,
                ticker=ticker,
                news_high=round(news_high, 5),
                news_low=round(news_low, 5),
                candle_time=candle_time,
                monitor_expiry=expiry_dt.strftime("%H:%M ET"),
            )

            # Register active monitor
            monitor_key = f"{event_id}_{instrument}"
            _active_monitors[monitor_key] = {
                "event_id":    event_id,
                "level_id":    level_id,
                "session_id":  session_id,
                "instrument":  instrument,
                "ticker":      ticker,
                "event_name":  event["title"],
                "impact":      event["impact"],
                "news_high":   news_high,
                "news_low":    news_low,
                "start_dt":    monitor_start,
                "expiry_dt":   expiry_dt,
                "signal_fired": False,
            }

            # Schedule hard expiry job
            expiry_job_id = f"expire_{session_id}"
            scheduler.add_job(
                _expire_monitor,
                trigger=DateTrigger(run_date=expiry_dt),
                args=[monitor_key, session_id, event["title"], instrument],
                id=expiry_job_id,
                replace_existing=True,
            )
            logger.info("Expiry job '%s' scheduled at %s", expiry_job_id, expiry_dt.strftime("%H:%M ET"))

        except Exception as exc:
            logger.error("Error processing %s for '%s': %s", instrument, event["title"], exc)


# ---------------------------------------------------------------------------
# Expiry handler — called at T+32+120 (2 hours after monitoring starts)
# ---------------------------------------------------------------------------

def _expire_monitor(monitor_key: str, session_id: int, event_name: str, instrument: str):
    """
    Called exactly 2 hours after monitoring began.
    If no signal was fired, log 'NO SETUP — window expired' and notify via Telegram.
    """
    monitor = _active_monitors.get(monitor_key)

    if monitor and not monitor["signal_fired"]:
        note = "NO SETUP — window expired"
        db.expire_monitor_session(session_id, note)
        logger.info("%s | %s | %s", instrument, event_name, note)
        tg.send_no_setup_alert(
            instrument=instrument,
            event_name=event_name,
            impact=monitor["impact"],
            news_high=round(monitor["news_high"], 5),
            news_low=round(monitor["news_low"], 5),
        )
    elif monitor and monitor["signal_fired"]:
        # Already fired — session already closed via mark_session_signal_fired
        logger.debug("Expiry for %s: signal already fired, nothing to do", monitor_key)
    else:
        # Monitor was already cleaned up
        logger.debug("Expiry for key %s: monitor not found in memory", monitor_key)

    _active_monitors.pop(monitor_key, None)


# ---------------------------------------------------------------------------
# Job: 5-min scan — sweep + Strat signal detection
# ---------------------------------------------------------------------------

def scan_5min_signals():
    """
    Runs every 5 minutes.
    For each active monitor within its 2-hour window, fetch recent 5-min candles
    and check for a valid trade signal.
    """
    if not _active_monitors:
        return

    now = datetime.now(ET)

    for key, monitor in list(_active_monitors.items()):
        # Respect the hard expiry (belt-and-suspenders in case expiry job missed)
        if now >= monitor["expiry_dt"]:
            logger.info("scan_5min: monitor %s past expiry — triggering expire", key)
            _expire_monitor(
                key,
                monitor["session_id"],
                monitor["event_name"],
                monitor["instrument"],
            )
            continue

        if monitor["signal_fired"]:
            continue

        try:
            candles = get_5min_candles_since(monitor["ticker"], monitor["start_dt"])

            if len(candles) < 3:
                logger.debug("%s: only %d 5-min candles so far, waiting…", key, len(candles))
                continue

            signal = detect_signal(
                candles=candles,
                news_high=monitor["news_high"],
                news_low=monitor["news_low"],
                event_id=monitor["event_id"],
                level_id=monitor["level_id"],
                instrument=monitor["instrument"],
                event_name=monitor["event_name"],
                impact=monitor["impact"],
                ticker=monitor["ticker"],
            )

            if signal:
                signal_id = db.save_signal(signal)
                db.mark_session_signal_fired(monitor["session_id"])
                logger.info("Signal #%d fired for %s / %s", signal_id, monitor["instrument"], monitor["event_name"])
                tg.send_signal_alert(signal)
                monitor["signal_fired"] = True

        except Exception as exc:
            logger.error("scan_5min_signals error for %s: %s", key, exc)


# ---------------------------------------------------------------------------
# Job: outcome checker (every 15 min)
# ---------------------------------------------------------------------------

def check_open_signal_outcomes() -> int:
    """Check open signals against current price to see if target/stop is hit."""
    open_signals = db.get_open_signals()
    updated = 0

    for sig in open_signals:
        ticker = settings.INSTRUMENTS.get(sig["instrument"])
        if not ticker:
            continue

        price = get_latest_price(ticker)
        if price is None:
            continue

        outcome = evaluate_outcome(sig, price)
        if outcome:
            pnl_r = calc_pnl_r(sig, outcome)
            db.update_signal_outcome(sig["id"], outcome, pnl_r)
            tg.send_outcome_alert(sig["id"], sig["instrument"], sig["event_name"], outcome, pnl_r)
            logger.info("Signal #%d outcome: %s (%.2fR)", sig["id"], outcome, pnl_r)
            updated += 1

    return updated


# ---------------------------------------------------------------------------
# Scheduler setup / teardown
# ---------------------------------------------------------------------------

def start_scheduler():
    """Initialise the database and start all recurring jobs."""
    db.init_db()

    # Daily news fetch at 6:00 AM ET
    scheduler.add_job(
        fetch_news_job,
        trigger=CronTrigger(hour=6, minute=0, timezone=ET),
        id="fetch_news_daily",
        replace_existing=True,
    )

    # 5-min signal scan
    scheduler.add_job(
        scan_5min_signals,
        trigger=IntervalTrigger(minutes=5),
        id="scan_5min",
        replace_existing=True,
    )

    # Outcome check every 15 min
    scheduler.add_job(
        check_open_signal_outcomes,
        trigger=IntervalTrigger(minutes=15),
        id="check_outcomes",
        replace_existing=True,
    )

    scheduler.start()
    logger.info("Scheduler started (monitor window = %d min)", MONITOR_WINDOW_MINUTES)

    # Fetch news immediately on startup (don't wait until 6 AM)
    fetch_news_job()


def stop_scheduler():
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped")
