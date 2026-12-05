#!/usr/bin/env python3
"""news-image-20261205: one newspaper front page summing up Saturday
5 December 2026 in a single 1024x1024 PNG.

Pure Python standard library. No network, no clock, no randomness: the same
repository always writes the same bytes. The DejaVu fonts are vendored under
vendor/ and rasterised here by a small TrueType reader, so the program needs
nothing outside its own repository.

Layout (the proven front-page pattern): masthead naming the day, a subhead of
the three biggest stories, a KPI strip, a region strip, a six-slot UTC
timeline, three lead cards with drawn scenes, ten small cards with drawn
scenes, an "AND ALSO" list taking the total to 44 stories, a numbered world
map, a DATE CHECK box for stories that are NOT 5 December, and a footer
legend. Every story carries its own source and a status mark.
"""
import math
import os
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
W, H = 1024, 1024

# The harness runs the program with MAKEFUN_INPUT_DIR / MAKEFUN_OUTPUT_DIR
# set; resolve them first. No input files are needed: every story is data
# inside this file. The image is written to <output>/entry.png.
INPUT_DIR = os.environ.get("MAKEFUN_INPUT_DIR", "")


def out_dir():
    d = os.environ.get("MAKEFUN_OUTPUT_DIR")
    if d:
        return d
    if os.path.isdir("/output"):
        return "/output"
    return os.path.join(os.getcwd(), "out")


# ------------------------------------------------------------ binary reads
def be16(buf, off):
    return struct.unpack_from(">H", buf, off)[0]


def be16s(buf, off):
    return struct.unpack_from(">h", buf, off)[0]


def be32(buf, off):
    return struct.unpack_from(">I", buf, off)[0]


def fixed214(raw):
    if raw >= 0x8000:
        raw -= 0x10000
    return raw / 16384.0


# ------------------------------------------------------------ TrueType font
class Font:
    """Small TrueType reader: cmap (formats 4 and 12), glyf (simple and
    composite outlines), hmtx and kern. Glyphs are rendered to greyscale
    coverage bitmaps with 2x supersampling, then blitted onto the canvas."""

    SS = 2

    def __init__(self, path):
        with open(path, "rb") as fh:
            self.data = fh.read()
        d = self.data
        count = be16(d, 4)
        self.tables = {}
        for i in range(count):
            o = 12 + i * 16
            tag = d[o:o + 4].decode("latin-1")
            self.tables[tag] = (be32(d, o + 8), be32(d, o + 12))
        head = self._tab("head")
        self.upem = be16(head, 18)
        self.locfmt = be16s(head, 50)
        self.nglyphs = be16(self._tab("maxp"), 4)
        self.nmetrics = be16(self._tab("hhea"), 34)
        self.cmap = self._read_cmap()
        self.kerntab = self._read_kern()
        self._outlines = {}
        self._bitmaps = {}
        self.missing = set()

    def _tab(self, tag):
        off, ln = self.tables[tag]
        return self.data[off:off + ln]

    def _read_cmap(self):
        c = self._tab("cmap")
        nsub = be16(c, 2)
        pick = None
        for i in range(nsub):
            plat = be16(c, 4 + i * 8)
            off = be32(c, 8 + i * 8)
            fmt = be16(c, off)
            rank = (1 if fmt == 12 else 0, 1 if plat in (0, 3) else 0)
            if pick is None or rank > pick[0]:
                pick = (rank, off, fmt)
        _, off, fmt = pick
        out = {}
        if fmt == 12:
            ngroups = be32(c, off + 12)
            for i in range(ngroups):
                o = off + 16 + i * 12
                a, b, g = be32(c, o), be32(c, o + 4), be32(c, o + 8)
                for cp in range(a, b + 1):
                    out[cp] = g + (cp - a)
            return out
        # format 4
        segcount = be16(c, off + 6) // 2
        ends = [be16(c, off + 14 + 2 * i) for i in range(segcount)]
        starts = [be16(c, off + 16 + 2 * segcount + 2 * i)
                  for i in range(segcount)]
        deltas = [be16s(c, off + 16 + 4 * segcount + 2 * i)
                  for i in range(segcount)]
        ranges = [be16(c, off + 16 + 6 * segcount + 2 * i)
                  for i in range(segcount)]
        glyph_base = off + 16 + 6 * segcount
        for i in range(segcount):
            if starts[i] == 0xFFFF and ends[i] == 0xFFFF:
                continue
            for cp in range(starts[i], ends[i] + 1):
                if ranges[i] == 0:
                    out[cp] = (cp + deltas[i]) & 0xFFFF
                else:
                    go = glyph_base + 2 * i + ranges[i] + 2 * (cp - starts[i])
                    out[cp] = be16(c, go)
        return out

    def _read_kern(self):
        if "kern" not in self.tables or be16(self._tab("kern"), 0) != 0:
            return {}
        k = self._tab("kern")
        pairs = {}
        ntab = be16(k, 2)
        o = 4
        for _ in range(ntab):
            if o + 6 > len(k):
                break
            ln = be16(k, o + 2)
            cov = be16(k, o + 4)
            if (cov & 0xFFF0) == 0 and (cov & 1):
                n = be16(k, o + 6)
                for i in range(n):
                    p = o + 14 + i * 6
                    pairs[(be16(k, p), be16(k, p + 2))] = be16s(k, p + 4)
            o += ln
        return pairs

    def gid(self, ch):
        g = self.cmap.get(ord(ch), 0)
        if g == 0 and ch != "\x00":
            self.missing.add(ch)
        return g

    def adv(self, gid):
        hm = self._tab("hmtx")
        if gid < self.nmetrics:
            return be16(hm, gid * 4)
        return be16(hm, (self.nmetrics - 1) * 4)

    def kern(self, left, right):
        return self.kerntab.get((left, right), 0)

    def _glyph_slice(self, gid):
        loca = self._tab("loca")
        if self.locfmt == 0:
            a = be16(loca, gid * 2) * 2
            b = be16(loca, (gid + 1) * 2) * 2
        else:
            a = be32(loca, gid * 4)
            b = be32(loca, (gid + 1) * 4)
        if b <= a:
            return b""
        return self._tab("glyf")[a:b]

    def outline(self, gid):
        """Glyph outline as a list of contours; each contour is a list of
        (x, y) points in font units, quadratics already flattened."""
        if gid in self._outlines:
            return self._outlines[gid]
        raw = self._glyph_slice(gid)
        if len(raw) < 10:
            self._outlines[gid] = []
            return []
        ncont = be16s(raw, 0)
        if ncont < 0:
            res = self._composite(raw)
        elif ncont == 0:
            res = []
        else:
            res = self._simple(raw, ncont)
        self._outlines[gid] = res
        return res

    def _simple(self, raw, ncont):
        ends = [be16(raw, 10 + 2 * i) for i in range(ncont)]
        npts = ends[-1] + 1
        ilen = be16(raw, 10 + 2 * ncont)
        p = 10 + 2 * ncont + 2 + ilen
        flags = []
        while len(flags) < npts:
            f = raw[p]
            p += 1
            flags.append(f)
            if f & 0x08:
                rep = raw[p]
                p += 1
                flags.extend([f] * rep)
        xs = []
        x = 0
        for f in flags:
            if f & 0x02:
                dx = raw[p]
                p += 1
                if not (f & 0x10):
                    dx = -dx
            elif f & 0x10:
                dx = 0
            else:
                dx = be16s(raw, p)
                p += 2
            x += dx
            xs.append(x)
        ys = []
        y = 0
        for f in flags:
            if f & 0x04:
                dy = raw[p]
                p += 1
                if not (f & 0x20):
                    dy = -dy
            elif f & 0x20:
                dy = 0
            else:
                dy = be16s(raw, p)
                p += 2
            y += dy
            ys.append(y)
        pts = [(xs[i], ys[i], bool(flags[i] & 0x01)) for i in range(npts)]
        out = []
        s = 0
        for e in ends:
            out.append(self._flatten(pts[s:e + 1]))
            s = e + 1
        return out

    def _composite(self, raw):
        p = 10
        out = []
        while True:
            flags = be16(raw, p)
            comp = be16(raw, p + 2)
            p += 4
            if flags & 0x0001:
                ax = be16s(raw, p)
                ay = be16s(raw, p + 2)
                p += 4
            else:
                ax = raw[p] - 256 if raw[p] >= 128 else raw[p]
                ay = raw[p + 1] - 256 if raw[p + 1] >= 128 else raw[p + 1]
                p += 2
            sx = sy = 1.0
            x01 = y10 = 0.0
            if flags & 0x0008:
                sx = sy = fixed214(be16(raw, p))
                p += 2
            elif flags & 0x0080:
                sx = fixed214(be16(raw, p))
                sy = fixed214(be16(raw, p + 2))
                p += 4
            elif flags & 0x0040:
                sx = fixed214(be16(raw, p))
                x01 = fixed214(be16(raw, p + 2))
                y10 = fixed214(be16(raw, p + 4))
                sy = fixed214(be16(raw, p + 6))
                p += 8
            for contour in self.outline(comp):
                out.append([(ax + sx * px + x01 * py,
                             ay + y10 * px + sy * py) for (px, py) in contour])
            if not (flags & 0x0020):
                break
        return out

    def _flatten(self, pts):
        """Contour of (x, y, on_curve) -> polyline of (x, y)."""
        n = len(pts)
        if n == 0:
            return []
        if pts[0][2]:
            start = (pts[0][0], pts[0][1])
            i = 1
        else:
            start = ((pts[-1][0] + pts[0][0]) / 2.0,
                     (pts[-1][1] + pts[0][1]) / 2.0)
            i = 0
        poly = [start]
        cur = start
        prev_on = True
        prev_off = None
        for (x, y, on) in pts[i:] + pts[:i]:
            if on:
                if prev_on:
                    poly.append((x, y))
                    cur = (x, y)
                else:
                    cx, cy = prev_off
                    for t in range(1, 13):
                        tt = t / 12.0
                        poly.append(((1 - tt) ** 2 * cur[0]
                                     + 2 * (1 - tt) * tt * cx + tt ** 2 * x,
                                     (1 - tt) ** 2 * cur[1]
                                     + 2 * (1 - tt) * tt * cy + tt ** 2 * y))
                    cur = (x, y)
                prev_on = True
            else:
                if not prev_on:
                    mx = (prev_off[0] + x) / 2.0
                    my = (prev_off[1] + y) / 2.0
                    cx, cy = prev_off
                    for t in range(1, 13):
                        tt = t / 12.0
                        poly.append(((1 - tt) ** 2 * cur[0]
                                     + 2 * (1 - tt) * tt * cx + tt ** 2 * mx,
                                     (1 - tt) ** 2 * cur[1]
                                     + 2 * (1 - tt) * tt * cy + tt ** 2 * my))
                    cur = (mx, my)
                prev_off = (x, y)
                prev_on = False
        if not prev_on:
            cx, cy = prev_off
            x, y = start
            for t in range(1, 13):
                tt = t / 12.0
                poly.append(((1 - tt) ** 2 * cur[0]
                             + 2 * (1 - tt) * tt * cx + tt ** 2 * x,
                             (1 - tt) ** 2 * cur[1]
                             + 2 * (1 - tt) * tt * cy + tt ** 2 * y))
        return poly

    def measure(self, text, size):
        scale = size / self.upem
        total = 0.0
        prev = None
        for ch in text:
            g = self.gid(ch)
            if prev is not None:
                total += self.kern(prev, g) * scale
            total += self.adv(g) * scale
            prev = g
        return total

    def bitmap(self, gid, size):
        """-> (coverage bytes 0..255, w, h, dx, dy): draw at
        (pen_x + dx, baseline_y - dy)."""
        key = (gid, size)
        if key in self._bitmaps:
            return self._bitmaps[key]
        ss = self.SS
        contours = self.outline(gid)
        if not contours:
            res = (b"", 0, 0, 0, 0)
            self._bitmaps[key] = res
            return res
        scale = size / self.upem * ss
        xs = [x for c in contours for (x, y) in c]
        ys = [y for c in contours for (x, y) in c]
        x0 = (math.floor(min(xs) * scale) // ss) * ss
        x1 = -((-math.ceil(max(xs) * scale)) // ss) * ss
        y0 = (math.floor(min(ys) * scale) // ss) * ss
        y1 = -((-math.ceil(max(ys) * scale)) // ss) * ss
        sw, sh = x1 - x0, y1 - y0
        if sw <= 0 or sh <= 0:
            res = (b"", 0, 0, 0, 0)
            self._bitmaps[key] = res
            return res
        cov = bytearray(sw * sh)
        scaled = [[(x * scale - x0, y * scale - y0) for (x, y) in c]
                  for c in contours]
        for row in range(sh):
            yc = y1 - y0 - row - 0.5
            hits = []
            for poly in scaled:
                m = len(poly)
                for i in range(m):
                    ax, ay = poly[i]
                    bx, by = poly[(i + 1) % m]
                    if (ay <= yc < by) or (by <= yc < ay):
                        t = (yc - ay) / (by - ay)
                        hits.append(ax + t * (bx - ax))
            hits.sort()
            for i in range(0, len(hits) - 1, 2):
                a = max(0, math.ceil(hits[i] - 0.5))
                b = min(sw, math.floor(hits[i + 1] - 0.5) + 1)
                for xx in range(a, b):
                    cov[row * sw + xx] = 1
        w = (sw + ss - 1) // ss
        h = (sh + ss - 1) // ss
        out = bytearray(w * h)
        for yy in range(h):
            for xx in range(w):
                s = 0
                for dy in range(ss):
                    for dx in range(ss):
                        sx, sy = xx * ss + dx, yy * ss + dy
                        if sx < sw and sy < sh:
                            s += cov[sy * sw + sx]
                out[yy * w + xx] = min(255, s * 255 // (ss * ss))
        dx = x0 // ss if x0 >= 0 else -((-x0 + ss - 1) // ss)
        dy = (y1 + ss - 1) // ss
        res = (bytes(out), w, h, dx, dy)
        self._bitmaps[key] = res
        return res

    def draw(self, cv, text, size, x, y, color):
        """Draw text with its baseline at y; returns the pen x after it."""
        scale = size / self.upem
        pen = x
        prev = None
        for ch in text:
            g = self.gid(ch)
            if prev is not None:
                pen += self.kern(prev, g) * scale
            bmp, w, h, dx, dy = self.bitmap(g, size)
            if w and h:
                cv.blit(bmp, w, h, int(round(pen)) + dx,
                        int(round(y)) - dy, color)
            pen += self.adv(g) * scale
            prev = g
        return pen



# ------------------------------------------------------------ canvas
class Canvas:
    def __init__(self, w, h, bg):
        self.w, self.h = w, h
        self.px = bytearray(w * h * 3)
        self.fill(0, 0, w, h, bg)

    def _put(self, x, y, color):
        if 0 <= x < self.w and 0 <= y < self.h:
            i = (y * self.w + x) * 3
            self.px[i:i + 3] = bytes(color)

    def fill(self, x, y, w, h, color):
        x0, y0 = max(0, int(x)), max(0, int(y))
        x1, y1 = min(self.w, int(x + w)), min(self.h, int(y + h))
        if x1 <= x0 or y1 <= y0:
            return
        row = bytes(color) * (x1 - x0)
        for yy in range(y0, y1):
            i = (yy * self.w + x0) * 3
            self.px[i:i + len(row)] = row

    def frame(self, x, y, w, h, color, t=1):
        self.fill(x, y, w, t, color)
        self.fill(x, y + h - t, w, t, color)
        self.fill(x, y, t, h, color)
        self.fill(x + w - t, y, t, h, color)

    def hline(self, x, y, w, color, t=1):
        self.fill(x, y, w, t, color)

    def vline(self, x, y, h, color, t=1):
        self.fill(x, y, t, h, color)

    def blit(self, bmp, w, h, x, y, color):
        r, g, b = color
        for yy in range(h):
            py = y + yy
            if py < 0 or py >= self.h:
                continue
            for xx in range(w):
                c = bmp[yy * w + xx]
                if c == 0:
                    continue
                px = x + xx
                if px < 0 or px >= self.w:
                    continue
                i = (py * self.w + px) * 3
                if c == 255:
                    self.px[i] = r
                    self.px[i + 1] = g
                    self.px[i + 2] = b
                else:
                    self.px[i] = (r * c + self.px[i] * (255 - c)) // 255
                    self.px[i + 1] = (g * c + self.px[i + 1] * (255 - c)) // 255
                    self.px[i + 2] = (b * c + self.px[i + 2] * (255 - c)) // 255

    def poly(self, pts, color):
        """Fill a polygon given as [(x, y), ...] (floats allowed)."""
        if len(pts) < 3:
            return
        ys = [p[1] for p in pts]
        y0 = max(0, math.floor(min(ys)))
        y1 = min(self.h, math.ceil(max(ys)))
        m = len(pts)
        for row in range(y0, y1):
            yc = row + 0.5
            inter = []
            for i in range(m):
                ax, ay = pts[i]
                bx, by = pts[(i + 1) % m]
                if (ay <= yc < by) or (by <= yc < ay):
                    t = (yc - ay) / (by - ay)
                    inter.append(ax + t * (bx - ax))
            inter.sort()
            for i in range(0, len(inter) - 1, 2):
                a = max(0, int(math.ceil(inter[i])))
                b = min(self.w, int(math.floor(inter[i + 1])) + 1)
                for xx in range(a, b):
                    self._put(xx, row, color)

    def disc(self, cx, cy, r, color):
        pts = []
        n = 36
        for i in range(n):
            a = 2 * math.pi * i / n
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        self.poly(pts, color)

    def oval(self, cx, cy, rx, ry, color):
        pts = []
        n = 44
        for i in range(n):
            a = 2 * math.pi * i / n
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        self.poly(pts, color)

    def ring(self, cx, cy, rx, ry, color, t=1):
        pts = []
        n = 44
        for i in range(n):
            a = 2 * math.pi * i / n
            pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
        for i in range(n):
            ax, ay = pts[i]
            bx, by = pts[(i + 1) % n]
            self.line(ax, ay, bx, by, t, color)

    def line(self, x0, y0, x1, y1, w, color):
        dx, dy = x1 - x0, y1 - y0
        ln = math.hypot(dx, dy)
        if ln == 0:
            return
        nx, ny = -dy / ln * w / 2.0, dx / ln * w / 2.0
        self.poly([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                   (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], color)

    def to_png(self):
        raw = bytearray()
        prev = bytes(self.w * 3)
        for y in range(self.h):
            row = bytes(self.px[y * self.w * 3:(y + 1) * self.w * 3])
            s0 = sum(abs(b - 128) for b in row)
            up = bytes((a - b) & 0xFF for a, b in zip(row, prev))
            s2 = sum((b if b < 128 else 256 - b) for b in up)
            if s2 < s0:
                raw.append(2)
                raw += up
            else:
                raw.append(0)
                raw += row
            prev = row

        def chunk(tag, data):
            c = struct.pack(">I", len(data)) + tag + data
            return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

        ihdr = struct.pack(">IIBBBBB", self.w, self.h, 8, 2, 0, 0, 0)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
                + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
                + chunk(b"IEND", b""))


# ------------------------------------------------------------ text layout
def wrap_text(font, text, size, width):
    """Greedy word wrap -> list of lines that fit in width."""
    lines = []
    for raw in text.split("\n"):
        words = raw.split(" ")
        cur = ""
        for wd in words:
            trial = (cur + " " + wd).strip()
            if font.measure(trial, size) <= width or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = wd
        lines.append(cur)
    return lines


def draw_para(cv, font, text, size, x, y, width, color, leading=None,
              align="left"):
    """Draw wrapped text; y is the top. Returns the y below the block."""
    lh = leading if leading is not None else size * 1.18
    for line in wrap_text(font, text, size, width):
        wl = font.measure(line, size)
        lx = x
        if align == "center":
            lx = x + (width - wl) / 2.0
        elif align == "right":
            lx = x + width - wl
        font.draw(cv, line, size, lx, y + size * 0.92, color)
        y += lh
    return y


# ------------------------------------------------------------ palette
PAPER = (247, 243, 234)
CARD = (255, 255, 255)
INK = (26, 26, 26)
GREY = (110, 105, 96)
RULE = (210, 203, 188)
RED = (179, 39, 30)
BLUE = (29, 78, 137)
TEAL = (11, 110, 91)
INDIGO = (84, 66, 138)
OCHRE = (150, 104, 0)
GREEN = (47, 111, 79)
GOLD = (198, 142, 38)
OKGREEN = (46, 125, 50)
AMBER = (176, 118, 0)
SKY = (168, 205, 226)
NIGHT = (16, 24, 48)
NIGHT2 = (30, 45, 80)
SAND = (232, 214, 170)

REGION_COLORS = {
    "EUROPE": BLUE, "MIDDLE EAST": RED, "E. ASIA": TEAL,
    "S. ASIA": INDIGO, "S.E. ASIA": (24, 120, 130),
    "N. AMERICA": (120, 60, 120), "S. AMERICA": OCHRE,
    "AFRICA": (150, 104, 0), "OCEANIA": GREEN, "WORLD": (90, 90, 90),
}

# status: (mark, label, color)
STATUS = {
    "confirmed": ("\u25cf", "CONFIRMED", OKGREEN),
    "claim": ("\u25d0", "CLAIM, UNVERIFIED", AMBER),
    "disputed": ("\u25d0", "CLAIM DISPUTED", AMBER),
    "due": ("\u25f7", "DUE TODAY", BLUE),
    "reported": ("\u25cf", "REPORTED", GREY),
}


# ------------------------------------------------------------ drawn scenes
def scene_havana(cv, x, y, w, h):
    """Leaflets over Havana: sky, Capitol dome, small plane, falling slips."""
    cv.fill(x, y, w, h, SKY)
    cv.fill(x, y + h - 14, w, 14, (120, 140, 120))
    # Capitol dome
    cx = x + w * 0.30
    cv.fill(cx - 16, y + h - 44, 32, 30, (240, 235, 220))
    cv.oval(cx, y + h - 46, 16, 10, (200, 170, 90))
    cv.fill(cx - 2, y + h - 58, 4, 12, (200, 170, 90))
    # rooftops
    cv.fill(x + w * 0.62, y + h - 30, w * 0.16, 16, (190, 120, 90))
    cv.fill(x + w * 0.82, y + h - 24, w * 0.14, 10, (170, 110, 110))
    # small plane
    px, py = x + w * 0.62, y + h * 0.26
    cv.oval(px, py, 14, 4, (250, 250, 250))
    cv.line(px - 14, py, px + 14, py, 2, (250, 250, 250))
    cv.line(px + 10, py - 2, px + 16, py - 8, 2, (250, 250, 250))
    # falling leaflets
    for dx, dy in [(0.50, 0.45), (0.56, 0.55), (0.62, 0.62), (0.70, 0.50)]:
        cv.fill(x + dx * w, y + dy * h, 5, 3, (255, 255, 255))


def scene_bitcoin(cv, x, y, w, h):
    """Falling chart: dark board, red down-line, broken $50k level."""
    cv.fill(x, y, w, h, (24, 28, 40))
    cv.line(x + 8, y + h * 0.62, x + w - 8, y + h * 0.62, 1, (120, 120, 130))
    pts = [(0.08, 0.22), (0.26, 0.30), (0.44, 0.26), (0.62, 0.52),
           (0.80, 0.66), (0.94, 0.86)]
    for i in range(len(pts) - 1):
        ax, ay = pts[i]
        bx, by = pts[i + 1]
        cv.line(x + ax * w, y + ay * h, x + bx * w, y + by * h, 3, (220, 60, 50))
    cv.disc(x + w * 0.94, y + h * 0.86, 4, (220, 60, 50))
    cv.disc(x + w * 0.08, y + h * 0.22, 3, (240, 200, 90))


def scene_reko(cv, x, y, w, h):
    """Reko Diq: desert mountains, mine camp, flag."""
    cv.fill(x, y, w, h, (238, 214, 170))
    cv.poly([(x, y + h), (x + w * 0.25, y + h * 0.25),
             (x + w * 0.50, y + h), (x + w * 0.72, y + h * 0.35),
             (x + w, y + h)], (176, 130, 80))
    cv.fill(x, y + h - 16, w, 16, (150, 105, 60))
    # camp huts
    for fx in (0.18, 0.42, 0.66):
        bx = x + fx * w
        cv.fill(bx, y + h - 30, 16, 14, (245, 240, 225))
        cv.poly([(bx - 2, y + h - 30), (bx + 8, y + h - 38),
                 (bx + 18, y + h - 30)], (140, 60, 40))
    # flag pole
    fx = x + w * 0.86
    cv.fill(fx, y + h * 0.30, 2, h * 0.55, (60, 60, 60))
    cv.fill(fx + 2, y + h * 0.30, 16, 9, (20, 120, 60))


def scene_bolton(cv, x, y, w, h):
    """Courthouse columns and a gavel."""
    cv.fill(x, y, w, h, (226, 222, 210))
    cv.fill(x + w * 0.5 - 34, y + h * 0.12, 68, 10, (120, 110, 95))
    for i in range(3):
        cx = x + w * (0.30 + i * 0.20)
        cv.fill(cx - 5, y + h * 0.22, 10, h * 0.55, (245, 242, 230))
    cv.fill(x + w * 0.18, y + h * 0.77, w * 0.64, 8, (120, 110, 95))
    # gavel
    gx, gy = x + w * 0.74, y + h * 0.30
    cv.line(gx - 12, gy + 12, gx + 12, gy - 12, 5, (90, 60, 30))
    cv.fill(gx + 10, gy - 16, 12, 7, (90, 60, 30))


def scene_beirut(cv, x, y, w, h):
    """Beirut street at dusk, burst of a grenade blast."""
    cv.fill(x, y, w, h, (60, 52, 70))
    cv.fill(x, y + h - 18, w, 18, (40, 36, 46))
    for bx in (0.06, 0.28, 0.62, 0.84):
        cv.fill(x + bx * w, y + h * 0.42, w * 0.14, h * 0.45, (30, 26, 38))
    # blast star
    cx, cy = x + w * 0.48, y + h * 0.34
    for ang in range(0, 360, 30):
        a = math.radians(ang)
        cv.line(cx, cy, cx + 16 * math.cos(a), cy + 16 * math.sin(a), 3,
                (250, 190, 60))
    cv.disc(cx, cy, 7, (255, 240, 180))


def scene_chess(cv, x, y, w, h):
    """Chessboard with two kings facing off."""
    cv.fill(x, y, w, h, (238, 230, 210))
    sq = min(w, h) * 0.62 / 4
    bx = x + (w - sq * 4) / 2
    by = y + (h - sq * 4) / 2
    for r in range(4):
        for c in range(4):
            if (r + c) % 2 == 0:
                cv.fill(bx + c * sq, by + r * sq, sq, sq, (60, 50, 40))
    # white king
    kx, ky = bx + sq * 0.7, by + sq * 1.1
    cv.disc(kx, ky, sq * 0.42, (250, 250, 250))
    cv.fill(kx - 1, ky - sq * 0.55, 2, sq * 0.4, (250, 250, 250))
    cv.fill(kx - sq * 0.22, ky - sq * 0.45, sq * 0.44, 2, (250, 250, 250))
    # black king
    kx2, ky2 = bx + sq * 3.3, by + sq * 2.9
    cv.disc(kx2, ky2, sq * 0.42, (20, 20, 20))
    cv.fill(kx2 - 1, ky2 - sq * 0.55, 2, sq * 0.4, (20, 20, 20))
    cv.fill(kx2 - sq * 0.22, ky2 - sq * 0.45, sq * 0.44, 2, (20, 20, 20))


def scene_sarov(cv, x, y, w, h):
    """Sarov plant: factory blocks, smoke, blast glow."""
    cv.fill(x, y, w, h, (200, 205, 210))
    cv.fill(x + w * 0.08, y + h * 0.45, w * 0.22, h * 0.40, (120, 125, 130))
    cv.fill(x + w * 0.36, y + h * 0.35, w * 0.26, h * 0.50, (100, 105, 110))
    cv.fill(x + w * 0.68, y + h * 0.50, w * 0.24, h * 0.35, (130, 135, 140))
    cv.fill(x + w * 0.44, y + h * 0.12, 6, h * 0.28, (90, 95, 100))
    # smoke + blast glow
    cx, cy = x + w * 0.49, y + h * 0.30
    cv.disc(cx - 14, cy - 8, 8, (230, 230, 230))
    cv.disc(cx + 2, cy - 14, 10, (235, 235, 235))
    cv.disc(cx, cy + 6, 9, (250, 180, 60))
    cv.disc(cx, cy + 6, 4, (255, 240, 160))


def scene_kyiv(cv, x, y, w, h):
    """Kyiv at night: skyline, missile streak, lit windows."""
    cv.fill(x, y, w, h, NIGHT)
    for sx, sy, r in [(0.12, 0.14, 2), (0.34, 0.08, 1), (0.55, 0.16, 2),
                      (0.78, 0.10, 1), (0.90, 0.22, 1)]:
        cv.disc(x + sx * w, y + sy * h, r, (240, 238, 225))
    base = y + h
    for bx, bh in [(0.00, 0.42), (0.14, 0.58), (0.30, 0.40), (0.46, 0.62),
                   (0.62, 0.46), (0.78, 0.55)]:
        cv.fill(x + bx * w, base - h * bh, w * 0.13, h * bh, (8, 12, 26))
    for wx, wy in [(0.05, 0.60), (0.19, 0.52), (0.35, 0.66), (0.51, 0.54),
                   (0.67, 0.62), (0.83, 0.56)]:
        cv.fill(x + wx * w, base - h * wy, 3, 4, (250, 200, 90))
    # missile streak
    cv.line(x + w * 0.15, y + h * 0.18, x + w * 0.42, y + h * 0.42, 2,
            (255, 200, 80))
    cv.disc(x + w * 0.42, y + h * 0.42, 4, (255, 220, 120))


def scene_gaza(cv, x, y, w, h):
    """Flooded tents: grey rain sky, white tents, standing water."""
    cv.fill(x, y, w, h, (150, 165, 175))
    for rx in range(6):
        rx0 = x + (rx * 37) % int(w)
        cv.line(rx0, y + 4, rx0 - 4, y + 16, 1, (220, 225, 230))
    cv.fill(x, y + h - 20, w, 20, (90, 130, 160))
    for tx in (0.10, 0.38, 0.66):
        bx = x + tx * w
        cv.poly([(bx, y + h - 34), (bx + 14, y + h - 52),
                 (bx + 28, y + h - 34)], (245, 244, 238))
        cv.fill(bx, y + h - 34, 28, 14, (235, 233, 225))


def scene_tunisia(cv, x, y, w, h):
    """Sea rescue: waves and a small boat."""
    cv.fill(x, y, w, h, (120, 170, 200))
    for wy in (0.55, 0.70, 0.85):
        for wx in range(0, 10):
            cv.disc(x + wx * w / 9, y + wy * h, 3, (200, 225, 240))
    bx, by = x + w * 0.38, y + h * 0.42
    cv.poly([(bx, by), (bx + w * 0.26, by), (bx + w * 0.20, by + 10),
             (bx + w * 0.06, by + 10)], (120, 70, 40))
    cv.fill(bx + w * 0.12, by - 14, 3, 14, (60, 50, 40))
    cv.poly([(bx + w * 0.12, by - 14), (bx + w * 0.12, by - 2),
             (bx + w * 0.22, by - 2)], (250, 250, 250))


def scene_sydney(cv, x, y, w, h):
    """Sydney heat: big sun, harbour skyline, cool change cloud."""
    cv.fill(x, y, w, h, (250, 220, 140))
    cv.disc(x + w * 0.76, y + h * 0.26, 13, (255, 180, 40))
    cv.disc(x + w * 0.76, y + h * 0.26, 8, (255, 210, 90))
    cv.fill(x, y + h - 22, w, 22, (70, 110, 150))
    for bx, bh in [(0.04, 0.30), (0.18, 0.42), (0.34, 0.26), (0.52, 0.38)]:
        cv.fill(x + bx * w, y + h - 22 - h * bh, w * 0.12, h * bh + 22,
                (50, 60, 80))
    cv.disc(x + w * 0.20, y + h * 0.20, 9, (255, 255, 255))
    cv.disc(x + w * 0.30, y + h * 0.24, 11, (255, 255, 255))


def scene_forthood(cv, x, y, w, h):
    """Scales of justice over a courthouse step."""
    cv.fill(x, y, w, h, (226, 222, 210))
    cv.fill(x + w * 0.5 - 2, y + h * 0.18, 4, h * 0.55, (80, 70, 55))
    cv.line(x + w * 0.22, y + h * 0.24, x + w * 0.78, y + h * 0.24, 3,
            (80, 70, 55))
    for side in (-1, 1):
        sx = x + w * 0.5 + side * w * 0.26
        cv.line(sx, y + h * 0.24, sx, y + h * 0.40, 2, (80, 70, 55))
        cv.poly([(sx - 12, y + h * 0.40), (sx + 12, y + h * 0.40),
                 (sx, y + h * 0.52)], (150, 130, 80))
    cv.fill(x + w * 0.30, y + h * 0.78, w * 0.40, 6, (120, 110, 95))


def scene_hasina(cv, x, y, w, h):
    """Homecoming plane over a green delta river."""
    cv.fill(x, y, w, h, SKY)
    cv.fill(x, y + h - 16, w, 16, (60, 130, 90))
    cv.line(x, y + h - 16, x + w, y + h - 16, 1, (240, 240, 240))
    px, py = x + w * 0.30, y + h * 0.34
    cv.oval(px, py, 16, 5, (250, 250, 250))
    cv.line(px - 16, py, px + 16, py, 2, (250, 250, 250))
    cv.line(px + 12, py - 2, px + 18, py - 10, 2, (250, 250, 250))
    cv.fill(x + w * 0.70, y + h - 34, 18, 18, (20, 120, 60))
    cv.disc(x + w * 0.70 + 9, y + h - 25, 5, (220, 40, 40))


SCENES = {
    "havana": scene_havana, "bitcoin": scene_bitcoin, "reko": scene_reko,
    "bolton": scene_bolton, "beirut": scene_beirut, "chess": scene_chess,
    "sarov": scene_sarov, "kyiv": scene_kyiv, "gaza": scene_gaza,
    "tunisia": scene_tunisia, "sydney": scene_sydney,
    "forthood": scene_forthood, "hasina": scene_hasina,
}


# ------------------------------------------------------------ world map
# Coarse land spans per row (56 columns, lon -180..180; rows lat 75..-60).
MAP_ROWS = [
    [(2, 9), (29, 32), (36, 55)],
    [(1, 11), (28, 34), (35, 55)],
    [(1, 13), (27, 34), (34, 55)],
    [(2, 14), (26, 33), (35, 54)],
    [(3, 15), (26, 33), (36, 53)],
    [(4, 16), (27, 33), (37, 53)],
    [(5, 17), (27, 32), (38, 52)],
    [(6, 17), (26, 32), (38, 51)],
    [(7, 17), (26, 32), (39, 51)],
    [(8, 17), (26, 31), (40, 50)],
    [(10, 16), (27, 31), (41, 49)],
    [(14, 17), (27, 32), (43, 47)],
    [(15, 18), (27, 33), (44, 48)],
    [(15, 19), (27, 33), (45, 49)],
    [(15, 20), (28, 33), (45, 51)],
    [(16, 20), (28, 33), (45, 52)],
    [(16, 21), (29, 33), (46, 52)],
    [(16, 21), (29, 32), (46, 51)],
    [(17, 21), (30, 32), (47, 50)],
    [(17, 21), (30, 32), (47, 50)],
    [(17, 20), (47, 49)],
    [(18, 20)],
    [(18, 19)],
    [(18, 19)],
]


def lonlat_to_xy(lon, lat, x, y, w, h):
    px = x + (lon + 180.0) / 360.0 * w
    py = y + (75.0 - lat) / 135.0 * h
    return px, py


def draw_map(cv, fonts, x, y, w, h, pins):
    """Dotted world map with numbered red pins for the 13 scene stories."""
    reg, bold = fonts
    cv.fill(x, y, w, h, (232, 240, 244))
    cv.frame(x, y, w, h, RULE, 1)
    cw, ch = w / 56.0, h / 24.0
    for r, spans in enumerate(MAP_ROWS):
        for (a, b) in spans:
            for c in range(a, b + 1):
                cv.disc(x + (c + 0.5) * cw, y + (r + 0.5) * ch,
                        max(1.2, cw * 0.30), (120, 140, 120))
    for num, (lon, lat) in pins:
        px, py = lonlat_to_xy(lon, lat, x + 4, y + 4, w - 8, h - 8)
        cv.disc(px, py, 8, RED)
        lab = str(num)
        lw = bold.measure(lab, 9)
        bold.draw(cv, lab, 9, px - lw / 2, py + 3, (255, 255, 255))
    tw = bold.measure("WHERE IT HAPPENED", 11)
    cv.fill(x + 4, y + 4, tw + 10, 16, (232, 240, 244))
    bold.draw(cv, "WHERE IT HAPPENED", 11, x + 8, y + 16, BLUE)


def draw_globe(cv, cx, cy, r):
    """Small drawn globe: ring, meridian + latitude outlines, land dots."""
    cv.disc(cx, cy, r, BLUE)
    cv.disc(cx, cy, r - 2, PAPER)
    cv.ring(cx, cy - r * 0.55, r * 0.83, max(2, r * 0.16), BLUE)
    cv.ring(cx, cy + r * 0.55, r * 0.83, max(2, r * 0.16), BLUE)
    cv.ring(cx, cy, r * 0.45, r, BLUE)
    cv.ring(cx, cy, r * 0.85, r, BLUE)
    for dx, dy in [(-0.35, -0.25), (-0.15, -0.35), (0.25, -0.15),
                   (0.05, 0.25), (-0.30, 0.35), (0.40, 0.30)]:
        cv.disc(cx + dx * r, cy + dy * r, max(2, r * 0.10), TEAL)
    cv.ring(cx, cy, r, r, BLUE)


# ------------------------------------------------------------ stories
# Every headline was written in this session from reporting dated Saturday
# 5 December 2026 (Reuters, CNN, WSJ, BBC, Al Jazeera, Chess.com, UN,
# NDTV, Cricbuzz, WMO, wire reports) and the morning roundups of the day.
# (region, place, headline, deck, source, status, scene, lon, lat)
LEADS = [
    ("N. AMERICA", "HAVANA",
     "Leaflets rain on Havana",
     ("A mystery plane drops \u2018freedom\u2019 leaflets over Havana; "
      "Cuba calls it a \u2018flagrant violation\u2019."),
     "CNN \u00b7 REUTERS", "confirmed", "havana", -82.4, 23.1),
    ("WORLD", "MARKETS",
     "Bitcoin sinks below $50,000",
     ("The fear gauge hits a record low as an AI encryption warning "
      "rattles markets; worst week since FTX."),
     "WSJ \u00b7 INVESTOPEDIA", "confirmed", "bitcoin", -74.0, 40.7),
    ("S. ASIA", "REKO DIQ",
     "Gunmen seize hostages at Reko Diq",
     ("Militants storm Barrick\u2019s copper-gold camp; troops move in."),
     "REUTERS", "confirmed", "reko", 62.0, 29.0),
]

# (region, place, headline, source, status, scene, lon, lat)
CARDS = [
    ("N. AMERICA", "WASHINGTON", "Bolton jailed six months",
     "BBC \u00b7 WSJ", "confirmed", "bolton", -77.0, 38.9),
    ("MIDDLE EAST", "BEIRUT", "Grenade wounds 3 soldiers in Beirut",
     "AL JAZEERA", "confirmed", "beirut", 35.5, 33.9),
    ("EUROPE", "GENEVA", "Gukesh survives Game 9 scare",
     "CHESS.COM", "confirmed", "chess", 6.1, 46.2),
    ("EUROPE", "SAROV", "Blast kills five at Sarov arms site",
     "REUTERS", "confirmed", "sarov", 43.3, 54.9),
    ("EUROPE", "KYIV", "Kyiv hit again as defences run low",
     "REUTERS", "confirmed", "kyiv", 30.5, 50.5),
    ("MIDDLE EAST", "GAZA", "Storm floods 20,000 Gaza tents",
     "REUTERS", "confirmed", "gaza", 34.5, 31.5),
    ("AFRICA", "TUNISIA", "23 migrants die as boat sinks off Tunisia",
     "REUTERS", "confirmed", "tunisia", 10.5, 35.5),
    ("OCEANIA", "SYDNEY", "Sydney cools after 41\u00b0C peak",
     "REUTERS", "confirmed", "sydney", 151.2, -33.9),
    ("N. AMERICA", "FORT HOOD", "Court clears Fort Hood execution",
     "BBC", "confirmed", "forthood", -97.8, 31.1),
    ("S. ASIA", "DHAKA", "Hasina plans return to Bangladesh",
     "WIRE REPORTS", "reported", "hasina", 90.4, 23.8),
]

# (region, headline, source)
ALSO = [
    ("AFRICA", "UN seeks $2.8bn to fight Horn of Africa hunger", "UN"),
    ("AFRICA", "Madagascar court seeks arrest of ex-president", "REUTERS"),
    ("S. AMERICA", "Latin America bloc: \u2018we have the merit\u2019 to head UN",
     "REUTERS"),
    ("N. AMERICA", "Trump: Putin \u2018won\u2019t attend\u2019 G20; Lavrov to lead Russia",
     "REUTERS"),
    ("N. AMERICA", "Huang to face House intelligence panel on 10 Dec", "REUTERS"),
    ("EUROPE", "Italy races EU quantum-safe deadline", "REUTERS"),
    ("EUROPE", "Russia builds up military sites near Finland", "REUTERS"),
    ("MIDDLE EAST", "Iran president: Tehran ready for dialogue", "REUTERS"),
    ("EUROPE", "Ukraine hits Russian explosives plant, intel centre, port",
     "WIRE REPORTS"),
    ("S.E. ASIA", "Duterte blasts \u2018persecution\u2019 at impeachment trial",
     "WIRE REPORTS"),
    ("S. ASIA", "Taliban denies banning women\u2019s names", "BBC"),
    ("S. ASIA", "Separatists ambush Bangladesh troops; 1 dead, 6 missing", "BBC"),
    ("S. ASIA", "Mamata apologises to Bengal voters", "NDTV"),
    ("S. ASIA", "Andhra, Baroda reach SMAT cricket final", "CRICBUZZ"),
    ("S. ASIA", "Narang takes IOA top job unopposed", "WIRE REPORTS"),
    ("S. ASIA", "Four cheetah cubs born at Kuno; total hits 66", "WIRE REPORTS"),
    ("MIDDLE EAST", "Syria won\u2019t pay Assad-era debts to Russia, Iran",
     "WIRE REPORTS"),
    ("E. ASIA", "China jails US researcher Min Zin before summit",
     "WIRE REPORTS"),
    ("E. ASIA", "Joshua Wong appeals 10-year Hong Kong sentence",
     "WIRE REPORTS"),
    ("S. ASIA", "ADB gives Bangladesh $350m for schools", "ADB"),
    ("EUROPE", "Macron urges firms to keep hiring the young", "WIRE REPORTS"),
    ("WORLD", "World marks Soil Day as El Ni\u00f1o looms into 2027", "WMO"),
    ("WORLD", "US tariffs \u2018won\u2019t hit hard, for now\u2019", "FOREX FACTORY"),
    ("S. ASIA", "SpiceJet grounds flights 5\u201310 Dec", "INDIAN EXPRESS"),
    ("MIDDLE EAST", "Eisenkot camp: Netanyahu must go", "AL JAZEERA"),
    ("MIDDLE EAST", "Syria officers killed in Saudi incident", "WIRE REPORTS"),
    ("N. AMERICA", "Jobs shock leaves Fed\u2019s December call in doubt", "REUTERS"),
    ("N. AMERICA", "Cuba endures US fuel blockade as tensions rise",
     "WIRE REPORTS"),
    ("N. AMERICA", "Trump\u2019s sweeping makeover of Washington", "REUTERS"),
    ("MIDDLE EAST", "Trump: US \u2018kicking the hell out of Iran\u2019",
     "WIRE REPORTS"),
    ("EUROPE", "Zelenskyy pushes for interceptors as attacks grow",
     "AL JAZEERA"),
]

# (slot label, headline) — when each big story was reported, UTC
TIMELINE = [
    ("OVERNIGHT", "Hostages seized at Reko Diq mine"),
    ("MORNING", "Leaflets rain on Havana"),
    ("MIDDAY", "Sarov blast kills five"),
    ("AFTERNOON", "Bitcoin sinks below $50,000"),
    ("EVENING", "Bolton jailed six months"),
    ("TONIGHT", "Fort Hood execution due"),
]

# Stories that are NOT 5 December — deliberately left out of the day's news.
# (headline, true date)
NOT_TODAY = [
    ("US jobs report: \u22126,000 in November", "reported Fri 4 Dec"),
    ("RBI hikes repo rate to 6%", "announced Fri 4 Dec"),
    ("Kim ends Beijing visit, heads home", "Fri 4 Dec"),
    ("Papua unrest: 62 dead", "reported Fri 4 Dec"),
    ("Buffett dies, 96", "Tue 1 Dec"),
    ("Caine dies, 93", "Tue 1 Dec"),
    ("Italy general strike", "Fri 4 Dec"),
    ("Kyiv mall strike, 5 dead", "Thu 4 Dec"),
]

TOTAL_STORIES = 3 + len(CARDS) + len(ALSO)


# ------------------------------------------------------------ layout
def region_counts():
    counts = {}
    order = []
    for (region, *_rest) in LEADS + CARDS:
        if region not in counts:
            counts[region] = 0
            order.append(region)
        counts[region] += 1
    for (region, _h, _s) in ALSO:
        if region not in counts:
            counts[region] = 0
            order.append(region)
        counts[region] += 1
    return [(r, counts[r]) for r in order]


def source_list():
    seen = []
    for entry in LEADS:
        for s in entry[4].split(" \u00b7 "):
            if s not in seen:
                seen.append(s)
    for entry in CARDS:
        for s in entry[3].split(" \u00b7 "):
            if s not in seen:
                seen.append(s)
    for (_r, _h, s) in ALSO:
        if s not in seen:
            seen.append(s)
    return seen


def draw_lead(cv, fonts, x, y, w, h, num, lead):
    region, place, headline, deck, source, status, scene, _lon, _lat = lead
    reg, bold = fonts
    col = REGION_COLORS[region]
    cv.fill(x, y, w, h, CARD)
    cv.frame(x, y, w, h, RULE, 1)
    SCENES[scene](cv, x + 1, y + 1, w - 2, 54)
    tx = x + 10
    tw = w - 20
    ky = y + 62
    bold.draw(cv, "%d \u00b7 %s" % (num, place), 10, tx, ky + 9, col)
    hy = draw_para(cv, bold, headline, 18, tx, ky + 14, tw, INK, leading=20)
    hy = draw_para(cv, reg, deck, 11, tx, hy + 2, tw, (58, 58, 58),
                   leading=13)
    mark, label, scol = STATUS[status]
    sy = y + h - 10
    reg.draw(cv, mark, 10, tx, sy + 2, scol)
    mx = tx + reg.measure(mark + " ", 10)
    reg.draw(cv, source, 9, mx, sy + 1, GREY)
    lx = x + w - 10 - reg.measure(label, 8)
    reg.draw(cv, label, 8, lx, sy + 1, scol)


def draw_card(cv, fonts, x, y, w, h, num, card):
    region, place, headline, source, status, scene, _lon, _lat = card
    reg, bold = fonts
    col = REGION_COLORS[region]
    cv.fill(x, y, w, h, CARD)
    cv.frame(x, y, w, h, RULE, 1)
    SCENES[scene](cv, x + 1, y + 1, w - 2, 30)
    kx, ky = x + 7, y + 32
    bold.draw(cv, "%d \u00b7 %s" % (num, place), 9, kx, ky + 8, col)
    hy = y + 44
    lines = wrap_text(bold, headline, 11, w - 14)[:2]
    for ln in lines:
        bold.draw(cv, ln, 11, kx, hy + 10, INK)
        hy += 13
    mark, label, scol = STATUS[status]
    sy = y + h - 8
    reg.draw(cv, mark, 9, kx, sy + 2, scol)
    mx = kx + reg.measure(mark + " ", 9)
    reg.draw(cv, source, 8, mx, sy + 1, GREY)


def build():
    reg = Font(os.path.join(HERE, "vendor", "DejaVuSans.ttf"))
    bold = Font(os.path.join(HERE, "vendor", "DejaVuSans-Bold.ttf"))
    fonts = (reg, bold)
    cv = Canvas(W, H, PAPER)
    counts = region_counts()
    sources = source_list()
    nsrc = len(sources)

    # ---- masthead
    bold.draw(cv, "THE WORLD IN ONE DAY", 44, 24, 58, INK)
    date_w = bold.measure("SATURDAY 5 DECEMBER 2026", 18)
    bold.draw(cv, "SATURDAY 5 DECEMBER 2026", 18, W - 24 - date_w, 58, RED)
    cv.hline(24, 70, W - 48, INK, 3)
    cv.hline(24, 75, W - 48, INK, 1)
    sub = ("44 dated stories \u00b7 10 regions \u00b7 13 drawn scenes \u2014 "
           "Leaflets over Havana \u00b7 Bitcoin below $50,000 \u00b7 "
           "Hostages at Reko Diq")
    reg.draw(cv, sub, 13, 24, 92, GREY)

    # ---- KPI strip
    kpis = [("44", "STORIES"), (str(len(counts)), "REGIONS"),
            ("13", "DRAWN SCENES"), (str(nsrc), "SOURCES")]
    kx = 24
    for num, lab in kpis:
        txt = "%s %s" % (num, lab)
        bw = bold.measure(txt, 13) + 18
        cv.fill(kx, 100, bw, 22, INK)
        bold.draw(cv, txt, 13, kx + 9, 116, (255, 255, 255))
        kx += bw + 8
    rw = reg.measure("ALL STORIES DATED 5 DECEMBER 2026", 12)
    reg.draw(cv, "ALL STORIES DATED 5 DECEMBER 2026", 12, W - 24 - rw, 116,
             GREY)

    # ---- region strip
    rx = 24
    for name, count in counts:
        col = REGION_COLORS[name]
        lab = "%s %d" % (name, count)
        bw = bold.measure(lab, 11) + 14
        cv.fill(rx, 130, bw, 20, col)
        bold.draw(cv, lab, 11, rx + 7, 145, (255, 255, 255))
        rx += bw + 6

    # ---- UTC timeline
    ty = 158
    bold.draw(cv, "THE DAY IN UTC", 11, 24, ty + 11, BLUE)
    slot_w = (W - 48 - 130) / 6.0
    for i, (lab, head) in enumerate(TIMELINE):
        sx = 24 + 130 + i * slot_w
        bold.draw(cv, lab, 10, sx, ty + 11, RED)
        draw_para(cv, reg, head, 10, sx, ty + 15, slot_w - 8, INK,
                  leading=12)
    cv.hline(24, ty + 46, W - 48, RULE, 1)

    # ---- three lead cards
    ly, lh = 206, 160
    lw = (W - 48 - 16) / 3.0
    for i, lead in enumerate(LEADS):
        draw_lead(cv, fonts, 24 + i * (lw + 8), ly, lw, lh, i + 1, lead)

    # ---- ten small cards, 5 x 2
    gy = 374
    cw, ch, gap = 188, 90, 9
    for i, card in enumerate(CARDS):
        row, col_i = divmod(i, 5)
        x = 24 + col_i * (cw + gap)
        y = gy + row * (ch + gap)
        draw_card(cv, fonts, x, y, cw, ch, i + 4, card)

    # ---- AND ALSO list, stories 14-44
    ay = 569
    bold.draw(cv, "AND ALSO \u2014 STORIES 14\u201344", 12, 24, ay + 12, BLUE)
    cv.hline(24, ay + 18, W - 48, RULE, 1)
    col_w = (W - 48 - 16) / 2.0
    for i, (region, head, src) in enumerate(ALSO):
        col_i, row = divmod(i, 16)
        x = 24 + col_i * (col_w + 16)
        y = ay + 24 + row * 15.5
        num = 14 + i
        bold.draw(cv, "%d." % num, 11, x, y + 10, REGION_COLORS[region])
        nx = x + bold.measure("%d. " % num, 11)
        txt = "%s \u2014 %s" % (head, src)
        reg.draw(cv, txt, 11, nx, y + 10, INK)

    # ---- map + date check
    my = 846
    mh = 142
    pins = []
    for i, lead in enumerate(LEADS):
        pins.append((i + 1, (lead[7], lead[8])))
    for i, card in enumerate(CARDS):
        pins.append((i + 4, (card[6], card[7])))
    # nudge crowded pins apart so no two red discs touch
    nudges = {1: (14, 14), 3: (0, 12), 4: (-16, -16), 7: (12, 0),
              9: (20, 16), 10: (0, 14)}
    draw_map(cv, fonts, 24, my, 560, mh, pins)
    for num, (lon, lat) in pins:
        if num in nudges:
            dx, dy = nudges[num]
            if dx or dy:
                px, py = lonlat_to_xy(lon, lat, 28, my + 4, 552, mh - 8)
                cv.line(px, py, px + dx, py + dy, 1, RED)
                cv.disc(px + dx, py + dy, 8, RED)
                lab = str(num)
                lw = bold.measure(lab, 9)
                bold.draw(cv, lab, 9, px + dx - lw / 2, py + dy + 3,
                          (255, 255, 255))
    # date check
    dx0, dw = 592, W - 24 - 592
    cv.fill(dx0, my, dw, mh, (232, 228, 214))
    cv.frame(dx0, my, dw, mh, RULE, 1)
    draw_globe(cv, dx0 + 32, my + mh / 2, 20)
    tx = dx0 + 60
    bold.draw(cv, "DATE CHECK", 11, tx, my + 18, BLUE)
    bold.draw(cv, "Not 5 December \u2014 left out on purpose", 12, tx,
              my + 35, INK)
    yy = my + 48
    for head, when in NOT_TODAY:
        reg.draw(cv, "\u2022 " + head, 10, tx, yy + 9, INK)
        ww = reg.measure(when, 10)
        reg.draw(cv, when, 10, dx0 + dw - 10 - ww, yy + 9, GREY)
        yy += 10.5
        if yy > my + mh - 10:
            break

    # ---- footer
    fy = 998
    fx = 24
    for key in ("confirmed", "reported"):
        mark, label, scol = STATUS[key]
        reg.draw(cv, mark, 10, fx, fy + 2, scol)
        fx += reg.measure(mark + " ", 10)
        reg.draw(cv, label, 10, fx, fy + 2, GREY)
        fx += reg.measure(label + "   ", 10)
    src = ("Sources: Reuters \u00b7 BBC \u00b7 WSJ \u00b7 CNN \u00b7 Al Jazeera "
           "\u00b7 Chess.com \u00b7 UN \u00b7 NDTV \u00b7 Cricbuzz \u00b7 WMO "
           "\u00b7 ADB \u00b7 Investopedia \u00b7 Wires \u00b7 Forex Factory "
           "\u00b7 Indian Express")
    sw = reg.measure(src, 10)
    reg.draw(cv, src, 10, W - 24 - sw, fy + 2, GREY)
    if reg.missing or bold.missing:
        sys.stderr.write("MISSING GLYPHS: %r %r\n"
                         % (sorted(reg.missing), sorted(bold.missing)))
    return cv


def main():
    out = out_dir()
    os.makedirs(out, exist_ok=True)
    cv = build()
    data = cv.to_png()
    path = os.path.join(out, "entry.png")
    with open(path, "wb") as fh:
        fh.write(data)
    sys.stdout.write("wrote %s %d bytes %dx%d\n" % (path, len(data), W, H))


if __name__ == "__main__":
    main()
