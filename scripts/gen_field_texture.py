#!/usr/bin/env python3
"""Generate the Soccer Infrared field textures (SPEC §2). Python standard library only.

Writes into protos/textures/:
  rcj_field.png   floor inside the walls: white boundary line, penalty areas,
                  black centre circle, neutral spots and pushing lines on green carpet
  rcj_carpet.png  plain carpet, used by the wedges so both greens always match

Run again after changing a number below, then commit both PNGs:
    python3 scripts/gen_field_texture.py
`make unit` fails if the committed PNGs differ from what this script renders.
"""

import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pngio  # noqa: E402

# --- Field geometry, SPEC §2 (metres). Origin at the field centre, +X towards
# the blue goal, +Y to the left of +X. The texture covers the floor inside the walls.
INNER_X = 2.43                       # inside the walls, along X
INNER_Y = 1.82                       # inside the walls, along Y
LINE_W = 0.02                        # white lines
LINE_FROM_WALL = 0.12                # outer edge of the boundary line to the wall
PLAY_HX = INNER_X / 2 - LINE_FROM_WALL   # 1.095: half length of the playing field
PLAY_HY = INNER_Y / 2 - LINE_FROM_WALL   # 0.79: half width of the playing field
AREA_DEPTH = 0.25                    # from the inner edge of the boundary line
AREA_HALF_W = 0.40                   # 80 cm wide, line included
AREA_R = 0.15                        # outer radius of the front corners (inner 13 cm)
CIRCLE_R = 0.30                      # centre circle, to the middle of the marker line
MARKER_W = 0.003                     # thin black marker (width not in the rules)
PUSH_LINE = 0.05                     # pushing line: its middle, inside the outer edge of the area line
SPOT_R = 0.005                       # neutral spots, 1 cm diameter
SPOT_X = PLAY_HX - 0.45              # 45 cm from the short edge of the playing field
SPOT_Y = 0.40                        # aligned with the sides of the penalty areas
SPOTS = [(0.0, 0.0)] + [(sx * SPOT_X, sy * SPOT_Y) for sx in (1, -1) for sy in (1, -1)]

# --- Image. Webots warns about textures whose sides are not powers of two, so the
# pixels are not square: 1.19 mm along X, 1.78 mm along Y (SPEC asks for <= 2 mm).
WIDTH, HEIGHT = 2048, 1024
CARPET_SIZE = 8
SUPERSAMPLE = 4                      # 4 x 4 samples per edge pixel for anti-aliasing

# --- Colours (8-bit sRGB).
CARPET = (34, 120, 52)               # [knob] SPEC §2: carpet colour
WHITE = (245, 245, 245)
BLACK = (20, 20, 20)

TEXTURE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "protos", "textures")
FIELD_PNG = os.path.join(TEXTURE_DIR, "rcj_field.png")
CARPET_PNG = os.path.join(TEXTURE_DIR, "rcj_carpet.png")

PIXEL_X = INNER_X / WIDTH
PIXEL_Y = INNER_Y / HEIGHT


# --- Signed distance functions: negative inside, positive outside, 1-Lipschitz.
def sdf_box(x, y, cx, cy, hx, hy):
    dx = abs(x - cx) - hx
    dy = abs(y - cy) - hy
    return math.hypot(max(dx, 0.0), max(dy, 0.0)) + min(max(dx, dy), 0.0)


def sdf_round_box(x, y, cx, cy, hx, hy, r):
    return sdf_box(x, y, cx, cy, hx - r, hy - r) - r


def inner_band(d, width):
    """Band of `width` just inside the shape whose distance is `d`."""
    return abs(d + width / 2) - width / 2


def sdf_boundary_line(x, y):
    return inner_band(sdf_box(x, y, 0.0, 0.0, PLAY_HX, PLAY_HY), LINE_W)


def sdf_penalty_area_line(x, y, side):
    """Line of the penalty area in front of the goal at side * X (side = +1 or -1).

    The area starts at the inner edge of the boundary line and reaches AREA_DEPTH
    towards the centre. Its back is left open by placing it far behind the goal
    and clipping it inside the boundary line, which is white anyway.
    """
    u = side * x
    front = PLAY_HX - LINE_W - AREA_DEPTH
    back = 1.5
    d = sdf_round_box(u, y, (front + back) / 2, 0.0, (back - front) / 2, AREA_HALF_W, AREA_R)
    return max(inner_band(d, LINE_W), u - (PLAY_HX - LINE_W / 2))


def sdf_pushing_line(x, y, side):
    """Pushing line of the area in front of the goal at side * X (rules 2027): a marker line that
    follows the shape of the penalty area PUSH_LINE inside its edge, up to the boundary line."""
    u = side * x
    front = PLAY_HX - LINE_W - AREA_DEPTH + PUSH_LINE
    back = 1.5
    d = sdf_round_box(u, y, (front + back) / 2, 0.0, (back - front) / 2, AREA_HALF_W - PUSH_LINE, AREA_R - PUSH_LINE)
    return max(abs(d) - MARKER_W / 2, u - (PLAY_HX - LINE_W))


def sdf_centre_circle(x, y):
    return abs(math.hypot(x, y) - CIRCLE_R) - MARKER_W / 2


def world_to_pixel(x, y):
    """Pixel (column, row) containing field point (x, y). Row 0 is +Y (Webots Plane)."""
    return int((x + INNER_X / 2) / PIXEL_X), int((INNER_Y / 2 - y) / PIXEL_Y)


def _paint(layer, sdf, xmin, xmax, ymin, ymax):
    """Raise coverage (0..255) in `layer` where sdf < 0, inside the given bounds."""
    i0 = max(0, int((xmin + INNER_X / 2) / PIXEL_X) - 1)
    i1 = min(WIDTH, int((xmax + INNER_X / 2) / PIXEL_X) + 2)
    j0 = max(0, int((INNER_Y / 2 - ymax) / PIXEL_Y) - 1)
    j1 = min(HEIGHT, int((INNER_Y / 2 - ymin) / PIXEL_Y) + 2)
    half_diag = 0.5 * math.hypot(PIXEL_X, PIXEL_Y)
    offs = [((k + 0.5) / SUPERSAMPLE - 0.5) for k in range(SUPERSAMPLE)]
    sub = [(ox * PIXEL_X, oy * PIXEL_Y) for ox in offs for oy in offs]
    n = len(sub)
    for j in range(j0, j1):
        y = INNER_Y / 2 - (j + 0.5) * PIXEL_Y
        base = j * WIDTH
        for i in range(i0, i1):
            x = -INNER_X / 2 + (i + 0.5) * PIXEL_X
            d = sdf(x, y)
            if d >= half_diag:
                continue
            if d <= -half_diag:
                cov = 255
            else:
                inside = sum(1 for sx, sy in sub if sdf(x + sx, y + sy) < 0.0)
                cov = (inside * 255 + n // 2) // n
            if cov > layer[base + i]:
                layer[base + i] = cov


def render_field():
    """Return the rows (bytes, RGB) of the field texture, top row first."""
    white = bytearray(WIDTH * HEIGHT)
    black = bytearray(WIDTH * HEIGHT)
    m = LINE_W  # margin around each band

    # Boundary line, painted as four strips so only pixels near it are evaluated.
    hx, hy = PLAY_HX, PLAY_HY
    for s in (1, -1):
        y0, y1 = sorted((s * (hy + m), s * (hy - 2 * m)))
        _paint(white, sdf_boundary_line, -hx - m, hx + m, y0, y1)
        x0, x1 = sorted((s * (hx + m), s * (hx - 2 * m)))
        _paint(white, sdf_boundary_line, x0, x1, -hy - m, hy + m)

    front = PLAY_HX - LINE_W - AREA_DEPTH
    for side in (1, -1):
        def area(x, y, side=side):
            return sdf_penalty_area_line(x, y, side)
        lo, hi = front - m, PLAY_HX
        _paint(white, area, min(side * lo, side * hi), max(side * lo, side * hi),
               -AREA_HALF_W - m, AREA_HALF_W + m)

        def pushing(x, y, side=side):
            return sdf_pushing_line(x, y, side)
        lo, hi = front + PUSH_LINE - m, PLAY_HX - LINE_W
        _paint(black, pushing, min(side * lo, side * hi), max(side * lo, side * hi),
               -AREA_HALF_W, AREA_HALF_W)

    r = CIRCLE_R + MARKER_W
    _paint(black, sdf_centre_circle, -r, r, -r, r)
    for cx, cy in SPOTS:
        def spot(x, y, cx=cx, cy=cy):
            return math.hypot(x - cx, y - cy) - SPOT_R
        _paint(black, spot, cx - 2 * SPOT_R, cx + 2 * SPOT_R, cy - 2 * SPOT_R, cy + 2 * SPOT_R)

    carpet_row = bytes(CARPET) * WIDTH
    nonzero = re.compile(b"[^\x00]+")
    rows = []
    for j in range(HEIGHT):
        w = bytes(white[j * WIDTH:(j + 1) * WIDTH])
        b = bytes(black[j * WIDTH:(j + 1) * WIDTH])
        touched = set()
        for layer in (w, b):
            for run in nonzero.finditer(layer):
                touched.update(range(run.start(), run.end()))
        if not touched:
            rows.append(carpet_row)
            continue
        row = bytearray(carpet_row)
        for i in touched:
            cw, cb = w[i] / 255.0, b[i] / 255.0
            for c in range(3):
                v = CARPET[c] + (WHITE[c] - CARPET[c]) * cw
                v += (BLACK[c] - v) * cb
                row[3 * i + c] = int(v + 0.5)
        rows.append(bytes(row))
    return rows


def render_carpet():
    return [bytes(CARPET) * CARPET_SIZE] * CARPET_SIZE


def main():
    os.makedirs(TEXTURE_DIR, exist_ok=True)
    pngio.write_rgb(FIELD_PNG, WIDTH, HEIGHT, render_field())
    pngio.write_rgb(CARPET_PNG, CARPET_SIZE, CARPET_SIZE, render_carpet())
    for path in (FIELD_PNG, CARPET_PNG):
        print("wrote %s (%d bytes)" % (os.path.relpath(path), os.path.getsize(path)))


if __name__ == "__main__":
    main()
