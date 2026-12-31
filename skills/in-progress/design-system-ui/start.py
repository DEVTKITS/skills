#!/usr/bin/env python3
"""Startet die App auf Windows, macOS und Linux — ohne KI-Modell, ohne Cloud.

  python start.py              einrichten (einmalig) und starten, Browser öffnet sich
  python start.py --lan        auch für Handy/TV im WLAN (ohne Anmeldung!)
  python start.py --offline    nichts nachladen
  Weitere: --port 8000  --openclaw  --no-browser
"""
import argparse
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_PY = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def setup() -> None:
    """Zusätze (DuckDB, yt-dlp). Scheitert das, läuft die App trotzdem."""
    done = ROOT / ".venv" / "fertig"
    if done.exists():
        return
    print("Einmalige Einrichtung: Zusätze für Verlauf, Bibliothek und YouTube …")
    try:
        if not VENV_PY.exists():
            subprocess.run([sys.executable, "-m", "venv", str(ROOT / ".venv")], check=True)
        subprocess.run([str(VENV_PY), "-m", "pip", "install", "-q", "--disable-pip-version-check",
                        "-r", str(ROOT / "requirements.txt")], check=True)
        done.write_text("ok", encoding="utf-8")
    except (OSError, subprocess.SubprocessError):
        print("Zusätze nicht installiert (kein Internet?). Die App startet trotzdem, "
              "Chatverlauf, SVG-Bibliothek und YouTube bleiben aus.")


def free_port(port: int) -> int:
    for p in range(port, port + 20):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    sys.exit(f"Kein freier Port zwischen {port} und {port + 19}")


def open_when_ready(url: str) -> None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(100):
        try:
            opener.open(url + "health", timeout=1).close()
            webbrowser.open(url)
            return
        except OSError:
            time.sleep(0.2)


def main() -> int:
    if sys.version_info < (3, 10):
        sys.exit("Python 3.10 oder neuer nötig: https://www.python.org/downloads/")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8000")))
    for flag in ("--lan", "--offline", "--openclaw", "--no-browser"):
        ap.add_argument(flag, action="store_true")
    a = ap.parse_args()
    if not a.offline:
        setup()
    port = free_port(a.port)
    env = {**os.environ, "PORT": str(port), "PYTHONUTF8": "1",
           "EDITION": "openclaw" if a.openclaw else os.environ.get("EDITION", "normal")}
    if a.lan:
        env["HOST"] = "0.0.0.0"
        print("Achtung: im WLAN für jeden offen, es gibt keine Anmeldung.")
    url = f"http://localhost:{port}/"
    print(f"\n  Die App läuft auf {url}\n  Beenden mit Strg+C\n", flush=True)
    if not a.no_browser:
        threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()
    try:
        return subprocess.run([str(VENV_PY if VENV_PY.exists() else sys.executable), str(ROOT / "server.py")],
                              env=env, cwd=ROOT).returncode
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    sys.exit(main())
