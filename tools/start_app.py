"""Run MandiScreen on this computer and open it in the browser. START_APP.bat calls this after setting up Python.

    python tools/start_app.py            # until the window is closed
    python tools/start_app.py --check    # start, ask for one page, stop

The app's pages come from web/dist. If that folder is missing, the built pages of the last daily refresh are downloaded from
this project's own GitHub release; if that fails they are built here, which needs Node.
"""
from __future__ import annotations

import io
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import threading
import time
import webbrowser
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
DIST = Path(os.environ.get("SITE_DIST") or ROOT / "web" / "dist")
RELEASE = "https://github.com/Mitun-S/MandiScreen/releases/download/data-latest"
PORT = 8080


def pages() -> None:
    if (DIST / "index.html").exists():
        return
    print("Getting the app's pages. This happens once.", flush=True)
    try:
        r = httpx.get(f"{RELEASE}/site.tar.gz", follow_redirects=True, timeout=120)
        r.raise_for_status()
        DIST.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(r.content)) as tar:
            tar.extractall(DIST, filter="data")
    except (httpx.HTTPError, tarfile.TarError) as e:
        npm = shutil.which("npm")
        if not npm:
            raise SystemExit(f"The pages could not be downloaded ({type(e).__name__}), and Node is not installed to build them.") from e
        print(f"Download failed ({type(e).__name__}); building them instead.", flush=True)
        for command in (["ci", "--no-audit", "--no-fund"], ["run", "build"]):
            subprocess.run([npm, *command], cwd=ROOT / "web", check=True)
    if not (DIST / "index.html").exists():
        raise SystemExit("The app's pages are not complete. Delete web/dist and try again.")


def free_port() -> int:
    for port in range(PORT, PORT + 20):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)):
                return port
    raise SystemExit(f"No free port between {PORT} and {PORT + 19}.")


def main() -> int:
    check = "--check" in sys.argv
    pages()
    port = free_port()
    home = f"http://localhost:{port}"
    env = os.environ | {"PYTHONUTF8": "1", "SITE_DIST": str(DIST), "PAGES_URL": os.environ.get("PAGES_URL", RELEASE)}
    server = subprocess.Popen([sys.executable, "-m", "granian", "--interface", "asgi", "--host", "127.0.0.1", "--port", str(port), "--workers", "1", "server.site:app"], cwd=ROOT, env=env)
    ok = threading.Event()

    def open_when_ready() -> None:
        while server.poll() is None:
            try:
                if httpx.get(f"http://127.0.0.1:{port}/api/v1/health", timeout=2).status_code == 200:
                    ok.set()
                    print(f"\nMandiScreen is open at {home}. Keep this window open while you use it; close it to stop.", flush=True)
                    if not check:
                        webbrowser.open(home)
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.3)

    threading.Thread(target=open_when_ready, daemon=True).start()
    if not check:
        try:
            return server.wait()
        except KeyboardInterrupt:
            return 0
    try:
        ready = ok.wait(60) and httpx.get(f"http://127.0.0.1:{port}/", timeout=5).text.lower().startswith("<!doctype html>")
        print("check passed" if ready else "check failed", flush=True)
        return 0 if ready else 1
    finally:
        # On Windows a stop reaches only the first process and would leave the server's worker running.
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/pid", str(server.pid), "/T", "/F"], capture_output=True, check=False)
        else:
            server.terminate()


if __name__ == "__main__":
    raise SystemExit(main())
