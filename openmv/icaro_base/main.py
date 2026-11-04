# icaro_base: ball, goals and obstacles for the omni camera (OpenMV H7, mirror looking down).
#
# Every frame: one find_blobs per colour inside the ring of the mirror where the field is,
# the biggest blob of each colour, its angle (robot frame: 0 = front, counter-clockwise
# positive) and its distance from a table of image radius -> distance, measured on the ball.
# Goals and robots are taller than the ball, so their distances come out too long: use their
# angles, or see openmv/polare (distance of their foot on the floor). The result goes
# to the main board as a 21-byte packet on UART(3) at 115200 baud; the sketch reads it with
# libraries/icaro_common/omni_link.h. The same file runs on the real camera.
#
# To tune on the real robot (app, Camera tab):
# - CX, CY, R_IN, R_OUT: centre of the mirror in the image and the useful ring;
# - TABLE: run openmv/taratura_distanze with the ball at known distances;
# - the LAB thresholds: threshold editor on a photo taken by the camera.
import math
import sensor
import time
import ustruct
from pyb import LED, UART

CX, CY = 160, 120  # centre of the mirror in the image, pixels
R_IN = 58          # radius of the robot itself seen in the mirror: nothing to look for inside
R_OUT = 104        # outer edge of the useful part of the mirror
R_OBSTACLE = 92    # obstacles only nearer than this (the walls are dark too)
R_OBSTACLE_IN = 62 # ...and farther than this: the edge of the robot itself is dark
# Image radius of the ball (pixels) -> its distance from the robot centre (cm), increasing.
# Measured with openmv/taratura_distanze on the default robot of the simulator; the last pair
# is a guess (the ball is too small to be found beyond about 1.5 m).
TABLE = ((58, 27), (63.9, 35), (67.2, 40), (70.6, 45), (73.4, 50), (78.3, 60), (83.7, 75), (87.7, 90),
         (89.2, 100), (92.8, 125), (95.6, 150), (98, 200))

# LAB thresholds (L min, L max, A min, A max, B min, B max).
BALL = (40, 85, 18, 75, 22, 75)
YELLOW = (45, 90, -16, 15, 28, 80)
BLUE = (15, 60, 0, 45, -85, -28)
OBSTACLE = (22, 40, -10, 14, -10, 8)  # dark grey robots; the black walls are darker

TARGETS = (  # threshold, nearest and farthest radius, fewest pixels, colour of the box on the frame
    (BALL, R_IN, R_OUT, 3, (255, 128, 0)),  # 1 m away the ball is a handful of pixels
    (YELLOW, R_IN, R_OUT, 10, (255, 255, 0)),
    (BLUE, R_IN, R_OUT, 10, (0, 64, 255)),
    (OBSTACLE, R_OBSTACLE_IN, R_OBSTACLE, 10, (255, 0, 255)),
)
ROI = (CX - R_OUT, CY - R_OUT, 2 * R_OUT, 2 * R_OUT)

sensor.reset()
sensor.set_pixformat(sensor.RGB565)
sensor.set_framesize(sensor.QVGA)
sensor.skip_frames(time=600)       # automatic exposure and white balance settle...
sensor.set_auto_gain(False)        # ...then they stay fixed, so the thresholds keep working
sensor.set_auto_whitebal(False)

uart = UART(3, 115200, timeout_char=10)
ball_led = LED(2)
clock = time.clock()
seq = 0
printed = time.ticks_ms()
print("icaro_base: packets on UART(3) at 115200")


def polar(x, y):
    """Angle (degrees, robot frame) and radius (pixels) of an image point."""
    dx, dy = x - CX, CY - y
    return math.degrees(math.atan2(dx, dy)), math.sqrt(dx * dx + dy * dy)


def distance_cm(r):
    if r <= TABLE[0][0]:
        return TABLE[0][1]
    for (r0, d0), (r1, d1) in zip(TABLE, TABLE[1:]):
        if r <= r1:
            return d0 + (d1 - d0) * (r - r0) / (r1 - r0)
    return TABLE[-1][1]


while True:
    clock.tick()
    img = sensor.snapshot()
    # The robot itself in the middle of the mirror: grey, so that no threshold sees it.
    img.draw_circle(CX, CY, R_IN, color=(128, 128, 128), fill=True)
    flags = 0
    values = []
    for i, (threshold, r_min, r_max, fewest, colour) in enumerate(TARGETS):
        search = img
        if threshold is OBSTACLE:  # on a copy, black outside its circle (the walls, the mirror's rim)
            search = img.copy().mask_circle(CX, CY, R_OBSTACLE)
        best, best_r = None, 0
        for b in search.find_blobs([threshold], roi=ROI, pixels_threshold=fewest, area_threshold=fewest, merge=True,
                                    margin=3):
            angle, r = polar(b.cx(), b.cy())
            if r_min <= r <= r_max and (best is None or b.pixels() > best.pixels()):
                best, best_angle, best_r = b, angle, r
        if best:
            flags |= 1 << i
            values += [int(round(best_angle * 10)), int(distance_cm(best_r) * 10)]
            img.draw_rectangle(best.rect(), color=colour)
            img.draw_cross(best.cx(), best.cy(), color=colour)
        else:
            values += [0, 0]
    body = ustruct.pack("<BBhHhHhHhH", seq, flags, *values)
    uart.write(b"\xa5\x5a" + body + bytes([sum(body) & 255]))
    seq = (seq + 1) & 255
    if flags & 1:
        ball_led.on()
    else:
        ball_led.off()
    if time.ticks_diff(time.ticks_ms(), printed) > 2000:
        printed = time.ticks_ms()
        print("fps %.0f" % clock.fps())
