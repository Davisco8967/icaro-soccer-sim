"""OpenMV camera models (docs/SPEC.md §4.5): sensor, frame rates, processor speed, UARTs.

The only place these numbers live. The runner sends what the C++ side needs (sensor size,
noise, readout) at start and with every snapshot. Values tagged as knobs are estimates from
the OpenMV documentation: tune them by comparing clock.fps() and photos with the real
camera (docs/TARATURA.md, "Camera omnidirezionale").
"""

# Frame sizes: name -> (width, height). Same names as the sensor module of the firmware.
FRAMESIZES = {
    "QQQQVGA": (40, 30), "QQQVGA": (80, 60), "QQVGA": (160, 120), "QVGA": (320, 240), "VGA": (640, 480),
    "HQQQQVGA": (30, 20), "HQQQVGA": (60, 40), "HQQVGA": (120, 80), "HQVGA": (240, 160), "HVGA": (480, 320),
    "QQCIF": (88, 72), "QCIF": (176, 144), "CIF": (352, 288), "QQSIF": (88, 60), "QSIF": (176, 120),
    "SIF": (352, 240), "B64X32": (64, 32), "B64X64": (64, 64), "B128X64": (128, 64), "B128X128": (128, 128),
    "B160X160": (160, 160), "B320X320": (320, 320), "LCD": (128, 160), "QQVGA2": (128, 160),
    "WVGA": (720, 480), "WVGA2": (752, 480), "SVGA": (800, 600), "XGA": (1024, 768), "WXGA": (1280, 768),
    "SXGA": (1280, 1024), "SXGAM": (1280, 960), "UXGA": (1600, 1200), "HD": (1280, 720),
    "FHD": (1920, 1080), "QHD": (2560, 1440), "QXGA": (2048, 1536), "WQXGA": (2560, 1600),
    "WQXGA2": (2592, 1944),
}

SENSORS = {
    "OV7725": {
        "id": 0x77,
        "native": (640, 480),
        "pixel_pitch": 6.0e-6,  # m
        "full_well": 12000,  # OV7725: electrons at saturation, gain 1 [knob]
        "read_noise": 12,  # OV7725: electrons rms [knob]
        # Frame rates: (largest pixel count, fps). Docs: 150 fps up to 320x240, 75 above.
        "fps": ((320 * 240, 150), (640 * 480, 75)),
    },
    "OV5640": {
        "id": 0x5640,
        "native": (2592, 1944),
        "pixel_pitch": 1.4e-6,
        "full_well": 4500,  # OV5640: electrons at saturation, gain 1 [knob]
        "read_noise": 3,  # OV5640: electrons rms [knob]
        "fps": ((320 * 240, 80), (640 * 480, 60), (1280 * 960, 40), (2592 * 1944, 15)),
    },
}

# Processor time of the image functions on the OpenMV Cam H7 (480 MHz), microseconds per
# unit of work (pixel, or call for "pixel" and "blobs"). The other models scale them by
# their "speed". Tune with the fps of a script that only does one thing.
OP_COST_US = {
    "find_blobs": 0.03,  # per pixel and threshold [knob]
    "blobs": 10,  # per blob found [knob]
    "binary": 0.015,  # per pixel and threshold [knob]
    "statistics": 0.02,  # per pixel (statistics, histograms) [knob]
    "regression": 0.03,  # per pixel [knob]
    "remap": 0.05,  # per pixel (linpolar, logpolar, lens_corr) [knob]
    "copy": 0.005,  # per pixel (copy, crop, conversions) [knob]
    "mask": 0.01,  # per pixel [knob]
    "filter": 0.004,  # per pixel and kernel tap [knob]
    "draw": 0.02,  # per pixel drawn [knob]
    "pixel": 3,  # per get_pixel/set_pixel call (MicroPython call overhead) [knob]
    "snapshot": 300,  # per snapshot, frame buffer handling [knob]
    "line": 1.0,  # per line of Python executed by the script [knob]
}

MODELS = {
    "OpenMV H7": {
        "board": "H7", "arch": "OMV4 H7 1MB", "sensor": "OV7725",
        "speed": 1.0,  # H7: processor time factor (H7 = 1) [knob]
        "uarts": (1, 3), "wired_uart": 3, "has_pyb": True,
        "reset_s": 0.2,  # H7: sensor.reset() time, s [knob]
    },
    "OpenMV H7 Plus": {
        "board": "H7", "arch": "OMV4P H7 32MB", "sensor": "OV5640",
        "speed": 1.15,  # H7 Plus: slower than H7 with frame buffers in SDRAM [knob]
        "uarts": (1, 3), "wired_uart": 3, "has_pyb": True,
        "reset_s": 0.3,  # H7 Plus: sensor.reset() time, s [knob]
    },
    "OpenMV RT1062": {
        "board": "RT1060", "arch": "OMV4 RT1060 32MB", "sensor": "OV5640",
        "speed": 0.8,  # RT1062: 600 MHz [knob]
        "uarts": (1,), "wired_uart": 1, "has_pyb": False,
        "reset_s": 0.3,  # RT1062: sensor.reset() time, s [knob]
    },
    "OpenMV Cam M7": {
        "board": "M7", "arch": "OMV3 F7 512", "sensor": "OV7725",
        "speed": 2.2,  # M7: 216 MHz [knob]
        "uarts": (1, 3), "wired_uart": 3, "has_pyb": True,
        "reset_s": 0.2,  # M7: sensor.reset() time, s [knob]
    },
}

DEFAULT_MODEL = "OpenMV H7"


def model(name):
    """Model dictionary with its sensor merged in; KeyError with the valid names."""
    if name not in MODELS:
        raise KeyError("modello OpenMV sconosciuto %r: %s" % (name, ", ".join(MODELS)))
    m = dict(MODELS[name])
    m["name"] = name
    m["sensor_info"] = SENSORS[m["sensor"]]
    return m


def frame_rate(m, width, height):
    """Frames per second of the sensor for this frame size."""
    n = width * height
    for limit, fps in m["sensor_info"]["fps"]:
        if n <= limit:
            return fps
    return m["sensor_info"]["fps"][-1][1]


def op_cost(m, op, amount):
    """Seconds of processor time for `amount` units of operation `op` on model m."""
    return OP_COST_US[op] * amount * m["speed"] * 1e-6
