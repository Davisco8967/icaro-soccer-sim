"""The simulated OpenMV image module (libraries/openmv_sim/image.py) against plain
implementations: LAB, thresholds, find_blobs (strides, roi, merge, codes), binary,
statistics, histograms, regression, polar remap, masks, files, cost reports."""
import math
import os
import random
import sys
import tempfile
import unittest
from collections import deque

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "libraries", "openmv_sim"))

import image  # noqa: E402

ORANGE = (255, 110, 20)
GREEN = (30, 110, 40)
T_ORANGE = (30, 80, 20, 80, 20, 80)
T_GREEN = (20, 60, -60, -10, 0, 60)


def lab_of(p):
    return image._LT[p], image._AT[p] - 128, image._BT[p] - 128


def inside(p, t):
    lo_hi = image._norm_threshold(t, image.RGB565)
    return all(lo <= v <= hi for v, (lo, hi) in zip(lab_of(p), lo_hi))


def brute_blobs(img, thresholds, roi=None, xs=2, ys=1, area_t=10, pix_t=10, merge=False, margin=0, invert=False):
    """Flood fill on pixels, 4-connected, seeds on the stride grid: the definition."""
    w, h = img.width(), img.height()
    x0, y0, rw, rh = roi or (0, 0, w, h)
    out = []
    for ti, t in enumerate(thresholds):
        ok = [(inside(img._px[i], t) != invert) for i in range(w * h)]
        seen = [False] * (w * h)
        comps = []
        for y in range(y0, y0 + rh):
            for x in range(x0, x0 + rw):
                i = y * w + x
                if not ok[i] or seen[i]:
                    continue
                q, pix = deque([(x, y)]), []
                seen[i] = True
                while q:
                    cx, cy = q.popleft()
                    pix.append((cx, cy))
                    for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                        if x0 <= nx < x0 + rw and y0 <= ny < y0 + rh and not seen[ny * w + nx] and ok[ny * w + nx]:
                            seen[ny * w + nx] = True
                            q.append((nx, ny))
                comps.append(pix)
        for pix in comps:
            if not any((x - x0) % xs == 0 and (y - y0) % ys == 0 for x, y in pix):
                continue
            xs_, ys_ = [p[0] for p in pix], [p[1] for p in pix]
            rect = (min(xs_), min(ys_), max(xs_) - min(xs_) + 1, max(ys_) - min(ys_) + 1)
            if rect[2] * rect[3] < area_t or len(pix) < pix_t:
                continue
            out.append({"rect": rect, "n": len(pix), "sx": sum(xs_), "sy": sum(ys_), "code": 1 << ti, "count": 1})
    if merge:
        changed = True
        while changed:
            changed = False
            res = []
            while out:
                a = out.pop(0)
                i = 0
                while i < len(out):
                    b = out[i]
                    ax, ay, aw, ah = a["rect"]
                    bx, by, bw, bh = b["rect"]
                    if ax - margin < bx + bw and bx - margin < ax + aw and ay - margin < by + bh and by - margin < ay + ah:
                        out.pop(i)
                        x1, y1 = min(ax, bx), min(ay, by)
                        x2, y2 = max(ax + aw, bx + bw), max(ay + ah, by + bh)
                        a = {"rect": (x1, y1, x2 - x1, y2 - y1), "n": a["n"] + b["n"], "sx": a["sx"] + b["sx"],
                             "sy": a["sy"] + b["sy"], "code": a["code"] | b["code"], "count": a["count"] + b["count"]}
                        changed = True
                    else:
                        i += 1
                res.append(a)
            out = res
    return sorted((b["rect"], b["n"], b["code"], b["count"], round(b["sx"] / b["n"], 6), round(b["sy"] / b["n"], 6))
                  for b in out)


def as_tuples(blobs):
    return sorted((b.rect(), b.pixels(), b.code(), b.count(), round(b.cxf(), 6), round(b.cyf(), 6)) for b in blobs)


def random_scene(rng, w=48, h=36):
    img = image.Image(w, h, image.RGB565)
    img.draw_rectangle(0, 0, w, h, color=GREEN, fill=True)
    for _ in range(rng.randint(3, 9)):
        color = ORANGE if rng.random() < 0.6 else (240, 200, 20)
        if rng.random() < 0.5:
            img.draw_circle(rng.randrange(w), rng.randrange(h), rng.randint(1, 6), color=color, fill=True)
        else:
            img.draw_rectangle(rng.randrange(w), rng.randrange(h), rng.randint(1, 9), rng.randint(1, 9), color=color,
                               fill=True)
    for _ in range(rng.randint(0, 30)):  # specks
        img.set_pixel(rng.randrange(w), rng.randrange(h), ORANGE)
    return img


class LabTest(unittest.TestCase):
    def test_reference_colours(self):
        self.assertEqual(image.rgb_to_lab((255, 255, 255)), (100, 0, 0))
        self.assertEqual(image.rgb_to_lab((0, 0, 0)), (0, 0, 0))
        L, A, B = image.rgb_to_lab((255, 0, 0))
        self.assertTrue(abs(L - 53) <= 1 and abs(A - 80) <= 1 and abs(B - 67) <= 1, (L, A, B))
        L, A, B = image.rgb_to_lab((0, 0, 255))
        self.assertTrue(abs(L - 32) <= 1 and abs(A - 79) <= 1 and abs(B + 108) <= 1, (L, A, B))
        for rgb in ((255, 110, 20), (30, 90, 230), (128, 128, 128)):
            back = image.lab_to_rgb(image.rgb_to_lab(rgb))
            self.assertTrue(all(abs(a - b) <= 12 for a, b in zip(back, rgb)), (rgb, back))

    def test_threshold_tuples(self):
        self.assertEqual(image._norm_threshold((10, 20), image.RGB565), ((10, 20), (-128, 127), (-128, 127)))
        self.assertEqual(image._norm_threshold((80, 30, 20, 80, 80, 20), image.RGB565), ((30, 80), (20, 80), (20, 80)))
        self.assertEqual(image._norm_threshold((200, 100), image.GRAYSCALE), ((100, 200),))

    def test_table_matches_definition(self):
        tb = image._table(T_ORANGE, image.RGB565)
        rng = random.Random(3)
        for p in [rng.randrange(65536) for _ in range(3000)]:
            self.assertEqual(tb[p], 1 if inside(p, T_ORANGE) else 0)
        inv = image._table(T_ORANGE, image.RGB565, invert=True)
        self.assertTrue(all(a ^ b == 1 for a, b in zip(tb[:5000], inv[:5000])))


class FindBlobsTest(unittest.TestCase):
    def test_against_brute_force(self):
        rng = random.Random(7)
        for k in range(25):
            img = random_scene(rng)
            kw = {"x_stride": rng.choice([1, 2, 3]), "y_stride": rng.choice([1, 2]),
                  "area_threshold": rng.choice([1, 4, 10]), "pixels_threshold": rng.choice([1, 3, 10])}
            ths = [T_ORANGE] if k % 3 else [T_ORANGE, (60, 100, -20, 20, 50, 100)]
            roi = None if k % 4 else (3, 2, 40, 30)
            merge = k % 5 == 0
            margin = rng.choice([0, 2])
            got = img.find_blobs(ths, roi=roi, merge=merge, margin=margin, **kw)
            want = brute_blobs(img, ths, roi, kw["x_stride"], kw["y_stride"], kw["area_threshold"],
                               kw["pixels_threshold"], merge, margin)
            self.assertEqual(as_tuples(got), want, "scene %d" % k)

    def test_invert_and_codes(self):
        img = image.Image(40, 30, image.RGB565)
        img.draw_rectangle(0, 0, 40, 30, color=GREEN, fill=True)
        img.draw_rectangle(5, 5, 6, 6, color=ORANGE, fill=True)
        img.draw_rectangle(25, 10, 8, 8, color=(240, 200, 20), fill=True)
        got = img.find_blobs([T_ORANGE, (60, 100, -20, 20, 50, 100)], pixels_threshold=1, area_threshold=1)
        self.assertEqual(sorted(b.code() for b in got), [1, 2])
        self.assertEqual(as_tuples(img.find_blobs([T_GREEN], invert=True, pixels_threshold=1, area_threshold=1)),
                         brute_blobs(img, [T_GREEN], xs=2, ys=1, area_t=1, pix_t=1, invert=True))
        merged = img.find_blobs([T_ORANGE, (60, 100, -20, 20, 50, 100)], pixels_threshold=1, area_threshold=1,
                                merge=True, margin=20)
        self.assertEqual(len(merged), 1)
        self.assertEqual((merged[0].code(), merged[0].count()), (3, 2))

    def test_blob_measures(self):
        img = image.Image(80, 60, image.RGB565)
        img.draw_rectangle(10, 20, 40, 10, color=ORANGE, fill=True)  # 40 x 10 bar, horizontal
        b, = img.find_blobs([T_ORANGE])
        self.assertEqual((b.x(), b.y(), b.w(), b.h(), b.pixels()), (10, 20, 40, 10, 400))
        self.assertAlmostEqual(b.cxf(), 29.5)
        self.assertAlmostEqual(b.cyf(), 24.5)
        self.assertAlmostEqual(b.rotation(), 0.0, places=6)
        self.assertLess(b.roundness(), 0.3)
        self.assertEqual(b.density(), 1.0)
        self.assertEqual(b.perimeter(), 2 * 40 + 2 * 8)
        self.assertEqual(sum(b.x_hist_bins()), 400)
        self.assertEqual(b[0:4], (10, 20, 40, 10))
        img.clear()
        img.draw_circle(40, 30, 12, color=ORANGE, fill=True)
        c, = img.find_blobs([T_ORANGE])
        self.assertGreater(c.roundness(), 0.95)
        self.assertGreater(c.solidity(), 0.9)
        self.assertGreater(c.compactness(), 0.5)
        x, y, r = c.enclosing_circle()
        self.assertTrue(abs(x - 40) <= 1 and abs(y - 30) <= 1 and 12 <= r <= 14)

    def test_grayscale(self):
        img = image.Image(30, 20, image.GRAYSCALE)
        img.draw_rectangle(3, 3, 5, 5, color=200, fill=True)
        b, = img.find_blobs([(150, 255)], pixels_threshold=1, area_threshold=1)
        self.assertEqual((b.rect(), b.pixels()), ((3, 3, 5, 5), 25))


class OtherFunctionsTest(unittest.TestCase):
    def setUp(self):
        self.img = image.Image(64, 48, image.RGB565)
        self.img.draw_rectangle(0, 0, 64, 48, color=GREEN, fill=True)
        self.img.draw_rectangle(10, 10, 10, 10, color=ORANGE, fill=True)

    def test_binary(self):
        b = self.img.copy().binary([T_ORANGE])
        self.assertEqual(b.get_pixel(15, 15), (255, 255, 255))
        self.assertEqual(b.get_pixel(0, 0), (0, 0, 0))
        z = self.img.copy().binary([T_ORANGE], zero=True)
        self.assertEqual(z.get_pixel(15, 15), (0, 0, 0))
        self.assertEqual(z.get_pixel(0, 0), self.img.get_pixel(0, 0))
        g = self.img.copy().to_grayscale().binary([(100, 255)])
        self.assertIn(g.get_pixel(15, 15), (0, 255))

    def test_statistics_and_histogram(self):
        s = self.img.get_statistics(roi=(10, 10, 10, 10))
        L, A, B = lab_of(self.img._px[15 * 64 + 15])
        self.assertEqual((s.l_mean(), s.a_mean(), s.b_mean(), s.l_stdev()), (L, A, B, 0))
        s2 = self.img.get_statistics(thresholds=[T_ORANGE])
        self.assertEqual(s2.l_min(), L)
        gray = image.Image(20, 10, image.GRAYSCALE)
        gray.draw_rectangle(0, 0, 10, 10, color=40, fill=True)
        gray.draw_rectangle(10, 0, 10, 10, color=200, fill=True)
        h = gray.get_histogram()
        self.assertTrue(40 <= h.get_threshold().value() < 200)
        self.assertEqual(h.get_percentile(0.25).value(), 40)
        self.assertEqual(h.get_statistics().median(), 40)
        self.assertAlmostEqual(sum(h.bins()), 1.0)

    def test_regression(self):
        img = image.Image(80, 60, image.GRAYSCALE)
        for x in range(10, 70):
            img.set_pixel(x, 30 + (x - 10) // 3, 255)
        line = img.get_regression([(200, 255)], x_stride=1)
        self.assertIsNotNone(line)
        slope = math.degrees(math.atan2(line.y2() - line.y1(), line.x2() - line.x1()))
        self.assertAlmostEqual(slope, math.degrees(math.atan(1 / 3)), delta=3)
        self.assertIsNone(image.Image(10, 10, image.GRAYSCALE).get_regression([(200, 255)]))

    def test_linpolar_maps_rings_to_columns(self):
        img = image.Image(80, 60, image.GRAYSCALE)
        img.draw_circle(40, 30, 20, color=255, thickness=2)
        img.linpolar()
        rmax = math.hypot(40, 30)
        col = int(round(19.5 * 80 / rmax))
        hits = sum(1 for y in range(60) if any(img.get_pixel(x, y) for x in range(col - 2, col + 3)))
        self.assertGreater(hits, 50)
        self.assertEqual(sum(1 for y in range(60) if img.get_pixel(5, y)), 0)

    def test_mask_circle(self):
        img = image.Image(40, 40, image.GRAYSCALE)
        img.draw_rectangle(0, 0, 40, 40, color=100, fill=True)
        img.mask_circle(20, 20, 10)
        self.assertEqual(img.get_pixel(20, 20), 100)
        self.assertEqual(img.get_pixel(1, 1), 0)

    def test_drawing_and_files(self):
        img = self.img.copy()
        img.draw_string(2, 2, "OK 42", color=(255, 0, 0))
        img.draw_cross(30, 30, color=(0, 0, 255))
        img.draw_line(0, 47, 63, 0, color=(255, 255, 255), thickness=2)
        self.assertEqual(img.get_pixel(30, 30), (0, 0, 255))
        with tempfile.TemporaryDirectory() as d:
            for name in ("a.bmp", "a.ppm"):
                path = os.path.join(d, name)
                img.save(path)
                back = image.Image(path)
                self.assertEqual((back.width(), back.height()), (64, 48))
                self.assertEqual(list(back._px), list(img._px))
            g = img.copy().to_grayscale()
            g.save(os.path.join(d, "g.pgm"))
            self.assertEqual(list(image.Image(os.path.join(d, "g.pgm"))._px), list(g._px))

    def test_copy_scale(self):
        small = self.img.copy(x_scale=0.5, y_scale=0.5)
        self.assertEqual((small.width(), small.height()), (32, 24))
        part = self.img.copy(roi=(10, 10, 10, 10))
        self.assertTrue(all(p == self.img._px[15 * 64 + 15] for p in part._px))

    def test_costs_reported(self):
        seen = []
        image._charge = lambda op, n: seen.append((op, n))
        try:
            self.img.find_blobs([T_ORANGE, T_GREEN])
            self.img.get_pixel(1, 1)
        finally:
            image._charge = None
        self.assertIn(("find_blobs", 64 * 48 * 2), seen)
        self.assertIn(("pixel", 1), seen)

    def test_not_simulated_is_explicit(self):
        with self.assertRaises(image.NotSimulatedError):
            self.img.find_circles()


if __name__ == "__main__":
    unittest.main()
