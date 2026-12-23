#!/usr/bin/env python3
"""Draws the isometric Keepsake box: an illustration for large places such as the start
screen of the GUI or a project page, not the application icon, which is drawn from the
front as Breeze icons are.

Usage: tools/isometric_icon.py <dark wood> <mid wood> <shaded side> \
           > src/keepsake/gui/icons/keepsake-isometric.svg
The walnut version: "#4e3122" "#7a4f35" "#2f1d14".
"""

import math
import sys

W, D, H, T = 24.0, 17.0, 9.0, 1.3  # width (x), depth (y), height (z), wall thickness
C, S_ = math.cos(math.radians(30)), math.sin(math.radians(30))


def gradient(name, top, bottom):
    return (
        f'  <linearGradient id="{name}" x1="0" y1="0" x2="0" y2="1">'
        f'<stop offset="0" stop-color="{top}"/><stop offset="1" stop-color="{bottom}"/>'
        "</linearGradient>"
    )


def P(x, y, z):
    return ((x - y) * C, (x + y) * S_ - z)


shapes = []


def poly(pts, fill, opacity=1.0):
    shapes.append((pts, fill, opacity))


def quad3(a, b, c, d, fill, op=1.0):
    poly([P(*a), P(*b), P(*c), P(*d)], fill, op)


dark, mid, light = sys.argv[1], sys.argv[2], sys.argv[3]
wood_in, wood_in2, rim = "#e9cc94", "#cfa665", "#f3dcae"

# lid, open: hinged at the back top edge (y=0, z=H), leaning back by 18 degrees
a = math.radians(18)
dy, dz = -D * math.sin(a), D * math.cos(a)
quad3((0, 0, H), (W, 0, H), (W, dy, H + dz), (0, dy, H + dz), dark)  # outer edge seen
quad3(
    (T * 0.6, 0.2, H + 0.4),
    (W - T * 0.6, 0.2, H + 0.4),
    (W - T * 0.6, dy + 0.2, H + dz - 0.9),
    (T * 0.6, dy + 0.2, H + dz - 0.9),
    wood_in,
)
# inside: back and left walls
quad3((0, 0, 0), (W, 0, 0), (W, 0, H), (0, 0, H), wood_in2)
quad3((0, 0, 0), (0, D, 0), (0, D, H), (0, 0, H), wood_in)
quad3((0, 0, 0), (W, 0, 0), (W, D, 0), (0, D, 0), wood_in2)


# stacked desktops lying in the box, the top one above the rim
def card(z, yaw, dx, dyy):
    cx, cy = W / 2 + dx, D / 2 + dyy
    w, d = W - 3.2, D - 3.0
    r = math.radians(yaw)

    def pt(u, v):  # u along width, v along depth from the card center
        return (cx + u * math.cos(r) - v * math.sin(r), cy + u * math.sin(r) + v * math.cos(r), z)

    edge = [
        P(*pt(-w / 2, -d / 2)),
        P(*pt(w / 2, -d / 2)),
        P(*pt(w / 2, d / 2)),
        P(*pt(-w / 2, d / 2)),
    ]
    # thickness: the near edges a little lower
    side = [P(*pt(-w / 2, d / 2)), P(*pt(w / 2, d / 2)), P(*pt(w / 2, -d / 2))]

    def lo(q):
        return (q[0], q[1] + 0.7)

    poly([side[0], side[1], side[2], lo(side[2]), lo(side[1]), lo(side[0])], "#c8ccd0")
    poly(edge, "#fcfcfc")
    m = 0.9
    scr = [
        P(*pt(-w / 2 + m, -d / 2 + m)),
        P(*pt(w / 2 - m, -d / 2 + m)),
        P(*pt(w / 2 - m, d / 2 - m)),
        P(*pt(-w / 2 + m, d / 2 - m)),
    ]
    poly(scr, "url(#screen)")
    # a hill across the wallpaper
    hill = [
        P(*pt(-w / 2 + m, 0.5)),
        P(*pt(-2, -3)),
        P(*pt(w / 2 - m, 1.5)),
        P(*pt(w / 2 - m, d / 2 - m - 2.4)),
        P(*pt(-w / 2 + m, d / 2 - m - 2.4)),
    ]
    poly(hill, "#ffffff", 0.15)
    # panel along the near (bottom) edge of the desktop
    pan = [
        P(*pt(-w / 2 + m, d / 2 - m - 2.6)),
        P(*pt(w / 2 - m, d / 2 - m - 2.6)),
        P(*pt(w / 2 - m, d / 2 - m)),
        P(*pt(-w / 2 + m, d / 2 - m)),
    ]
    poly(pan, "#232629")

    def box(u0, u1, v0, v1, fill):
        poly([P(*pt(u0, v0)), P(*pt(u1, v0)), P(*pt(u1, v1)), P(*pt(u0, v1))], fill)

    vp0, vp1 = d / 2 - m - 2.0, d / 2 - m - 0.6
    box(-w / 2 + m + 0.8, -w / 2 + m + 2.2, vp0, vp1, "#3daee9")
    box(-w / 2 + m + 3.2, -w / 2 + m + 5.0, vp0, vp1, "#bdc3c7")
    box(-w / 2 + m + 5.8, -w / 2 + m + 7.6, vp0, vp1, "#bdc3c7")


card(H - 1.2, -7, -0.6, 0.3)
card(H + 0.1, 5, 0.5, -0.3)
card(H + 1.4, 0, 0, 0)
# outer walls: front (y=D) and right (x=W), and the rim on top of them
quad3((0, D, 0), (W, D, 0), (W, D, H), (0, D, H), "url(#front)")
quad3((W, 0, 0), (W, D, 0), (W, D, H), (W, 0, H), "url(#side)")
quad3((0, D - T, H), (W, D - T, H), (W, D, H), (0, D, H), rim)
quad3((W - T, 0, H), (W, 0, H), (W, D, H), (W - T, D - T, H), rim)
# clasp on the front
cx = W / 2
quad3(
    (cx - 2.2, D, H - 0.6),
    (cx + 2.2, D, H - 0.6),
    (cx + 2.2, D, H - 5),
    (cx - 2.2, D, H - 5),
    "url(#brass)",
)
quad3(
    (cx - 0.9, D, H - 2),
    (cx + 0.9, D, H - 2),
    (cx + 0.9, D, H - 3.7),
    (cx - 0.9, D, H - 3.7),
    "#7a5410",
)

xs = [p[0] for s in shapes for p in s[0]]
ys = [p[1] for s in shapes for p in s[0]]
minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
size = max(maxx - minx, maxy - miny)
pad = 2.5
scale = (48 - 2 * pad) / size
ox = pad + ((48 - 2 * pad) - (maxx - minx) * scale) / 2 - minx * scale
oy = pad + ((48 - 2 * pad) - (maxy - miny) * scale) / 2 - miny * scale
out = [
    '<svg xmlns="http://www.w3.org/2000/svg" width="48" height="48" viewBox="0 0 48 48">',
    " <defs>",
    gradient("front", mid, dark),
    gradient("side", dark, light),
    gradient("screen", "#3daee9", "#1d78c4"),
    gradient("brass", "#f4cf6a", "#c08a1e"),
    " </defs>",
]
for pts, fill, op in shapes:
    s = " ".join(f"{ox + x * scale:.2f},{oy + y * scale:.2f}" for x, y in pts)
    out.append(
        f' <polygon points="{s}" fill="{fill}"' + (f' opacity="{op}"' if op != 1 else "") + "/>"
    )
out.append("</svg>")
print("\n".join(out))
