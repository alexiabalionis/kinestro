"""Hand tracking + pinch mouse. Started by server.py.

Reads color frames from the local server and writes one JSON line per frame to stdout.
Commands on stdin: "mouse 0|1", "speed 1-10". Runs outside the browser so it keeps
working while the Kinect tab is hidden behind the app being controlled.
"""
import json, math, os, sys, threading, time, urllib.request
from collections import deque

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PINCH_ON, PINCH_OFF = 0.22, 0.38  # thumb-index distance / palm size
PINCH_FRAMES = 2       # consecutive frames that confirm a pinch
TRACK_POINT = 5        # index knuckle: unlike the fingertip, it stays put while pinching
DEADZONE = 30          # points the hand must move, pinched, before it becomes a drag
REST_MARGIN = 0.08     # a hand this far below the control area (on the desk or lap) is ignored
LOST_GRACE = 0.25      # seconds without a hand before letting go...
HOLD_GRACE = 0.6       # ...and while dragging, since the tracker drops the hand for up to ~0.4 s
TAKEOVER, TAKEOVER_PAUSE = 12, 1.5   # real mouse moved this far (points) in 0.25 s: hand control pauses (s)
TICK = 1 / 120         # the cursor moves at this rate, between the camera's 30 frames per second
GLIDE = 0.035          # time constant of the cursor's glide to the hand's position (s)
SETTLE = 0.25          # time constant for hiding the offset left by a click or grab (s)
JUMP = 0.25            # a hand that moves this much of the image in one frame is a tracking glitch
DOUBLE_CLICK = 0.5
CURLED_PINCH_FRAMES = 5   # a pinch with the other fingers curled may be a fist closing: wait longer
FIST_FRAMES = 3           # consecutive frames that confirm a fist, or its end
SWIPE_TIME = 0.3          # a swipe crosses SWIPE_DIST of the control area within this time (s)
SWIPE_DIST = 0.45
SWIPE_LOST = 0.25         # enough if the hand vanished mid-swipe (fast hands blur)
FINGERS = ((8, 6), (12, 10), (16, 14), (20, 18))   # (tip, middle joint) of index, middle, ring, little


def neighbor(screen, side, screens):
    """The screen next to this one on that side (the one sharing the longest edge), or None. Screens are (x, y, w, h)."""
    x, y, w, h = screen
    def shared(s):
        if s == screen:
            return 0
        beyond = {"left": s[0] + s[2] <= x + 1, "right": s[0] >= x + w - 1, "up": s[1] + s[3] <= y + 1, "down": s[1] >= y + h - 1}[side]
        across = min(y + h, s[1] + s[3]) - max(y, s[1]) if side in ("left", "right") else min(x + w, s[0] + s[2]) - max(x, s[0])
        return across if beyond else 0
    best = max(screens, key=shared)
    return best if shared(best) > 0 else None


def curled(pts, margin=1.0):
    """Which fingers are folded: tip closer to the wrist than the middle joint."""
    return [math.dist(pts[t], pts[0]) < math.dist(pts[j], pts[0]) * margin for t, j in FINGERS]


class OneEuro:
    """Smooths hard when the hand is still and little when it moves fast (less lag than a fixed average)."""
    def __init__(self, min_cutoff=1.0, beta=6.0):
        self.min_cutoff, self.beta, self.x, self.dx, self.t = min_cutoff, beta, None, 0.0, 0.0

    def __call__(self, x, t):
        if self.x is None:
            self.x, self.t = x, t
            return x
        dt = max(t - self.t, 1e-3)
        a = lambda cutoff: 1 / (1 + 1 / (2 * math.pi * cutoff * dt))
        self.dx += a(1.0) * ((x - self.x) / dt - self.dx)
        self.x += a(self.min_cutoff + self.beta * abs(self.dx)) * (x - self.x)
        self.t = t
        return self.x


class Controller:
    """Turns hand landmarks into mouse events. update() runs per camera frame and decides; tick() runs at 120 Hz and moves.

    post(kind, x, y, clicks), cursor(), screens() and windows are injected for testing.
    """
    def __init__(self, post, cursor, screens, windows):
        self.post, self.cursor, self.screens, self.windows = post, cursor, screens, windows
        self.screen = screens()[0]            # the one the hand points at
        self.enabled, self.speed = False, 5
        self.down = self.dragging = self.pinched = self.resting = False
        self.fist = self.fist_spent = False   # spent: this fist already did its job, wait for the hand to open
        self.close = self.open = self.fist_count = self.jumps = 0
        self.held = self.grab_from = None     # app name; (cursor x, y, window x, y) when grabbed
        self.trail, self.snapped = [], ""
        self.raw = self.filters = None
        self.pos = self.target = None         # where the cursor is and where the hand points
        self.offset = (0.0, 0.0)              # added to target, fades out: keeps grabs and drags from jumping
        self.anchor = self.pinch_target = (0.0, 0.0)
        self.paused_until = self.seen = self.last_click = self.last_tick = 0.0
        self.click_pos, self.clicks = (0, 0), 1
        self.real = deque()                   # (time, distance) of real mouse movement, filled by another thread

    def base(self):
        """Hand movement (fraction of the image) that crosses one screen; speed 5 = the original demo."""
        w = 0.9 - 0.06 * self.speed
        return w, w * 0.55 / 0.6

    def layout(self):
        """(region, desktop): the part of the mirrored image that covers the box around all screens, and that box."""
        all_ = self.screens()
        x, y = min(s[0] for s in all_), min(s[1] for s in all_)
        dw, dh = max(s[0] + s[2] for s in all_) - x, max(s[1] + s[3] for s in all_) - y
        w, h = self.base()
        # More screens get a larger area, but not proportionally: the arm has to reach it.
        w, h = min(0.9, w * min(1.5, dw / all_[0][2])), min(0.72, h * min(1.5, dh / all_[0][3]))
        top = max(0.05, 0.425 - h / 2)
        return (0.5 - w / 2, top, 0.5 + w / 2, top + h), (x, y, dw, dh)

    def screen_map(self):
        """Each screen as (x0, y0, x1, y1) in the mirrored image, for the overlay."""
        (x0, y0, x1, y1), (dx, dy, dw, dh) = self.layout()
        fx, fy = (x1 - x0) / dw, (y1 - y0) / dh
        return [[round(v, 3) for v in (x0 + (x - dx) * fx, y0 + (y - dy) * fy, x0 + (x + w - dx) * fx, y0 + (y + h - dy) * fy)]
                for x, y, w, h in self.screens()]

    def place(self, x, y):
        """Nearest point that is on a screen, and that screen: screens of different sizes leave gaps in the box."""
        near = lambda s: (min(max(x, s[0]), s[0] + s[2] - 1), min(max(y, s[1]), s[1] + s[3] - 1))
        screen = min(self.screens(), key=lambda s: math.dist(near(s), (x, y)))
        return near(screen), screen

    def emit(self, kind, x, y):
        self.post(kind, x, y, self.clicks)
        self.pos = (x, y)

    def let_go(self):
        if self.held:
            self.windows.drop()
        self.held = None

    def release(self):
        if self.down:
            self.emit("up", *self.pos)
        self.down = self.dragging = False
        if self.held:
            self.let_go()
            self.fist_spent = True

    def park(self):
        """Stop steering; the next hand glides from wherever the cursor is."""
        self.release()
        self.target = self.pos = None

    def set_enabled(self, on):
        if on == self.enabled:
            return
        self.park()
        self.enabled, self.paused_until = on, 0.0
        self.real.clear()

    def lost(self, now):
        away = now - self.seen
        if self.held and away > 0.1 and self.swipe(SWIPE_LOST):
            self.release()
        if away > (HOLD_GRACE if self.down or self.held else LOST_GRACE):
            self.park()
            self.pinched = self.fist = self.fist_spent = self.resting = False
            self.close = self.open = self.fist_count = 0
            self.filters = self.raw = None

    def swipe(self, needed):
        """If the latest movement was a swipe, throw the held window to the screen on that side, or snap it if there is none."""
        if len(self.trail) < 2:
            return False
        needed *= max(1, 0.54 / self.base()[0])   # at high speed a small hand movement crosses the screen; still ask for a real swipe
        dx, dy = self.trail[-1][1] - self.trail[0][1], self.trail[-1][2] - self.trail[0][2]
        if abs(dx) >= needed and abs(dx) > 1.5 * abs(dy):
            side = "right" if dx > 0 else "left"
        elif abs(dy) >= needed and abs(dy) > 1.5 * abs(dx):
            side = "down" if dy > 0 else "up"
        else:
            return False
        source = self.trail[0][3]   # the window follows the hand, so mid-swipe it may already be past the edge
        target = neighbor(source, side, self.screens())
        if target:
            self.windows.throw(source, target)
            self.snapped = "screen"
        elif side == "down":
            return False
        else:
            self.windows.snap(side, source)
            self.snapped = side
        return True

    def update(self, lm, now, world=None):
        """lm: 21 (x, y) landmarks in the raw, unmirrored image. world: the same in 3D, better for finger folding."""
        raw = lm[TRACK_POINT]
        if self.raw and math.dist(raw, self.raw) > JUMP and self.jumps < 3:
            self.jumps += 1
            return None
        self.raw, self.jumps, self.seen = raw, 0, now
        ratio = self.read_gesture(lm, world or lm)
        if self.filters is None:
            self.filters = OneEuro(), OneEuro()
            self.trail = []
        nx, ny = self.filters[0](1 - raw[0], now), self.filters[1](raw[1], now)
        (x0, y0, x1, y1), (dx, dy, dw, dh) = self.layout()
        point, self.screen = self.place(dx + (nx - x0) / (x1 - x0) * dw, dy + (ny - y0) / (y1 - y0) * dh)
        bw, bh = self.base()
        self.trail = [p for p in self.trail if now - p[0] <= SWIPE_TIME] + [(now, nx / bw, ny / bh, self.screen)]
        self.resting = raw[1] > y1 + (REST_MARGIN / 2 if self.resting else REST_MARGIN)
        if self.resting:
            if self.held:
                self.swipe(SWIPE_LOST)   # a downward swipe can end below the control area
            self.park()
        elif self.enabled and now >= self.paused_until:
            # Fingers closing or opening nudge the knuckle: hold still until the gesture is decided.
            if self.target is None or not (self.close or self.open or self.fist_count):
                self.target = point
            if self.pos is None:
                self.pos, self.offset = self.cursor(), (0.0, 0.0)
            self.act(now)
        return ratio

    def read_gesture(self, lm, world):
        folded = curled(world)
        # Once closed, the fist ends only when two fingers are clearly open.
        fist = sum(curled(world, 1.15)) >= 3 if self.fist else all(folded)
        self.fist_count = self.fist_count + 1 if fist != self.fist else 0
        if self.fist_count >= FIST_FRAMES:
            self.fist, self.fist_count = fist, 0
            if not fist:
                self.fist_spent = False
        ratio = math.dist(lm[4], lm[8]) / max(math.dist(lm[0], lm[9]), 1e-6)
        if self.fist or all(folded):
            self.close = self.open = 0
            self.pinched = self.pinched and not self.fist
        elif self.pinched:
            self.open = self.open + 1 if ratio > PINCH_OFF else 0
            if self.open >= (3 if self.dragging else 2):   # one odd frame must not end a drag
                self.pinched, self.open = False, 0
        else:
            self.close = self.close + 1 if ratio < PINCH_ON else 0
            if self.close >= (CURLED_PINCH_FRAMES if all(folded[1:]) else PINCH_FRAMES):
                self.pinched, self.close = True, 0
        return ratio

    def keep_place(self):
        """Continue from where the cursor is now, instead of jumping to where the hand points."""
        self.offset = self.pos[0] - self.target[0], self.pos[1] - self.target[1]

    def act(self, now):
        if self.held:
            if not self.fist:
                self.let_go()
                self.keep_place()
            elif self.swipe(SWIPE_DIST):
                self.release()
            return
        if self.fist:
            if not self.fist_spent:
                self.release()   # in case a pinch turned into a fist
                found = self.windows.grab(*self.pos)
                self.fist_spent, self.snapped = not found, ""
                if found:
                    self.held, self.grab_from, self.trail = found[0], (*self.pos, found[1], found[2]), self.trail[-1:]
                    self.keep_place()
        elif self.pinched and not self.down:
            double = now - self.last_click < DOUBLE_CLICK and math.dist(self.pos, self.click_pos) < DEADZONE * 1.5
            self.clicks = 2 if double and self.clicks == 1 else 1
            self.anchor = self.click_pos if self.clicks == 2 else self.pos
            self.pinch_target, self.dragging, self.down = self.target, False, True
            self.emit("down", *self.anchor)
        elif self.down and not self.pinched:
            if not self.dragging:
                self.last_click, self.click_pos = now, self.anchor
            self.release()
            self.keep_place()
        elif self.down and not self.dragging and math.dist(self.target, self.pinch_target) > DEADZONE:
            self.dragging = True
            self.keep_place()

    def user_took_over(self, now):
        """The real mouse always wins: pause while it moves and a little after."""
        while self.real and now - self.real[0][0] > 0.25:
            self.real.popleft()
        if sum(d for _, d in list(self.real)) > TAKEOVER:
            if self.pos:
                self.pos = self.cursor()
            self.park()
            self.paused_until = now + TAKEOVER_PAUSE
        return now < self.paused_until

    def tick(self, now):
        dt, self.last_tick = min(now - self.last_tick, 0.05), now
        if not self.enabled or self.user_took_over(now) or self.target is None or self.pos is None:
            return
        if self.down and not self.dragging:
            return   # a click stays exactly where it started
        fade, k = math.exp(-dt / SETTLE), 1 - math.exp(-dt / GLIDE)
        self.offset = self.offset[0] * fade, self.offset[1] * fade
        goal = self.place(self.target[0] + self.offset[0], self.target[1] + self.offset[1])[0]
        if math.dist(goal, self.pos) < 0.3:
            return
        x, y = self.place(self.pos[0] + (goal[0] - self.pos[0]) * k, self.pos[1] + (goal[1] - self.pos[1]) * k)[0]
        self.emit("drag" if self.dragging else "move", x, y)
        if self.held:
            cx, cy, wx, wy = self.grab_from
            self.windows.move(wx + x - cx, wy + y - cy)


def main():
    import mediapipe as mp
    import numpy as np
    import Quartz as Q
    from windows import Windows
    from mediapipe.tasks.python import BaseOptions, vision

    kinds = {"move": Q.kCGEventMouseMoved, "down": Q.kCGEventLeftMouseDown,
             "up": Q.kCGEventLeftMouseUp, "drag": Q.kCGEventLeftMouseDragged}

    last = [0.0, 0.0]

    def post(kind, x, y, clicks):
        ev = Q.CGEventCreateMouseEvent(None, kinds[kind], (x, y), Q.kCGMouseButtonLeft)
        if kind != "move":
            Q.CGEventSetIntegerValueField(ev, Q.kCGMouseEventClickState, clicks)
        # Some apps follow the deltas rather than the position.
        Q.CGEventSetIntegerValueField(ev, Q.kCGMouseEventDeltaX, round(x) - round(last[0]))
        Q.CGEventSetIntegerValueField(ev, Q.kCGMouseEventDeltaY, round(y) - round(last[1]))
        last[:] = x, y
        Q.CGEventPost(Q.kCGHIDEventTap, ev)

    def cursor():
        p = Q.CGEventGetLocation(Q.CGEventCreate(None))
        return p.x, p.y

    def screens():
        ids = Q.CGGetActiveDisplayList(16, None, None)[1]
        rects = [Q.CGDisplayBounds(d) for d in sorted(ids, key=lambda d: d != Q.CGMainDisplayID())]
        return [(r.origin.x, r.origin.y, r.size.width, r.size.height) for r in rects]

    ctl, lock = Controller(post, cursor, screens, Windows()), threading.Lock()
    watching = threading.Event()   # set once we can see the real mouse
    wanted = False                 # the user switched mouse control on, even if macOS does not allow it

    def allowed():
        return bool(Q.CGPreflightPostEventAccess() and Windows.allowed() and watching.is_set())

    def commands():
        nonlocal wanted
        for line in sys.stdin:
            name, _, value = line.strip().partition(" ")
            with lock:
                if name == "mouse":
                    wanted = value == "1"
                    ctl.set_enabled(wanted and watching.is_set())
                elif name == "speed":
                    ctl.speed = min(10, max(1, int(value)))
        with lock:
            ctl.set_enabled(False)   # server went away: never leave a button pressed
            os._exit(0)

    def watch_real_mouse():
        """Our own events carry this process's id; anything else counts as the user."""
        moves = (Q.kCGEventMouseMoved, Q.kCGEventLeftMouseDragged, Q.kCGEventRightMouseDragged)
        clicks = (Q.kCGEventLeftMouseDown, Q.kCGEventRightMouseDown)

        def seen(proxy, kind, ev, ref):
            if kind in (Q.kCGEventTapDisabledByTimeout, Q.kCGEventTapDisabledByUserInput):
                Q.CGEventTapEnable(tap, True)
            elif Q.CGEventGetIntegerValueField(ev, Q.kCGEventSourceUnixProcessID) != os.getpid():
                ctl.real.append((time.monotonic(), TAKEOVER + 1 if kind in clicks else math.hypot(
                    Q.CGEventGetIntegerValueField(ev, Q.kCGMouseEventDeltaX), Q.CGEventGetIntegerValueField(ev, Q.kCGMouseEventDeltaY))))
            return ev

        mask = sum(Q.CGEventMaskBit(k) for k in moves + clicks)
        tap = Q.CGEventTapCreate(Q.kCGHIDEventTap, Q.kCGTailAppendEventTap, Q.kCGEventTapOptionListenOnly, mask, seen, None)
        if not tap:
            return   # without this the user could not take the mouse back, so control stays off
        Q.CFRunLoopAddSource(Q.CFRunLoopGetCurrent(), Q.CFMachPortCreateRunLoopSource(None, tap, 0), Q.kCFRunLoopCommonModes)
        watching.set()
        Q.CFRunLoopRun()

    def steer():
        while True:
            start = time.monotonic()
            with lock:
                ctl.tick(start)
            # While nothing moves, tick slowly.
            time.sleep(max(0.001, (TICK if ctl.enabled and ctl.target else 0.05) - (time.monotonic() - start)))

    for job in (watch_real_mouse, steer, commands):
        threading.Thread(target=job, daemon=True).start()
    marker = vision.HandLandmarker.create_from_options(vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=os.path.join(ROOT, "web", "vendor", "hand_landmarker.task")),
        running_mode=vision.RunningMode.VIDEO, num_hands=1,
        min_hand_presence_confidence=0.35, min_tracking_confidence=0.35))
    url, seq, ts, start = f"http://127.0.0.1:{sys.argv[1]}/rgb?after=", 0, 0, time.monotonic()
    while True:
        try:
            with urllib.request.urlopen(url + str(seq), timeout=5) as r:
                seq, buf = int(r.headers["X-Seq"]), r.read()
        except OSError:
            buf = b""
        now = time.monotonic()
        lm = ratio = None
        if len(buf) == 640 * 480 * 3:
            frame = np.frombuffer(buf, np.uint8).reshape(480, 640, 3)
            ts = max(ts + 1, int((now - start) * 1000))
            found = marker.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=frame), ts)
            if found.hand_landmarks:
                lm = [(p.x, p.y) for p in found.hand_landmarks[0]]
                world = [(p.x, p.y, p.z) for p in found.hand_world_landmarks[0]]
        else:
            time.sleep(0.3)
        with lock:
            if lm:
                ratio = ctl.update(lm, now, world)
            else:
                ctl.lost(now)
            state = {"mouse": ctl.enabled, "speed": ctl.speed, "pinch": ctl.pinched, "down": ctl.down, "drag": ctl.dragging,
                     "fist": ctl.fist, "held": ctl.held, "snapped": ctl.snapped if ctl.fist else "",
                     "paused": now < ctl.paused_until, "resting": ctl.resting, "map": ctl.screen_map(),
                     "blocked": wanted and not allowed(), "ms": round((time.monotonic() - now) * 1000),
                     "ratio": ratio and round(ratio, 2), "lm": lm and [[round(x, 4), round(y, 4)] for x, y in lm]}
        print(json.dumps(state), flush=True)


if __name__ == "__main__":
    main()
