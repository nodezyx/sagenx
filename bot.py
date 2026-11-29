"""
sagenx_bot — a minimal, dependency-light Telegram bot.

Runs on the raw Bot API (HTTP long-poll getUpdates) using only `requests`,
so it's trivial to deploy and test. No heavy framework, no webhooks.

Start:
    export TELEGRAM_BOT_TOKEN=123:ABC...
    python bot.py
"""

import os
import sys
import time
import logging

import requests

API = "https://api.telegram.org/bot{token}"

# --- logging ----------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("sagenx")


class Bot:
    def __init__(self, token: str):
        self.token = token
        self.base = API.format(token=token)
        self.offset = None

    # low-level call with retry
    def call(self, method: str, **params):
        url = f"{self.base}/{method}"
        for attempt in range(3):
            try:
                r = requests.post(url, json=params, timeout=40)
                data = r.json()
                if data.get("ok"):
                    return data["result"]
                log.warning("API %s not ok: %s", method, data)
                return None
            except requests.RequestException as e:
                log.warning("API %s error (attempt %d): %s", method, attempt + 1, e)
                time.sleep(2)
        return None

    # --- public helpers used by tests --------------------------------------
    def get_me(self):
        """Return the bot's own profile, or None. Proves the token is valid."""
        return self.call("getMe")

    def get_updates_once(self, timeout_s: int = 0):
        """Single getUpdates poll — proves the update endpoint is reachable."""
        return self.call("getUpdates", timeout=timeout_s, allowed_updates=[None])

    def send(self, chat_id, text):
        return self.call("sendMessage", chat_id=chat_id, text=text)

    # --- command handlers ---------------------------------------------------
    def _handle(self, chat_id, text, from_user):
        text = (text or "").strip()
        who = from_user.get("first_name", "friend")
        if text in ("/start", "/hello"):
            self.send(chat_id, f"Hey {who}! I'm **sagenx**, up and running. 🟢\n\n"
                               "Try me:\n"
                               "  /ping\n"
                               "  /time\n"
                               "  /help")
        elif text == "/ping":
            self.send(chat_id, "pong 🏓")
        elif text == "/time":
            self.send(chat_id, f"Server time: {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}")
        elif text in ("/help", "/h"):
            self.send(chat_id, "sagenx commands:\n"
                               "  /start – intro\n"
                               "  /ping – liveness check\n"
                               "  /time – server time\n"
                               "  /help – this menu")
        else:
            self.send(chat_id, f"You said: {text}\n\nI'm a minimal echo bot. /help for commands.")

    # --- main loop ----------------------------------------------------------
    def run_forever(self, poll_timeout: int = 30):
        me = self.get_me()
        if not me:
            log.error("getMe failed — bad token? Exiting.")
            sys.exit(1)
        log.info("Running as @%s (id=%s). Polling every %ds…", me.get("username"), me.get("id"), poll_timeout)
        # clear any stale pending updates so we don't double-process old ones
        self.call("getUpdates", offset=0)

        while True:
            res = self.call("getUpdates", timeout=poll_timeout, offset=self.offset)
            if res is None:
                # network blip — wait and retry
                time.sleep(5)
                continue
            for upd in res:
                self.offset = upd["update_id"] + 1
                msg = upd.get("message") or upd.get("edited_message") or {}
                chat = msg.get("chat") or {}
                if not chat:
                    continue
                self._handle(chat["id"], msg.get("text"), msg.get("from") or {})
            time.sleep(0.5)


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        log.error("TELEGRAM_BOT_TOKEN environment variable is not set.")
        sys.exit(1)
    Bot(token).run_forever()


if __name__ == "__main__":
    main()
