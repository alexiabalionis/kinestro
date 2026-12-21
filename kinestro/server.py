#!/usr/bin/env python3
"""Local web UI for the Kinect v1. Runs build/bridge and serves http://127.0.0.1:8765 (stdlib only)."""
import os, struct, subprocess, sys, threading, time
from collections import deque
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WEB = os.path.join(ROOT, "web")
BUILD = os.path.join(ROOT, "build")   # made by "make"
PORT = int(os.environ.get("PORT", 8765))

latest = {"V": b"", "D": b"", "T": b"{}", "A": b"{}", "H": b"{}"}
seq = {"V": 0, "D": 0, "H": 0}
cond = threading.Condition()
stopping = threading.Event()
bridge = mic = hand = None


def start(*cmd, **options):
    """Run a helper that stops when its stdin closes. In its own session, so that Ctrl-C reaches only this server
    and the helpers can finish properly (release the mouse button, close the Kinect)."""
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, start_new_session=True, **options)


def stop(proc, timeout):
    if not proc or proc.poll() is not None:
        return
    try:
        proc.stdin.close()
    except OSError:
        pass   # it died with a command still unsent
    try:
        proc.wait(timeout)
    except subprocess.TimeoutExpired:
        proc.kill()   # a hung helper would keep the Kinect busy
        proc.wait()


def send(proc, line):
    try:
        proc.stdin.write((line + "\n").encode())
        proc.stdin.flush()
        return True
    except (AttributeError, OSError, ValueError):   # not started, or gone
        return False


def reader():
    out = bridge.stdout
    while True:
        hdr = out.read(5)
        if len(hdr) < 5:
            if stopping.is_set():
                return
            print("The Kinect connection closed. Check its USB cable and power adapter, and that no other program is using it.\n"
                  "If you just stopped another run, try again.", file=sys.stderr)
            os._exit(1)
        t, n = chr(hdr[0]), struct.unpack("<I", hdr[1:])[0]
        payload = out.read(n)
        with cond:
            latest[t] = payload
            if t in seq:
                seq[t] += 1
            cond.notify_all()


FIRMWARE = os.path.expanduser("~/.libfreenect/audios.bin")


def mic_reader(proc, seen):
    while True:
        hdr = proc.stdout.read(5)
        if len(hdr) < 5:
            return
        latest["A"] = proc.stdout.read(struct.unpack("<I", hdr[1:])[0])
        seen[0] = time.monotonic()


def mic_supervisor():
    """Keep build/mic alive. The audio stream often comes up dead (or dies) while video runs; a restart fixes it."""
    global mic
    with cond:  # video start-up disturbs audio, so let both streams settle first
        cond.wait_for(lambda: seq["V"] > 60 and seq["D"] > 60)
    while not stopping.is_set():
        mic = start(os.path.join(BUILD, "mic"))
        seen = [time.monotonic() + 2]  # 2 s extra to open the device
        threading.Thread(target=mic_reader, args=(mic, seen), daemon=True).start()
        while mic.poll() is None and time.monotonic() - seen[0] < 3:
            if stopping.wait(0.5):
                return
        if os.path.exists(FIRMWARE):
            latest["A"] = b"{}"
        else:
            latest["A"] = b'{"error":"Microphone firmware missing, see the README"}'
        print("no microphone data, restarting build/mic", file=sys.stderr)
        stop(mic, 4)
        stopping.wait(3)


HAND_PYTHON = os.path.join(ROOT, "venv/bin/python")   # made by "make setup"


def set_hand(body):
    with cond:
        latest["H"] = body
        seq["H"] += 1
        cond.notify_all()


def hand_supervisor():
    global hand
    if not (os.path.exists(HAND_PYTHON) and os.path.exists(os.path.join(WEB, "vendor/hand_landmarker.task"))):
        return set_hand(b'{"error":"Not installed yet. Run \\"make setup\\", then restart."}')
    with cond:
        cond.wait_for(lambda: seq["V"] > 0)
    while not stopping.is_set():
        hand = start(HAND_PYTHON, os.path.join(HERE, "hand.py"), str(PORT), stderr=subprocess.PIPE)
        # MediaPipe logs a lot, so show its last lines only if the tracker dies.
        errors = deque(maxlen=15)
        threading.Thread(target=errors.extend, args=(hand.stderr,), daemon=True).start()
        for line in hand.stdout:
            set_hand(line)
        hand.wait()
        if stopping.is_set():
            return
        print("hand tracker stopped, restarting. Its last messages:\n" + b"".join(list(errors)).decode(errors="replace"), file=sys.stderr)
        set_hand(b'{"error":"Hand tracker stopped, restarting"}')
        stopping.wait(5)


def number(query, name, low, high, kind=int):
    """A query parameter as a number. ValueError if it is outside low..high (or nan), KeyError if missing."""
    value = kind(query[name][0])
    if not low <= value <= high:
        raise ValueError(name)
    return value


class Server(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):   # a tab closed mid-frame is not an error
            super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, ctype, code=200, **headers):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), str(value))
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
            with open(os.path.join(WEB, "index.html"), "rb") as f:
                self._send(f.read(), "text/html; charset=utf-8")
        elif u.path in ("/rgb", "/depth", "/hand"):
            t = {"/rgb": "V", "/depth": "D", "/hand": "H"}[u.path]
            try:
                after = int(parse_qs(u.query).get("after", ["0"])[0])
            except ValueError:
                return self._send(b"bad request", "text/plain", 400)
            with cond:  # wait for a frame newer than the client's last one
                cond.wait_for(lambda: seq[t] > after, timeout=2)
                body, n = latest[t], seq[t]
            self._send(body, "application/octet-stream", X_Seq=n)
        elif u.path == "/state":
            self._send(latest["T"], "application/json")
        elif u.path.startswith("/vendor/"):
            base = os.path.join(WEB, "vendor")
            f = os.path.realpath(os.path.join(WEB, u.path.lstrip("/")))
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
                ok = send(bridge, f"tilt {number(q, 'deg', -27, 27, float)}")
            elif u.path == "/led":
                ok = send(bridge, f"led {number(q, 'mode', 0, 6)}")
            elif u.path == "/hand":
                cmds = [f"{k} {number(q, k, low, high)}" for k, low, high in (("mouse", 0, 1), ("speed", 1, 10)) if k in q]
                ok = all(send(hand, c) for c in cmds)
            else:
                return self._send(b"not found", "text/plain", 404)
        except (KeyError, ValueError):
            return self._send(b"bad request", "text/plain", 400)
        if not ok:
            return self._send(b"not running", "text/plain", 503)
        self._send(b"{}", "application/json")


def main():
    global bridge
    try:   # before touching the Kinect: another kinestro may be using it
        srv = Server(("127.0.0.1", PORT), Handler)
    except OSError as e:
        sys.exit(f"Could not open port {PORT} ({e.strerror}). Is kinestro already running? "
                 f"If not, choose another port: PORT={PORT + 1} make run")
    bridge = start(os.path.join(BUILD, "bridge"))
    threading.Thread(target=reader, daemon=True).start()
    threading.Thread(target=mic_supervisor, daemon=True).start()
    threading.Thread(target=hand_supervisor, daemon=True).start()
    print(f"kinestro on http://127.0.0.1:{PORT}")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stopping.set()
        stop(hand, 3)
        stop(mic, 4)
        stop(bridge, 5)


if __name__ == "__main__":
    main()
