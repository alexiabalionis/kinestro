"""Draws the README art: hands as the Kinect would see them, near = warm, far = cool. Run: python3 docs/make_art.py"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
BONES = [[0, 1, 2, 3, 4], [0, 5, 6, 7, 8], [5, 9, 13, 17], [9, 10, 11, 12], [13, 14, 15, 16], [0, 17, 18, 19, 20]]
OPEN = [(50, 92), (36, 84), (25, 72), (17, 61), (10, 51), (36, 52), (32, 35), (30, 24), (28, 14), (48, 49), (47, 30),
        (46, 18), (46, 7), (59, 52), (61, 34), (62, 23), (63, 13), (69, 58), (74, 45), (77, 36), (80, 27)]
PINCH = [(54, 94), (40, 86), (25, 80), (10, 71), (3, 56), (40, 52), (31, 33), (14, 34), (4, 50)] + [(x + 4, y) for x, y in OPEN[9:]]
FIST = [(50, 96), (34, 86), (25, 74), (32, 64), (50, 65), (32, 50), (33, 45), (33, 47), (34, 54), (45, 47), (45, 41),
        (46, 44), (47, 53), (58, 48), (58, 42), (58, 45), (58, 54), (70, 53), (69, 48), (69, 50), (68, 57)]
DEPTH = ["#30386f", "#3a62d8", "#2aa5e8", "#20d6a8", "#8ee84a", "#f2c531", "#f5792a", "#c9290f"]
BG, LINE = "#111214", "#fff6e0"


def hand(pts, x, y, size, spread=30, bones=BONES):
    p = [(x + a * size / 100, y + b * size / 100) for a, b in pts]
    path = " ".join("M" + " L".join(f"{p[i][0]:.1f} {p[i][1]:.1f}" for i in b) for b in BONES)
    lines = " ".join("M" + " L".join(f"{p[i][0]:.1f} {p[i][1]:.1f}" for i in b) for b in bones)
    palm = "M" + " L".join(f"{p[i][0]:.1f} {p[i][1]:.1f}" for i in (0, 1, 5, 9, 13, 17)) + " Z"
    out, n = [], len(DEPTH)
    for i, c in enumerate(DEPTH):
        w = size / 100 * (spread - (spread - 5) * i / (n - 1))
        out.append(f'<g stroke="{c}" stroke-width="{w:.1f}"><path d="{path}" fill="none"/><path d="{palm}" fill="{c}"/></g>')
    out.append(f'<path d="{lines}" fill="none" stroke="{LINE}" stroke-width="{size / 90:.1f}"/>')
    out += [f'<circle cx="{p[i][0]:.1f}" cy="{p[i][1]:.1f}" r="{size / 60:.1f}" fill="{LINE}"/>' for i in sorted({i for b in bones for i in b})]
    return f'<g stroke-linecap="round" stroke-linejoin="round">{"".join(out)}</g>'


def svg(name, w, h, title, body):
    with open(os.path.join(HERE, name), "w") as f:
        f.write(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" aria-label="{title}">'
                f'<title>{title}</title><rect width="{w}" height="{h}" rx="16" fill="{BG}"/>{body}</svg>\n')


def arrow(x0, y0, x1, y1, head=11):
    dx, dy = x1 - x0, y1 - y0
    d = (dx * dx + dy * dy) ** .5
    ux, uy = dx / d, dy / d
    tip = " L".join(f"{x1 - ux * head + s * uy * head * .75:.1f} {y1 - uy * head - s * ux * head * .75:.1f}" for s in (1,))
    tip2 = f"{x1 - ux * head - uy * head * .75:.1f} {y1 - uy * head + ux * head * .75:.1f}"
    return (f'<path d="M{x0} {y0} L{x1} {y1} M{tip} L{x1} {y1} L{tip2}" fill="none" stroke="{LINE}" stroke-width="4" '
            f'stroke-linecap="round" stroke-linejoin="round"/>')


FONT = 'font-family="-apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial, sans-serif"'
svg("banner.svg", 1280, 420, "kinect-ui: wave at your Mac",
    f'<text x="80" y="200" {FONT} font-size="104" font-weight="700" letter-spacing="-3" fill="#f4f4f2">kinect-ui</text>'
    f'<text x="84" y="262" {FONT} font-size="33" fill="#b9bec8">Move your Mac\'s windows with your bare hands,</text>'
    f'<text x="84" y="306" {FONT} font-size="33" fill="#b9bec8">using an old Xbox 360 Kinect.</text>'
    + hand(OPEN, 860, 38, 340, 34))
box = lambda x, y, w, h, o=1: (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="#2b2f37" stroke="#7b8290" stroke-width="2" opacity="{o}"/>'
                               f'<path d="M{x} {y + 13} h{w}" stroke="#7b8290" stroke-width="2" opacity="{o}"/>')
svg("move.svg", 240, 180, "Open hand: move the cursor", hand(OPEN, 26, 20, 140) + arrow(172, 66, 218, 66) + arrow(196, 90, 196, 134))
svg("pinch.svg", 240, 180, "Pinch: click", hand(PINCH, 72, 24, 134, 17)
    + "".join(f'<path d="M{a} {b} L{c} {d}" stroke="{LINE}" stroke-width="4" stroke-linecap="round"/>'
              for a, b, c, d in ((50, 96, 30, 96), (54, 78, 39, 66), (54, 114, 39, 126))))
KNUCKLES = [[0, 1, 2, 3, 4], [0, 5, 6], [5, 9, 13, 17], [9, 10], [13, 14], [0, 17, 18]]   # folded fingers, seen from the back
svg("grab.svg", 240, 180, "Closed fist: grab and drag a window", box(16, 20, 132, 88, .35) + box(48, 44, 132, 88)
    + hand(FIST, 64, 34, 124, 32, KNUCKLES) + arrow(196, 60, 224, 60))
svg("throw.svg", 240, 180, "Fist and quick swipe: throw a window to another screen", box(48, 12, 144, 50)
    + hand(FIST, 62, 52, 108, 32, KNUCKLES) + arrow(206, 156, 206, 84))
