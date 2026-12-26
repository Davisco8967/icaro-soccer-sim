"""Field texture (SPEC §2): sample pixels at known field points.

Run with `make unit`. Expected positions are written from SPEC §2, not taken from
the generator, so a wrong constant in the generator makes these tests fail.
"""

import math
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import gen_field_texture as tex  # noqa: E402
import pngio  # noqa: E402

WALL_X = 1.215   # inner face of the short walls (243 cm / 2)
WALL_Y = 0.91    # inner face of the long walls (182 cm / 2)

_rows = None


def rows():
    global _rows
    if _rows is None:
        width, height, _rows = pngio.read_rgb(tex.FIELD_PNG)
        assert (width, height) == (tex.WIDTH, tex.HEIGHT)
    return _rows


def pixel(x, y):
    i, j = tex.world_to_pixel(x, y)
    row = rows()[j]
    return tuple(row[3 * i:3 * i + 3])


def is_white(rgb):
    return min(rgb) >= 230


def is_green(rgb):
    return rgb == tex.CARPET


def is_black(rgb):
    return max(rgb) <= 60


def is_power_of_two(n):
    return n > 0 and n & (n - 1) == 0


class TextureFileTest(unittest.TestCase):
    def test_size_and_resolution(self):
        width, height, _ = pngio.read_rgb(tex.FIELD_PNG)
        self.assertTrue(is_power_of_two(width) and is_power_of_two(height))
        # The texture spans the floor inside the walls at <= 2 mm per pixel.
        self.assertLessEqual(2 * WALL_X / width, 0.002)
        self.assertLessEqual(2 * WALL_Y / height, 0.002)
        self.assertAlmostEqual(tex.INNER_X, 2 * WALL_X)
        self.assertAlmostEqual(tex.INNER_Y, 2 * WALL_Y)

    def test_committed_png_matches_generator(self):
        self.assertEqual(tex.render_field(), rows(),
                         "rcj_field.png is stale: run python3 scripts/gen_field_texture.py")

    def test_carpet_png_matches_field_green(self):
        width, height, carpet = pngio.read_rgb(tex.CARPET_PNG)
        self.assertTrue(is_power_of_two(width) and is_power_of_two(height))
        self.assertEqual(carpet, tex.render_carpet())
        for row in carpet:
            self.assertEqual(row, bytes(tex.CARPET) * width)

    def test_symmetric(self):
        # The field is symmetric in X and Y, so the texture orientation on the Plane
        # cannot matter.
        r = rows()
        self.assertEqual(r, r[::-1])
        for row in r[::37]:
            pixels = [row[k:k + 3] for k in range(0, len(row), 3)]
            self.assertEqual(pixels, pixels[::-1])


class BoundaryLineTest(unittest.TestCase):
    def test_white_line_12_cm_from_walls(self):
        # Line 2 cm wide, outer edge 12 cm from the wall: its middle is 13 cm away.
        for t in (-0.9, -0.3, 0.0, 0.5, 1.0):
            for s in (1, -1):
                self.assertTrue(is_white(pixel(t, s * (WALL_Y - 0.13))), (t, s))
        for t in (-0.7, -0.2, 0.0, 0.3, 0.7):
            for s in (1, -1):
                self.assertTrue(is_white(pixel(s * (WALL_X - 0.13), t)), (t, s))

    def test_line_edges(self):
        # 3 mm inside the line is white, 3 mm outside is carpet, on all four sides.
        for s in (1, -1):
            self.assertTrue(is_white(pixel(0.5, s * (WALL_Y - 0.123))))
            self.assertTrue(is_white(pixel(0.5, s * (WALL_Y - 0.137))))
            self.assertTrue(is_green(pixel(0.5, s * (WALL_Y - 0.117))))
            self.assertTrue(is_green(pixel(0.5, s * (WALL_Y - 0.143))))
            self.assertTrue(is_white(pixel(s * (WALL_X - 0.123), 0.6)))
            self.assertTrue(is_white(pixel(s * (WALL_X - 0.137), 0.6)))
            self.assertTrue(is_green(pixel(s * (WALL_X - 0.117), 0.6)))
            self.assertTrue(is_green(pixel(s * (WALL_X - 0.143), 0.6)))

    def test_line_crosses_goal_mouth(self):
        # Goal posts stand on the line and the line runs inside the goal.
        for s in (1, -1):
            self.assertTrue(is_white(pixel(s * (WALL_X - 0.13), 0.0)))
            self.assertTrue(is_green(pixel(s * (WALL_X - 0.10), 0.0)))  # inside the goal

    def test_outer_area_and_wedges_are_carpet(self):
        for x, y in ((1.20, 0.6), (-1.16, -0.2), (0.3, 0.86), (-0.8, -0.90)):
            self.assertTrue(is_green(pixel(x, y)), (x, y))


class PenaltyAreaTest(unittest.TestCase):
    # Area outer edge: 25 cm from the inner edge of the boundary line, so
    # |x| = 1.215 - 0.14 - 0.25 = 0.825. Sides at |y| = 0.40, line inside.
    FRONT = 0.825

    def test_front_and_side_lines(self):
        for s in (1, -1):
            self.assertTrue(is_white(pixel(s * (self.FRONT + 0.01), 0.0)))
            self.assertTrue(is_green(pixel(s * (self.FRONT - 0.004), 0.0)))
            self.assertTrue(is_green(pixel(s * (self.FRONT + 0.024), 0.0)))
            for sy in (1, -1):
                self.assertTrue(is_white(pixel(s * 1.02, sy * 0.39)), (s, sy))
                self.assertTrue(is_green(pixel(s * 1.02, sy * 0.404)), (s, sy))
                self.assertTrue(is_green(pixel(s * 1.02, sy * 0.376)), (s, sy))

    def test_inside_is_carpet(self):
        for s in (1, -1):
            self.assertTrue(is_green(pixel(s * 0.95, 0.0)))
            self.assertTrue(is_green(pixel(s * 1.0, 0.3)))

    def test_rounded_corners_r15(self):
        # Outer radius 15 cm, inner 13 cm, centred 15 cm inside both outer edges.
        for s in (1, -1):
            for sy in (1, -1):
                cx, cy = s * (self.FRONT + 0.15), sy * 0.25
                for deg in (20, 45, 70):
                    a = math.radians(deg)
                    def at(r):
                        return pixel(cx - s * r * math.cos(a), cy + sy * r * math.sin(a))
                    self.assertTrue(is_white(at(0.14)), (s, sy, deg))
                    self.assertTrue(is_green(at(0.155)), (s, sy, deg))
                    self.assertTrue(is_green(at(0.125)), (s, sy, deg))
                # The square corner of the 80 x 25 cm rectangle is outside the area.
                self.assertTrue(is_green(pixel(s * (self.FRONT + 0.005), sy * 0.395)))

    def test_area_does_not_enter_the_outer_area(self):
        for s in (1, -1):
            self.assertTrue(is_green(pixel(s * (WALL_X - 0.10), 0.39)))


class MarksTest(unittest.TestCase):
    def test_centre_circle(self):
        for deg in range(0, 360, 30):
            a = math.radians(deg)
            self.assertTrue(is_black(pixel(0.30 * math.cos(a), 0.30 * math.sin(a))), deg)
            self.assertTrue(is_green(pixel(0.31 * math.cos(a), 0.31 * math.sin(a))), deg)
            self.assertTrue(is_green(pixel(0.29 * math.cos(a), 0.29 * math.sin(a))), deg)

    def test_pushing_lines(self):
        # Rules 2027: a thin black line 5 cm inside the outer edge of the penalty area line,
        # following its shape (front corners R 10 cm), up to the white boundary line.
        front = 0.825 + 0.05
        for s in (1, -1):
            self.assertTrue(is_black(pixel(s * front, 0.0)))
            self.assertTrue(is_green(pixel(s * (front + 0.006), 0.0)))
            self.assertTrue(is_green(pixel(s * (front - 0.006), 0.0)))
            for sy in (1, -1):
                self.assertTrue(is_black(pixel(s * 1.0, sy * 0.35)))
                self.assertTrue(is_black(pixel(s * 1.07, sy * 0.35)))
                self.assertTrue(is_white(pixel(s * 1.085, sy * 0.35)))   # not over the white line
                a = math.radians(45)
                self.assertTrue(max(pixel(s * (0.975 - 0.10 * math.cos(a)), sy * (0.25 + 0.10 * math.sin(a)))) < 110)

    def test_neutral_spots(self):
        for x, y in ((0, 0), (0.645, 0.40), (0.645, -0.40), (-0.645, 0.40), (-0.645, -0.40)):
            self.assertTrue(is_black(pixel(x, y)), (x, y))
            for dx, dy in ((0.01, 0), (-0.01, 0), (0, 0.012), (0, -0.012)):
                self.assertTrue(is_green(pixel(x + dx, y + dy)), (x, y, dx, dy))

    def test_middle_of_each_half_is_carpet(self):
        for x, y in ((0.4, 0.0), (-0.4, 0.0), (0.0, 0.5), (0.0, -0.5), (0.6, 0.6)):
            self.assertTrue(is_green(pixel(x, y)), (x, y))


class PngTest(unittest.TestCase):
    def test_roundtrip(self):
        rows_in = [bytes(range(12)), bytes(range(12, 24))]
        png = pngio.encode_rgb(4, 2, rows_in)
        self.assertEqual(pngio.decode_rgb(png), (4, 2, rows_in))

    def test_decodes_all_filter_types(self):
        # Other tools write PNGs with filters 1-4; build one by hand.
        import struct
        import zlib
        width, height = 3, 5
        pixels = [bytes((17 * x + 31 * y + c * 70) & 255 for x in range(width) for c in range(3))
                  for y in range(height)]

        def paeth(a, b, c):
            p = a + b - c
            pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
            return a if pa <= pb and pa <= pc else (b if pb <= pc else c)

        raw = bytearray()
        prev = bytes(3 * width)
        for kind, line in enumerate(pixels):
            raw.append(kind)
            for i, v in enumerate(line):
                left = line[i - 3] if i >= 3 else 0
                up_left = prev[i - 3] if i >= 3 else 0
                pred = (0, left, prev[i], (left + prev[i]) >> 1, paeth(left, prev[i], up_left))[kind]
                raw.append((v - pred) & 255)
            prev = line

        def chunk(kind, data):
            return (struct.pack(">I", len(data)) + kind + data
                    + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF))

        png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
               + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b""))
        self.assertEqual(pngio.decode_rgb(png), (width, height, pixels))

    def test_rejects_wrong_row_length(self):
        with self.assertRaises(ValueError):
            pngio.encode_rgb(4, 1, [bytes(11)])


if __name__ == "__main__":
    unittest.main()
