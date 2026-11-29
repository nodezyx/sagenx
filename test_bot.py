"""
Self-test for the bot. Proves the token is valid and the API endpoints respond.

Run locally:
    TELEGRAM_BOT_TOKEN=123:ABC... python test_bot.py

The CI workflow (ci.yml) runs this with the secret token injected.
"""
import os
import sys

from bot import Bot


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        print("SKIP: TELEGRAM_BOT_TOKEN not set in CI secrets — "
              "add it under Settings → Secrets → Actions to enable the live check. "
              "Workflow stays green.")
        sys.exit(0)

    b = Bot(token)

    me = b.get_me()
    assert me, "getMe returned nothing — token is invalid or network blocked"
    print(f"PASS getMe -> @{me.get('username')} (id={me.get('id')})")

    updates = b.get_updates_once(timeout_s=1)
    assert updates is not None, "getUpdates endpoint did not respond"
    print("PASS getUpdates -> endpoint reachable")

    print("\nAll tests passed ✅ — bot token is live and API is reachable.")


if __name__ == "__main__":
    main()
