#!/usr/bin/env python3
"""Local web UI for the Kinect v1. Runs ./bridge and serves http://127.0.0.1:8765 (stdlib only)."""
import json, os, struct, subprocess, sys, threading, time
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PORT", 8765))

latest = {"V": b"", "D": b"", "T": b"{}", "A": b"{}", "H": b"{}"}
seq = {"V": 0, "D": 0, "H": 0}
cond = threading.Condition()

bridge = None


def reader():
    out = bridge.stdout
    while True:
        hdr = out.read(5)
        if len(hdr) < 5:
            print("The Kinect connection closed. Check its USB cable and power adapter, and that no other program is using it.\n"
                  "If you just stopped another run, wait about 7 seconds and try again.", file=sys.stderr)
            os._exit(1)
        t, n = chr(hdr[0]), struct.unpack("<I", hdr[1:])[0]
        payload = out.read(n)
        with cond:
            latest[t] = payload
            if t in seq:
                seq[t] += 1
            cond.notify_all()


FIRMWARE = os.path.expanduser("~/.libfreenect/audios.bin")
stopping = threading.Event()
mic = None


def mic_reader(proc, seen):
    while True:
        hdr = proc.stdout.read(5)
        if len(hdr) < 5:
            return
        latest["A"] = proc.stdout.read(struct.unpack("<I", hdr[1:])[0])
        seen[0] = time.monotonic()


def stop_mic():
    if mic and mic.poll() is None:
        mic.stdin.close()
        try:
            mic.wait(timeout=4)
        except subprocess.TimeoutExpired:
            mic.kill()
            mic.wait()


def mic_supervisor():
    """Keep ./mic alive. The audio stream often comes up dead (or dies) while video runs; a restart fixes it."""
    global mic
    with cond:  # video start-up disturbs audio, so let both streams settle first
        cond.wait_for(lambda: seq["V"] > 60 and seq["D"] > 60)
    while not stopping.is_set():
        mic = subprocess.Popen([os.path.join(HERE, "mic")], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        seen = [time.monotonic() + 2]  # 2 s extra to open the device
        threading.Thread(target=mic_reader, args=(mic, seen), daemon=True).start()
        while mic.poll() is None and time.monotonic() - seen[0] < 3:
            if stopping.wait(0.5):
                return
        if os.path.exists(FIRMWARE):
            latest["A"] = b"{}"
        else:
            latest["A"] = b'{"error":"Microphone firmware missing, see the README"}'
        print("no microphone data, restarting ./mic", file=sys.stderr)
        stop_mic()
        stopping.wait(3)


HAND_PYTHON = os.path.join(HERE, "venv/bin/python")   # made by "make setup"
hand = None


def set_hand(body):
    with cond:
        latest["H"] = body
        seq["H"] += 1
        cond.notify_all()


def hand_supervisor():
    global hand
    if not (os.path.exists(HAND_PYTHON) and os.path.exists(os.path.join(HERE, "vendor/hand_landmarker.task"))):
        return set_hand(b'{"error":"Not installed yet. Run \\"make setup\\", then restart."}')
    with cond:
        cond.wait_for(lambda: seq["V"] > 0)
    while not stopping.is_set():
        hand = subprocess.Popen([HAND_PYTHON, os.path.join(HERE, "hand.py"), str(PORT)], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        for line in hand.stdout:
            set_hand(line)
        set_hand(b'{"error":"Hand tracker stopped, restarting"}')
        stopping.wait(5)


def send_hand(line):
    try:
        hand.stdin.write((line + "\n").encode())
        hand.stdin.flush()
        return True
    except (AttributeError, OSError, ValueError):
        return False


def stop_hand():
    if hand and hand.poll() is None:
        hand.stdin.close()  # hand.py releases the mouse button and exits
        try:
            hand.wait(timeout=3)
        except subprocess.TimeoutExpired:
            hand.kill()


def send_cmd(line):
    bridge.stdin.write((line + "\n").encode())
    bridge.stdin.flush()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, ctype, code=200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def trusted(self):
        """Only this machine's own page may talk to us: the server shows a camera and can move the mouse.

        Checking Host stops DNS rebinding (a website whose name is pointed at 127.0.0.1). Checking Origin stops
        other websites from sending simple POSTs here.
        """
        hosts = (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
        origin = self.headers.get("Origin")
        if self.headers.get("Host") in hosts and (not origin or origin in [f"http://{h}" for h in hosts]):
            return True
        self._send(b"forbidden", "text/plain", 403)
        return False

    def do_GET(self):
        if not self.trusted():
            return
        u = urlparse(self.path)
        if u.path == "/":
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                self._send(f.read(), "text/html; charset=utf-8")
        elif u.path in ("/rgb", "/depth", "/hand"):
            t = {"/rgb": "V", "/depth": "D", "/hand": "H"}[u.path]
            after = int(parse_qs(u.query).get("after", ["0"])[0])
            with cond:  # wait for a frame newer than the client's last one
                cond.wait_for(lambda: seq[t] > after, timeout=2)
                body, n = latest[t], seq[t]
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Seq", str(n))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        elif u.path == "/state":
            self._send(latest["T"], "application/json")
        elif u.path.startswith("/vendor/"):
            base = os.path.join(HERE, "vendor")
            f = os.path.realpath(os.path.join(HERE, u.path.lstrip("/")))
            if not f.startswith(base + os.sep) or not os.path.isfile(f):
                return self._send(b"not found", "text/plain", 404)
            ctype = {".mjs": "text/javascript", ".js": "text/javascript", ".wasm": "application/wasm"}.get(
                os.path.splitext(f)[1], "application/octet-stream")
            with open(f, "rb") as fh:
                self._send(fh.read(), ctype)
        elif u.path == "/audio":
            self._send(latest["A"], "application/json")
        else:
            self._send(b"not found", "text/plain", 404)

    def do_POST(self):
        if not self.trusted():
            return
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path == "/tilt":
                send_cmd(f"tilt {float(q['deg'][0])}")
            elif u.path == "/led":
                send_cmd(f"led {int(q['mode'][0])}")
            elif u.path == "/hand":
                cmds = [f"{k} {int(q[k][0])}" for k in ("mouse", "speed") if k in q]
                if not all(send_hand(c) for c in cmds):
                    return self._send(b"hand tracker not running", "text/plain", 503)
            else:
                return self._send(b"not found", "text/plain", 404)
        except (KeyError, ValueError):
            return self._send(b"bad request", "text/plain", 400)
        self._send(b"{}", "application/json")


def main():
    global bridge
    bridge = subprocess.Popen([os.path.join(HERE, "bridge")], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    threading.Thread(target=reader, daemon=True).start()
    threading.Thread(target=mic_supervisor, daemon=True).start()
    threading.Thread(target=hand_supervisor, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Kinect UI on http://127.0.0.1:{PORT}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stopping.set()
        stop_hand()
        stop_mic()
        bridge.stdin.close()
        bridge.wait(timeout=5)


if __name__ == "__main__":
    main()
