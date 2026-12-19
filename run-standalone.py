#!/usr/bin/env python3
"""Glass Compost standalone launcher: start the local server and open it in the browser.

    python run-standalone.py            # http://127.0.0.1:43182/
    python run-standalone.py --no-open  # start the server without opening a browser

The server listens on 127.0.0.1 only unless GLASS_COMPOST_HOST says otherwise.
Set GLASS_COMPOST_PORT to use another port.

Your imported chat logs live in data/yard.db (made by prod/import-logs.py),
your cuts live in data/store/bench.db, and faxes are copied to data/fax/.
Nothing is written outside this folder, and no .mypi folder is created.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SERVER = ROOT / "prod" / "bench_sys" / "server.py"
HOST = os.environ.get("GLASS_COMPOST_HOST", "127.0.0.1")
PORT = os.environ.get("GLASS_COMPOST_PORT", "43182")
URL = f"http://127.0.0.1:{PORT}/"
HEALTH = f"http://127.0.0.1:{PORT}/api/health"


def healthy() -> bool:
    try:
        with urllib.request.urlopen(HEALTH, timeout=1.0) as resp:
            return resp.status == 200
    except Exception:
        return False


def main() -> int:
    if not SERVER.is_file():
        print(f"server missing: {SERVER}", file=sys.stderr)
        return 1
    open_browser = "--no-open" not in sys.argv[1:]
    if healthy():
        print(f"The Glass Compost is already running at {URL}")
        if open_browser:
            webbrowser.open(URL)
        return 0
    env = dict(os.environ)
    env.setdefault("GLASS_COMPOST_HOST", HOST)
    proc = subprocess.Popen([sys.executable, str(SERVER)], cwd=str(SERVER.parent), env=env)
    print(f"The Glass Compost on {URL}")
    if not (ROOT / "data" / "yard.db").is_file() and not os.environ.get("GLASS_COMPOST_YARD_DB"):
        print("No chat logs imported yet. Try: python prod/import-logs.py samples/demo-conversations.json --testament DEMO")
    print("Press Ctrl+C to stop.")
    if open_browser:
        def opener() -> None:
            for _ in range(100):
                if healthy():
                    webbrowser.open(URL)
                    return
                if proc.poll() is not None:
                    return
                time.sleep(0.2)
        threading.Thread(target=opener, daemon=True).start()
    try:
        return proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        print("\nbye")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
