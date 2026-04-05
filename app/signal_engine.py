"""
Strategy: News Candle — Red/Orange Folder  (Strat framework)

Signal logic:
  1. 30-min candle sets News High and News Low at news release time.
  2. Monitor 5-min candles for a temporary sweep of NH or NL.
  3. After a sweep, look for a Strat 1 (inside bar) or Strat 3 (outside bar)
     candle with a confirming close direction.
  4. Calculate RR.  Only fire if RR >= MIN_RR.

Sweep detection:
  - High sweep: 5-min candle high > News High  (price takes out the top)
  - Low  sweep: 5-min candle low  < News Low   (price takes out the bottom)

Direction after sweep:
  - Low sweep  → look for LONG  (bullish setup after flushing lows)
  - High sweep → look for SHORT (bearish setup after grabbing highs)

Strat candle classification (vs previous bar):
  Type 1 — Inside bar:  high < prev_high AND low > prev_low
  Type 2 — Directional: only one side broken
  Type 3 — Outside bar: high > prev_high AND low < prev_low
  Close direction: close > midpoint → bullish; else bearish

RR:
  entry  = close of confirming candle
  stop   = sweep extreme (low of sweep candle for long, high for short)
  target = opposite news level (NH for long, NL for short)
  rr     = |target - entry| / |entry - stop|
"""

import logging
from typing import Optional

from app.config import settings

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Candle helpers
# ---------------------------------------------------------------------------

def classify_strat_candle(current: dict, previous: dict) -> int:
    """Return 1, 2, or 3 based on Strat candle type (vs previous candle)."""
    breaks_high = current["high"] > previous["high"]
    breaks_low  = current["low"]  < previous["low"]

    if not breaks_high and not breaks_low:
        return 1  # Inside bar
    if breaks_high and breaks_low:
        return 3  # Outside bar
    return 2       # Directional


def close_direction(candle: dict) -> str:
    """Return 'bullish' if close is in the upper half of the candle range."""
    mid = (candle["high"] + candle["low"]) / 2
    return "bullish" if candle["close"] >= mid else "bearish"


# ---------------------------------------------------------------------------
# Sweep detection
# ---------------------------------------------------------------------------

def find_sweep(
    candles: list[dict],
    news_high: float,
    news_low: float,
    after_index: int = 0,
) -> Optional[dict]:
    """
    Scan candles[after_index:] for the first sweep of News High or News Low.
    Returns:
        {candle, direction ('high_sweep'|'low_sweep'), sweep_extreme, index}
    or None.
    """
    for i, c in enumerate(candles[after_index:], start=after_index):
        if c["high"] > news_high:
            return {
                "candle":        c,
                "direction":     "high_sweep",
                "sweep_extreme": c["high"],
                "index":         i,
            }
        if c["low"] < news_low:
            return {
                "candle":        c,
                "direction":     "low_sweep",
                "sweep_extreme": c["low"],
                "index":         i,
            }
    return None


# ---------------------------------------------------------------------------
# Signal detection
# ---------------------------------------------------------------------------

def detect_signal(
    candles: list[dict],
    news_high: float,
    news_low: float,
    event_id: int,
    level_id: int,
    instrument: str,
    event_name: str,
    impact: str,
    ticker: str,
) -> Optional[dict]:
    """
    Given a sequence of 5-min candles and the news levels, detect a valid
    trade signal.  Returns a signal dict or None.
    """
    if len(candles) < 3:
        return None

    # Find the first sweep
    sweep = find_sweep(candles, news_high, news_low)
    if sweep is None:
        return None

    sweep_idx   = sweep["index"]
    sweep_dir   = sweep["direction"]     # 'high_sweep' | 'low_sweep'
    sweep_ext   = sweep["sweep_extreme"]
    trade_dir   = "short" if sweep_dir == "high_sweep" else "long"

    # We need at least 2 candles after the sweep candle to form a Strat setup
    if sweep_idx + 2 > len(candles) - 1:
        return None

    # Check every candle pair after the sweep for a Strat 1 or 3
    for i in range(sweep_idx + 1, len(candles)):
        current  = candles[i]
        previous = candles[i - 1]

        candle_type  = classify_strat_candle(current, previous)
        close_dir    = close_direction(current)

        if candle_type not in (1, 3):
            continue

        # Confirm close direction aligns with trade direction
        if trade_dir == "long"  and close_dir != "bullish":
            continue
        if trade_dir == "short" and close_dir != "bearish":
            continue

        # RR calculation
        entry  = current["close"]
        stop   = sweep_ext
        target = news_high if trade_dir == "long" else news_low

        if trade_dir == "long":
            risk   = entry - stop
            reward = target - entry
        else:
            risk   = stop  - entry
            reward = entry - target

        if risk <= 0 or reward <= 0:
            logger.debug(
                "Invalid RR geometry: entry=%.5f stop=%.5f target=%.5f dir=%s",
                entry, stop, target, trade_dir,
            )
            continue

        rr = reward / risk

        if rr < settings.MIN_RR:
            logger.debug(
                "RR %.2f < MIN_RR %.2f — skipping signal on %s",
                rr, settings.MIN_RR, instrument,
            )
            continue

        logger.info(
            "SIGNAL: %s %s | dir=%s entry=%.5f stop=%.5f target=%.5f RR=%.2f candle=%d",
            instrument, event_name, trade_dir, entry, stop, target, rr, candle_type,
        )

        return {
            "event_id":       event_id,
            "level_id":       level_id,
            "instrument":     instrument,
            "ticker":         ticker,
            "event_name":     event_name,
            "impact":         impact,
            "direction":      trade_dir,
            "entry":          round(entry,  6),
            "stop":           round(stop,   6),
            "target":         round(target, 6),
            "rr":             round(rr, 2),
            "candle_type":    candle_type,
            "candle_close_dir": close_dir,
            "sweep_extreme":  round(sweep_ext, 6),
            "sweep_direction": sweep_dir,
            "fired_at":       current["timestamp"],
            "news_high":      news_high,
            "news_low":       news_low,
        }

    return None


# ---------------------------------------------------------------------------
# Outcome evaluation
# ---------------------------------------------------------------------------

def evaluate_outcome(signal: dict, current_price: float) -> Optional[str]:
    """
    Check if a signal has hit its target or stop.
    Returns 'win', 'loss', or None (still open).
    """
    entry  = signal["entry"]
    stop   = signal["stop"]
    target = signal["target"]
    direction = signal["direction"]

    if direction == "long":
        if current_price >= target:
            return "win"
        if current_price <= stop:
            return "loss"
    else:  # short
        if current_price <= target:
            return "win"
        if current_price >= stop:
            return "loss"

    return None  # still open


def calc_pnl_r(signal: dict, outcome: str) -> float:
    """Calculate P&L in R multiples."""
    entry  = signal["entry"]
    stop   = signal["stop"]
    target = signal["target"]
    direction = signal["direction"]

    risk = abs(entry - stop)
    if risk == 0:
        return 0.0

    if outcome == "win":
        return abs(target - entry) / risk
    elif outcome == "loss":
        return -1.0
    return 0.0
