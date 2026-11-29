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
        # Some egress firewalls/interceptors block the default "python-requests"
        # User-Agent. Use a standard browser UA so getUpdates/getMe pass through.
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "sagenx-bot/1.0 (+https://github.com/nodezyx/sagenx)"

    # low-level call with retry
    def call(self, method: str, **params):
        url = f"{self.base}/{method}"
        for attempt in range(5):
            try:
                r = self.session.post(url, json=params, timeout=40)
                if r.status_code != 200:
                    # transient egress drops return 404/5xx — back off and retry
                    log.warning("API %s HTTP %d (attempt %d/5), retrying",
                                method, r.status_code, attempt + 1)
                    time.sleep(1 + attempt)
                    continue
                data = r.json()
                if data.get("ok"):
                    return data["result"]
                log.warning("API %s not ok: %s", method, data)
                return None
            except requests.RequestException as e:
                log.warning("API %s error (attempt %d/5): %s", method, attempt + 1, e)
                time.sleep(1 + attempt)
        log.error("API %s exhausted retries — giving up", method)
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
    def _get_me_with_backoff(self):
        """Keep trying until getMe succeeds — a transient network blip must
        never kill a 24/7 daemon at startup."""
        delay = 3
        n = 0
        while True:
            n += 1
            me = self.get_me()
            if me:
                return me
            log.info("getMe attempt %d failed, retrying in %ds…", n, delay)
            time.sleep(delay)
            delay = min(delay * 1.5, 30)  # ramp up to a 30s max

    def _process(self, updates):
        """Handle a batch of updates and advance the offset."""
        for upd in updates:
            self.offset = upd["update_id"] + 1
            msg = upd.get("message") or upd.get("edited_message") or {}
            chat = msg.get("chat") or {}
            if not chat:
                continue
            self._handle(chat["id"], msg.get("text"), msg.get("from") or {})

    def run_forever(self, poll_timeout: int = 30, duration: int | None = None,
                    start_offset: int | None = None) -> int | None:
        """Poll Telegram and process updates.

        duration=None   -> run forever (normal 24/7 daemon)
        duration=NN     -> run for NN seconds then exit cleanly (used by the
                           GitHub Actions 5-minute cron "ticks"). Updates still
                           pending at the deadline stay on Telegram for the
                           next tick — nothing is lost.
        start_offset    -> update_id to resume from (persisted between ticks).

        Returns the final offset (callers persist it for the next tick).
        """
        self.offset = start_offset
        me = self._get_me_with_backoff()
        suffix = f" for up to {duration}s (cron tick)" if duration else "…"
        log.info("Running as @%s (id=%s), offset=%s, polling every %ds%s",
                 me.get("username"), me.get("id"), self.offset, poll_timeout, suffix)

        deadline = time.time() + duration if duration else None
        while True:
            res = self.call("getUpdates", timeout=poll_timeout, offset=self.offset)
            if res is not None:
                if res:
                    self._process(res)
                else:
                    time.sleep(0.5)
            else:
                time.sleep(5)  # network blip
            if deadline is not None and time.time() >= deadline:
                break

        if deadline is not None:
            # drain updates that arrived right at the deadline boundary
            tail = self.call("getUpdates", offset=self.offset)
            if tail:
                self._process(tail)
            log.info("Reached %ds window — tick complete. Final offset=%s",
                     duration, self.offset)
        return self.offset


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        log.error("TELEGRAM_BOT_TOKEN environment variable is not set.")
        sys.exit(1)

    # Tick mode for GitHub Actions: run only for TICK_SECONDS then exit.
    # e.g. TICK_SECONDS=270  -> poll for 4.5 min, hand off to next tick.
    tick_s = os.environ.get("TICK_SECONDS", "").strip()
    duration = int(tick_s) if tick_s else None

    # Persist the poll offset across stateless ticks (file in the repo),
    # so a fresh GitHub runner resumes exactly where the last tick stopped.
    offset_file = os.environ.get("OFFSET_FILE", "bot_offset.txt")
    start_offset = None
    if os.path.exists(offset_file):
        try:
            with open(offset_file) as f:
                s = f.read().strip()
            start_offset = int(s) if s else None
        except (ValueError, OSError):
            start_offset = None

    final = Bot(token).run_forever(poll_timeout=30, duration=duration,
                                   start_offset=start_offset)
    # only persist when we actually advanced past a real update_id
    if final is not None:
        old = None
        if os.path.exists(offset_file):
            with open(offset_file) as f:
                old = f.read().strip()
        new = str(final)
        if old != new:
            with open(offset_file, "w") as f:
                f.write(new + "\n")
            log.info("Persisted poll offset %s -> %s (%s)", old, new, offset_file)
        else:
            log.info("Poll offset unchanged (%s)", new)
    else:
        log.info("No updates seen this tick — nothing to persist.")


if __name__ == "__main__":
    main()
