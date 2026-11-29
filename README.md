# 🤖 @sagenx_bot

A minimal, dependency-light Telegram bot built on the raw Bot API (one dependency: `requests`).

## Commands
- `/start` — intro
- `/ping` — liveness check
- `/time` — server time
- `/help` — menu

## Run locally
```bash
pip install -r requirements.txt
export TELEGRAM_BOT_TOKEN="123:ABC..."
python bot.py
```

## Test (CI)
The `ci.yml` workflow runs `test_bot.py` on push — it verifies the token is valid
and the Bot API is reachable. Set the `TELEGRAM_BOT_TOKEN` repository secret.

## Deploy 24/7
A long-running process needs a host (Render / Railway / VPS / Heroku).
It is a foreground service — not a GitHub Action (Actions can't run forever).
