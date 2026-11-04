# taratura_distanze: prints the image radius of the ball, to fill TABLE in icaro_base.
#
# Put the ball at known distances from the robot centre (for example 30, 40, 50, 75, 100,
# 150, 200 cm, always in the same direction), read the radius printed here for each one and
# write the pairs (radius, cm) in TABLE, nearest first. Use the same CX, CY and thresholds as
# icaro_base. The circle drawn on the frame shows the radius being measured.
import math
import sensor
import time

CX, CY = 160, 120
R_IN, R_OUT = 58, 104
BALL = (40, 85, 18, 75, 22, 75)

sensor.reset()
sensor.set_pixformat(sensor.RGB565)
sensor.set_framesize(sensor.QVGA)
sensor.skip_frames(time=600)
sensor.set_auto_gain(False)
sensor.set_auto_whitebal(False)
ROI = (CX - R_OUT, CY - R_OUT, 2 * R_OUT, 2 * R_OUT)
printed = time.ticks_ms()

while True:
    img = sensor.snapshot()
    img.draw_circle(CX, CY, R_IN, color=(128, 128, 128), fill=True)
    best = None
    for b in img.find_blobs([BALL], roi=ROI, pixels_threshold=4, area_threshold=4, merge=True, margin=3):
        r = math.sqrt((b.cxf() - CX) ** 2 + (b.cyf() - CY) ** 2)
        if R_IN <= r <= R_OUT and (best is None or b.pixels() > best.pixels()):
            best, best_r = b, r
    if best:
        img.draw_circle(CX, CY, int(best_r + 0.5), color=(255, 128, 0))
    if time.ticks_diff(time.ticks_ms(), printed) > 250:
        printed = time.ticks_ms()
        if best:
            angle = math.degrees(math.atan2(best.cxf() - CX, CY - best.cyf()))
            print("ball: radius %.1f px, angle %.1f deg, %d pixels" % (best_r, angle, best.pixels()))
        else:
            print("no ball (too far, hidden, or BALL needs tuning)")
