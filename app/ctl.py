#!/usr/bin/env python3
"""On-demand Chrome: Caddy in front, this controller behind it on 127.0.0.1:8081.

  GET  /              start page (Start, Stop, open the viewer)
  GET  /healthz       "ok <version>", whether or not the browser runs
  GET  /ctl/status    {"running": ..., "idle_stop_in": s, "hard_stop_in": s}
  POST /ctl/start     start the browser, or count as a keepalive if it runs
  POST /ctl/keepalive push back both stops
  POST /ctl/stop      stop it

The browser stops by itself after IDLE_MINUTES with no VNC viewer and no
start or keepalive, and at most MAX_MINUTES after the last start or keepalive.
Standard library only.
"""
import glob
import json
import os
import signal
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = os.environ.get("VERSION", "dev")
IDLE = int(os.environ.get("IDLE_MINUTES", "15")) * 60
MAX = int(os.environ.get("MAX_MINUTES", "60")) * 60
GEOMETRY = os.environ.get("GEOMETRY", "1600x1000")
CHROME_FLAGS = os.environ.get("CHROME_FLAGS", "--no-sandbox").split()
PROFILE = "/profile"
DISPLAY = ":99"
VNC_PORT = 5900

lock = threading.Lock()
procs = []          # Xvfb, x11vnc, websockify, chrome, in start order
last_touch = 0.0    # last start or keepalive
last_active = 0.0   # last start, keepalive or connected viewer


def log(msg):
    print(msg, flush=True)


def running():
    return bool(procs) and all(p.poll() is None for p in procs)


def vnc_viewers():
    """Established TCP connections to the local VNC port (x11vnc's side)."""
    n = 0
    for path in ("/proc/net/tcp", "/proc/net/tcp6"):
        try:
            with open(path) as f:
                next(f)
                for line in f:
                    local, state = line.split()[1], line.split()[3]
                    if state == "01" and int(local.split(":")[1], 16) == VNC_PORT:
                        n += 1
        except OSError:
            pass
    return n


def spawn(argv, **kw):
    p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, start_new_session=True, **kw)
    procs.append(p)
    return p


def start():
    global last_touch, last_active
    now = time.time()
    last_touch = last_active = now
    if running():
        return
    stop()
    os.makedirs(os.environ["HOME"], exist_ok=True)
    env = dict(os.environ, DISPLAY=DISPLAY)
    spawn(["Xvfb", DISPLAY, "-screen", "0", f"{GEOMETRY}x24", "-nolisten", "tcp"])
    for _ in range(100):
        if os.path.exists("/tmp/.X11-unix/X99"):
            break
        time.sleep(0.1)
    # Cloudflare Access guards the page, so VNC has no password; it listens on localhost only.
    spawn(["x11vnc", "-display", DISPLAY, "-rfbport", str(VNC_PORT), "-localhost", "-nopw",
           "-forever", "-shared", "-quiet", "-noxdamage"], env=env)
    spawn(["websockify", "127.0.0.1:6081", f"127.0.0.1:{VNC_PORT}"],
          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # A new container has a new hostname, so Chrome's old lock would block the profile.
    for f in glob.glob(f"{PROFILE}/Singleton*"):
        os.remove(f)
    spawn(["google-chrome-stable", f"--user-data-dir={PROFILE}", "--no-first-run",
           "--no-default-browser-check", "--password-store=basic", "--disable-dev-shm-usage",
           "--window-position=0,0", f"--window-size={GEOMETRY.replace('x', ',')}",
           *CHROME_FLAGS, "about:blank"], env=env)
    log("browser started")


def stop():
    if not procs:
        return
    for p in reversed(procs):
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGTERM)
    deadline = time.time() + 10
    for p in reversed(procs):
        try:
            p.wait(max(0.1, deadline - time.time()))
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
    procs.clear()
    log("browser stopped")


def status():
    if not running():
        return {"running": False}
    now = time.time()
    return {"running": True, "viewers": vnc_viewers(),
            "idle_stop_in": int(last_active + IDLE - now),
            "hard_stop_in": int(last_touch + MAX - now)}


def watchdog():
    global last_active
    while True:
        time.sleep(15)
        with lock:
            if not procs:
                continue
            now = time.time()
            if not running():
                log("a browser process exited")
                stop()
            elif vnc_viewers():
                last_active = now
            if procs and (now - last_active > IDLE or now - last_touch > MAX):
                log("idle or time cap reached")
                stop()


PAGE = """<!doctype html><meta charset="utf-8"><title>Claude browser</title>
<meta name="viewport" content="width=device-width">
<style>body{font:16px system-ui;max-width:36em;margin:3em auto;padding:0 1em}
button{font:inherit;padding:.5em 1em;margin-right:.5em}</style>
<h1>Claude browser</h1><p id="s">…</p>
<button onclick="go('start')">Start browser</button>
<button onclick="go('stop')">Stop</button>
<p><a id="v" href="vnc.html?path=websockify&amp;autoconnect=1&amp;resize=remote">Open the viewer</a></p>
<script>
async function show(r){const j=await r.json();document.getElementById('s').textContent=
 j.running?`Running. Stops after ${Math.round(j.idle_stop_in/60)} min without a viewer or keepalive, at the latest in ${Math.round(j.hard_stop_in/60)} min.`:'Stopped.';}
async function go(a){await show(await fetch('ctl/'+a,{method:'POST'}));}
fetch('ctl/status').then(show);
</script>"""


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/healthz":
            return self._send(200, f"ok {VERSION}", "text/plain")
        if self.path == "/":
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if self.path == "/ctl/status":
            with lock:
                return self._send(200, status())
        self._send(404, {"error": "not found"})

    def do_POST(self):
        global last_touch, last_active
        action = {"/ctl/start": start, "/ctl/stop": stop}.get(self.path)
        with lock:
            if self.path == "/ctl/keepalive":
                if not running():
                    return self._send(409, {"running": False, "error": "not running; POST /ctl/start"})
                last_touch = last_active = time.time()
            elif action:
                action()
            else:
                return self._send(404, {"error": "not found"})
            self._send(200, status())

    def log_message(self, fmt, *args):
        if self.path != "/healthz":
            log(f"{self.command} {self.path} {args[1] if len(args) > 1 else ''}")


def main():
    caddy = subprocess.Popen(["caddy", "run", "--config", "/app/Caddyfile", "--adapter", "caddyfile"])
    server = ThreadingHTTPServer(("127.0.0.1", 8081), Handler)

    def shutdown(*_):
        with lock:
            stop()
        caddy.terminate()
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    threading.Thread(target=watchdog, daemon=True).start()
    # Without Caddy nothing is reachable: exit, so the container restarts.
    threading.Thread(target=lambda: (caddy.wait(), log("caddy exited"), os._exit(1)), daemon=True).start()
    log(f"server-browser {VERSION}: controller up, port {os.environ.get('PORT', '3000')}")
    server.serve_forever()


if __name__ == "__main__":
    main()
