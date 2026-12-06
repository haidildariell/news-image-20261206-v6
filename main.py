# THE WORLD IN ONE DAY - a one-image broadsheet of Sunday 6 December 2026.
# Entry program for make.fun bounty news-image-20261206.
# Python 3.13 standard library only. Renders a deterministic 1024x1024 PNG.
import base64
import math
import os
import struct
import sys
import zlib

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from font_data import FONT_BOLD_B64, FONT_REG_B64

W, H, SS = 1024, 1024, 2  # canvas size and supersample factor


def _u16(b, o):
    return struct.unpack_from(">H", b, o)[0]


def _i16(b, o):
    return struct.unpack_from(">h", b, o)[0]


def _u32(b, o):
    return struct.unpack_from(">I", b, o)[0]


class Font:
    """Minimal TrueType reader: cmap format 4, glyf outlines, hmtx advances."""

    def __init__(self, b64):
        d = base64.b64decode(b64)
        self.d = d
        num = _u16(d, 4)
        self.tab = {}
        for i in range(num):
            o = 12 + i * 16
            self.tab[d[o:o + 4].decode("latin1")] = (_u32(d, o + 8), _u32(d, o + 12))
        head = self.tab["head"][0]
        self.upem = _u16(d, head + 18)
        self.locfmt = _i16(d, head + 50)
        self.nglyphs = _u16(d, self.tab["maxp"][0] + 4)
        hhea = self.tab["hhea"][0]
        self.nhmtx = _u16(d, hhea + 34)
        self._cmap = self._read_cmap()
        self._adv = {}
        self._out = {}

    def _read_cmap(self):
        d = self.d
        off = self.tab["cmap"][0]
        n = _u16(d, off + 2)
        sub = None
        for i in range(n):
            o = off + 4 + i * 8
            so = off + _u32(d, o + 4)
            if _u16(d, so) == 4:
                sub = so
                break
        m = {}
        if sub is None:
            return m
        seg2 = _u16(d, sub + 6) // 2
        eo = sub + 14
        so_ = eo + 2 * seg2 + 2
        io = so_ + 2 * seg2
        ro = io + 2 * seg2
        go = ro + 2 * seg2
        for s in range(seg2):
            end = _u16(d, eo + 2 * s)
            start = _u16(d, so_ + 2 * s)
            delta = _i16(d, io + 2 * s)
            roff = _u16(d, ro + 2 * s)
            for c in range(start, min(end, start + 400) + 1):
                if roff == 0:
                    g = (c + delta) & 0xFFFF
                else:
                    ga = ro + 2 * s + roff + 2 * (c - start)
                    g = _u16(d, ga)
                    if g:
                        g = (g + delta) & 0xFFFF
                if g:
                    m[c] = g
        return m

    def glyph(self, ch):
        return self._cmap.get(ord(ch), 0)

    def advance(self, gid):
        if gid in self._adv:
            return self._adv[gid]
        off = self.tab["hmtx"][0]
        g = min(gid, self.nhmtx - 1)
        a = _u16(self.d, off + 4 * g)
        self._adv[gid] = a
        return a

    def _loca(self, gid):
        off = self.tab["loca"][0]
        if self.locfmt == 1:
            return _u32(self.d, off + 4 * gid), _u32(self.d, off + 4 * gid + 4)
        return 2 * _u16(self.d, off + 2 * gid), 2 * _u16(self.d, off + 2 * gid + 2)

    def outline(self, gid):
        """Return list of contours; each contour is a list of (x, y) polygon points."""
        if gid in self._out:
            return self._out[gid]
        d = self.d
        a, b = self._loca(gid)
        go = self.tab["glyf"][0]
        res = []
        if b > a:
            p = go + a
            ncon = _i16(d, p)
            if ncon > 0:
                ends = [_u16(d, p + 10 + 2 * i) for i in range(ncon)]
                npts = ends[-1] + 1
                ip = p + 10 + 2 * ncon
                ilen = _u16(d, ip)
                ip += 2 + ilen
                flags = []
                while len(flags) < npts:
                    f = d[ip]
                    ip += 1
                    flags.append(f)
                    if f & 8:
                        rep = d[ip]
                        ip += 1
                        flags.extend([f] * rep)
                xs, ys = [], []
                x = 0
                for f in flags:
                    if f & 2:  # x-short: unsigned byte, sign from bit 4
                        v = d[ip]
                        ip += 1
                        x += v if (f & 16) else -v
                    elif not (f & 16):
                        x += _i16(d, ip)
                        ip += 2
                    xs.append(x)
                y = 0
                for f in flags:
                    if f & 4:  # y-short: unsigned byte, sign from bit 5
                        v = d[ip]
                        ip += 1
                        y += v if (f & 32) else -v
                    elif not (f & 32):
                        y += _i16(d, ip)
                        ip += 2
                    ys.append(y)
                pts = [(xs[i], ys[i], bool(flags[i] & 1)) for i in range(npts)]
                ci = 0
                for e in ends:
                    seg = pts[ci:e + 1]
                    ci = e + 1
                    res.append(self._flatten(seg))
            elif ncon < 0:  # composite glyph: shift components into place
                while True:
                    fl = _u16(d, p + 10)
                    comp = _u16(d, p + 12)
                    q = p + 14
                    if fl & 1:
                        dx, dy = _i16(d, q), _i16(d, q + 2)
                        q += 4
                    else:
                        dx, dy = struct.unpack_from(">b", d, q)[0], struct.unpack_from(">b", d, q + 1)[0]
                        q += 2
                    if fl & 8:
                        q += 2
                    elif fl & 64:
                        q += 4
                    elif fl & 128:
                        q += 8
                    for cont in self.outline(comp):
                        res.append([(x + dx, y + dy) for (x, y) in cont])
                    p = q
                    if not (fl & 32):
                        break
        self._out[gid] = res
        return res

    def _flatten(self, seg):
        # Expand a contour's on/off-curve points into a polygon, flattening curves.
        if not seg:
            return []
        pts = list(seg)
        if pts[0][2]:
            start = (pts[0][0], pts[0][1])
            seq = pts[1:] + [pts[0]]
        elif pts[-1][2]:
            start = (pts[-1][0], pts[-1][1])
            seq = pts[:-1]
        else:
            start = ((pts[0][0] + pts[-1][0]) / 2.0, (pts[0][1] + pts[-1][1]) / 2.0)
            seq = pts
        out = [start]
        i = 0
        while i < len(seq):
            p = seq[i]
            if p[2]:
                out.append((p[0], p[1]))
                i += 1
                continue
            nxt = seq[(i + 1) % len(seq)]
            if nxt[2]:
                ex, ey = nxt[0], nxt[1]
                adv = 2
            else:
                ex, ey = (p[0] + nxt[0]) / 2.0, (p[1] + nxt[1]) / 2.0
                adv = 1
            x0, y0 = out[-1]
            steps = 6
            for s in range(1, steps + 1):
                t = s / steps
                mt = 1 - t
                out.append((mt * mt * x0 + 2 * mt * t * p[0] + t * t * ex,
                            mt * mt * y0 + 2 * mt * t * p[1] + t * t * ey))
            i += adv
        return out


REG = Font(FONT_REG_B64)
BOLD = Font(FONT_BOLD_B64)


class Canvas:
    def __init__(self):
        self.w = W * SS
        self.h = H * SS
        self.buf = bytearray(self.w * self.h * 3)

    def set_px(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h:
            o = (y * self.w + x) * 3
            self.buf[o] = c[0]
            self.buf[o + 1] = c[1]
            self.buf[o + 2] = c[2]

    def rect(self, x, y, w, h, c):
        x0, y0 = int(x * SS), int(y * SS)
        x1, y1 = int((x + w) * SS), int((y + h) * SS)
        x0 = max(0, x0)
        y0 = max(0, y0)
        x1 = min(self.w, x1)
        y1 = min(self.h, y1)
        if x1 <= x0 or y1 <= y0:
            return
        row = bytes(c) * (x1 - x0)
        n = (x1 - x0) * 3
        for yy in range(y0, y1):
            o = (yy * self.w + x0) * 3
            self.buf[o:o + n] = row

    def poly(self, pts, c):
        # Scanline fill, nonzero winding rule, points in logical units.
        P = [(px * SS, py * SS) for (px, py) in pts]
        ys = [p[1] for p in P]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(self.h - 1, int(math.ceil(max(ys))))
        n = len(P)
        edges = []
        for i in range(n):
            xa, ya = P[i]
            xb, yb = P[(i + 1) % n]
            if ya != yb:
                edges.append((ya, yb, xa, xb))
        for yy in range(y0, y1 + 1):
            yc = yy + 0.5
            hits = []
            for (ya, yb, xa, xb) in edges:
                if (ya <= yc < yb) or (yb <= yc < ya):
                    xi = xa + (yc - ya) * (xb - xa) / (yb - ya)
                    hits.append((xi, 1 if yb > ya else -1))
            if not hits:
                continue
            hits.sort()
            wind = 0
            prev = None
            for (xi, d) in hits:
                if wind != 0 and prev is not None:
                    xa = max(0, int(math.ceil(prev - 0.5)))
                    xb = min(self.w - 1, int(math.floor(xi - 0.5)))
                    for xx in range(xa, xb + 1):
                        self.set_px(xx, yy, c)
                wind += d
                prev = xi

    def circle(self, cx, cy, r, c):
        pts = []
        steps = 36
        for i in range(steps):
            a = 2 * math.pi * i / steps
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        self.poly(pts, c)

    def line(self, x0, y0, x1, y1, wdt, c):
        dx, dy = x1 - x0, y1 - y0
        ln = math.hypot(dx, dy)
        if ln == 0:
            self.circle(x0, y0, wdt / 2, c)
            return
        nx, ny = -dy / ln * wdt / 2, dx / ln * wdt / 2
        self.poly([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                   (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], c)
        self.circle(x0, y0, wdt / 2, c)
        self.circle(x1, y1, wdt / 2, c)

    def tri(self, a, b, cc, c):
        self.poly([a, b, cc], c)

    def text_w(self, s, font, size):
        sc = size / font.upem
        total = 0.0
        for ch in s:
            total += font.advance(font.glyph(ch)) * sc
        return total

    def text(self, x, ybase, s, font, size, c):
        sc = size / font.upem
        cx = x
        for ch in s:
            gid = font.glyph(ch)
            for cont in font.outline(gid):
                pts = [(cx + px * sc, ybase - py * sc) for (px, py) in cont]
                if len(pts) >= 3:
                    self.poly(pts, c)
            cx += font.advance(gid) * sc
        return cx - x

    def text_c(self, cx, ybase, s, font, size, c):
        wdt = self.text_w(s, font, size)
        return self.text(cx - wdt / 2, ybase, s, font, size, c)

    def text_r(self, xr, ybase, s, font, size, c):
        wdt = self.text_w(s, font, size)
        return self.text(xr - wdt, ybase, s, font, size, c)


def wrap_text(cv, s, font, size, maxw):
    words = s.split()
    lines = []
    cur = ""
    for wd in words:
        t = wd if not cur else cur + " " + wd
        if cv.text_w(t, font, size) <= maxw or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def png_bytes(cv):
    # Downsample the supersampled buffer by box average, then encode.
    sw, sh = cv.w, cv.h
    out = bytearray(W * H * 3)
    for y in range(H):
        for x in range(W):
            r = g = b = 0
            for dy in range(SS):
                base = ((y * SS + dy) * sw + x * SS) * 3
                for dx in range(SS):
                    o = base + dx * 3
                    r += cv.buf[o]
                    g += cv.buf[o + 1]
                    b += cv.buf[o + 2]
            n = SS * SS
            o = (y * W + x) * 3
            out[o] = r // n
            out[o + 1] = g // n
            out[o + 2] = b // n
    raw = bytearray()
    stride = W * 3
    prev = bytes(stride)
    for y in range(H):
        row = bytes(out[y * stride:(y + 1) * stride])
        filt = bytearray(stride)
        s0 = 0
        for i in range(stride):
            v = (row[i] - prev[i]) & 0xFF
            filt[i] = v
            s0 += v if v < 128 else 256 - v
        if s0 <= stride * 2:
            raw.append(2)
            raw += filt
        else:
            raw.append(0)
            raw += row
        prev = row
    comp = zlib.compress(bytes(raw), 9)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", comp) + chunk(b"IEND", b""))


# ---------------------------------------------------------------- palette
PAPER = (246, 241, 228)
CARD = (255, 253, 246)
INK = (24, 24, 28)
NAVY = (16, 34, 72)
NAVY2 = (24, 52, 102)
RED = (176, 44, 38)
GOLD = (214, 158, 44)
TEAL = (18, 104, 116)
SKY = (168, 205, 228)
SEA = (120, 172, 205)
LAND = (196, 178, 132)
LAND2 = (170, 158, 116)
GREY = (96, 96, 100)
LGREY = (214, 208, 192)
WHITE = (255, 255, 255)
FLAME = (238, 116, 32)
FLAME2 = (247, 178, 44)

REGIONS = ["MIDDLE EAST", "SOUTH ASIA", "EUROPE", "NORTH AMERICA",
           "SOUTH AMERICA", "AFRICA", "ASIA-PACIFIC", "GLOBAL"]

# ------------------------------------------------------------- story data
# (num, region, field, headline lines are wrapped at draw time, chip)
HERO = {
    "region": "MIDDLE EAST",
    "title": "FIVE TANKERS ABLAZE IN THE STRAIT OF HORMUZ, IRAN SAYS",
    "body": ("Iran's Revolutionary Guards said five oil tankers were struck by "
             "explosions and caught fire in the eastern Strait of Hormuz. "
             "Britain's UKMTO centre logged separate strikes off Fujairah; "
             "Tehran's count is unverified."),
    "chip": "REPORTED",
}

CARDS = [
    (2, "SOUTH ASIA", "SECURITY", "mine",
     "Attack on Reko Diq mine camp in Balochistan: 8 workers killed, hostages taken"),
    (3, "MIDDLE EAST", "WAR", "dome",
     "Israel says its forces killed the military chief of Hamas in Gaza"),
    (4, "EUROPE", "WAR", "missile",
     "Russian strikes kill 12 across Ukraine; Kaniv hydro dam targeted"),
    (5, "NORTH AMERICA", "JUSTICE", "gavel",
     "Fort Hood gunman Nidal Hasan executed by firing squad in Texas"),
    (6, "MIDDLE EAST", "SPORT", "flag",
     "F1 season ends at Yas Marina: Antonelli champion on 427 points"),
    (7, "GLOBAL", "SCIENCE", "star",
     "ESA's Gaia maps 2 billion stars in landmark data release"),
    (8, "ASIA-PACIFIC", "DISASTER", "tunnel",
     "Truck fire in Fujian highway tunnel kills 26 in China"),
    (9, "AFRICA", "POLITICS", "ballot",
     "Gambia counts the vote as Barrow seeks a third term"),
    (10, "ASIA-PACIFIC", "DISASTER", "wave",
     "Death toll in Papua disaster rises to 62, Indonesia says"),
    (11, "EUROPE", "MIGRATION", "boat",
     "Three migrants die in two days crossing the English Channel"),
    (12, "SOUTH AMERICA", "WEATHER", "rain",
     "Torrential rain floods Ecuador: 1 dead, 3 missing as El Nino grows"),
    (13, "ASIA-PACIFIC", "WILDLIFE", "fin",
     "Surfer killed by a shark off New South Wales, Australia"),
]

BRIEFS = [
    (14, "Saudi, Egyptian, Pakistani and Turkish foreign ministers meet in Doha"),
    (15, "Saudi air defences intercept two Houthi drones aimed at Riyadh"),
    (16, "Coalition strike destroys a missile launcher in Sanaa, Yemen"),
    (17, "Houthis threaten Aramco headquarters and Riyadh tower"),
    (18, "Hezbollah supporters block Beirut roads for a fifth day"),
    (19, "Eisenkot faces Sunday deadline to form an Israeli government"),
    (20, "Syria's Sharaa: security deal awaits a new Israeli government"),
    (21, "Iran's foreign minister hints at a nuclear doctrine shift"),
    (22, "France halves the tourist visas it grants to Russians"),
    (23, "US payrolls fall by 6,000 in November, a weak jobs report"),
    (24, "ICC witness says Duterte controlled Davao police amid killings"),
    (25, "UNESCO adds henna art, India's mehndi, to its heritage list"),
    (26, "Winter floods swamp tent camps across Gaza"),
    (27, "Senegal's president visits families after the Bargny tragedy"),
    (28, "Australia's under-16 social media ban touches 1.5 million accounts"),
    (29, "Machado convoy pelted with stones in western Venezuela"),
    (30, "Trump grants a posthumous pardon to jazz singer Billie Holiday"),
    (31, "122 ransomware claims logged worldwide in 48 hours"),
    (32, "India-flagged tanker Desh Viraat hit at Fujairah anchorage"),
    (33, "Kyiv strikes damage German embassy, UK ambassador's residence"),
    (34, "Winter storm brings flash flooding to Southern California"),
    (35, "UK MPs weigh banning smart glasses inside Parliament"),
    (36, "Cyberattack knocks Greece's tax portal offline"),
    (37, "Mercedes take the team crown; Russell defends third place"),
    (38, "Study flags ethical risks of AI tools in farm research"),
    (39, "Chef dies after New York subway attack; boy of 12 charged"),
    (40, "Gambians vote with glass marbles dropped into drums"),
]

DATE_CHECK = [
    "FRI 5 DEC - US F-16 down near Hormuz; pilot saved by drone boat",
    "SAT 5 DEC - Hadjar's first F1 pole, Yas Marina, 1:23.956",
    "TUE 2 DEC - Tanker afire after a mine strike in Hormuz",
    "MON 1 DEC - Oil up over 4% as Hormuz attacks mount",
]

TIMELINE = [
    ("EARLY", "Gambia count under way"),
    ("05:25", "Iran tanker claim out"),
    ("MORNING", "Ukraine toll rises"),
    ("13:00", "F1 finale, Yas Marina"),
    ("EVENING", "Doha talks on tension"),
    ("LATE", "Gambia result awaited"),
]

NUMBERS = [
    ("5", "tankers ablaze, Iran says"),
    ("8", "workers killed at Reko Diq"),
    ("26", "dead in Fujian tunnel fire"),
    ("62", "Papua toll, still rising"),
    ("427", "Antonelli title points"),
    ("2 bn", "stars in Gaia's new map"),
]

# pin positions (x, y) on the map panel for cards 1..13
PINS = {
    1: (441, 301), 2: (458, 310), 3: (394, 290), 4: (390, 272),
    5: (155, 297), 6: (428, 314), 7: (366, 268), 8: (556, 301),
    9: (306, 314), 10: (593, 330), 11: (334, 286), 12: (194, 327),
    13: (617, 358),
}

# stylised world landmasses as (lon, lat) polygons, projected at draw time
LAND_POLYS = [
    [(-165, 68), (-140, 72), (-115, 70), (-95, 72), (-82, 68), (-78, 62),
     (-88, 57), (-95, 55), (-105, 50), (-122, 47), (-120, 35), (-108, 24),
     (-97, 19), (-90, 20), (-84, 15), (-79, 9), (-92, 15), (-104, 22),
     (-112, 30), (-125, 42), (-150, 60)],
    [(-79, 9), (-70, 11), (-60, 8), (-50, 0), (-44, -3), (-35, -8),
     (-39, -14), (-41, -22), (-48, -27), (-55, -34), (-62, -39), (-65, -45),
     (-67, -52), (-70, -54), (-73, -50), (-73, -40), (-72, -30), (-70, -20),
     (-75, -15), (-79, -6), (-80, 1)],
    [(-45, 60), (-30, 68), (-22, 70), (-28, 78), (-45, 80), (-58, 76), (-55, 66)],
    [(-10, 36), (-9, 43), (-2, 44), (0, 46), (-4, 48), (1, 51), (5, 53),
     (8, 55), (8, 57), (18, 56), (21, 55), (24, 58), (30, 60), (28, 66),
     (40, 68), (50, 69), (60, 69), (45, 66), (35, 65), (32, 60), (30, 55),
     (28, 52), (23, 52), (18, 50), (14, 48), (10, 44), (8, 44), (3, 42),
     (0, 39), (-2, 37)],
    [(-5, 50), (-3, 53), (-5, 56), (-8, 55), (-6, 52)],
    [(-6, 35), (0, 36), (10, 37), (20, 32), (30, 31), (35, 28), (38, 22),
     (40, 15), (43, 12), (48, 11), (51, 12), (48, 5), (42, -5), (40, -15),
     (36, -22), (33, -27), (28, -33), (20, -35), (17, -32), (15, -27),
     (13, -18), (12, -10), (13, -5), (9, 0), (9, 4), (-8, 5), (-13, 8),
     (-17, 12), (-17, 15), (-16, 20), (-15, 25), (-13, 28), (-9, 31)],
    [(30, 60), (50, 69), (70, 72), (90, 75), (110, 74), (130, 72), (150, 70),
     (170, 67), (178, 65), (170, 60), (158, 52), (150, 45), (142, 42),
     (140, 35), (135, 34), (130, 32), (122, 30), (120, 25), (115, 23),
     (108, 18), (105, 9), (103, 5), (100, 8), (98, 12), (94, 17), (90, 22),
     (88, 22), (86, 20), (80, 15), (77, 8), (72, 20), (68, 23), (66, 25),
     (61, 25), (57, 26), (54, 26), (51, 28), (48, 30), (44, 29), (42, 32),
     (39, 36), (36, 36), (33, 36), (30, 36), (27, 37), (30, 41), (28, 45),
     (30, 50), (28, 55)],
    [(100, 0), (110, -1), (115, -2), (120, -1), (125, -2), (131, -3),
     (136, -3), (141, -4), (147, -6), (147, -9), (140, -8), (133, -4),
     (126, -1), (118, 0), (110, 1)],
    [(130, 31), (133, 34), (137, 35), (140, 36), (141, 40), (142, 44),
     (145, 44), (143, 42), (140, 39), (138, 37), (135, 34), (132, 33)],
    [(113, -22), (114, -28), (115, -34), (118, -35), (124, -33), (129, -32),
     (132, -32), (135, -35), (138, -35), (140, -38), (145, -38), (150, -37),
     (153, -30), (153, -25), (150, -22), (146, -19), (142, -15), (142, -11),
     (140, -13), (136, -15), (135, -12), (132, -11), (130, -12), (126, -14),
     (122, -17), (118, -20)],
]


# ------------------------------------------------------------- scenes
def scene_tanker(cv, x, y, w, h, big=False):
    cv.rect(x, y, w, h, SKY)
    cv.rect(x, y + h * 0.62, w, h * 0.38, SEA)
    for i in range(3):
        wy = y + h * (0.7 + 0.1 * i)
        cv.line(x + w * 0.06, wy, x + w * 0.3, wy, 2, WHITE)
        cv.line(x + w * 0.6, wy, x + w * 0.9, wy, 2, WHITE)
    hx, hy = x + w * 0.16, y + h * 0.52
    hw, hh = w * 0.68, h * 0.13
    cv.poly([(hx, hy), (hx + hw, hy), (hx + hw - w * 0.05, hy + hh),
             (hx + w * 0.05, hy + hh)], (38, 38, 44))
    cv.rect(hx + w * 0.04, hy - h * 0.07, hw * 0.8, h * 0.07, (120, 126, 134))
    cv.rect(hx + hw * 0.72, hy - h * 0.2, w * 0.07, h * 0.2, (70, 74, 82))
    cv.rect(hx + hw * 0.1, hy - h * 0.16, w * 0.05, h * 0.16, (70, 74, 82))
    fx = hx + hw * 0.42
    fy = hy - h * 0.06
    s = 1.6 if big else 1.0
    cv.tri((fx - 9 * s, fy), (fx + 9 * s, fy), (fx, fy - 30 * s), FLAME)
    cv.tri((fx - 5 * s, fy), (fx + 5 * s, fy), (fx + 2 * s, fy - 19 * s), FLAME2)
    cv.tri((fx + 16 * s, fy), (fx + 26 * s, fy), (fx + 21 * s, fy - 16 * s), FLAME)


def scene_mine(cv, x, y, w, h):
    cv.rect(x, y, w, h, (216, 190, 150))
    cv.poly([(x, y + h), (x + w * 0.3, y + h * 0.45), (x + w * 0.55, y + h)], (150, 122, 84))
    cv.poly([(x + w * 0.45, y + h), (x + w * 0.75, y + h * 0.4), (x + w, y + h)], (132, 106, 70))
    cv.rect(x + w * 0.4, y + h * 0.62, w * 0.2, h * 0.2, (52, 44, 36))
    cv.line(x + w * 0.5, y + h * 0.62, x + w * 0.5, y + h * 0.3, 3, (52, 44, 36))
    cv.line(x + w * 0.5, y + h * 0.3, x + w * 0.78, y + h * 0.3, 3, (52, 44, 36))
    cv.circle(x + w * 0.78, y + h * 0.42, 6, GOLD)


def scene_dome(cv, x, y, w, h):
    cv.rect(x, y, w, h, SKY)
    cv.rect(x, y + h * 0.78, w, h * 0.22, LAND)
    cx = x + w / 2
    cv.poly([(cx - w * 0.2, y + h * 0.55), (cx + w * 0.2, y + h * 0.55),
             (cx, y + h * 0.18)], GOLD)
    cv.rect(cx - w * 0.3, y + h * 0.55, w * 0.6, h * 0.23, (226, 220, 204))
    cv.line(cx, y + h * 0.18, cx, y + h * 0.08, 2.5, INK)
    cv.circle(cx, y + h * 0.66, 5, NAVY)


def scene_missile(cv, x, y, w, h):
    cv.rect(x, y, w, h, (196, 208, 222))
    cv.rect(x, y + h * 0.8, w, h * 0.2, (110, 116, 120))
    cv.poly([(x + w * 0.2, y + h * 0.62), (x + w * 0.62, y + h * 0.2),
             (x + w * 0.74, y + h * 0.32), (x + w * 0.32, y + h * 0.74)], (84, 90, 100))
    cv.tri((x + w * 0.62, y + h * 0.2), (x + w * 0.8, y + h * 0.14),
           (x + w * 0.74, y + h * 0.32), RED)
    cv.tri((x + w * 0.2, y + h * 0.62), (x + w * 0.12, y + h * 0.86),
           (x + w * 0.3, y + h * 0.78), FLAME)
    cv.tri((x + w * 0.3, y + h * 0.74), (x + w * 0.24, y + h * 0.9),
           (x + w * 0.42, y + h * 0.8), FLAME2)


def scene_gavel(cv, x, y, w, h):
    cv.rect(x, y, w, h, (232, 222, 198))
    cv.line(x + w * 0.3, y + h * 0.66, x + w * 0.66, y + h * 0.3, 7, (120, 84, 44))
    cv.rect(x + w * 0.6, y + h * 0.14, w * 0.2, h * 0.16, (146, 102, 52))
    cv.rect(x + w * 0.16, y + h * 0.8, w * 0.5, h * 0.09, (120, 84, 44))
    cv.line(x + w * 0.2, y + h * 0.72, x + w * 0.34, y + h * 0.6, 3, GOLD)


def scene_flag(cv, x, y, w, h):
    cv.rect(x, y, w, h, (44, 48, 58))
    cv.rect(x, y + h * 0.72, w, h * 0.28, (88, 92, 100))
    sq = w / 8
    for r in range(3):
        for cc in range(8):
            if (r + cc) % 2 == 0:
                cv.rect(x + cc * sq, y + h * 0.12 + r * sq * 0.62, sq, sq * 0.62, WHITE)
    cv.poly([(x + w * 0.14, y + h * 0.78), (x + w * 0.86, y + h * 0.78),
             (x + w * 0.78, y + h * 0.62), (x + w * 0.22, y + h * 0.62)], (196, 44, 40))
    cv.circle(x + w * 0.32, y + h * 0.83, 6, (20, 20, 24))
    cv.circle(x + w * 0.68, y + h * 0.83, 6, (20, 20, 24))


def scene_star(cv, x, y, w, h):
    cv.rect(x, y, w, h, (18, 24, 54))
    for (sx, sy, sr) in [(0.15, 0.25, 2.2), (0.35, 0.6, 1.6), (0.55, 0.2, 2.6),
                         (0.7, 0.5, 1.8), (0.85, 0.3, 2.2), (0.25, 0.78, 1.7),
                         (0.62, 0.8, 2.0), (0.9, 0.68, 1.5), (0.45, 0.4, 1.4)]:
        cv.circle(x + w * sx, y + h * sy, sr, WHITE)
    cv.circle(x + w * 0.78, y + h * 0.78, w * 0.1, (240, 200, 90))
    cv.circle(x + w * 0.75, y + h * 0.75, w * 0.03, (214, 164, 60))
    cv.line(x + w * 0.1, y + h * 0.85, x + w * 0.5, y + h * 0.55, 1.5, (140, 160, 210))


def scene_tunnel(cv, x, y, w, h):
    cv.rect(x, y, w, h, (96, 92, 86))
    cv.poly([(x + w * 0.18, y + h), (x + w * 0.18, y + h * 0.42),
             (x + w * 0.5, y + h * 0.14), (x + w * 0.82, y + h * 0.42),
             (x + w * 0.82, y + h)], (30, 28, 30))
    cv.rect(x + w * 0.38, y + h * 0.6, w * 0.24, h * 0.2, (168, 60, 44))
    cv.tri((x + w * 0.44, y + h * 0.6), (x + w * 0.56, y + h * 0.6),
           (x + w * 0.5, y + h * 0.38), FLAME)
    cv.tri((x + w * 0.47, y + h * 0.6), (x + w * 0.53, y + h * 0.6),
           (x + w * 0.5, y + h * 0.47), FLAME2)


def scene_ballot(cv, x, y, w, h):
    cv.rect(x, y, w, h, (210, 224, 236))
    cv.rect(x + w * 0.24, y + h * 0.42, w * 0.52, h * 0.42, NAVY2)
    cv.rect(x + w * 0.3, y + h * 0.5, w * 0.4, h * 0.07, INK)
    cv.poly([(x + w * 0.36, y + h * 0.08), (x + w * 0.6, y + h * 0.08),
             (x + w * 0.56, y + h * 0.44), (x + w * 0.4, y + h * 0.44)], WHITE)
    cv.circle(x + w * 0.48, y + h * 0.24, 6, RED)


def scene_wave(cv, x, y, w, h):
    cv.rect(x, y, w, h, SEA)
    for i in range(3):
        yy = y + h * (0.3 + 0.22 * i)
        cv.line(x + w * 0.08, yy, x + w * 0.42, yy, 3, WHITE)
        cv.line(x + w * 0.55, yy, x + w * 0.92, yy, 3, WHITE)
    cv.poly([(x + w * 0.3, y + h * 0.95), (x + w * 0.7, y + h * 0.95),
             (x + w * 0.6, y + h * 0.6), (x + w * 0.4, y + h * 0.6)], LAND2)


def scene_boat(cv, x, y, w, h):
    cv.rect(x, y, w, h, (186, 206, 224))
    cv.rect(x, y + h * 0.55, w, h * 0.45, SEA)
    cv.poly([(x + w * 0.2, y + h * 0.58), (x + w * 0.8, y + h * 0.58),
             (x + w * 0.68, y + h * 0.78), (x + w * 0.3, y + h * 0.78)], (226, 224, 216))
    cv.rect(x + w * 0.4, y + h * 0.4, w * 0.2, h * 0.18, WHITE)
    cv.line(x + w * 0.5, y + h * 0.4, x + w * 0.5, y + h * 0.16, 2.5, INK)
    cv.tri((x + w * 0.5, y + h * 0.16), (x + w * 0.5, y + h * 0.34),
           (x + w * 0.68, y + h * 0.34), RED)


def scene_rain(cv, x, y, w, h):
    cv.rect(x, y, w, h, (172, 188, 200))
    cv.circle(x + w * 0.36, y + h * 0.3, w * 0.16, (240, 242, 244))
    cv.circle(x + w * 0.56, y + h * 0.26, w * 0.2, (240, 242, 244))
    cv.circle(x + w * 0.7, y + h * 0.32, w * 0.14, (240, 242, 244))
    for i in range(4):
        rx = x + w * (0.24 + 0.16 * i)
        cv.line(rx, y + h * 0.52, rx - w * 0.05, y + h * 0.78, 2.5, NAVY2)
    cv.rect(x, y + h * 0.86, w, h * 0.14, TEAL)


def scene_fin(cv, x, y, w, h):
    cv.rect(x, y, w, h, SEA)
    cv.tri((x + w * 0.3, y + h * 0.62), (x + w * 0.52, y + h * 0.62),
           (x + w * 0.46, y + h * 0.2), (52, 62, 74))
    cv.line(x + w * 0.06, y + h * 0.7, x + w * 0.4, y + h * 0.7, 2.5, WHITE)
    cv.line(x + w * 0.6, y + h * 0.78, x + w * 0.94, y + h * 0.78, 2.5, WHITE)


SCENES = {
    "mine": scene_mine, "dome": scene_dome, "missile": scene_missile,
    "gavel": scene_gavel, "flag": scene_flag, "star": scene_star,
    "tunnel": scene_tunnel, "ballot": scene_ballot, "wave": scene_wave,
    "boat": scene_boat, "rain": scene_rain, "fin": scene_fin,
}


# ------------------------------------------------------------- layout
def chip(cv, x, y, label, bg, fg=WHITE, size=9.5):
    wdt = cv.text_w(label, BOLD, size) + 12
    cv.rect(x, y, wdt, 15, bg)
    cv.text(x + 6, y + 11.5, label, BOLD, size, fg)
    return wdt


def draw_masthead(cv):
    cv.rect(0, 0, W, 80, NAVY)
    cv.rect(0, 80, W, 4, GOLD)
    cv.text(16, 40, "THE WORLD IN ONE DAY", BOLD, 31, WHITE)
    cv.text(16, 66, "40 STORIES - 8 REGIONS - ONE DAY'S NEWS, IN ONE PICTURE",
            BOLD, 12.5, (196, 214, 240))
    cv.text_r(1008, 44, "SUNDAY 6 DECEMBER 2026", BOLD, 25, GOLD)
    cv.text_r(1008, 68, "THE DATE THIS PAGE SUMS UP", BOLD, 11, WHITE)


def draw_hero(cv):
    y = 90
    cv.rect(12, y, 290, 136, CARD)
    scene_tanker(cv, 16, y + 4, 282, 128, big=True)
    cv.circle(34, y + 22, 11, RED)
    cv.text_c(34, y + 26.5, "1", BOLD, 13, WHITE)
    x = 318
    cv.text(x, y + 18, "MIDDLE EAST - THE DAY'S TOP STORY", BOLD, 12, RED)
    ly = y + 42
    for ln in wrap_text(cv, HERO["title"], BOLD, 21, 694):
        cv.text(x, ly, ln, BOLD, 21, INK)
        ly += 24
    by = ly + 6
    for ln in wrap_text(cv, HERO["body"], REG, 11, 694)[:2]:
        cv.text(x, by, ln, REG, 11, (52, 52, 58))
        by += 13
    w1 = chip(cv, x, y + 118, HERO["chip"], RED)
    w2 = chip(cv, x + w1 + 8, y + 118, "AS REPORTED BY IRAN'S GUARDS", NAVY2)
    chip(cv, x + w1 + w2 + 16, y + 118, "UKMTO LOGS FUJAIRAH STRIKES", TEAL)


def draw_map(cv):
    y = 232
    cv.rect(12, y, 688, 170, SEA)
    for poly_ll in LAND_POLYS:
        pts = [(24 + (lon + 170) / 360 * 664, y + 12 + (85 - lat) / 150 * 146)
               for (lon, lat) in poly_ll]
        cv.poly(pts, LAND)
    cv.text(22, y + 20, "WHERE IT HAPPENED - PINS MATCH THE NUMBERED STORIES",
            BOLD, 11, NAVY)
    for num, (px, py) in PINS.items():
        cv.circle(px, py, 9, RED)
        cv.circle(px, py, 9, RED)
        cv.text_c(px, py + 3.5, str(num), BOLD, 9.5, WHITE)
    lx = 712
    cv.text(lx, y + 16, "LEGEND", BOLD, 12, NAVY)
    items = [("RED PIN", "numbered story on the map", RED),
             ("REPORTED", "carried by news wires", NAVY2),
             ("DATE CHECK", "other days - not today's news", GOLD)]
    ly = y + 34
    for (a, b, c) in items:
        cv.rect(lx, ly - 9, 12, 12, c)
        cv.text(lx + 18, ly + 1, a + " - " + b, REG, 9.5, INK)
        ly += 17
    by = ly + 6
    cv.rect(lx, by, 300, 96, (238, 230, 208))
    cv.text(lx + 8, by + 16, "DATE CHECK - SAME WEEK, OTHER DAYS", BOLD, 10, (122, 84, 10))
    dy = by + 33
    for ln in DATE_CHECK:
        for wl in wrap_text(cv, ln, REG, 8.5, 284):
            cv.text(lx + 8, dy, wl, REG, 8.5, (70, 62, 40))
            dy += 10.5
        dy += 2.5


def draw_cards(cv):
    y0 = 408
    cw, chh, gap = 247, 94, 8
    for i, (num, region, field, icon, head) in enumerate(CARDS):
        r, cc = divmod(i, 4)
        x = 12 + cc * (cw + gap)
        y = y0 + r * (chh + 5)
        cv.rect(x, y, cw, chh, CARD)
        cv.rect(x, y, cw, 2, NAVY2)
        SCENES[icon](cv, x + 5, y + 20, 74, 68)
        cv.circle(x + 14, y + 13, 9, RED)
        cv.text_c(x + 14, y + 16.5, str(num), BOLD, 10, WHITE)
        cv.text(x + 27, y + 17, region + " - " + field, BOLD, 8.5, TEAL)
        ly = y + 33
        for ln in wrap_text(cv, head, BOLD, 11.5, 158)[:5]:
            cv.text(x + 84, ly, ln, BOLD, 11.5, INK)
            ly += 13.5


def draw_briefs(cv):
    y = 706
    cv.rect(12, y, 1000, 22, NAVY)
    cv.text(20, y + 15.5, "ALSO ON SUNDAY 6 DECEMBER 2026 - STORIES 14 TO 40",
            BOLD, 12.5, WHITE)
    cv.text_r(1004, y + 15.5, "THE DATE AGAIN: 6 DEC 2026", BOLD, 11, GOLD)
    cols = [(12, 0), (348, 9), (684, 18)]
    for (cx, start) in cols:
        ly = y + 40
        for (num, txt) in BRIEFS[start:start + 9]:
            cv.text(cx, ly, str(num), BOLD, 9.5, RED)
            lines = wrap_text(cv, txt, REG, 9.5, 302)
            for ln in lines[:2]:
                cv.text(cx + 22, ly, ln, REG, 9.5, INK)
                ly += 11.5
            ly += 2.5


def draw_timeline(cv):
    y = 912
    cv.rect(12, y, 1000, 30, (232, 226, 208))
    cv.text(20, y + 19, "THE DAY IN UTC", BOLD, 11, NAVY)
    x = 150
    for (t, ev) in TIMELINE:
        cv.text(x, y + 12.5, t, BOLD, 9.5, RED)
        lines = wrap_text(cv, ev, REG, 8.5, 134)
        if lines:
            cv.text(x, y + 24, lines[0], REG, 8.5, INK)
        x += 143


def draw_numbers(cv):
    y = 950
    cw = 1000 / 6
    for i, (big, small) in enumerate(NUMBERS):
        x = 12 + i * cw
        cv.rect(x + 2, y, cw - 4, 34, NAVY2)
        cv.text(x + 10, y + 17, big, BOLD, 16, GOLD)
        wbig = cv.text_w(big, BOLD, 16)
        for j, ln in enumerate(wrap_text(cv, small, REG, 8, cw - wbig - 22)[:2]):
            cv.text(x + 16 + wbig, y + 12 + j * 10, ln, REG, 8, WHITE)


def draw_footer(cv):
    y = 992
    cv.rect(0, y, W, 32, NAVY)
    cv.text(16, y + 20, "SUNDAY 6 DECEMBER 2026", BOLD, 13, GOLD)
    cv.text(238, y + 20, "- one day, 40 stories, every region of the world",
            REG, 11, WHITE)
    cv.text_r(1008, y + 20, "SOURCES: REUTERS - AP - AFP - BBC - UKMTO",
              BOLD, 10, (196, 214, 240))


def build():
    cv = Canvas()
    cv.rect(0, 0, W, H, PAPER)
    draw_masthead(cv)
    draw_hero(cv)
    draw_map(cv)
    draw_cards(cv)
    draw_briefs(cv)
    draw_timeline(cv)
    draw_numbers(cv)
    draw_footer(cv)
    return png_bytes(cv)


def main():
    data = build()
    outdir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    try:
        os.makedirs(outdir, exist_ok=True)
        with open(os.path.join(outdir, "entry.png"), "wb") as f:
            f.write(data)
    except OSError:
        pass
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        with open(os.path.join(here, "entry.png"), "wb") as f:
            f.write(data)
    except OSError:
        pass


if __name__ == "__main__":
    main()
