- 👋 Hi, I'm @Nailahlovell
- 👀 I'm interested in art, technology and entrepreneurship..
- 🌱 I'm currently enhancing my programming skills in SQL and Python...
- 💞️ I'm looking to collaborate on tech and startup projects domestically and internationally...
- 📫 Find me on Linkedin...

---

## Day Trader News App

Automated news-candle trading tool for **AUD/USD · M6A · MYM · BTC/USD**  
Strategy: Red & Orange Folder news events from Forex Factory.

### How It Works

| Time | Event |
|------|-------|
| T+0  | News release (Forex Factory event fires) |
| T+30 | 30-min candle closes → News High & News Low captured |
| T+32 | 5-min chart monitoring activates |
| T+152 | Window expires (T+32 + 120 min) — logs "NO SETUP" if nothing fired |

### Signal Logic

1. **News Candle** — capture High & Low of the 30-min bar at release time
2. **Sweep Detection** — 5-min candle takes out News High or News Low
3. **Strat Candle Confirmation** — Type 1 (Inside Bar) or Type 3 (Outside Bar)
4. **RR Filter ≥ 1.2** — Entry = candle close · Stop = sweep extreme · Target = opposite news level

### Quick Start

```bash
pip install -r requirements.txt
cp .env.example .env   # fill in TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, DASHBOARD_PASSWORD
python run.py
# open http://localhost:8000
```

### Environment Variables

| Variable | Description | Default |
|----------|-------------|---------|
| `TELEGRAM_BOT_TOKEN` | Bot token from @BotFather | — |
| `TELEGRAM_CHAT_ID` | Your Telegram chat ID | — |
| `DASHBOARD_PASSWORD` | Login password for the dashboard | `changeme123` |
| `SECRET_KEY` | Random secret for session cookies | dev value |
| `MIN_RR` | Minimum Risk:Reward ratio | `1.2` |
| `MONITOR_HOURS` | Monitoring window after candle close (hours) | `2` |
| `FF_TIMEZONE` | Timezone for FF calendar | `US/Eastern` |
| `DATABASE_PATH` | SQLite file path | `trading.db` |
| `PORT` | Server port | `8000` |

<!---
Nailahlovell/Nailahlovell is a ✨ special ✨ repository because its `README.md` (this file) appears on your GitHub profile.
You can click the Preview link to take a look at your changes.
--->
