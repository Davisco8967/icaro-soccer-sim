# polare: the ring of the mirror unrolled into a rectangle with linpolar. Every row of the
# unrolled image is a direction around the robot and every column a distance from it, so:
# - the useful ring is just a band of columns (no circles to mask: the robot in the middle
#   and the walls beyond R_OBSTACLE are simply outside the band);
# - the nearest point of an object is the left side of its box (for goals and robots: their
#   foot on the floor, read with the floor table);
# - an object right behind the seam (row 0 = the robot's left side) comes in two halves,
#   joined again by join_seam().
# It sends the same 21-byte packet as icaro_base (libraries/icaro_common/omni_link.h), so a
# sketch works with either script, and prints the obstacles around the robot (a radar).
import math
import sensor
import time
import ustruct
from pyb import UART

CX, CY = 160, 120   # centre of the mirror in the image, pixels
R_IN = 58           # the robot itself, inside
R_OUT = 104         # outer edge of the useful ring
R_OBSTACLE = 92     # obstacles only nearer than this (the walls are dark too)
R_OBSTACLE_IN = 62  # ...and farther than this: the edge of the robot itself is dark
SIDE = 2 * R_OUT    # the square around the mirror that is unrolled: SIDE x SIDE
K = math.sqrt(2)    # column of the unrolled image = image radius * K (its last column is the corner)
# Image radius (pixels) -> distance from the robot centre (cm), increasing. FLOOR: a point on
# the floor (the "floor_table" of the camera preview in the app); BALL: the centre of the
# ball (openmv/taratura_distanze).
FLOOR = ((59.0, 35), (63.2, 40), (69.8, 50), (74.8, 60), (80.4, 75), (84.4, 90), (86.5, 100), (90.3, 125),
         (93.1, 150), (94.9, 175), (96.6, 200), (98.8, 250))
BALL_TABLE = ((58, 27), (63.9, 35), (67.2, 40), (70.6, 45), (73.4, 50), (78.3, 60), (83.7, 75),
              (87.7, 90), (89.2, 100), (92.8, 125), (95.6, 150), (98, 200))

BALL = (40, 85, 18, 75, 22, 75)
YELLOW = (45, 90, -16, 15, 28, 80)
BLUE = (15, 60, 0, 45, -85, -28)
OBSTACLE = (22, 40, -10, 14, -10, 8)  # dark grey robots; the black walls are darker

BAND = (int(R_IN * K), 0, int((R_OUT - R_IN) * K), SIDE)            # x, y, w, h in the unrolled image
BAND_OBSTACLE = (int(R_OBSTACLE_IN * K), 0, int((R_OBSTACLE - R_OBSTACLE_IN) * K), SIDE)

sensor.reset()
sensor.set_pixformat(sensor.RGB565)
sensor.set_framesize(sensor.QVGA)
sensor.skip_frames(time=600)
sensor.set_auto_gain(False)
sensor.set_auto_whitebal(False)

uart = UART(3, 115200, timeout_char=10)
clock = time.clock()
seq = 0
printed = time.ticks_ms()


def lookup(table, r):
    if r <= table[0][0]:
        return table[0][1]
    for (r0, d0), (r1, d1) in zip(table, table[1:]):
        if r <= r1:
            return d0 + (d1 - d0) * (r - r0) / (r1 - r0)
    return table[-1][1]


def angle_of_row(y):
    """Row of the unrolled image -> angle in the robot frame (deg, 0 = front, CCW positive)."""
    a = y * 360.0 / SIDE + 90
    return a - 360 if a > 180 else a


def join_seam(blobs):
    """(pixels, angle, nearest column, centre column) of each object; the two halves cut by the
    seam joined."""
    out = []
    top = [b for b in blobs if b.y() == 0]
    bottom = [b for b in blobs if b.y() + b.h() >= SIDE]
    used = []
    for t in top:
        for b in bottom:
            if b not in used and b.x() < t.x() + t.w() and t.x() < b.x() + b.w():
                used += [t, b]
                n = t.pixels() + b.pixels()
                # rows past the seam continue from SIDE: mean row of the whole object
                row = (t.cyf() + SIDE) * t.pixels() / n + b.cyf() * b.pixels() / n
                col = (t.cxf() * t.pixels() + b.cxf() * b.pixels()) / n
                out.append((n, angle_of_row(row % SIDE), min(t.x(), b.x()), col))
                break
    for b in blobs:
        if b not in used:
            out.append((b.pixels(), angle_of_row(b.cyf()), b.x(), b.cxf()))
    return out


def mark(img, angle, r, colour):
    """Cross on the camera frame at an angle and image radius."""
    a = math.radians(angle)
    img.draw_cross(int(CX + r * math.sin(a)), int(CY - r * math.cos(a)), color=colour, size=6)


while True:
    clock.tick()
    img = sensor.snapshot()
    polar = img.copy(roi=(CX - R_OUT, CY - R_OUT, SIDE, SIDE)).linpolar()
    flags = 0
    values = []
    radar = []
    for i, (threshold, band, fewest, colour) in enumerate((
            (BALL, BAND, 3, (255, 128, 0)),
            (YELLOW, BAND, 10, (255, 255, 0)),
            (BLUE, BAND, 10, (0, 64, 255)),
            (OBSTACLE, BAND_OBSTACLE, 10, (255, 0, 255)))):
        found = join_seam(polar.find_blobs([threshold], roi=band, pixels_threshold=fewest,
                                           area_threshold=fewest, merge=True, margin=2))
        if not found:
            values += [0, 0]
            continue
        flags |= 1 << i
        if threshold is OBSTACLE:
            radar += [(angle, lookup(FLOOR, near / K)) for n, angle, near, centre in found]
            n, angle, near, centre = min(found, key=lambda f: f[2])  # the nearest one
            r = near / K                                             # its foot on the floor
            distance = lookup(FLOOR, r)
        else:
            n, angle, near, centre = max(found, key=lambda f: f[0])  # the biggest one
            if threshold is BALL:
                r = centre / K                                       # its centre, as taratura_distanze
                distance = lookup(BALL_TABLE, r)
            else:
                r = near / K                                         # the goal's foot
                distance = lookup(FLOOR, r)
        values += [int(round(angle * 10)), int(distance * 10)]
        mark(img, angle, r, colour)
    body = ustruct.pack("<BBhHhHhHhH", seq, flags, *values)
    uart.write(b"\xa5\x5a" + body + bytes([sum(body) & 255]))
    seq = (seq + 1) & 255
    if time.ticks_diff(time.ticks_ms(), printed) > 2000:
        printed = time.ticks_ms()
        print("fps %.0f, obstacles: %s" % (clock.fps(), ", ".join(
            "%.0f deg %.0f cm" % o for o in sorted(radar)) or "none"))
