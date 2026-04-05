import os
from dotenv import load_dotenv

load_dotenv()


class Settings:
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "")
    DASHBOARD_PASSWORD: str = os.getenv("DASHBOARD_PASSWORD", "changeme123")
    SECRET_KEY: str = os.getenv("SECRET_KEY", "dev-secret-key-change-in-production")
    MIN_RR: float = float(os.getenv("MIN_RR", "1.2"))
    # Monitoring window: 2 hours after the 30-min news candle closes.
    # Total time per event from release = 30min (candle) + 120min (monitoring) = 150min.
    MONITOR_HOURS: int = int(os.getenv("MONITOR_HOURS", "2"))
    FF_TIMEZONE: str = os.getenv("FF_TIMEZONE", "US/Eastern")
    DATABASE_PATH: str = os.getenv("DATABASE_PATH", "/tmp/trading.db")
    PORT: int = int(os.getenv("PORT", "8000"))

    # Instrument → yfinance ticker mapping
    INSTRUMENTS = {
        "AUD/USD": "AUDUSD=X",
        "M6A":     "AUDUSD=X",   # Micro AUD/USD futures — use spot as proxy
        "MYM":     "MYM=F",
        "BTC/USD": "BTC-USD",
    }

    # Which currencies trigger which instruments
    INSTRUMENT_CURRENCIES = {
        "AUD/USD": ["AUD", "USD"],
        "M6A":     ["AUD", "USD"],
        "MYM":     ["USD"],
        "BTC/USD": [],             # BTC has no FF news mapping by default
    }

    # Impact levels to track (FF uses "High" = red, "Medium" = orange)
    TRACKED_IMPACTS = {"High", "Medium"}


settings = Settings()
