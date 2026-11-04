"""Messages between the robot controller (C++, libraries/icaro_hal/omni_camera.cpp) and the
OpenMV runner (runner.py), over the child's stdin and stdout.

Message: tag (4 ASCII bytes) | u32 control length | u32 data length | control | data
- control: "key=value;key=value" text (numbers, short names), as Robot.customData;
- data: records  u8 kind | f64 time | u32 length | bytes  (or raw pixels for FRAM).

Runner -> controller:
  HELO  model constants (once, at start)
  SNAP  the script wants a frame: time and sensor settings; records: its output so far
  WAIT  the script used up the time it was given (time=); records: its output
  DONE  the script ended (records: the error, if any); the runner then exits
Controller -> runner:
  STEP  run until time t; records: bytes arrived on the camera's UART (kind RX)
  FRAM  the frame asked by SNAP (pixels), then run until t
  QUIT  stop now
Record kinds: UART_TX (4 bytes of baud rate, big endian, then the data: with no data the
script has just opened the port), PRINT (one line, without its "\n"), ERROR, UART_RX (bytes from
the robot), LED (n, on).
All little endian. Times are simulation seconds.
"""
import struct

HEADER = struct.Struct("<4sII")
RECORD = struct.Struct("<BdI")

UART_TX, PRINT, ERROR, UART_RX, LED = 1, 2, 3, 4, 5


def encode_control(values):
    parts = []
    for k, v in values.items():
        if isinstance(v, bool):
            v = int(v)
        if isinstance(v, (list, tuple)):
            v = ",".join(repr(float(x)) if isinstance(x, float) else str(x) for x in v)
        elif isinstance(v, float):
            v = repr(v)
        s = str(v)
        if ";" in s or "=" in s:
            raise ValueError("control value with ; or =: %r" % s)
        parts.append("%s=%s" % (k, s))
    return ";".join(parts).encode("ascii")


def decode_control(data):
    out = {}
    for item in data.decode("ascii", "replace").split(";"):
        if "=" in item:
            k, v = item.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def encode_records(records):
    return b"".join(RECORD.pack(kind, t, len(data)) + data for kind, t, data in records)


def decode_records(data):
    out, i = [], 0
    while i + RECORD.size <= len(data):
        kind, t, n = RECORD.unpack_from(data, i)
        i += RECORD.size
        out.append((kind, t, data[i:i + n]))
        i += n
    return out


def write_message(stream, tag, control=None, data=b""):
    ctl = encode_control(control or {})
    stream.write(HEADER.pack(tag.encode("ascii"), len(ctl), len(data)) + ctl + data)
    stream.flush()


def read_exact(stream, n):
    buf = b""
    while len(buf) < n:
        chunk = stream.read(n - len(buf))
        if not chunk:
            raise EOFError("controller closed the pipe")
        buf += chunk
    return buf


def read_message(stream):
    tag, nc, nd = HEADER.unpack(read_exact(stream, HEADER.size))
    ctl = decode_control(read_exact(stream, nc)) if nc else {}
    data = read_exact(stream, nd) if nd else b""
    return tag.decode("ascii"), ctl, data
