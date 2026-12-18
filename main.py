#!/usr/bin/env python3
"""World's Worst Alarm Clock: Wake the Cat.

Draws one caption-free cartoon with a tiny pure-stdlib rasterizer
(no Pillow in the sandbox): a frantic red alarm clock screaming through
a megaphone, bells ringing, sweat flying -- while a huge orange cat
sleeps blissfully on its back wearing fluffy earmuffs. No text anywhere:
the clock face uses dots, and sleep is shown with bubbles, not letters.
Writes /output/entry.png (1024x1024). Deterministic: same bytes every run.
"""
import math
import os
import struct
import zlib

SS = 2                 # supersample factor for anti-aliasing
W = H = 1024
SW, SH = W * SS, H * SS

INK = (38, 34, 54)     # cartoon outline colour


def C(hexs):
    return tuple(int(hexs[i:i + 2], 16) for i in (1, 3, 5))


class Canvas:
    def __init__(self):
        self.rows = [bytearray(SW * 3) for _ in range(SH)]

    def _span(self, y, x0, x1, col):
        if y < 0 or y >= SH:
            return
        x0 = max(0, x0)
        x1 = min(SW - 1, x1)
        if x1 < x0:
            return
        self.rows[y][x0 * 3:(x1 + 1) * 3] = bytes(col) * (x1 - x0 + 1)

    def vgrad(self, y0, y1, top, bot):
        for yy in range(int(y0 * SS), int(y1 * SS)):
            t = (yy / SS - y0) / max(1.0, y1 - y0)
            col = tuple(round(top[i] + (bot[i] - top[i]) * t) for i in range(3))
            self._span(yy, 0, SW - 1, col)

    def ellipse(self, cx, cy, rx, ry, col):
        cx, cy, rx, ry = cx * SS, cy * SS, rx * SS, ry * SS
        for yy in range(int(cy - ry), int(cy + ry) + 1):
            t = (yy - cy) / ry
            if abs(t) > 1:
                continue
            dx = rx * math.sqrt(1 - t * t)
            self._span(yy, int(cx - dx), int(cx + dx), col)

    def oellipse(self, cx, cy, rx, ry, col, ow=5):
        self.ellipse(cx, cy, rx + ow, ry + ow, INK)
        self.ellipse(cx, cy, rx, ry, col)

    def circle(self, cx, cy, r, col):
        self.ellipse(cx, cy, r, r, col)

    def ocircle(self, cx, cy, r, col, ow=5):
        self.oellipse(cx, cy, r, r, col, ow)

    def poly(self, pts, col):
        p = [(x * SS, y * SS) for x, y in pts]
        ys = [q[1] for q in p]
        for yy in range(int(min(ys)), int(max(ys)) + 1):
            xs = []
            for i in range(len(p)):
                x1, y1 = p[i]
                x2, y2 = p[(i + 1) % len(p)]
                if (y1 <= yy < y2) or (y2 <= yy < y1):
                    xs.append(x1 + (yy - y1) * (x2 - x1) / (y2 - y1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(yy, int(xs[i]), int(xs[i + 1]), col)

    def opoly(self, pts, col, ow=5):
        # outline by stamping the edges, then fill
        for i in range(len(pts)):
            self.capsule(pts[i], pts[(i + 1) % len(pts)], ow * 2, INK)
        self.poly(pts, col)

    def capsule(self, a, b, w, col):
        ax, ay = a
        bx, by = b
        dist = math.hypot(bx - ax, by - ay)
        steps = max(1, int(dist * SS / 2))
        for i in range(steps + 1):
            t = i / steps
            self.circle(ax + (bx - ax) * t, ay + (by - ay) * t, w / 2, col)

    def arc(self, cx, cy, r, a0, a1, w, col):
        steps = max(2, int(abs(a1 - a0) * r * SS / 3))
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            self.circle(cx + r * math.cos(a), cy + r * math.sin(a), w / 2, col)

    def drop(self, cx, cy, s, ang, col):
        # teardrop: circle + triangle tip, rotated by ang
        pts = []
        for k in range(24):
            a = k / 24 * 2 * math.pi
            rr = s * (0.55 + 0.45 * math.cos(a))
            x = rr * math.sin(a)
            y = -rr * math.cos(a) * 1.5
            pts.append((cx + x * math.cos(ang) - y * math.sin(ang),
                        cy + x * math.sin(ang) + y * math.cos(ang)))
        self.poly(pts, col)

    def star(self, cx, cy, s, col):
        pts = []
        for k in range(8):
            a = k * math.pi / 4
            rr = s if k % 2 == 0 else s * 0.32
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        self.poly(pts, col)

    def downscale(self):
        out = []
        for y in range(H):
            r0, r1 = self.rows[2 * y], self.rows[2 * y + 1]
            row = bytearray(W * 3)
            for x in range(W):
                i = x * 6
                o = x * 3
                row[o] = (r0[i] + r0[i + 3] + r1[i] + r1[i + 3] + 2) // 4
                row[o + 1] = (r0[i + 1] + r0[i + 4] + r1[i + 1] + r1[i + 4] + 2) // 4
                row[o + 2] = (r0[i + 2] + r0[i + 5] + r1[i + 2] + r1[i + 5] + 2) // 4
            out.append(bytes(row))
        return out


def write_png(path, rows):
    raw = b"".join(b"\x00" + r for r in rows)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(raw, 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def scene():
    cv = Canvas()
    # ---- room: night wall, floor, rug, moon & stars ----
    cv.vgrad(0, 830, C("#1b2a4a"), C("#2e4a6b"))
    cv.vgrad(830, 1024, C("#6b4226"), C("#4a2c17"))
    for x in range(0, 1024, 128):                     # floorboards
        cv.capsule((x, 1024), (x + 60, 830), 3, C("#3c2312"))
    cv.capsule((0, 830), (1024, 830), 6, INK)
    cv.oellipse(590, 905, 430, 95, C("#14666b"), 5)   # rug
    cv.ellipse(590, 905, 355, 72, C("#1b7f85"))
    cv.ellipse(590, 905, 275, 52, C("#14666b"))
    moon = []
    for k in range(25):                               # crescent moon
        a = -1.25 + k / 24 * 2.5
        moon.append((905 + 58 * math.cos(a), 118 + 58 * math.sin(a)))
    for k in range(24, -1, -1):
        a = -1.25 + k / 24 * 2.5
        moon.append((928 + 48 * math.cos(a), 118 + 48 * math.sin(a)))
    cv.poly(moon, C("#f7d774"))
    for sx, sy, ss in [(120, 90, 13), (330, 60, 10), (520, 110, 12),
                       (700, 70, 9), (820, 210, 10), (60, 230, 9),
                       (450, 190, 8), (640, 160, 8)]:
        cv.star(sx, sy, ss, C("#ffe9a8"))

    ORANGE, ORANGE_D, CREAM, PINK = C("#f59b23"), C("#d97c0e"), C("#ffe3b3"), C("#f49ac1")

    # ---- the cat: huge, on its back, utterly asleep ----
    cv.oellipse(665, 845, 320, 92, C("#7c4dbd"), 6)   # cushion
    cv.ellipse(665, 828, 320, 78, C("#9668d8"))
    for k in range(9):                                # cushion buttons
        cv.circle(420 + k * 62, 852, 7, C("#7c4dbd"))
    # tail curling out to the right, tip flopped
    cv.capsule((905, 790), (975, 700), 52, INK)
    cv.capsule((905, 790), (975, 700), 40, ORANGE)
    cv.capsule((975, 700), (950, 615), 52, INK)
    cv.capsule((975, 700), (950, 615), 40, ORANGE)
    cv.ocircle(950, 610, 27, ORANGE, 5)
    cv.arc(950, 610, 16, 0.4, math.pi - 0.4, 9, ORANGE_D)
    # body + belly
    cv.oellipse(640, 720, 295, 175, ORANGE, 6)
    cv.ellipse(640, 748, 185, 122, CREAM)
    for bx, by, ang in [(430, 640, 0.5), (455, 600, 0.7), (855, 625, -0.5),
                        (880, 675, -0.7), (500, 810, 0.2), (790, 815, -0.2)]:
        cv.capsule((bx, by), (bx + 34 * math.sin(ang), by + 34 * math.cos(ang)), 15, ORANGE_D)
    # hind paws kicked up in the air, pink pads showing
    for px, py in [(470, 845), (820, 850)]:
        cv.oellipse(px, py, 62, 46, ORANGE, 6)
        cv.ellipse(px, py + 4, 26, 19, PINK)
        for tx in (-30, 0, 30):
            cv.circle(px + tx, py - 26, 10, PINK)
    # front paws curled on the belly
    for px, py in [(565, 700), (720, 700)]:
        cv.oellipse(px, py, 44, 34, ORANGE, 5)
        cv.arc(px, py - 6, 20, 0.3, math.pi - 0.3, 5, ORANGE_D)
    # head, tipped back in bliss
    HX, HY = 762, 500
    for ex, sgn in [(HX - 105, -1), (HX + 105, 1)]:   # ears
        cv.opoly([(ex - 42 * sgn, HY - 78), (ex + 30 * sgn, HY - 165),
                  (ex + 52 * sgn, HY - 55)], ORANGE, 5)
        cv.poly([(ex - 18 * sgn, HY - 82), (ex + 26 * sgn, HY - 138),
                 (ex + 36 * sgn, HY - 68)], PINK)
    cv.ocircle(HX, HY, 148, ORANGE, 6)
    cv.ellipse(HX, HY + 62, 92, 66, CREAM)            # muzzle
    for fx in (-48, 0, 48):                           # forehead stripes
        cv.capsule((HX + fx, HY - 138), (HX + fx, HY - 100), 14, ORANGE_D)
    for sgn in (-1, 1):                               # cheek stripes
        cv.capsule((HX + sgn * 128, HY + 10), (HX + sgn * 96, HY + 22), 12, ORANGE_D)
        cv.capsule((HX + sgn * 124, HY + 48), (HX + sgn * 94, HY + 54), 12, ORANGE_D)
    # closed, contented eyes (happy downward arcs) + brows
    for sgn in (-1, 1):
        cv.arc(HX + sgn * 62, HY - 28, 30, math.pi * 0.12, math.pi * 0.88, 10, INK)
    # nose + blissful smile + tongue tip
    cv.opoly([(HX - 17, HY + 30), (HX + 17, HY + 30), (HX, HY + 50)], C("#e55a7a"), 3)
    cv.arc(HX - 26, HY + 48, 27, math.pi * 0.05, math.pi * 0.95, 8, INK)
    cv.arc(HX + 26, HY + 48, 27, math.pi * 0.05, math.pi * 0.95, 8, INK)
    cv.oellipse(HX + 8, HY + 92, 20, 26, PINK, 4)
    cv.capsule((HX + 8, HY + 74), (HX + 8, HY + 108), 5, C("#e55a7a"))
    for sgn in (-1, 1):                               # whiskers
        for wy, tilt in [(38, -14), (56, 2), (74, 18)]:
            cv.capsule((HX + sgn * 62, HY + wy),
                       (HX + sgn * 168, HY + wy + tilt), 5, C("#fff6e5"))
    cv.ellipse(HX - 108, HY + 52, 30, 18, C("#f7b267"))   # blush
    cv.ellipse(HX + 108, HY + 52, 30, 18, C("#f7b267"))
    # fluffy earmuffs: the whole joke, worn proudly
    cv.arc(HX, HY - 6, 158, math.pi * 1.08, math.pi * 1.92, 26, INK)
    cv.arc(HX, HY - 6, 158, math.pi * 1.08, math.pi * 1.92, 16, C("#2ec4b6"))
    for sgn in (-1, 1):
        ex, ey = HX + sgn * 150, HY - 12
        for k in range(10):                           # fluff scallops
            a = k / 10 * 2 * math.pi
            cv.circle(ex + 40 * math.cos(a), ey + 52 * math.sin(a), 24, INK)
        cv.oellipse(ex, ey, 44, 58, C("#2ec4b6"), 5)
        cv.ellipse(ex, ey, 26, 38, C("#7fe3d8"))
    # sleep bubbles drifting up from the nose
    for bx, by, br in [(HX + 40, HY - 190, 13), (HX + 78, HY - 238, 19),
                       (HX + 128, HY - 298, 27)]:
        cv.ocircle(bx, by, br, C("#bfe8ff"), 4)
        cv.circle(bx - br * 0.35, by - br * 0.35, br * 0.28, (255, 255, 255))

    # ---- the clock: frantic, red, losing ----
    RED, RED_D = C("#e63946"), C("#b51f2d")
    KX, KY = 242, 612
    # braced legs + shoes, leaning into the shout
    cv.capsule((KX - 70, KY + 150), (KX - 105, KY + 238), 34, INK)
    cv.capsule((KX - 70, KY + 150), (KX - 105, KY + 238), 22, RED_D)
    cv.capsule((KX + 78, KY + 148), (KX + 128, KY + 232), 34, INK)
    cv.capsule((KX + 78, KY + 148), (KX + 128, KY + 232), 22, RED_D)
    cv.oellipse(KX - 118, KY + 252, 52, 24, C("#ffd166"), 5)
    cv.oellipse(KX + 142, KY + 246, 52, 24, C("#ffd166"), 5)
    # left arm windmilling behind for balance
    cv.capsule((KX - 150, KY + 30), (KX - 198, KY - 58), 36, INK)
    cv.capsule((KX - 150, KY + 30), (KX - 198, KY - 58), 24, RED)
    cv.ocircle(KX - 206, KY - 74, 30, C("#ffd166"), 5)
    for k in range(4):                                # splayed fingers
        a = -2.4 + k * 0.55
        cv.capsule((KX - 206, KY - 74),
                   (KX - 206 + 40 * math.cos(a), KY - 74 + 40 * math.sin(a)), 13, INK)
    # megaphone arm thrust toward the cat
    cv.capsule((KX + 145, KY + 55), (KX + 212, KY - 18), 36, INK)
    cv.capsule((KX + 145, KY + 55), (KX + 212, KY - 18), 24, RED)
    # megaphone cone aimed at the earmuff
    cv.opoly([(KX + 196, KY - 58), (KX + 330, KY - 168),
              (KX + 330, KY + 52), (KX + 196, KY + 6)], C("#ffd166"), 5)
    cv.oellipse(KX + 330, KY - 58, 26, 112, C("#ffb703"), 5)
    cv.ellipse(KX + 330, KY - 58, 13, 84, C("#8a5a00"))
    cv.capsule((KX + 212, KY - 30), (KX + 212, KY + 34), 30, INK)   # handle
    cv.ocircle(KX + 208, KY - 22, 29, C("#ffd166"), 5)              # gripping hand
    # body + face
    cv.ocircle(KX, KY, 172, RED, 7)
    cv.ocircle(KX, KY, 140, C("#fff8ec"), 5)
    for k in range(12):                               # hour dots, no numerals
        a = k * math.pi / 6
        big = k % 3 == 0
        cv.circle(KX + 118 * math.cos(a), KY + 118 * math.sin(a),
                  10 if big else 6, INK)
    # hands frozen at seven o'clock sharp (the deadline that means nothing)
    cv.capsule((KX, KY), (KX, KY - 92), 17, INK)
    cv.capsule((KX, KY), (KX - 52, KY + 74), 21, INK)
    cv.ocircle(KX, KY, 17, RED, 4)
    # bells + hammer, ringing themselves silly
    for sgn in (-1, 1):
        bx, by = KX + sgn * 128, KY - 168
        cv.capsule((KX + sgn * 88, KY - 128), (bx, by + 26), 26, INK)
        cv.capsule((KX + sgn * 88, KY - 128), (bx, by + 26), 16, RED_D)
        pts = []
        for k in range(21):
            a = math.pi + k / 20 * math.pi
            x = bx + 66 * math.cos(a)
            y = by + 58 * math.sin(a)
            ca, sa = math.cos(sgn * 0.35), math.sin(sgn * 0.35)
            pts.append((bx + (x - bx) * ca - (y - by) * sa,
                        by + (x - bx) * sa + (y - by) * ca))
        cv.opoly(pts, C("#ffd166"), 5)
        cv.arc(bx, by - 6, 88, math.pi * 1.15, math.pi * 1.85, 9, C("#ffe9a8"))
        cv.arc(bx, by - 6, 112, math.pi * 1.22, math.pi * 1.78, 9, C("#ffe9a8"))
    cv.capsule((KX, KY - 150), (KX + 26, KY - 212), 15, INK)        # hammer
    cv.ocircle(KX + 30, KY - 218, 20, RED, 4)
    # strained face: squeezed-shut eyes, angled brows, shouting mouth
    for sgn in (-1, 1):
        ex = KX + sgn * 58
        cv.capsule((ex - 26, KY - 66), (ex + 26, KY - 38), 13, INK)
        cv.capsule((ex - 26, KY - 38), (ex + 26, KY - 66), 13, INK)
        cv.capsule((ex - 30, KY - 96), (ex + 28, KY - 78), 13, INK)
    cv.oellipse(KX + 6, KY + 66, 40, 52, C("#5c1a1a"), 5)           # open shout
    cv.ellipse(KX + 6, KY + 92, 28, 24, PINK)                       # tongue
    cv.ellipse(KX - 104, KY + 30, 26, 16, C("#f28b82"))             # exertion blush
    # vibration arcs around the whole clock
    for r in (196, 224):
        cv.arc(KX, KY, r, math.pi * 0.62, math.pi * 1.38, 9, C("#ffe9a8"))
    # sweat flying off in every direction
    for sx, sy, ang in [(KX - 196, KY - 150, -0.9), (KX - 60, KY - 262, -0.3),
                        (KX + 150, KY - 252, 0.5), (KX - 208, KY + 46, -1.4),
                        (KX + 40, KY - 300, 0.1)]:
        cv.drop(sx, sy, 21, ang, C("#7fd4ff"))
    # sound blasts from the megaphone, bouncing off the earmuff
    for r in (28, 54, 80):
        cv.arc(KX + 352, KY - 58, r, -0.58, 0.58, 13, C("#ffd166"))
    for r in (30, 56):
        cv.arc(HX - 196, HY - 12, r, math.pi - 0.7, math.pi + 0.7, 10, C("#7fe3d8"))
    cv.star(HX - 212, HY - 88, 17, C("#ffe9a8"))      # impact sparkles
    cv.star(HX - 238, HY + 62, 13, C("#ffe9a8"))
    return cv


def main():
    out_dir = os.environ.get("OUTPUT_DIR", "/output")
    if not os.path.isdir(out_dir):
        out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
    os.makedirs(out_dir, exist_ok=True)
    for name in os.listdir(out_dir):                  # clear children only
        p = os.path.join(out_dir, name)
        if os.path.isfile(p):
            os.remove(p)
    size = write_png(os.path.join(out_dir, "entry.png"), scene().downscale())
    print(f"entry.png {W}x{H} {size} bytes -> {out_dir}")


if __name__ == "__main__":
    main()
