#!/usr/bin/env python3
"""Generate the robot number textures of IcaroRobot.proto. Python standard library only.

Writes protos/textures/robot_number_1.png and robot_number_2.png: a dark digit on white.
The PROTO puts the texture on the disc of the top plate and multiplies it by teamColor,
so the disc shows the team colour with the robot number on it (robotNumber field).

Run again after changing a number below, then commit both PNGs:
    python3 scripts/gen_robot_textures.py
`make unit` fails if the committed PNGs differ from what this script renders.
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pngio  # noqa: E402

SIZE = 128                 # pixels per side (a power of two, as Webots wants)
SUPERSAMPLE = 4            # 4 x 4 samples per pixel for anti-aliasing
STROKE = 0.055             # half width of a stroke, in texture units (texture = 1 x 1)
PAPER = 255                # white: the team colour shows as it is
INK = 28                   # dark grey digit

TEXTURE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "protos", "textures")


def png_path(number):
    return os.path.join(TEXTURE_DIR, "robot_number_%d.png" % number)


# Digits as strokes, in texture units with the origin at the centre and v up:
# ("line", x0, y0, x1, y1) or ("arc", cx, cy, r, from_deg, to_deg) counter-clockwise.
DIGITS = {
    1: [("line", 0.03, -0.30, 0.03, 0.30),
        ("line", 0.03, 0.30, -0.12, 0.17),
        ("line", -0.13, -0.30, 0.17, -0.30)],
    2: [("arc", 0.0, 0.12, 0.16, -30.0, 165.0),
        ("line", 0.16 * math.cos(math.radians(-30)), 0.12 + 0.16 * math.sin(math.radians(-30)),
         -0.16, -0.30),
        ("line", -0.16, -0.30, 0.18, -0.30)],
}


def dist_line(x, y, x0, y0, x1, y1):
    dx, dy = x1 - x0, y1 - y0
    t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy)))
    return math.hypot(x - x0 - t * dx, y - y0 - t * dy)


def dist_arc(x, y, cx, cy, r, a0, a1):
    a = math.degrees(math.atan2(y - cy, x - cx))
    span = (a1 - a0) % 360
    if (a - a0) % 360 <= span:
        return abs(math.hypot(x - cx, y - cy) - r)
    ends = [(cx + r * math.cos(math.radians(d)), cy + r * math.sin(math.radians(d))) for d in (a0, a1)]
    return min(math.hypot(x - ex, y - ey) for ex, ey in ends)


def inked(number, x, y):
    for s in DIGITS[number]:
        d = dist_line(x, y, *s[1:]) if s[0] == "line" else dist_arc(x, y, *s[1:])
        if d <= STROKE:
            return True
    return False


def render(number):
    """Rows of 8-bit RGB, top row first."""
    rows = []
    n = SUPERSAMPLE
    for j in range(SIZE):
        row = bytearray()
        for i in range(SIZE):
            hits = 0
            for sj in range(n):
                for si in range(n):
                    x = (i + (si + 0.5) / n) / SIZE - 0.5
                    y = 0.5 - (j + (sj + 0.5) / n) / SIZE
                    hits += inked(number, x, y)
            v = round(PAPER + (INK - PAPER) * hits / (n * n))
            row += bytes((v, v, v))
        rows.append(bytes(row))
    return rows


def main():
    for number in DIGITS:
        pngio.write_rgb(png_path(number), SIZE, SIZE, render(number))
        print("wrote", os.path.relpath(png_path(number)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
