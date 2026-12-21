"""Grab, move and snap other apps' windows through the macOS Accessibility API (ctypes, no extra packages)."""
import ctypes as C
import time

AX = C.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
CF = C.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
P = C.c_void_p


class Pair(C.Structure):  # CGPoint / CGSize
    _fields_ = [("a", C.c_double), ("b", C.c_double)]


def sig(lib, name, res, *args):
    f = getattr(lib, name)
    f.restype, f.argtypes = res, args
    return f


_str = sig(CF, "CFStringCreateWithCString", P, P, C.c_char_p, C.c_uint32)
_release = sig(CF, "CFRelease", None, P)
_equal = sig(CF, "CFEqual", C.c_ubyte, P, P)
_bool = sig(CF, "CFBooleanGetValue", C.c_ubyte, P)
_trusted = sig(AX, "AXIsProcessTrusted", C.c_ubyte)
_system = sig(AX, "AXUIElementCreateSystemWide", P)
_timeout = sig(AX, "AXUIElementSetMessagingTimeout", C.c_int, P, C.c_float)
_at = sig(AX, "AXUIElementCopyElementAtPosition", C.c_int, P, C.c_float, C.c_float, C.POINTER(P))
_get = sig(AX, "AXUIElementCopyAttributeValue", C.c_int, P, P, C.POINTER(P))
_set = sig(AX, "AXUIElementSetAttributeValue", C.c_int, P, P, P)
_act = sig(AX, "AXUIElementPerformAction", C.c_int, P, P)
_pid = sig(AX, "AXUIElementGetPid", C.c_int, P, C.POINTER(C.c_int))
_mk = sig(AX, "AXValueCreate", P, C.c_int, P)
_val = sig(AX, "AXValueGetValue", C.c_ubyte, P, C.c_int, P)
K = {n: _str(None, n.encode(), 0x08000100) for n in
     ("AXWindow", "AXRole", "AXPosition", "AXSize", "AXFullScreen", "AXRaise")}
POINT, SIZE = 1, 2


def get(el, name):
    out = P()
    return out.value if _get(el, K[name], C.byref(out)) == 0 else None


class Windows:
    def __init__(self):
        self.system, self.win = _system(), None
        _timeout(self.system, 0.5)

    @staticmethod
    def allowed():
        return bool(_trusted())

    def _put(self, name, kind, a, b):
        v = _mk(kind, C.byref(Pair(a, b)))
        err = _set(self.win, K[name], v)
        _release(v)
        return err == 0

    def position(self):
        v, p = get(self.win, "AXPosition"), Pair()
        if not v:
            return None
        _val(v, POINT, C.byref(p))
        _release(v)
        return p.a, p.b

    def grab(self, x, y):
        """Select and raise the window under (x, y). Returns (app name, window x, window y) or None."""
        from AppKit import NSRunningApplication
        self.drop()
        el = P()
        if _at(self.system, x, y, C.byref(el)) != 0 or not el.value:
            return None
        win = get(el, "AXWindow")
        role = get(el, "AXRole")
        if not win and role and _equal(role, K["AXWindow"]):
            win = el.value
        else:
            _release(el)
        if role:
            _release(role)
        if not win:
            return None
        self.win = win
        full = get(win, "AXFullScreen")
        fullscreen = bool(full and _bool(full))
        if full:
            _release(full)
        pos = self.position()
        if fullscreen or not pos:
            self.drop()
            return None
        pid = C.c_int()
        _pid(win, C.byref(pid))
        app = NSRunningApplication.runningApplicationWithProcessIdentifier_(pid.value)
        _act(win, K["AXRaise"])
        if app and not app.isActive():
            app.activateWithOptions_(2)
        return (app.localizedName() if app else "window"), *pos

    def move(self, x, y):
        return bool(self.win) and self._put("AXPosition", POINT, x, y)

    @staticmethod
    def screens():
        """[(whole screen, area without menu bar and Dock)], each (x, y, w, h) with y down from the main screen's top."""
        from AppKit import NSScreen
        all_ = NSScreen.screens()
        top = all_[0].frame().size.height   # AppKit counts y up from the bottom of the main screen
        rect = lambda r: (r.origin.x, top - r.origin.y - r.size.height, r.size.width, r.size.height)
        return [(rect(s.frame()), rect(s.visibleFrame())) for s in all_]

    def size(self):
        v, p = get(self.win, "AXSize"), Pair()
        if not v:
            return None
        _val(v, SIZE, C.byref(p))
        _release(v)
        return p.a, p.b

    def _usable(self, screen):
        return next((v for f, v in self.screens() if f == tuple(screen)), screen)

    def _place(self, x, y, w, h):
        start, t0 = self.position() or (x, y), time.monotonic()
        while (t := (time.monotonic() - t0) / 0.16) < 1:   # glide there, easing out
            e = 1 - (1 - t) ** 3
            self._put("AXPosition", POINT, start[0] + (x - start[0]) * e, start[1] + (y - start[1]) * e)
            time.sleep(0.008)
        self._put("AXPosition", POINT, x, y)
        self._put("AXSize", SIZE, w, h)
        return self._put("AXPosition", POINT, x, y)   # again: some apps clamp the first move to the old size

    def snap(self, side, screen):
        """left/right: that half of the screen. up: all of it."""
        if not self.win:
            return False
        x, y, w, h = self._usable(screen)
        if side != "up":
            w /= 2
            x += w if side == "right" else 0
        return self._place(x, y, w, h)

    def throw(self, source, target):
        """Center the window on another screen. It keeps its size, but a window that filled its screen fills the new one."""
        size = self.win and self.size()
        if not size:
            return False
        sw, sh = self._usable(source)[2:]
        x, y, w, h = self._usable(target)
        full = size[0] > 0.95 * sw and size[1] > 0.95 * sh
        ww, wh = (w, h) if full else (min(size[0], w), min(size[1], h))
        return self._place(x + (w - ww) / 2, y + (h - wh) / 2, ww, wh)

    def drop(self):
        if self.win:
            _release(self.win)
        self.win = None
