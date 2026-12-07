#!/usr/bin/env python3
"""Generate the drawn textures of the PROTOs. Python standard library only.

- protos/textures/robot_number_1.png and robot_number_2.png: a dark digit on white.
  IcaroRobot.proto puts it on the disc of the top plate and multiplies it by teamColor, so
  the disc shows the team colour with the robot number on it (robotNumber field).
- protos/textures/hall_floor.png: one square metre of wooden floor, planks 12.5 cm wide,
  repeated by RCJInfraredField.proto around the field (hallFloor field). Only for looks:
  the robots do not see it over the walls.

Run again after changing a number below, then commit the PNGs:
    python3 scripts/gen_textures.py
`make unit` fails if the committed PNGs differ from what this script renders.
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pngio  # noqa: E402

TEXTURE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "protos", "textures")

# ---- Robot numbers ---------------------------------------------------------------------------

SIZE = 128                 # pixels per side (a power of two, as Webots wants)
SUPERSAMPLE = 4            # 4 x 4 samples per pixel for anti-aliasing
STROKE = 0.055             # half width of a stroke, in texture units (texture = 1 x 1)
PAPER = 255                # white: the team colour shows as it is
INK = 28                   # dark grey digit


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


# ---- Hall floor ------------------------------------------------------------------------------

FLOOR_SIZE = 256           # pixels for one metre: the PROTO repeats it once per metre
PLANKS = 8                 # planks across one metre (12.5 cm each)
PLANK_LENGTH = 2           # planks along one metre (50 cm each), joints staggered row by row
WOOD = (188, 152, 110)     # light oak, lighter than the carpet so the field stands out
WOOD_SPREAD = 0.07         # each plank a bit lighter or darker than the next
GRAIN = 0.045              # depth of the grain stripes
JOINT = 0.72               # brightness of the 1-pixel joints between planks
FLOOR_SEED = 2026


def floor_path():
    return os.path.join(TEXTURE_DIR, "hall_floor.png")


def render_floor():
    """Rows of 8-bit RGB, top row first. Tiles seamlessly: every row and column of planks
    ends where the next copy begins."""
    state = FLOOR_SEED

    def rand():
        nonlocal state
        state = (state * 1664525 + 1013904223) % 4294967296
        return state / 4294967296

    width = FLOOR_SIZE // PLANKS                 # pixels across a plank
    length = FLOOR_SIZE // PLANK_LENGTH          # pixels along a plank
    offsets = [int(rand() * length) for _ in range(PLANKS)]
    tints = [[1 + WOOD_SPREAD * (2 * rand() - 1) for _ in range(PLANK_LENGTH)] for _ in range(PLANKS)]
    phases = [[rand() * 2 * math.pi for _ in range(PLANK_LENGTH)] for _ in range(PLANKS)]
    # Planks run along the texture rows (u, the field's x): grain stripes follow them.
    rows = []
    for j in range(FLOOR_SIZE):
        p, across = divmod(j, width)
        row = bytearray()
        for i in range(FLOOR_SIZE):
            along = (i - offsets[p]) % FLOOR_SIZE
            k, at = divmod(along, length)
            phase = phases[p][k]
            wave = math.sin(2 * math.pi * (across + 2.2 * math.sin(at * 0.031 + phase)) / 5.3 + phase)
            shade = tints[p][k] * (1 + GRAIN * wave)
            if across == 0 or at == 0:
                shade *= JOINT
            row += bytes(max(0, min(255, round(c * shade))) for c in WOOD)
        rows.append(bytes(row))
    return rows


def main():
    for number in DIGITS:
        pngio.write_rgb(png_path(number), SIZE, SIZE, render(number))
        print("wrote", os.path.relpath(png_path(number)))
    pngio.write_rgb(floor_path(), FLOOR_SIZE, FLOOR_SIZE, render_floor())
    print("wrote", os.path.relpath(floor_path()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
