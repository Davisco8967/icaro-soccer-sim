# linee_posizione: where the robot is on the field, from the two goals, and how near the white
# lines are, from rays around the robot.
# - Goals: the angle of each goal (its biggest blob) and the distance of its back wall (the
#   first goal pixel along the ray towards it, read with the floor table). With both goals,
#   locate() gives the position and the heading on the field.
# - Lines: N_RAYS rays from the robot outwards; along each, the first white pixel that is part
#   of a white blob big enough (small bright specks are reflections of the lamps on the plastic
#   tube, not lines). The nearest one is the line to keep away from. Careful: the white disc on
#   top of other robots is white too.
# Every frame one text line on UART(3) at 115200, easy to read in the sketch with
# Serial1.readStringUntil('\n'):
#   P <x cm> <y cm> <heading deg> <line angle deg> <line distance cm>
# with 999 for what was not seen. Field frame of docs/SPEC.md §1: origin at the centre, x
# towards the blue goal, heading 0 = facing the blue goal, angles counter-clockwise.
import image
import math
import sensor
import time
from pyb import UART

CX, CY = 160, 120   # centre of the mirror in the image, pixels
R_IN = 58           # the robot itself, inside
R_OUT = 104         # outer edge of the useful ring
R_LINES = 96        # lines farther than this are too thin to be seen
N_RAYS = 24         # one every 15 degrees
GOAL_BACK = 114.9   # cm, |x| of the inner back wall of the goals (SPEC §2)
# Image radius of a point on the floor (pixels) -> its distance from the robot centre (cm):
# the "floor_table" of the camera preview in the app.
FLOOR = ((59.0, 35), (63.2, 40), (69.8, 50), (74.8, 60), (80.4, 75), (84.4, 90), (86.5, 100), (90.3, 125),
         (93.1, 150), (94.9, 175), (96.6, 200), (98.8, 250))

YELLOW = (45, 90, -16, 15, 28, 80)
BLUE = (15, 60, 0, 45, -85, -28)
WHITE = (68, 100, -12, 12, -12, 14)

sensor.reset()
sensor.set_pixformat(sensor.RGB565)
sensor.set_framesize(sensor.QVGA)
sensor.skip_frames(time=600)
sensor.set_auto_gain(False)
sensor.set_auto_whitebal(False)

uart = UART(3, 115200, timeout_char=10)
clock = time.clock()
printed = time.ticks_ms()
ROI = (CX - R_OUT, CY - R_OUT, 2 * R_OUT, 2 * R_OUT)


def floor_cm(r):
    if r <= FLOOR[0][0]:
        return FLOOR[0][1]
    for (r0, d0), (r1, d1) in zip(FLOOR, FLOOR[1:]):
        if r <= r1:
            return d0 + (d1 - d0) * (r - r0) / (r1 - r0)
    return FLOOR[-1][1]


def inside(lab, t):
    return t[0] <= lab[0] <= t[1] and t[2] <= lab[1] <= t[3] and t[4] <= lab[2] <= t[5]


def in_boxes(x, y, blobs):
    for b in blobs:
        if b.x() <= x < b.x() + b.w() and b.y() <= y < b.y() + b.h():
            return True
    return False


def first_along(img, angle, threshold, r_from, r_to, blobs=None):
    """Image radius of the first pixel inside threshold along a ray (2 in a row, and inside the
    box of one of blobs if given), or None."""
    s, c = math.sin(math.radians(angle)), math.cos(math.radians(angle))
    run = 0
    for r in range(r_from, r_to):
        x, y = int(CX + r * s), int(CY - r * c)
        if inside(image.rgb_to_lab(img.get_pixel(x, y)), threshold) and (blobs is None or in_boxes(x, y, blobs)):
            run += 1
            if run == 2:
                return r - 1
        else:
            run = 0
    return None


def goal(img, threshold):
    """(angle deg, distance cm of the back wall) of a goal, or None."""
    blobs = img.find_blobs([threshold], roi=ROI, pixels_threshold=10, area_threshold=10, merge=True, margin=3)
    blobs = [b for b in blobs if math.sqrt((b.cx() - CX) ** 2 + (b.cy() - CY) ** 2) >= R_IN]
    if not blobs:
        return None
    b = max(blobs, key=lambda b: b.pixels())
    angle = math.degrees(math.atan2(b.cxf() - CX, CY - b.cyf()))
    r = first_along(img, angle, threshold, R_IN, R_OUT)
    return None if r is None else (angle, floor_cm(r))


def locate(blue, yellow):
    """Position (cm) and heading (deg) on the field from the two goals seen from the robot."""
    (ab, db), (ay, dy) = blue, yellow
    ab, ay = math.radians(ab), math.radians(ay)
    # From the yellow goal to the blue one, in the robot frame; on the field it points along +x.
    vx = db * math.cos(ab) - dy * math.cos(ay)
    vy = db * math.sin(ab) - dy * math.sin(ay)
    heading = -math.atan2(vy, vx)
    x = y = w = 0
    for a, d, gx in ((ab, db, GOAL_BACK), (ay, dy, -GOAL_BACK)):
        weight = 1 / (d * d)  # the nearer goal counts more: the table is finer near the robot
        x += weight * (gx - d * math.cos(heading + a))
        y += weight * (-d * math.sin(heading + a))
        w += weight
    return x / w, y / w, math.degrees(heading)


while True:
    clock.tick()
    img = sensor.snapshot()
    blue, yellow = goal(img, BLUE), goal(img, YELLOW)
    x = y = heading = 999
    if blue and yellow:
        x, y, heading = locate(blue, yellow)
    line_angle, line_cm = 999, 999
    lines = img.find_blobs([WHITE], roi=ROI, x_stride=1, pixels_threshold=8, area_threshold=8)
    for k in range(N_RAYS):
        angle = k * 360 / N_RAYS - 180
        r = first_along(img, angle, WHITE, R_IN + 2, R_LINES, lines)
        if r is not None:
            d = floor_cm(r)
            if d < line_cm:
                line_angle, line_cm = angle, d
            a = math.radians(angle)
            img.draw_circle(int(CX + r * math.sin(a)), int(CY - r * math.cos(a)), 2, color=(255, 0, 0))
    uart.write("P %d %d %d %d %d\n" % (x, y, heading, line_angle, line_cm))
    if time.ticks_diff(time.ticks_ms(), printed) > 1000:
        printed = time.ticks_ms()
        print("fps %.0f: x %d y %d cm, heading %d deg; nearest line %d deg %d cm"
              % (clock.fps(), x, y, heading, line_angle, line_cm))
