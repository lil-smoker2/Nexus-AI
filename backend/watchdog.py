#!/usr/bin/env python3
"""Aura backend watchdog — restarts the backend if it dies.

Run this in a separate terminal / as a service. It checks the /health
endpoint every few seconds and (re)starts uvicorn if the backend is not
responding. Intended to survive SIGSEGV crashes during UI/web actions.
"""

import os
import subprocess
import sys
import time
import urllib.request
import urllib.error

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
HEALTH_URL = "http://127.0.0.1:8001/health"
CHECK_EVERY = 5          # seconds between health checks
START_WAIT = 10          # seconds to wait for startup before considering it live

ENV = dict(os.environ)
ENV.update({
    "DISPLAY": ":0",
    "XAUTHORITY": "/run/user/1000/.mutter-Xwaylandauth.271EZ3",
    "PYTHONPATH": BACKEND_DIR,
})


def is_healthy() -> bool:
    try:
        with urllib.request.urlopen(HEALTH_URL, timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def start_backend() -> subprocess.Popen:
    cmd = [
        sys.executable, "-m", "uvicorn", "main:app",
        "--host", "127.0.0.1", "--port", "8001",
    ]
    proc = subprocess.Popen(cmd, cwd=BACKEND_DIR, env=ENV,
                            stdout=open(os.path.join(BACKEND_DIR, "watchdog_backend.log"), "ab"),
                            stderr=subprocess.STDOUT)
    return proc


def main():
    print(f"[watchdog] watching backend on {HEALTH_URL}")
    proc = None
    while True:
        if is_healthy():
            if proc is not None and proc.poll() is not None:
                print(f"[watchdog] backend process exited (code={proc.returncode}), will restart if unhealthy")
                proc = None
            time.sleep(CHECK_EVERY)
            continue

        # Unhealthy: start or restart
        if proc is not None and proc.poll() is None:
            print("[watchdog] backend unresponsive, terminating old process")
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

        print("[watchdog] starting backend…")
        proc = start_backend()

        # Wait for startup
        started = False
        for _ in range(START_WAIT):
            time.sleep(1)
            if is_healthy():
                print("[watchdog] backend is healthy")
                started = True
                break
        if not started:
            print("[watchdog] backend did not become healthy, will retry")

        time.sleep(CHECK_EVERY)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("[watchdog] stopping")
        if proc is not None and proc.poll() is None:
            proc.terminate()
        sys.exit(0)
