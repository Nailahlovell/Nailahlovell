"""
yfinance price data wrapper.

Key functions:
  get_30min_candle_at(ticker, dt)   → OHLC dict for the 30-min bar containing dt
  get_recent_5min_candles(ticker, n) → last n complete 5-min bars
  get_candle_after(ticker, after_dt, interval) → first complete bar after a datetime
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import pandas as pd
import yfinance as yf
import pytz

from app.config import settings

logger = logging.getLogger(__name__)

ET = pytz.timezone("US/Eastern")


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = ET.localize(dt)
    return dt.astimezone(timezone.utc)


def _floor_to_interval(dt: datetime, minutes: int) -> datetime:
    """Floor dt to the nearest interval boundary (e.g., 30-min bar start)."""
    total_minutes = dt.hour * 60 + dt.minute
    floored = (total_minutes // minutes) * minutes
    return dt.replace(hour=floored // 60, minute=floored % 60, second=0, microsecond=0)


def get_30min_candle_at(ticker: str, event_dt: datetime) -> Optional[dict]:
    """
    Fetch the 30-minute OHLC candle that contains event_dt.
    Returns a dict with keys: open, high, low, close, volume, timestamp
    or None if data is unavailable.
    """
    if event_dt.tzinfo is None:
        event_dt = ET.localize(event_dt)

    # The 30-min bar that opens at the floor of event_dt
    bar_start = _floor_to_interval(event_dt.astimezone(ET), 30)
    bar_end   = bar_start + timedelta(minutes=30)

    # Fetch a 2-hour window to ensure we capture the bar (yfinance may delay)
    fetch_start = (bar_start - timedelta(hours=1)).astimezone(timezone.utc)
    fetch_end   = (bar_end   + timedelta(hours=1)).astimezone(timezone.utc)

    try:
        df = yf.download(
            ticker,
            start=fetch_start,
            end=fetch_end,
            interval="30m",
            auto_adjust=True,
            progress=False,
        )
    except Exception as exc:
        logger.error("yfinance download error for %s: %s", ticker, exc)
        return None

    if df is None or df.empty:
        logger.warning("No 30m data returned for %s around %s", ticker, event_dt)
        return None

    # Flatten MultiIndex columns if present
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [col[0].lower() for col in df.columns]
    else:
        df.columns = [c.lower() for c in df.columns]

    # Ensure timezone-aware index
    if df.index.tzinfo is None:
        df.index = df.index.tz_localize("UTC")
    df.index = df.index.tz_convert(ET)

    # Find the bar whose index matches bar_start (within 1 minute tolerance)
    bar_start_et = bar_start
    for ts, row in df.iterrows():
        diff = abs((ts.replace(tzinfo=None) - bar_start_et.replace(tzinfo=None)).total_seconds())
        if diff <= 60:
            return {
                "timestamp": ts.isoformat(),
                "open":      float(row["open"]),
                "high":      float(row["high"]),
                "low":       float(row["low"]),
                "close":     float(row["close"]),
                "volume":    float(row.get("volume", 0)),
            }

    # Fallback: return the closest bar
    bar_start_utc = _to_utc(bar_start)
    df_utc = df.copy()
    df_utc.index = df_utc.index.tz_convert(timezone.utc)
    diffs = abs(df_utc.index - bar_start_utc)
    closest_idx = diffs.argmin()
    row = df_utc.iloc[closest_idx]
    ts  = df_utc.index[closest_idx]
    logger.warning(
        "Exact 30m bar not found for %s at %s; using closest bar at %s",
        ticker, bar_start, ts,
    )
    return {
        "timestamp": ts.isoformat(),
        "open":      float(row["open"]),
        "high":      float(row["high"]),
        "low":       float(row["low"]),
        "close":     float(row["close"]),
        "volume":    float(row.get("volume", 0)),
    }


def get_recent_5min_candles(ticker: str, lookback_hours: int = 2) -> list[dict]:
    """
    Return all complete 5-minute candles in the last `lookback_hours` hours.
    """
    end   = datetime.now(timezone.utc)
    start = end - timedelta(hours=lookback_hours)

    try:
        df = yf.download(
            ticker,
            start=start,
            end=end,
            interval="5m",
            auto_adjust=True,
            progress=False,
        )
    except Exception as exc:
        logger.error("yfinance 5m download error for %s: %s", ticker, exc)
        return []

    if df is None or df.empty:
        return []

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [col[0].lower() for col in df.columns]
    else:
        df.columns = [c.lower() for c in df.columns]

    if df.index.tzinfo is None:
        df.index = df.index.tz_localize("UTC")

    candles = []
    for ts, row in df.iterrows():
        candles.append({
            "timestamp": ts.isoformat(),
            "open":      float(row["open"]),
            "high":      float(row["high"]),
            "low":       float(row["low"]),
            "close":     float(row["close"]),
            "volume":    float(row.get("volume", 0)),
        })

    # Drop the last candle (may be incomplete)
    return candles[:-1] if len(candles) > 1 else candles


def get_5min_candles_since(ticker: str, since: datetime) -> list[dict]:
    """
    Return complete 5-min candles from `since` up to now.
    """
    if since.tzinfo is None:
        since = ET.localize(since)
    since_utc = since.astimezone(timezone.utc)
    end_utc   = datetime.now(timezone.utc)

    # yfinance requires at least a few minutes of window
    if (end_utc - since_utc).total_seconds() < 300:
        return []

    try:
        df = yf.download(
            ticker,
            start=since_utc,
            end=end_utc,
            interval="5m",
            auto_adjust=True,
            progress=False,
        )
    except Exception as exc:
        logger.error("yfinance 5m-since download error for %s: %s", ticker, exc)
        return []

    if df is None or df.empty:
        return []

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [col[0].lower() for col in df.columns]
    else:
        df.columns = [c.lower() for c in df.columns]

    if df.index.tzinfo is None:
        df.index = df.index.tz_localize("UTC")

    candles = [
        {
            "timestamp": ts.isoformat(),
            "open":  float(row["open"]),
            "high":  float(row["high"]),
            "low":   float(row["low"]),
            "close": float(row["close"]),
            "volume": float(row.get("volume", 0)),
        }
        for ts, row in df.iterrows()
    ]

    return candles[:-1] if len(candles) > 1 else candles


def get_latest_price(ticker: str) -> Optional[float]:
    """Fetch latest closing price for outcome checking."""
    try:
        df = yf.download(ticker, period="1d", interval="5m", auto_adjust=True, progress=False)
        if df is None or df.empty:
            return None
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = [col[0].lower() for col in df.columns]
        else:
            df.columns = [c.lower() for c in df.columns]
        return float(df["close"].iloc[-1])
    except Exception as exc:
        logger.error("get_latest_price error for %s: %s", ticker, exc)
        return None
