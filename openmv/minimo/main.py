# minimo: the smallest omni camera script, to learn. One colour (the ball), one search per
# frame, the angle printed in the console. Nothing is sent to the robot.
#
# Things to try: change BALL with the threshold editor (app, Camera tab), turn on the
# commented lines, look at what changes in the frame and in the console.
import math
import sensor
import time

CX, CY = 160, 120                    # centre of the mirror in the image, pixels
BALL = (40, 85, 18, 75, 22, 75)      # LAB: L min, L max, A min, A max, B min, B max

sensor.reset()
sensor.set_pixformat(sensor.RGB565)  # colour; sensor.GRAYSCALE is faster but has no colours
sensor.set_framesize(sensor.QVGA)    # 320 x 240
sensor.skip_frames(time=500)         # the automatic exposure settles
# sensor.set_auto_gain(False)        # then keep it fixed, so the colours do not drift
# sensor.set_auto_whitebal(False)

clock = time.clock()
printed = time.ticks_ms()
while True:
    clock.tick()
    img = sensor.snapshot()
    blobs = img.find_blobs([BALL], pixels_threshold=3, area_threshold=3, merge=True)
    if blobs:
        ball = max(blobs, key=lambda b: b.pixels())  # the biggest orange spot
        img.draw_cross(ball.cx(), ball.cy(), color=(255, 0, 0))
        # Angle around the robot: 0 = front (top of the image), positive to the left.
        angle = math.degrees(math.atan2(ball.cx() - CX, CY - ball.cy()))
        radius = math.sqrt((ball.cx() - CX) ** 2 + (ball.cy() - CY) ** 2)  # farther = bigger
        text = "ball %.0f deg, radius %.0f px" % (angle, radius)
    else:
        text = "no ball"
    if time.ticks_diff(time.ticks_ms(), printed) > 500:  # not every frame: the console is slow
        printed = time.ticks_ms()
        print(text, "- %.0f fps" % clock.fps())
