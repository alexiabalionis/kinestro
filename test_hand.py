"""Run: python3 test_hand.py   (no Kinect, no real mouse events)"""
import unittest
from hand import FINGERS, Controller


def hand(x, y, pinched, fist=False):
    """Landmarks whose mirrored index knuckle is at (x, y)."""
    lm = [(0.5, 0.5)] * 21
    lm[5], lm[0], lm[9] = (1 - x, y), (0.5, 0.9), (0.5, 0.7)
    lm[4], lm[8] = (0.5, 0.5), (0.5 + (0.02 if pinched else 0.15), 0.5)
    for tip, joint in FINGERS:
        lm[joint] = (0.5, 0.6)
        if tip != 8:
            lm[tip] = (0.5, 0.75 if fist else 0.45)
    if fist:
        lm[8] = (0.5, 0.75)
    return lm


class FakeWindows:
    def __init__(self): self.log, self.there = [], True
    def grab(self, x, y): self.log.append("grab"); return ("App", 100, 50) if self.there else None
    def move(self, x, y): self.log.append(("move", round(x), round(y)))
    def throw(self, a, b): self.log.append(("throw", b))
    def snap(self, side, screen): self.log.append(("snap", side))
    def drop(self): self.log.append("drop")


class PinchMouse(unittest.TestCase):
    def setUp(self):
        self.w, self.displays = FakeWindows(), [(0, 0, 1000, 800)]
        self.ev, self.pos, self.t = [], [0, 0], 10.0
        def post(kind, x, y, clicks):
            self.ev.append((kind, clicks)); self.pos[:] = x, y
        self.c = Controller(post, lambda: tuple(self.pos), lambda: self.displays, self.w)
        self.c.set_enabled(True)

    def run_hand(self, x, y, pinched, n=6, fist=False):
        for _ in range(n):
            self.c.update(hand(x, y, pinched, fist), self.t)
            self.ticks(4)

    def ticks(self, n):
        for _ in range(n):
            self.t += 0.033 / 4
            self.c.tick(self.t)

    def real_mouse(self, x, y):
        self.pos[:] = x, y
        self.c.real.append((self.t, 200))

    def kinds(self):
        return [k for k, _ in self.ev if k != "move"]

    def test_disabled_never_posts(self):
        self.c.set_enabled(False); self.run_hand(.5, .4, True); self.assertEqual(self.ev, [])

    def test_mirrored_and_covers_screen(self):
        self.run_hand(.1, .05, False, 60); self.assertLess(max(self.pos), 1)
        self.run_hand(.95, .74, False, 60); self.assertGreater(self.pos[0], 998); self.assertGreater(self.pos[1], 798)

    def test_click_stays_put(self):
        self.run_hand(.5, .4, False); before = tuple(self.pos)
        self.run_hand(.505, .4, True); self.run_hand(.5, .4, False, 2)
        self.assertEqual(self.kinds(), ["down", "up"])
        self.assertLess(abs(self.pos[0] - before[0]), 10)

    def test_double_click(self):
        for _ in range(2):
            self.run_hand(.5, .4, True, 4); self.run_hand(.5, .4, False, 3)
        self.assertEqual([c for k, c in self.ev if k == "down"], [1, 2])

    def test_drag(self):
        self.run_hand(.4, .4, True); self.run_hand(.7, .4, True, 20); self.run_hand(.7, .4, False)
        k = self.kinds(); self.assertEqual((k[0], k[1], k[-1]), ("down", "drag", "up"))

    def test_lost_hand_releases(self):
        self.run_hand(.5, .4, True); self.c.lost(self.t + 0.1); self.assertTrue(self.c.down)
        self.c.lost(self.t + 0.7); self.assertEqual(self.kinds(), ["down", "up"])

    def test_drag_survives_short_dropouts_and_odd_frames(self):
        self.run_hand(.4, .4, True); self.run_hand(.6, .4, True, 10)
        self.t += .4; self.c.lost(self.t); self.run_hand(.6, .4, True, 4)
        self.run_hand(.6, .4, False, 1); self.run_hand(.6, .4, True, 4)
        self.run_hand(.05, .9, True, 2); self.run_hand(.6, .4, True, 4)   # glitch: hand elsewhere for 2 frames
        self.assertEqual([k for k in self.kinds() if k != "drag"], ["down"])

    def test_motion_is_continuous(self):
        self.run_hand(.4, .4, False, 20); path = []
        post = self.c.post
        self.c.post = lambda k, x, y, n: (path.append(x), post(k, x, y, n))
        self.run_hand(.4, .4, True, 6)
        for i in range(30): self.run_hand(.4 + .2 * i / 30, .4, True, 1)
        self.run_hand(.6, .4, False, 15)
        steps = [abs(a - b) for a, b in zip(path, path[1:])]
        self.assertLess(max(steps), 9); self.assertGreater(len(path), 90)

    def test_hand_starts_from_the_current_cursor(self):
        self.pos[:] = 900, 700; self.run_hand(.4, .4, False, 1); self.assertGreater(self.pos[0], 345)

    def test_resting_hand_is_ignored(self):
        self.run_hand(.5, .5, True); self.run_hand(.5, .9, True, 10)
        self.assertEqual(self.kinds()[-1], "up"); n = len(self.ev)
        self.run_hand(.6, .9, True, 10); self.assertEqual(len(self.ev), n)

    def test_hand_that_left_is_not_resting(self):
        self.run_hand(.5, .9, False); self.assertTrue(self.c.resting)
        self.c.lost(self.t + 1); self.assertFalse(self.c.resting)

    def test_real_mouse_takes_over_then_returns(self):
        self.run_hand(.4, .4, True); self.real_mouse(900, 700); n = len(self.ev)
        self.run_hand(.6, .4, True, 10)
        self.assertEqual([k for k, _ in self.ev[n:]], ["up"]); self.assertEqual(self.pos, [900, 700])
        self.run_hand(.6, .4, False, 60); self.assertEqual(self.ev[-1][0], "move")

    def snaps(self):
        return [e[1] for e in self.w.log if e[0] == "snap"]

    def slide(self, x0, x1, n, y0=.4, y1=.4):
        for i in range(1, n + 1):
            self.run_hand(x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n, False, 1, True)

    def test_fist_drags_window_without_clicking(self):
        self.run_hand(.4, .4, False); self.run_hand(.4, .4, False, 6, True)
        self.slide(.4, .6, 45); self.run_hand(.6, .4, False, 15, True); self.run_hand(.6, .4, False)
        self.assertEqual(self.kinds(), []); self.assertEqual(self.snaps(), [])
        last = [e for e in self.w.log if e[0] == "move"][-1]
        self.assertAlmostEqual(last[1], 100 + 333, delta=8); self.assertEqual(self.w.log[-1], "drop")

    def test_fist_swipes_snap_once(self):
        for a, b, y0, y1, side in ((.3, .7, .4, .4, "right"), (.7, .3, .4, .4, "left"), (.5, .5, .65, .2, "up")):
            self.setUp(); self.run_hand(a, y0, False); self.run_hand(a, y0, False, 6, True)
            self.slide(a, b, 8, y0, y1); self.run_hand(b, y1, False, 10, True)
            self.assertEqual(self.snaps(), [side]); self.assertEqual(self.w.log.count("grab"), 1)

    def test_high_speed_needs_a_real_swipe(self):
        self.c.speed = 9; self.run_hand(.4, .4, False); self.run_hand(.4, .4, False, 6, True)
        self.slide(.4, .58, 8); self.run_hand(.58, .4, False, 10, True); self.assertEqual(self.snaps(), [])
        self.slide(.58, .25, 8); self.assertEqual(self.snaps(), ["left"])

    STACK = [(0, 0, 1000, 800), (-200, -1080, 1920, 1080)]

    def test_cursor_crosses_to_monitor_and_back_without_jumping(self):
        self.displays = self.STACK
        self.run_hand(.5, .7, False, 20); self.assertGreater(self.pos[1], 0)
        ys = []
        for ends in ((.7, .1), (.1, .7)):
            for i in range(61):
                self.run_hand(.5, ends[0] + (ends[1] - ends[0]) * i / 60, False, 1); ys.append(self.pos[1])
        self.assertLess(min(ys), -900); self.assertGreater(ys[-1], 0)
        self.assertLess(max(abs(a - b) for a, b in zip(ys, ys[1:])), 90)

    def test_cursor_never_leaves_the_screens(self):
        self.displays = self.STACK
        for x in (0, .2, .5, .8, 1):
            for y in (.05, .3, .5, .7, .8):
                self.run_hand(x, y, False, 25); p = self.pos
                self.assertTrue(any(s[0] <= p[0] < s[0] + s[2] and s[1] <= p[1] < s[1] + s[3] for s in self.STACK), p)

    def test_slow_drag_carries_window_across(self):
        self.displays = self.STACK
        self.run_hand(.5, .7, False); self.run_hand(.5, .7, False, 6, True); self.slide(.5, .5, 60, .7, .2)
        self.assertEqual([e for e in self.w.log if e[0] in ("throw", "snap")], [])
        self.assertLess([e for e in self.w.log if e[0] == "move"][-1][2], 0)

    def test_throw_to_monitor_above_and_back(self):
        self.displays = laptop, monitor = self.STACK
        self.run_hand(.5, .65, False); self.run_hand(.5, .65, False, 6, True)
        self.slide(.5, .5, 8, .65, .15); self.run_hand(.5, .15, False, 8, True); self.run_hand(.5, .2, False, 10)
        self.assertLess(self.pos[1], 0)
        self.run_hand(.5, .2, False, 10, True); self.slide(.5, .5, 8, .2, .7); self.run_hand(.5, .7, False, 8)
        self.assertEqual([e[1] for e in self.w.log if e[0] == "throw"], [monitor, laptop])
        self.assertGreaterEqual(self.pos[1], 0); self.assertEqual(self.kinds(), []); self.assertEqual(self.snaps(), [])

    def test_sideways_swipe_still_snaps_with_monitor_above(self):
        self.displays = self.STACK
        self.run_hand(.3, .4, False); self.run_hand(.3, .4, False, 6, True); self.slide(.3, .7, 8)
        self.assertEqual(self.snaps(), ["right"])

    def test_swipe_that_loses_the_hand_still_snaps(self):
        self.run_hand(.3, .4, False); self.run_hand(.3, .4, False, 6, True); self.slide(.3, .55, 5)
        self.c.lost(self.t + 0.5); self.assertEqual(self.snaps(), ["right"])

    def test_fist_on_nothing_grabs_only_once(self):
        self.w.there = False; self.run_hand(.4, .4, False, 20, True); self.assertEqual(self.w.log, ["grab"])

    def test_real_mouse_drops_window(self):
        self.run_hand(.4, .4, False, 10, True); self.real_mouse(900, 700)
        self.run_hand(.4, .4, False, 3, True); self.assertIsNone(self.c.held); self.assertEqual(self.w.log[-1], "drop")


if __name__ == "__main__":
    unittest.main()
