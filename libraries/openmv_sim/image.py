"""The OpenMV `image` module, simulated in pure Python (standard library only).

Same names, arguments and results as OpenMV firmware 4.x for the functions a soccer robot
uses (find_blobs, binary, statistics, histograms, regression, polar remaps, masks,
drawing). Pixels are RGB565 (array of 16-bit ints) or GRAYSCALE (bytearray). The colour
thresholds are LAB tuples computed from RGB565 like the firmware does, so a threshold
tuned on the real camera works here and the other way round.

Speed: per-pixel work runs at C speed (bytes.translate, map over tables, regular
expressions over masks); Python loops run over runs of pixels, not pixels.

Cost model: every function reports its work to `_charge(op, amount)`, which the runner
(runner.py) turns into simulated processor time (models.py). None outside the runner.
"""
import math
import operator
import re
import struct
from array import array
from collections import Counter

BINARY, GRAYSCALE, RGB565, BAYER, YUV422, JPEG = 0, 1, 2, 3, 4, 5
SEARCH_EX, SEARCH_DS = 0, 1
EDGE_CANNY, EDGE_SIMPLE = 0, 1
CORNER_FAST, CORNER_AGAST = 0, 1

_charge = None  # set by the runner: _charge(op, amount)


def _cost(op, amount):
    if _charge is not None:
        _charge(op, amount)


class NotSimulatedError(NotImplementedError):
    pass


def _not_simulated(name):
    raise NotSimulatedError(name + "() non è simulato: usa find_blobs, binary, get_statistics... (docs/SPEC.md §4.5)")


# ---- Colour tables (built once, 65536 entries for every RGB565 value) ---------------------
def _build_tables():
    r8 = bytearray(65536)
    g8 = bytearray(65536)
    b8 = bytearray(65536)
    gray = bytearray(65536)
    lt = bytearray(65536)
    at = bytearray(65536)  # A + 128
    bt = bytearray(65536)  # B + 128

    def lin(c):
        c /= 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    def f(t):
        return t ** (1 / 3) if t > 0.008856 else 7.787 * t + 16 / 116

    r5 = [(v << 3) | (v >> 2) for v in range(32)]
    g6 = [(v << 2) | (v >> 4) for v in range(64)]
    rl = [lin(c) for c in r5]
    gl = [lin(c) for c in g6]
    bl = rl
    for p in range(65536):
        ri, gi, bi = p >> 11, (p >> 5) & 63, p & 31
        r, g, b = r5[ri], g6[gi], r5[bi]
        r8[p], g8[p], b8[p] = r, g, b
        gray[p] = (r * 38 + g * 75 + b * 15) >> 7
        R, G, B = rl[ri], gl[gi], bl[bi]
        fx = f((0.4124 * R + 0.3576 * G + 0.1805 * B) / 0.95047)
        fy = f(0.2126 * R + 0.7152 * G + 0.0722 * B)
        fz = f((0.0193 * R + 0.1192 * G + 0.9505 * B) / 1.08883)
        lt[p] = max(0, min(100, int(round(116 * fy - 16))))
        at[p] = max(0, min(255, int(round(500 * (fx - fy))) + 128))
        bt[p] = max(0, min(255, int(round(200 * (fy - fz))) + 128))
    return bytes(r8), bytes(g8), bytes(b8), bytes(gray), bytes(lt), bytes(at), bytes(bt)


_R8, _G8, _B8, _GRAY, _LT, _AT, _BT = _build_tables()


def rgb_to_rgb565(r, g, b):
    r, g, b = (max(0, min(255, int(v))) for v in (r, g, b))
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)


def _gray_to_565(v):
    return ((v >> 3) << 11) | ((v >> 2) << 5) | (v >> 3)


_GRAY565 = [_gray_to_565(v) for v in range(256)]


def rgb_to_lab(rgb):
    p = rgb_to_rgb565(*rgb[:3])
    return (_LT[p], _AT[p] - 128, _BT[p] - 128)


def lab_to_rgb(lab):
    L, A, B = lab[:3]
    fy = (L + 16) / 116
    fx, fz = fy + A / 500, fy - B / 200

    def finv(t):
        return t ** 3 if t > 0.206893 else (t - 16 / 116) / 7.787

    x, y, z = finv(fx) * 0.95047, finv(fy), finv(fz) * 1.08883
    rgb = (3.2406 * x - 1.5372 * y - 0.4986 * z, -0.9689 * x + 1.8758 * y + 0.0415 * z,
           0.0557 * x - 0.2040 * y + 1.0570 * z)

    def enc(c):
        c = max(0.0, min(1.0, c))
        return int(round(255 * (12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055)))

    return tuple(enc(c) for c in rgb)


def rgb_to_grayscale(rgb):
    return _GRAY[rgb_to_rgb565(*rgb[:3])]


def grayscale_to_rgb(g):
    return (int(g), int(g), int(g))


# ---- Thresholds -------------------------------------------------------------------------
_TABLES = {}


def _norm_threshold(t, fmt):
    """(lo, hi) per channel; missing values are the full range, swapped ends fixed."""
    t = list(t)
    if fmt == GRAYSCALE:
        full = [0, 255]
    else:
        full = [0, 100, -128, 127, -128, 127]
    vals = [int(v) for v in t[:len(full)]] + full[len(t):]
    out = []
    for i in range(0, len(full), 2):
        lo, hi = vals[i], vals[i + 1]
        out.append((min(lo, hi), max(lo, hi)))
    return tuple(out)


def _table(t, fmt, invert=False):
    """bytes: 1 for the pixel values inside threshold t (65536 entries for RGB565, 256 gray)."""
    key = (_norm_threshold(t, fmt), fmt, bool(invert))
    tb = _TABLES.get(key)
    if tb is not None:
        return tb
    rng = key[0]
    if fmt == GRAYSCALE:
        (lo, hi), = rng
        tb = bytes((1 if lo <= v <= hi else 0) ^ invert for v in range(256))
    else:
        (l0, l1), (a0, a1), (b0, b1) = rng
        lok = bytes(1 if l0 <= v <= l1 else 0 for v in range(256))
        aok = bytes(1 if a0 <= v - 128 <= a1 else 0 for v in range(256))
        bok = bytes(1 if b0 <= v - 128 <= b1 else 0 for v in range(256))
        lm, am, bm = _LT.translate(lok), _AT.translate(aok), _BT.translate(bok)
        ok = (int.from_bytes(lm, "little") & int.from_bytes(am, "little") & int.from_bytes(bm, "little"))
        tb = ok.to_bytes(65536, "little")
        if invert:
            tb = tb.translate(bytes([1, 0]) + bytes(254))
    if len(_TABLES) > 256:
        _TABLES.clear()
    _TABLES[key] = tb
    return tb


def _bitmask(px, fmt, tb):
    """bytes of 0/1, one per pixel."""
    if fmt == GRAYSCALE:
        return bytes(px).translate(tb)
    return bytes(map(tb.__getitem__, px))


def _union_mask(img, thresholds, invert):
    m = None
    for t in thresholds:
        tm = int.from_bytes(_bitmask(img._px, img._fmt, _table(t, img._fmt)), "little")
        m = tm if m is None else m | tm
    n = img._w * img._h
    out = (m if m is not None else 0).to_bytes(n, "little")
    if invert:
        out = out.translate(bytes([1, 0]) + bytes(254))
    return out


def _roi(img, roi):
    if roi is None:
        return 0, 0, img._w, img._h
    x, y, w, h = (int(v) for v in roi[:4])
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(img._w, x + w), min(img._h, y + h)
    if x1 <= x0 or y1 <= y0:
        raise ValueError("ROI fuori dall'immagine")
    return x0, y0, x1 - x0, y1 - y0


_RUN = re.compile(rb"\x01+")


def _runs(mask, w, x0, y0, rw, rh):
    """[(y, [(a, b), ...])] horizontal runs of 1s, columns a..b-1, inside the roi."""
    out = []
    finditer = _RUN.finditer
    for y in range(y0, y0 + rh):
        base = y * w
        row = [(m.start() - base, m.end() - base) for m in finditer(mask, base + x0, base + x0 + rw)]
        out.append((y, row))
    return out


def _sum_sq(a, b):
    """sum of k^2 for k in a..b-1."""
    def s(n):
        return (n - 1) * n * (2 * n - 1) // 6
    return s(b) - s(a)


# ---- Result objects ----------------------------------------------------------------------
class Blob:
    """One connected group of pixels inside a threshold (OpenMV image.blob)."""

    def __init__(self, n, sx, sy, sxx, syy, sxy, rect, runs, code, count=1):
        self._n, self._sx, self._sy, self._sxx, self._syy, self._sxy = n, sx, sy, sxx, syy, sxy
        self._rect = rect
        self._runs = runs  # [(y, a, b)]
        self._code, self._count = code, count
        self._perim = None

    # Position and size.
    def rect(self):
        return self._rect

    def x(self):
        return self._rect[0]

    def y(self):
        return self._rect[1]

    def w(self):
        return self._rect[2]

    def h(self):
        return self._rect[3]

    def pixels(self):
        return self._n

    def cxf(self):
        return self._sx / self._n

    def cyf(self):
        return self._sy / self._n

    def cx(self):
        return int(round(self.cxf()))

    def cy(self):
        return int(round(self.cyf()))

    def _cov(self):
        n, cx, cy = self._n, self.cxf(), self.cyf()
        return self._sxx / n - cx * cx, self._sxy / n - cx * cy, self._syy / n - cy * cy

    def rotation(self):
        a, b, c = self._cov()
        r = 0.5 * math.atan2(2 * b, a - c)
        return r % math.pi

    rotation_rad = rotation

    def rotation_deg(self):
        return math.degrees(self.rotation())

    def code(self):
        return self._code

    def count(self):
        return self._count

    def area(self):
        return self._rect[2] * self._rect[3]

    def density(self):
        return self._n / max(1, self.area())

    extent = density

    def _eigen(self):
        a, b, c = self._cov()
        t = (a + c) / 2
        d = math.sqrt(max(0.0, ((a - c) / 2) ** 2 + b * b))
        return t + d, max(0.0, t - d)

    def roundness(self):
        big, small = self._eigen()
        return 1.0 if big <= 0 else math.sqrt(small / big)

    def elongation(self):
        return 1 - self.roundness()

    def perimeter(self):
        if self._perim is None:
            rows = {}
            for y, a, b in self._runs:
                rows.setdefault(y, []).append((a, b))
            p = 0
            for y, rr in rows.items():
                for a, b in rr:
                    edge = set()
                    if b - a <= 2:
                        edge.update(range(a, b))
                    else:
                        edge.update((a, b - 1))
                    for ny in (y - 1, y + 1):
                        covered = rows.get(ny, ())
                        for x in range(a, b):
                            if x in edge:
                                continue
                            if not any(c0 <= x < c1 for c0, c1 in covered):
                                edge.add(x)
                    p += len(edge)
            self._perim = p
        return self._perim

    def compactness(self):
        p = max(1, self.perimeter())
        return min(1.0, 4 * math.pi * self._n / (p * p))

    def _hull(self):
        pts = set()
        for y, a, b in self._runs:
            for x in (a, b):
                pts.add((x, y))
                pts.add((x, y + 1))
        pts = sorted(pts)
        if len(pts) <= 2:
            return pts

        def cross(o, a, b):
            return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
        lower, upper = [], []
        for p in pts:
            while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
                lower.pop()
            lower.append(p)
        for p in reversed(pts):
            while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
                upper.pop()
            upper.append(p)
        return lower[:-1] + upper[:-1]

    def solidity(self):
        h = self._hull()
        area = 0.0
        for i in range(len(h)):
            x1, y1 = h[i]
            x2, y2 = h[(i + 1) % len(h)]
            area += x1 * y2 - x2 * y1
        return min(1.0, self._n / max(1.0, abs(area) / 2))

    def convexity(self):
        h = self._hull()
        hp = sum(math.hypot(h[i][0] - h[i - 1][0], h[i][1] - h[i - 1][1]) for i in range(len(h)))
        return min(1.0, hp / max(1, self.perimeter()))

    def x_hist_bins(self):
        x0, _, w, _ = self._rect
        bins = [0] * w
        for _, a, b in self._runs:
            for x in range(a, b):
                bins[x - x0] += 1
        return bins

    def y_hist_bins(self):
        _, y0, _, h = self._rect
        bins = [0] * h
        for y, a, b in self._runs:
            bins[y - y0] += b - a
        return bins

    def _axis(self, major):
        big, small = self._eigen()
        ang = self.rotation() + (0 if major else math.pi / 2)
        half = 2 * math.sqrt(big if major else small)
        cx, cy = self.cxf(), self.cyf()
        dx, dy = half * math.cos(ang), half * math.sin(ang)
        return (int(round(cx - dx)), int(round(cy - dy)), int(round(cx + dx)), int(round(cy + dy)))

    def major_axis_line(self):
        return self._axis(True)

    def minor_axis_line(self):
        return self._axis(False)

    def enclosing_circle(self):
        cx, cy = self.cxf(), self.cyf()
        r = max(math.hypot(x - cx, y - cy) for x, y in self._hull()) if self._runs else 0
        return (int(round(cx)), int(round(cy)), int(math.ceil(r)))

    def enclosed_ellipse(self):
        big, small = self._eigen()
        return (self.cx(), self.cy(), int(round(2 * math.sqrt(big))), int(round(2 * math.sqrt(small))),
                int(round(self.rotation_deg())))

    def min_corners(self):
        ang = self.rotation()
        c, s = math.cos(ang), math.sin(ang)
        h = self._hull() or [(self.cx(), self.cy())]
        u = [x * c + y * s for x, y in h]
        v = [-x * s + y * c for x, y in h]
        corners = []
        for uu, vv in ((min(u), min(v)), (max(u), min(v)), (max(u), max(v)), (min(u), max(v))):
            corners.append((int(round(uu * c - vv * s)), int(round(uu * s + vv * c))))
        return corners

    corners = min_corners

    def __getitem__(self, i):
        return (self._rect[0], self._rect[1], self._rect[2], self._rect[3], self._n, self.cx(), self.cy(),
                self.rotation(), self._code, self._count)[i]

    def __len__(self):
        return 10

    def __repr__(self):
        return ('{"x":%d, "y":%d, "w":%d, "h":%d, "pixels":%d, "cx":%d, "cy":%d, "rotation":%f, "code":%d, '
                '"count":%d}' % (self[0], self[1], self[2], self[3], self._n, self.cx(), self.cy(),
                                 self.rotation(), self._code, self._count))


def _merge_blobs(a, b):
    x0 = min(a._rect[0], b._rect[0])
    y0 = min(a._rect[1], b._rect[1])
    x1 = max(a._rect[0] + a._rect[2], b._rect[0] + b._rect[2])
    y1 = max(a._rect[1] + a._rect[3], b._rect[1] + b._rect[3])
    return Blob(a._n + b._n, a._sx + b._sx, a._sy + b._sy, a._sxx + b._sxx, a._syy + b._syy, a._sxy + b._sxy,
                (x0, y0, x1 - x0, y1 - y0), a._runs + b._runs, a._code | b._code, a._count + b._count)


class Line:
    def __init__(self, x1, y1, x2, y2, magnitude=0, theta=0, rho=0):
        self._v = (int(round(x1)), int(round(y1)), int(round(x2)), int(round(y2)))
        self._mag, self._theta, self._rho = magnitude, theta, rho

    def line(self):
        return self._v

    def x1(self):
        return self._v[0]

    def y1(self):
        return self._v[1]

    def x2(self):
        return self._v[2]

    def y2(self):
        return self._v[3]

    def length(self):
        return int(round(math.hypot(self._v[2] - self._v[0], self._v[3] - self._v[1])))

    def magnitude(self):
        return self._mag

    def theta(self):
        return self._theta

    def rho(self):
        return self._rho

    def __getitem__(self, i):
        return (self._v + (self.length(), self._mag, self._theta, self._rho))[i]

    def __repr__(self):
        return '{"x1":%d, "y1":%d, "x2":%d, "y2":%d, "length":%d, "magnitude":%d, "theta":%d, "rho":%d}' % (
            self._v + (self.length(), self._mag, self._theta, self._rho))


def _hist_stats(counts, offset=0):
    """mean, median, mode, stdev, min, max, lq, uq of a histogram (value = index + offset)."""
    total = sum(counts)
    if total == 0:
        return (0,) * 8
    mean = sum(i * c for i, c in enumerate(counts)) / total
    var = sum(c * (i - mean) ** 2 for i, c in enumerate(counts)) / total
    nz = [i for i, c in enumerate(counts) if c]

    def pct(p):
        target, acc = p * total, 0
        for i, c in enumerate(counts):
            acc += c
            if acc >= target and c:
                return i
        return nz[-1]
    mode = max(range(len(counts)), key=lambda i: counts[i])
    return (int(round(mean)) + offset, pct(0.5) + offset, mode + offset, int(round(math.sqrt(var))),
            nz[0] + offset, nz[-1] + offset, pct(0.25) + offset, pct(0.75) + offset)


class Statistics:
    _NAMES = ("mean", "median", "mode", "stdev", "min", "max", "lq", "uq")

    def __init__(self, channels):
        self._ch = channels  # [8-tuple] gray, or L, A, B

    def __getattr__(self, name):
        prefix, _, what = name.partition("_")
        if not what:
            prefix, what = "", name
        idx = {"": 0, "l": 0, "a": 1, "b": 2}.get(prefix)
        if idx is None or what not in self._NAMES or idx >= len(self._ch):
            raise AttributeError(name)
        value = self._ch[idx][self._NAMES.index(what)]
        return lambda: value

    def __getitem__(self, i):
        return [v for ch in self._ch for v in ch][i]

    def __repr__(self):
        return "<statistics %r>" % (self._ch,)


class _Value:
    def __init__(self, values):
        self._v = values

    def value(self):
        return self._v[0]

    def l_value(self):
        return self._v[0]

    def a_value(self):
        return self._v[1]

    def b_value(self):
        return self._v[2]

    def __getitem__(self, i):
        return self._v[i]


class Histogram:
    def __init__(self, channels, offsets, raw):
        self._bins = channels  # normalised lists per channel
        self._offsets = offsets  # value of bin 0 per channel
        self._spans = [r[1] for r in raw]  # value span per channel
        self._raw = [r[0] for r in raw]  # raw counts per value

    def bins(self):
        return self._bins[0]

    def l_bins(self):
        return self._bins[0]

    def a_bins(self):
        return self._bins[1]

    def b_bins(self):
        return self._bins[2]

    def get_percentile(self, p):
        out = []
        for raw, off in zip(self._raw, self._offsets):
            total, acc, v = sum(raw), 0, 0
            for i, c in enumerate(raw):
                acc += c
                if total and acc >= p * total:
                    v = i
                    break
            out.append(v + off)
        return _Value(out)

    def get_threshold(self):
        """Otsu's threshold per channel."""
        out = []
        for raw, off in zip(self._raw, self._offsets):
            total = sum(raw)
            sum_all = sum(i * c for i, c in enumerate(raw))
            best, best_t, wb, sb = -1.0, 0, 0, 0.0
            for t, c in enumerate(raw):
                wb += c
                if wb == 0:
                    continue
                wf = total - wb
                if wf == 0:
                    break
                sb += t * c
                mb, mf = sb / wb, (sum_all - sb) / wf
                between = wb * wf * (mb - mf) ** 2
                if between > best:
                    best, best_t = between, t
            out.append(best_t + off)
        return _Value(out)

    def get_statistics(self):
        return Statistics([_hist_stats(raw, off) for raw, off in zip(self._raw, self._offsets)])


def _rebin(raw, bins):
    n = len(raw)
    bins = max(1, min(n, int(bins)))
    out = [0.0] * bins
    total = float(sum(raw)) or 1.0
    for i, c in enumerate(raw):
        out[i * bins // n] += c / total
    return out


# ---- Bitmap font for draw_string (5x7, column bytes, bit 0 at the top) -------------------
_FONT = bytes.fromhex(
    "0000000000" "00005f0000" "0007000700" "147f147f14" "242a7f2a12" "2313086462" "3649562050" "0008070300"
    "001c224100" "0041221c00" "2a1c7f1c2a" "08083e0808" "0080703000" "0808080808" "0000606000" "2010080402"
    "3e5149453e" "00427f4000" "7249494946" "2141494d33" "1814127f10" "2745454539" "3c4a494931" "4121110907"
    "3649494936" "464949291e" "0000140000" "0040340000" "0008142241" "1414141414" "0041221408" "0201590906"
    "3e415d594e" "7c1211127c" "7f49494936" "3e41414122" "7f4141413e" "7f49494941" "7f09090901" "3e41415173"
    "7f0808087f" "00417f4100" "2040413f01" "7f08142241" "7f40404040" "7f021c027f" "7f0408107f" "3e4141413e"
    "7f09090906" "3e4151215e" "7f09192946" "2649494932" "03017f0103" "3f4040403f" "1f2040201f" "3f4038403f"
    "6314081463" "0304780403" "61594d4943" "007f414141" "0204081020" "004141417f" "0402010204" "4040404040"
    "0003070800" "2054547840" "7f28444438" "3844444428" "384444287f" "3854545418" "00087e0902" "18a4a49c78"
    "7f08040478" "00447d4000" "2040403d00" "7f10284400" "00417f4000" "7c04780478" "7c08040478" "3844444438"
    "fc18242418" "18242418fc" "7c08040408" "4854545424" "04043f4424" "3c4040207c" "1c2040201c" "3c4030403c"
    "4428102844" "4c9090907c" "4464544c44" "0008364100" "0000770000" "0041360800" "0201020402")


# ---- Image -------------------------------------------------------------------------------
class Image:
    """An image: Image(path), Image(w, h, format) or the result of sensor.snapshot()."""

    def __init__(self, arg=None, height=None, fmt=RGB565, copy_to_fb=False, buffer=None):
        if isinstance(arg, str):
            w, h, fmt, px = _load(arg)
        elif isinstance(arg, int) and height is not None:
            w, h = int(arg), int(height)
            px = bytearray(w * h) if fmt == GRAYSCALE else array("H", bytes(2 * w * h))
            if buffer is not None:
                px = bytearray(buffer[:w * h]) if fmt == GRAYSCALE else array("H", bytes(buffer[:2 * w * h]))
        else:
            raise ValueError("Image(path) oppure Image(width, height, format)")
        if fmt not in (GRAYSCALE, RGB565):
            raise ValueError("formato non simulato: usa sensor.RGB565 o sensor.GRAYSCALE")
        self._w, self._h, self._fmt, self._px = w, h, fmt, px

    @classmethod
    def _wrap(cls, w, h, fmt, px):
        img = cls.__new__(cls)
        img._w, img._h, img._fmt, img._px = w, h, fmt, px
        return img

    # Information.
    def width(self):
        return self._w

    def height(self):
        return self._h

    def format(self):
        return self._fmt

    def size(self):
        return len(self._px) * (1 if self._fmt == GRAYSCALE else 2)

    def bytearray(self):
        return bytearray(self._px) if self._fmt == GRAYSCALE else bytearray(self._px.tobytes())

    def is_grayscale(self):
        return self._fmt == GRAYSCALE

    def is_rgb565(self):
        return self._fmt == RGB565

    def __repr__(self):
        return '{"w":%d, "h":%d, "type":"%s", "size":%d}' % (
            self._w, self._h, "grayscale" if self._fmt == GRAYSCALE else "rgb565", self.size())

    # Pixels.
    def _color(self, color):
        if color is None:
            color = (255, 255, 255)
        if self._fmt == GRAYSCALE:
            return rgb_to_grayscale(color) if isinstance(color, (tuple, list)) else int(color) & 255
        return rgb_to_rgb565(*color) if isinstance(color, (tuple, list)) else int(color) & 0xFFFF

    def get_pixel(self, x, y, rgbtuple=True):
        _cost("pixel", 1)
        x, y = int(x), int(y)
        if not (0 <= x < self._w and 0 <= y < self._h):
            return None
        p = self._px[y * self._w + x]
        if self._fmt == GRAYSCALE:
            return p
        return (_R8[p], _G8[p], _B8[p]) if rgbtuple else p

    def set_pixel(self, x, y, color):
        _cost("pixel", 1)
        x, y = int(x), int(y)
        if 0 <= x < self._w and 0 <= y < self._h:
            self._px[y * self._w + x] = self._color(color)
        return self

    def __getitem__(self, i):
        return self._px[i]

    def __setitem__(self, i, v):
        self._px[i] = v

    def __len__(self):
        return self._w * self._h

    # Copies and conversions.
    def copy(self, roi=None, x_scale=1.0, y_scale=1.0, copy_to_fb=False, hint=0):
        x0, y0, rw, rh = _roi(self, roi)
        nw, nh = max(1, int(rw * x_scale)), max(1, int(rh * y_scale))
        _cost("copy", nw * nh)
        if (x0, y0, rw, rh) == (0, 0, self._w, self._h) and (nw, nh) == (rw, rh):
            px = bytearray(self._px) if self._fmt == GRAYSCALE else array("H", self._px)
            return Image._wrap(nw, nh, self._fmt, px)
        cols = [x0 + min(rw - 1, int(i * rw / nw)) for i in range(nw)]
        idx = [(y0 + min(rh - 1, int(j * rh / nh))) * self._w + c for j in range(nh) for c in cols]
        vals = operator.itemgetter(*idx)(self._px) if len(idx) > 1 else (self._px[idx[0]],)
        px = bytearray(vals) if self._fmt == GRAYSCALE else array("H", vals)
        return Image._wrap(nw, nh, self._fmt, px)

    def crop(self, roi=None, x_scale=1.0, y_scale=1.0, copy=False, hint=0):
        out = self.copy(roi, x_scale, y_scale)
        if copy:
            return out
        self._w, self._h, self._px = out._w, out._h, out._px
        return self

    def scale(self, x_scale=1.0, y_scale=1.0, roi=None, copy=False, hint=0):
        return self.crop(roi, x_scale, y_scale, copy)

    def to_grayscale(self, copy=False):
        _cost("copy", self._w * self._h)
        if self._fmt == GRAYSCALE:
            px = bytearray(self._px)
        else:
            px = bytearray(map(_GRAY.__getitem__, self._px))
        if copy:
            return Image._wrap(self._w, self._h, GRAYSCALE, px)
        self._fmt, self._px = GRAYSCALE, px
        return self

    def to_rgb565(self, copy=False):
        _cost("copy", self._w * self._h)
        px = array("H", self._px) if self._fmt == RGB565 else array("H", map(_GRAY565.__getitem__, self._px))
        if copy:
            return Image._wrap(self._w, self._h, RGB565, px)
        self._fmt, self._px = RGB565, px
        return self

    def compress(self, quality=50):
        return self

    def compressed(self, quality=50):
        return self.copy()

    def compress_for_ide(self, quality=50):
        return self

    def save(self, path, roi=None, quality=50):
        img = self if roi is None else self.copy(roi)
        _save(img, path)
        return self

    def clear(self, mask=None):
        _cost("mask", self._w * self._h)
        if self._fmt == GRAYSCALE:
            self._px[:] = bytes(len(self._px))
        else:
            self._px = array("H", bytes(2 * len(self._px)))
        return self

    # Thresholds.
    def binary(self, thresholds, invert=False, zero=False, mask=None, to_bitmap=False, copy=False):
        img = self.copy() if copy else self
        n = img._w * img._h
        _cost("binary", n * max(1, len(thresholds)))
        m = _union_mask(img, thresholds, invert)
        if mask is not None:
            m = (int.from_bytes(m, "little") & int.from_bytes(_nonzero(mask), "little")).to_bytes(n, "little")
        if zero:
            keep = m.translate(bytes([1, 0]) + bytes(254))
            if img._fmt == GRAYSCALE:
                img._px = bytearray((int.from_bytes(img._px, "little") & int.from_bytes(keep.translate(bytes([0, 255]) + bytes(254)), "little")).to_bytes(n, "little"))
            else:
                img._px = array("H", (v if k else 0 for v, k in zip(img._px, keep)))
        else:
            if img._fmt == GRAYSCALE:
                img._px = bytearray(m.translate(bytes([0, 255]) + bytes(254)))
            else:
                img._px = array("H", map((0, 0xFFFF).__getitem__, m))
        return img

    def invert(self):
        _cost("binary", self._w * self._h)
        if self._fmt == GRAYSCALE:
            self._px = bytearray(bytes(self._px).translate(bytes(range(255, -1, -1))))
        else:
            self._px = array("H", (0xFFFF ^ v for v in self._px))
        return self

    def find_blobs(self, thresholds, invert=False, roi=None, x_stride=2, y_stride=1, area_threshold=10,
                   pixels_threshold=10, merge=False, margin=0, threshold_cb=None, merge_cb=None,
                   x_hist_bins_max=0, y_hist_bins_max=0):
        x0, y0, rw, rh = _roi(self, roi)
        x_stride, y_stride = max(1, int(x_stride)), max(1, int(y_stride))
        _cost("find_blobs", rw * rh * max(1, len(thresholds)))
        blobs = []
        for ti, t in enumerate(thresholds):
            tb = _table(t, self._fmt, invert)
            mask = _bitmask(self._px, self._fmt, tb)
            found = self._components(mask, x0, y0, rw, rh, x_stride, y_stride, 1 << ti)
            for b in found:
                if b.area() < area_threshold or b._n < pixels_threshold:
                    continue
                if threshold_cb is not None and not threshold_cb(b):
                    continue
                blobs.append(b)
        if merge:
            changed = True
            while changed:
                changed = False
                out = []
                while blobs:
                    a = blobs.pop(0)
                    i = 0
                    while i < len(blobs):
                        b = blobs[i]
                        ax, ay, aw, ah = a._rect
                        bx, by, bw, bh = b._rect
                        if (ax - margin < bx + bw and bx - margin < ax + aw and ay - margin < by + bh
                                and by - margin < ay + ah) and (merge_cb is None or merge_cb(a, b)):
                            a = _merge_blobs(a, blobs.pop(i))
                            changed = True
                        else:
                            i += 1
                    out.append(a)
                blobs = out
        _cost("blobs", len(blobs))
        return blobs

    def _components(self, mask, x0, y0, rw, rh, xs, ys, code):
        w = self._w
        parent = []

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        runs_all = []  # (y, a, b, id)
        prev = []
        for y, row in _runs(mask, w, x0, y0, rw, rh):
            cur = []
            j = 0
            for a, b in row:
                rid = len(parent)
                parent.append(rid)
                while j < len(prev) and prev[j][1] <= a:
                    j += 1
                k = j
                while k < len(prev) and prev[k][0] < b:
                    ra, rb_ = find(prev[k][2]), find(rid)
                    if ra != rb_:
                        parent[max(ra, rb_)] = min(ra, rb_)
                    k += 1
                cur.append((a, b, rid))
                runs_all.append((y, a, b, rid))
            prev = cur
        groups = {}
        for y, a, b, rid in runs_all:
            groups.setdefault(find(rid), []).append((y, a, b))
        blobs = []
        for root in sorted(groups):
            runs = groups[root]
            seeded = False
            for y, a, b in runs:
                if (y - y0) % ys:
                    continue
                first = a + (-(a - x0)) % xs
                if first < b:
                    seeded = True
                    break
            if not seeded:
                continue
            n = sx = sy = sxx = syy = sxy = 0
            minx = miny = 1 << 30
            maxx = maxy = -1
            for y, a, b in runs:
                c = b - a
                s1 = c * (a + b - 1) // 2
                n += c
                sx += s1
                sy += c * y
                sxx += _sum_sq(a, b)
                syy += c * y * y
                sxy += s1 * y
                minx = min(minx, a)
                maxx = max(maxx, b)
                miny = min(miny, y)
                maxy = max(maxy, y)
            blobs.append(Blob(n, sx, sy, sxx, syy, sxy, (minx, miny, maxx - minx, maxy - miny + 1), runs, code))
        return blobs

    def get_regression(self, thresholds, invert=False, roi=None, x_stride=2, y_stride=1, area_threshold=10,
                       pixels_threshold=10, robust=False):
        x0, y0, rw, rh = _roi(self, roi)
        _cost("regression", rw * rh)
        mask = _union_mask(self, thresholds, invert)
        n = sx = sy = sxx = syy = sxy = 0
        minx = miny = 1 << 30
        maxx = maxy = -1
        for y, row in _runs(mask, self._w, x0, y0, rw, rh):
            if (y - y0) % max(1, int(y_stride)):
                continue
            for a, b in row:
                c = b - a
                s1 = c * (a + b - 1) // 2
                n += c
                sx += s1
                sy += c * y
                sxx += _sum_sq(a, b)
                syy += c * y * y
                sxy += s1 * y
                minx, maxx, miny, maxy = min(minx, a), max(maxx, b - 1), min(miny, y), max(maxy, y)
        if n < max(1, pixels_threshold) or (maxx - minx + 1) * (maxy - miny + 1) < area_threshold:
            return None
        mx, my = sx / n, sy / n
        a, b, c = sxx / n - mx * mx, sxy / n - mx * my, syy / n - my * my
        ang = 0.5 * math.atan2(2 * b, a - c)  # direction of the line
        dx, dy = math.cos(ang), math.sin(ang)
        # Ends: the extent of the pixels along the line, clipped to the roi.
        half = 2 * math.sqrt(max(0.0, (a + c) / 2 + math.sqrt(((a - c) / 2) ** 2 + b * b)))
        x1, y1, x2, y2 = mx - dx * half, my - dy * half, mx + dx * half, my + dy * half
        x1, x2 = (max(x0, min(x0 + rw - 1, v)) for v in (x1, x2))
        y1, y2 = (max(y0, min(y0 + rh - 1, v)) for v in (y1, y2))
        big = (a + c) / 2 + math.sqrt(((a - c) / 2) ** 2 + b * b)
        small = max(0.0, (a + c) - big)
        magnitude = int(round(255 * (1 - math.sqrt(small / big)))) if big > 0 else 0
        theta = int(round(math.degrees(ang + math.pi / 2))) % 180
        rho = int(round(mx * math.cos(math.radians(theta)) + my * math.sin(math.radians(theta))))
        return Line(x1, y1, x2, y2, magnitude, theta, rho)

    def _values(self, roi, thresholds, invert):
        """Pixel values (RGB565 or gray) inside roi and, if given, the thresholds."""
        x0, y0, rw, rh = _roi(self, roi)
        w = self._w
        if thresholds:
            mask = _union_mask(self, thresholds, invert)
        vals = []
        for y in range(y0, y0 + rh):
            row = self._px[y * w + x0:y * w + x0 + rw]
            if thresholds:
                mrow = mask[y * w + x0:y * w + x0 + rw]
                row = [v for v, m in zip(row, mrow) if m]
            vals.extend(row)
        return vals, rw * rh

    def get_statistics(self, thresholds=None, invert=False, roi=None, bins=None, l_bins=None, a_bins=None,
                       b_bins=None, difference=None):
        vals, area = self._values(roi, thresholds, invert)
        _cost("statistics", area)
        cnt = Counter(vals)
        if self._fmt == GRAYSCALE:
            h = [0] * 256
            for v, c in cnt.items():
                h[v] += c
            return Statistics([_hist_stats(h)])
        hl, ha, hb = [0] * 101, [0] * 256, [0] * 256
        for v, c in cnt.items():
            hl[_LT[v]] += c
            ha[_AT[v]] += c
            hb[_BT[v]] += c
        return Statistics([_hist_stats(hl), _hist_stats(ha, -128), _hist_stats(hb, -128)])

    def get_histogram(self, thresholds=None, invert=False, roi=None, bins=None, l_bins=None, a_bins=None,
                      b_bins=None, difference=None):
        vals, area = self._values(roi, thresholds, invert)
        _cost("statistics", area)
        cnt = Counter(vals)
        if self._fmt == GRAYSCALE:
            h = [0] * 256
            for v, c in cnt.items():
                h[v] += c
            return Histogram([_rebin(h, bins or 256)], [0], [(h, 256)])
        hl, ha, hb = [0] * 101, [0] * 256, [0] * 256
        for v, c in cnt.items():
            hl[_LT[v]] += c
            ha[_AT[v]] += c
            hb[_BT[v]] += c
        return Histogram([_rebin(hl, l_bins or bins or 101), _rebin(ha, a_bins or bins or 256),
                          _rebin(hb, b_bins or bins or 256)], [0, -128, -128], [(hl, 101), (ha, 256), (hb, 256)])

    get_hist = get_histogram
    get_stats = get_statistics

    # Remaps (polar, lens correction): cached index tables.
    _maps = {}

    def _remap(self, key, build):
        idx = Image._maps.get(key)
        if idx is None:
            idx = build()
            if len(Image._maps) > 32:
                Image._maps.clear()
            Image._maps[key] = idx
        n = self._w * self._h
        _cost("remap", n)
        src = self._px
        zero = len(src)
        ext = (bytes(src) + b"\x00") if self._fmt == GRAYSCALE else array("H", src) + array("H", [0])
        vals = operator.itemgetter(*idx)(ext)
        self._px = bytearray(vals) if self._fmt == GRAYSCALE else array("H", vals)
        del zero
        return self

    def _polar(self, log, reverse):
        w, h = self._w, self._h

        def build():
            cx, cy = w / 2, h / 2
            rmax = math.hypot(cx, cy)
            out = []
            missing = w * h
            if not reverse:
                for y in range(h):
                    th = y * 2 * math.pi / h
                    c, s = math.cos(th), math.sin(th)
                    for x in range(w):
                        r = math.exp(x * math.log(rmax) / w) if log else x * rmax / w
                        sx, sy = int(cx + r * c), int(cy + r * s)
                        out.append(sy * w + sx if 0 <= sx < w and 0 <= sy < h else missing)
            else:
                for y in range(h):
                    for x in range(w):
                        dx, dy = x - cx, y - cy
                        r = math.hypot(dx, dy)
                        th = math.atan2(dy, dx) % (2 * math.pi)
                        px = (math.log(r) * w / math.log(rmax) if r > 1 else 0) if log else r * w / rmax
                        py = th * h / (2 * math.pi)
                        sx, sy = int(px), int(py) % h
                        out.append(sy * w + sx if 0 <= sx < w else missing)
            return out
        return self._remap(("log" if log else "lin", reverse, w, h), build)

    def linpolar(self, reverse=False):
        return self._polar(False, reverse)

    def logpolar(self, reverse=False):
        return self._polar(True, reverse)

    def lens_corr(self, strength=1.8, zoom=1.0, x_corr=0.0, y_corr=0.0):
        w, h = self._w, self._h

        def build():
            cx, cy = w / 2 + x_corr * w, h / 2 + y_corr * h
            half = math.hypot(w, h) / 2
            out, missing = [], w * h
            for y in range(h):
                for x in range(w):
                    dx, dy = (x - w / 2) / zoom, (y - h / 2) / zoom
                    r = math.hypot(dx, dy) / half
                    k = 1 + strength * 0.1 * r * r if strength else 1
                    # firmware: undistort by r' = r * (1 + k r^2) style approximation
                    sx, sy = int(cx + dx / k), int(cy + dy / k)
                    out.append(sy * w + sx if 0 <= sx < w and 0 <= sy < h else missing)
            return out
        return self._remap(("lens", w, h, round(strength, 4), round(zoom, 4), round(x_corr, 4), round(y_corr, 4)),
                           build)

    # Masks.
    def _mask_keep(self, inside):
        """Zeroes the pixels where `inside` (one byte per pixel, 0 or 1) is 0."""
        n = self._w * self._h
        _cost("mask", n)
        # AND with a mask of whole bytes, on big integers: as fast as C.
        if self._fmt == GRAYSCALE:
            keep = inside.translate(bytes([0, 255]) + bytes(254))
            self._px = bytearray((int.from_bytes(self._px, "little") & int.from_bytes(keep, "little"))
                                 .to_bytes(n, "little"))
        else:
            keep = Image._maps.get(("keep16", inside))
            if keep is None:
                keep = Image._maps[("keep16", inside)] = int.from_bytes(
                    bytes(inside).translate(bytes([0, 255]) + bytes(254)).replace(b"\xff", b"\xff\xff")
                    .replace(b"\x00", b"\x00\x00"), "little")
            raw = self._px.tobytes()
            px = array("H")
            px.frombytes((int.from_bytes(raw, "little") & keep).to_bytes(len(raw), "little"))
            self._px = px
        return self

    def mask_circle(self, x=None, y=None, radius=None):
        w, h = self._w, self._h
        if isinstance(x, (tuple, list)):
            x, y, radius = x[:3]
        x = w // 2 if x is None else int(x)
        y = h // 2 if y is None else int(y)
        radius = min(w, h) // 2 if radius is None else int(radius)
        key = ("circle", w, h, x, y, radius)
        inside = Image._maps.get(key)
        if inside is None:
            r2 = radius * radius
            inside = bytes(1 if (i % w - x) ** 2 + (i // w - y) ** 2 <= r2 else 0 for i in range(w * h))
            Image._maps[key] = inside
        return self._mask_keep(inside)

    def mask_rectangle(self, x=None, y=None, w=None, h=None):
        if isinstance(x, (tuple, list)):
            x, y, w, h = x[:4]
        W, H = self._w, self._h
        x = W // 4 if x is None else int(x)
        y = H // 4 if y is None else int(y)
        w = W // 2 if w is None else int(w)
        h = H // 2 if h is None else int(h)
        inside = bytes(1 if x <= i % W < x + w and y <= i // W < y + h else 0 for i in range(W * H))
        return self._mask_keep(inside)

    def mask_ellipse(self, x=None, y=None, radius_x=None, radius_y=None, rotation_angle_in_degrees=0):
        W, H = self._w, self._h
        x = W // 2 if x is None else int(x)
        y = H // 2 if y is None else int(y)
        rx = W // 2 if radius_x is None else max(1, int(radius_x))
        ry = H // 2 if radius_y is None else max(1, int(radius_y))
        a = math.radians(rotation_angle_in_degrees)
        c, s = math.cos(a), math.sin(a)
        inside = bytearray(W * H)
        for i in range(W * H):
            dx, dy = i % W - x, i // W - y
            u, v = dx * c + dy * s, -dx * s + dy * c
            inside[i] = 1 if (u / rx) ** 2 + (v / ry) ** 2 <= 1 else 0
        return self._mask_keep(bytes(inside))

    # Filters (simple versions, for completeness).
    def mean(self, size=1, threshold=False, offset=0, invert=False, mask=None):
        return self._box(int(size))

    def gaussian(self, size=1, unsharp=False, mul=None, add=0, threshold=False, offset=0, invert=False, mask=None):
        return self._box(int(size))

    def _box(self, k):
        w, h = self._w, self._h
        _cost("filter", w * h * (2 * k + 1) ** 2)
        if self._fmt == RGB565:
            chans = [bytes(map(t.__getitem__, self._px)) for t in (_R8, _G8, _B8)]
        else:
            chans = [bytes(self._px)]
        out = []
        for ch in chans:
            o = bytearray(w * h)
            for y in range(h):
                ys = range(max(0, y - k), min(h, y + k + 1))
                for x in range(w):
                    x0, x1 = max(0, x - k), min(w, x + k + 1)
                    s = 0
                    for yy in ys:
                        s += sum(ch[yy * w + x0:yy * w + x1])
                    o[y * w + x] = s // (len(ys) * (x1 - x0))
            out.append(o)
        if self._fmt == RGB565:
            self._px = array("H", (((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3) for r, g, b in zip(*out)))
        else:
            self._px = out[0]
        return self

    # Drawing.
    def _plot(self, x, y, c):
        if 0 <= x < self._w and 0 <= y < self._h:
            self._px[y * self._w + x] = c

    def _hline(self, x0, x1, y, c):
        if not 0 <= y < self._h:
            return
        x0, x1 = max(0, x0), min(self._w - 1, x1)
        if x1 < x0:
            return
        base = y * self._w
        if self._fmt == GRAYSCALE:
            self._px[base + x0:base + x1 + 1] = bytes([c]) * (x1 - x0 + 1)
        else:
            self._px[base + x0:base + x1 + 1] = array("H", [c]) * (x1 - x0 + 1)

    def draw_line(self, x0, y0=None, x1=None, y1=None, color=None, thickness=1):
        if isinstance(x0, (tuple, list)):
            x0, y0, x1, y1 = x0[:4]
            if y0 is not None and color is None and not isinstance(y0, int):
                pass
        x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
        c = self._color(color)
        _cost("draw", max(abs(x1 - x0), abs(y1 - y0)) + 1)
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        err, t = dx + dy, max(0, int(thickness) // 2)
        while True:
            for ox in range(-t, t + 1):
                for oy in range(-t, t + 1):
                    self._plot(x0 + ox, y0 + oy, c)
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy
        return self

    def draw_rectangle(self, x, y=None, w=None, h=None, color=None, thickness=1, fill=False):
        if isinstance(x, (tuple, list)):
            x, y, w, h = x[:4]
        x, y, w, h = int(x), int(y), int(w), int(h)
        c = self._color(color)
        _cost("draw", 2 * (w + h) if not fill else w * h)
        if fill:
            for yy in range(y, y + h):
                self._hline(x, x + w - 1, yy, c)
            return self
        for k in range(max(1, int(thickness))):
            self._hline(x + k, x + w - 1 - k, y + k, c)
            self._hline(x + k, x + w - 1 - k, y + h - 1 - k, c)
            for yy in range(y + k, y + h - k):
                self._plot(x + k, yy, c)
                self._plot(x + w - 1 - k, yy, c)
        return self

    def draw_circle(self, x, y=None, radius=None, color=None, thickness=1, fill=False):
        if isinstance(x, (tuple, list)):
            x, y, radius = x[:3]
        x, y, r = int(x), int(y), int(radius)
        c = self._color(color)
        _cost("draw", int(2 * math.pi * r) + 1)
        if fill:
            for dy in range(-r, r + 1):
                dx = int(math.sqrt(max(0, r * r - dy * dy)))
                self._hline(x - dx, x + dx, y + dy, c)
            return self
        for k in range(max(1, int(thickness))):
            rr = r - k
            steps = max(8, int(2 * math.pi * rr * 1.5))
            for i in range(steps):
                a = 2 * math.pi * i / steps
                self._plot(int(round(x + rr * math.cos(a))), int(round(y + rr * math.sin(a))), c)
        return self

    def draw_ellipse(self, cx, cy, rx, ry, rotation=0, color=None, thickness=1, fill=False):
        c = self._color(color)
        a = math.radians(rotation)
        steps = max(16, int(2 * math.pi * max(rx, ry)))
        for i in range(steps):
            t = 2 * math.pi * i / steps
            u, v = rx * math.cos(t), ry * math.sin(t)
            self._plot(int(round(cx + u * math.cos(a) - v * math.sin(a))),
                       int(round(cy + u * math.sin(a) + v * math.cos(a))), c)
        return self

    def draw_cross(self, x, y=None, color=None, size=5, thickness=1):
        if isinstance(x, (tuple, list)):
            x, y = x[:2]
        x, y = int(x), int(y)
        self.draw_line(x - size, y, x + size, y, color, thickness)
        return self.draw_line(x, y - size, x, y + size, color, thickness)

    def draw_arrow(self, x0, y0, x1, y1, color=None, size=10, thickness=1):
        self.draw_line(x0, y0, x1, y1, color, thickness)
        a = math.atan2(y1 - y0, x1 - x0)
        for s in (2.6, -2.6):
            self.draw_line(x1, y1, int(x1 + size * math.cos(a + s)), int(y1 + size * math.sin(a + s)), color, thickness)
        return self

    def draw_string(self, x, y, text, color=None, scale=1, x_spacing=0, y_spacing=0, mono_space=True,
                    char_rotation=0, char_hmirror=False, char_vflip=False, string_rotation=0, string_hmirror=False,
                    string_vflip=False):
        c = self._color(color)
        s = max(1, int(round(scale)))
        x0 = cx = int(x)
        cy = int(y)
        for ch in str(text):
            if ch == "\n":
                cx = x0
                cy += (10 + y_spacing) * s
                continue
            o = ord(ch) - 32
            if 0 <= o < len(_FONT) // 5:
                cols = _FONT[5 * o:5 * o + 5]
                for i, col in enumerate(cols):
                    for bit in range(8):
                        if col >> bit & 1:
                            for dx in range(s):
                                for dy in range(s):
                                    self._plot(cx + i * s + dx, cy + bit * s + dy, c)
            cx += (6 + x_spacing) * s
        _cost("draw", 30 * len(str(text)) * s * s)
        return self

    def draw_keypoints(self, *args, **kwargs):
        return self

    def draw_edges(self, corners, color=None, size=0, thickness=1, fill=False):
        for i in range(len(corners)):
            a, b = corners[i], corners[(i + 1) % len(corners)]
            self.draw_line(a[0], a[1], b[0], b[1], color, thickness)
        return self

    def draw_image(self, image, x=0, y=0, x_scale=1.0, y_scale=1.0, roi=None, rgb_channel=-1, alpha=256,
                   color_palette=None, alpha_palette=None, hint=0, mask=None):
        src = image.copy(roi, x_scale, y_scale)
        if src._fmt != self._fmt:
            src = src.to_grayscale() if self._fmt == GRAYSCALE else src.to_rgb565()
        for yy in range(src._h):
            ty = int(y) + yy
            if not 0 <= ty < self._h:
                continue
            for xx in range(src._w):
                self._plot(int(x) + xx, ty, src._px[yy * src._w + xx])
        return self

    # Not simulated (would be heavy in Python; say so clearly).
    def find_lines(self, *a, **k):
        _not_simulated("find_lines")

    def find_line_segments(self, *a, **k):
        _not_simulated("find_line_segments")

    def find_circles(self, *a, **k):
        _not_simulated("find_circles")

    def find_rects(self, *a, **k):
        _not_simulated("find_rects")

    def find_edges(self, *a, **k):
        _not_simulated("find_edges")

    def find_apriltags(self, *a, **k):
        _not_simulated("find_apriltags")

    def find_qrcodes(self, *a, **k):
        _not_simulated("find_qrcodes")

    def find_template(self, *a, **k):
        _not_simulated("find_template")

    def find_keypoints(self, *a, **k):
        _not_simulated("find_keypoints")


def _nonzero(img):
    if img._fmt == GRAYSCALE:
        return bytes(img._px).translate(bytes([0]) + bytes([1]) * 255)
    return bytes(1 if v else 0 for v in img._px)


# ---- Files: BMP (24 or 8 bit) and PPM/PGM -------------------------------------------------
def _load(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:2] == b"BM":
        off, = struct.unpack_from("<I", data, 10)
        w, h, planes, bpp = struct.unpack_from("<iiHH", data, 18)
        comp, = struct.unpack_from("<I", data, 30)
        if comp not in (0, 3) or bpp not in (8, 16, 24, 32):
            raise ValueError("BMP non supportato: %s" % path)
        flip = h > 0
        h = abs(h)
        stride = (w * bpp // 8 + 3) & ~3
        rows = range(h - 1, -1, -1) if flip else range(h)
        if bpp == 8:
            px = bytearray(w * h)
            for out_y, y in enumerate(rows):
                px[out_y * w:(out_y + 1) * w] = data[off + y * stride:off + y * stride + w]
            return w, h, GRAYSCALE, px
        px = array("H", bytes(2 * w * h))
        for out_y, y in enumerate(rows):
            base = off + y * stride
            for x in range(w):
                if bpp == 16:
                    px[out_y * w + x], = struct.unpack_from("<H", data, base + 2 * x)
                else:
                    k = base + x * (bpp // 8)
                    b, g, r = data[k], data[k + 1], data[k + 2]
                    px[out_y * w + x] = ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
        return w, h, RGB565, px
    if data[:2] in (b"P5", b"P6"):
        parts, i = [], 2
        while len(parts) < 3:
            while data[i:i + 1].isspace():
                i += 1
            if data[i:i + 1] == b"#":
                while data[i:i + 1] not in (b"\n", b""):
                    i += 1
                continue
            j = i
            while not data[j:j + 1].isspace():
                j += 1
            parts.append(int(data[i:j]))
            i = j
        i += 1
        w, h, _ = parts
        if data[:2] == b"P5":
            return w, h, GRAYSCALE, bytearray(data[i:i + w * h])
        rgb = data[i:i + 3 * w * h]
        px = array("H", (((rgb[k] >> 3) << 11) | ((rgb[k + 1] >> 2) << 5) | (rgb[k + 2] >> 3)
                         for k in range(0, 3 * w * h, 3)))
        return w, h, RGB565, px
    raise ValueError("formato non supportato (usa BMP, PPM o PGM): %s" % path)


def _save(img, path):
    w, h = img._w, img._h
    if path.lower().endswith((".ppm", ".pgm")):
        with open(path, "wb") as f:
            if img._fmt == GRAYSCALE:
                f.write(b"P5\n%d %d\n255\n" % (w, h) + bytes(img._px))
            else:
                f.write(b"P6\n%d %d\n255\n" % (w, h))
                f.write(bytes(v for p in img._px for v in (_R8[p], _G8[p], _B8[p])))
        return
    # BMP, 24 bit (grayscale saved as 24 bit too: every viewer opens it).
    stride = (3 * w + 3) & ~3
    out = bytearray(b"BM" + struct.pack("<IHHI", 54 + stride * h, 0, 0, 54))
    out += struct.pack("<IiiHHIIiiII", 40, w, h, 1, 24, 0, stride * h, 2835, 2835, 0, 0)
    pad = bytes(stride - 3 * w)
    for y in range(h - 1, -1, -1):
        row = img._px[y * w:(y + 1) * w]
        if img._fmt == GRAYSCALE:
            out += bytes(v for g in row for v in (g, g, g))
        else:
            out += bytes(v for p in row for v in (_B8[p], _G8[p], _R8[p]))
        out += pad
    with open(path, "wb") as f:
        f.write(out)


def load_image(path):
    return Image(path)
