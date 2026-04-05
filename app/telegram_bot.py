"""
Telegram notification helper.

Two message types:
  1. News Level Alert  — fires when the 30-min news candle closes
  2. Signal Alert      — fires when a full Strat signal is confirmed
"""

import logging
from typing import Optional
import requests

from app.config import settings

logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org/bot{token}/sendMessage"


def _send(text: str) -> bool:
    """Send a Markdown message to the configured Telegram chat."""
    if not settings.TELEGRAM_BOT_TOKEN or not settings.TELEGRAM_CHAT_ID:
        logger.warning("Telegram not configured — skipping notification")
        return False

    url = TELEGRAM_API.format(token=settings.TELEGRAM_BOT_TOKEN)
    payload = {
        "chat_id":    settings.TELEGRAM_CHAT_ID,
        "text":       text,
        "parse_mode": "Markdown",
    }
    try:
        resp = requests.post(url, json=payload, timeout=10)
        resp.raise_for_status()
        return True
    except Exception as exc:
        logger.error("Telegram send failed: %s", exc)
        return False


def _impact_emoji(impact: str) -> str:
    return "🔴" if impact == "High" else "🟠"


def send_news_level_alert(
    event_name: str,
    currency: str,
    impact: str,
    event_time: str,
    instrument: str,
    ticker: str,
    news_high: float,
    news_low: float,
    candle_time: str,
    monitor_expiry: str = "",
) -> bool:
    """Alert sent when the 30-min news candle has closed and levels are set."""
    emoji = _impact_emoji(impact)
    expiry_line = f"\n⏳ *Window expires:* {monitor_expiry}" if monitor_expiry else ""
    text = (
        f"{emoji} *NEWS CANDLE LEVELS SET*\n\n"
        f"📰 *Event:* {event_name} ({currency})\n"
        f"⏰ *Release:* {event_time} ET\n"
        f"📊 *Instrument:* {instrument} `{ticker}`\n"
        f"🕯 *Candle time:* {candle_time}\n\n"
        f"🔺 *News High:* `{news_high}`\n"
        f"🔻 *News Low:*  `{news_low}`"
        f"{expiry_line}\n\n"
        f"_Monitoring 5-min chart for 2 hours (sweep + Strat setup)…_"
    )
    return _send(text)


def send_signal_alert(signal: dict) -> bool:
    """Full trade signal alert."""
    emoji = _impact_emoji(signal["impact"])
    dir_emoji = "📈" if signal["direction"] == "long" else "📉"
    candle_name = "Inside Bar (1)" if signal["candle_type"] == 1 else "Outside Bar (3)"

    text = (
        f"🚨 *TRADE SIGNAL* {dir_emoji}\n\n"
        f"{emoji} *Event:* {signal['event_name']}\n"
        f"📊 *Instrument:* {signal['instrument']}\n"
        f"💡 *Direction:* {'LONG 🟢' if signal['direction'] == 'long' else 'SHORT 🔴'}\n\n"
        f"*Entry:*  `{signal['entry']}`\n"
        f"*Stop:*   `{signal['stop']}`\n"
        f"*Target:* `{signal['target']}`\n"
        f"*RR:*     `{signal['rr']:.2f}R`\n\n"
        f"📐 *Strat Setup:* {candle_name}\n"
        f"🎯 *Sweep:* {signal.get('sweep_direction', '').replace('_', ' ').title()}\n"
        f"🔺 *News High:* `{signal['news_high']}`  🔻 *News Low:* `{signal['news_low']}`"
    )
    return _send(text)


def send_outcome_alert(signal_id: int, instrument: str, event_name: str, outcome: str, pnl_r: float) -> bool:
    """Alert when an open signal hits its target or stop."""
    if outcome == "win":
        emoji = "✅"
        result = f"+{pnl_r:.2f}R WIN"
    else:
        emoji = "❌"
        result = f"-1.00R LOSS"

    text = (
        f"{emoji} *SIGNAL OUTCOME*\n\n"
        f"📊 *Instrument:* {instrument}\n"
        f"📰 *Event:* {event_name}\n"
        f"📋 *Signal ID:* #{signal_id}\n"
        f"🏁 *Result:* `{result}`"
    )
    return _send(text)


def send_no_setup_alert(
    instrument: str,
    event_name: str,
    impact: str,
    news_high: float,
    news_low: float,
) -> bool:
    """Alert when the 2-hour monitoring window closes with no valid setup."""
    emoji = _impact_emoji(impact)
    text = (
        f"🔕 *NO SETUP — WINDOW EXPIRED*\n\n"
        f"{emoji} *Event:* {event_name}\n"
        f"📊 *Instrument:* {instrument}\n\n"
        f"🔺 *News High:* `{news_high}`\n"
        f"🔻 *News Low:*  `{news_low}`\n\n"
        f"_2-hour monitoring window closed with no qualifying sweep + Strat signal._"
    )
    return _send(text)


def send_error_alert(message: str) -> bool:
    """Send a system error notification."""
    text = f"⚠️ *SYSTEM ALERT*\n\n{message}"
    return _send(text)
