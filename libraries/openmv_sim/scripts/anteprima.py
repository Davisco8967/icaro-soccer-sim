# Preview of the omni camera (app, Robot tab; worlds/omni_preview.wbt): the automatic
# exposure settles, then the camera keeps taking frames. The robot controller saves the
# last one. The app writes its own copy with the frame size chosen in the page.
import sensor

sensor.reset()
sensor.set_pixformat(sensor.RGB565)
sensor.set_framesize(sensor.QVGA)
sensor.skip_frames(time=500)
while True:
    sensor.snapshot()
