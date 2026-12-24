"""Run both processes under Docker's init. Restart the unit on child failure."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path


def main():
    os.umask(0o077)
    if (
        not os.getenv("BOT_TOKEN")
        or not os.getenv("TELEGRAM_USER_ID", "").isdigit()
        or int(os.getenv("TELEGRAM_USER_ID")) <= 0
    ):
        raise SystemExit("Set BOT_TOKEN and a positive TELEGRAM_USER_ID in .env")
    children = []

    def shutdown(*_):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, shutdown)
    try:
        if os.getenv("ENABLE_MISSAV", "").lower() == "true":
            Path("/data/queue").mkdir(exist_ok=True)
            env = {
                k: os.environ[k]
                for k in ("LANG", "PATH", "PYTHONUNBUFFERED", "PYTHONDONTWRITEBYTECODE")
                if k in os.environ
            }
            children.append(subprocess.Popen([sys.executable, "worker.py"], env=env))
        children.append(subprocess.Popen([sys.executable, "bot.py"]))
        while all(p.poll() is None for p in children):
            time.sleep(1)
        raise SystemExit("Service exited")
    finally:
        for p in children:
            if p.poll() is None:
                p.terminate()
        for p in children:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()


if __name__ == "__main__":
    main()
