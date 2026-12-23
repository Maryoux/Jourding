# Jourding

**A Telegram trading journal powered by Notion.**

Log trades, save chart screenshots, and review your performance — all through Telegram buttons.

## Features

- 📸 Log entry and exit charts directly from Telegram.
- 🤖 Optional AI detection for Entry, Stop Loss, and Take Profit.
- 🧠 Track pair, session, setup, emotion, and trade grade.
- 📊 View stats and performance breakdowns.
- ❌ Cancel invalidated trades without deleting their records.
- 🗂️ Store your journal and chart screenshots in Notion.

## Quick Start

**Requirements:** Python 3.10+ and Telegram/Notion accounts.

```bash
git clone https://github.com/Maryoux/Jourding.git
cd Jourding
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Add your credentials to `.env`:

| Variable | Required | Purpose |
|---|---|---|
| `TELEGRAM_TOKEN` | Yes | Telegram bot token from [@BotFather](https://t.me/BotFather) |
| `ALLOWED_USER_ID` | Recommended | Your Telegram user ID; use `0` to allow everyone |
| `NOTION_TOKEN` | Yes | Notion integration token |
| `NOTION_DATABASE_ID` | Yes | Jourding database ID |
| `IMGBB_API_KEY` | No | Save chart screenshots in Notion |
| `OPENROUTER_API_KEY` | No | Enable AI chart price detection |

Create a Notion integration at [notion.so/my-integrations](https://www.notion.so/my-integrations), then share the target page/database with that integration.

Create the database and start the bot:

```bash
python setup_notion.py
# Copy the database ID printed by the script into .env
python main.py
```

## Telegram Commands

| Command | Description |
|---|---|
| `/start` | Show bot help |
| `/stats` | View overall trading performance |
| `/analytics` | Compare performance by pair, setup, session, and more |
| `/open` | List open trades |
| `/canceltrade` | Mark an invalidated open trade as Cancelled |
| `/cancel` | Cancel the current logging flow |

**To log a trade:** send a chart screenshot and follow the buttons. Choose **Before** to record an entry or **After** to close an open trade.

## Optional Integrations

- **OpenRouter:** AI reads Entry / SL / TP from the Before chart. Without it, you can enter prices manually.
- **imgbb:** Hosts screenshots so they can be attached to Notion. Without an API key, trade data is still saved but screenshots are skipped.

## Security

Keep your `.env` file private. Never share your Telegram token, Notion token, or API keys. Set `ALLOWED_USER_ID` to your own Telegram user ID to restrict bot access.

---

Made for traders who want to focus on the charts, not the paperwork.
