#!/usr/bin/env python3
"""Mara Key default idle scenes: four island loops for a 1920x360 marquee, drawn from code (no outside art).

    python3 art/islands.py [--out DIR] [--fps 30] [--secs 12] [--only cay,chart,night,sundown] [--still]
                           [--holiday NAME[,NAME..]|all] [--at T]

--holiday adds one holiday's small touches to the same scenes (fairy lights on the palms, a carved pumpkin by the
lantern, ...) and names the files island-cay@christmas.mp4; the player picks them up while that holiday is on.
"all" renders every holiday in HOLIDAYS. --at T picks the loop moment (0..1) for --still.

Needs Pillow + ffmpeg on the machine that renders (not on the marquee box). Each scene is a seamless loop:
every moving part repeats a whole number of times per loop. Encoded like the test cards (x264 fastdecode) so a
small ARM board decodes it cheaply. --still writes one PNG per scene instead (frame 0) for a quick look.

Layout: the four corners and the bottom middle stay calm, because the stock overlays go there (date, clock,
countdown, weather).

Scenes (file name = idle scene name):
  island-cay       day: a sandbar with two palms, lagoon shallows, purple-to-peach sky
  island-chart     sea chart: a curving chain of keys and a ring atoll, a dotted route to an X
  island-night     night: island silhouette, moon path, lantern, hammock between the palms
  island-sundown   sunset: striped sun, a chain of low keys, a small sailboat

The art is released under CC BY-SA 4.0 (see art/LICENSE); this script is GPL-3.0 like the rest of Mara Key.
Hidden duck: set MARA_ART_DUCK to a folder holding a duck.py helper to tuck one into each scene (optional).
"""
import argparse
import math
import os
import random
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

S = 2                                   # draw at 2x, reduce to 1x per frame
W1, H1 = 1920, 360
W, H = W1 * S, H1 * S
FONT_DIRS = ["/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/TTF", "/usr/share/fonts/dejavu"]

CREAM = (255, 246, 228)
LAGOON = (90, 220, 210)
SAND = (244, 222, 170)
SAND_D = (214, 186, 128)
LEAF = (46, 150, 96)
LEAF_D = (26, 104, 70)
TRUNK = (128, 88, 56)
TAU = 2 * math.pi


def font(name, size):
    for d in FONT_DIRS:
        p = Path(d) / name
        if p.exists():
            return ImageFont.truetype(str(p), size)
    sys.exit(f"font {name} not found: install fonts-dejavu-core")


def lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(len(a)))


def grad_at(stops, t):
    t = min(1.0, max(0.0, t))
    for (ta, ca), (tb, cb) in zip(stops, stops[1:]):
        if ta <= t <= tb:
            return lerp(ca, cb, (t - ta) / (tb - ta))
    return stops[-1][1]


def vgrad(img, stops, y0=0, y1=None):
    d = ImageDraw.Draw(img)
    y1 = y1 or img.height
    for y in range(y0, y1):
        d.line([(0, y), (img.width, y)], fill=grad_at(stops, (y - y0) / max(1, y1 - y0 - 1)))


def layer():
    return Image.new("RGBA", (W, H))


def blurred(draw_fn, radius):
    lay = layer()
    draw_fn(ImageDraw.Draw(lay))
    return lay.filter(ImageFilter.GaussianBlur(radius))


def wave(t, cycles=1, phase=0.0):
    """Seamless loop helper: sin over the loop, `cycles` whole turns."""
    return math.sin(TAU * (t * cycles) + phase)


# ── shapes ────────────────────────────────────────────────────────────────────────────────────────────────
def frond(d, x, y, ang, ln, col):
    a = math.radians(ang)
    top, bot = [], []
    for i in range(13):
        t = i / 12
        px = x + math.cos(a) * ln * t
        py = y + math.sin(a) * ln * t + t * t * ln * 0.45
        w = math.sin(math.pi * t) * ln * 0.13 + 1
        nx, ny = -math.sin(a), math.cos(a)
        top.append((px + nx * w, py + ny * w * 0.5 - w * 0.4))
        bot.append((px - nx * w * 0.3, py - ny * w * 0.3 + w * 0.6))
    d.polygon(top + bot[::-1], fill=col)
    mid = [(x, y)] + [((p[0] + q[0]) / 2, (p[1] + q[1]) / 2) for p, q in zip(top, bot)]
    d.line(mid, fill=lerp(col, (0, 0, 0), 0.25), width=S)
    return mid


def palm(d, x, y, h, lean=0.25, scale=1.0, sway=0.0, trunk=TRUNK, leaf=LEAF, leaf_d=LEAF_D, coconuts=True, lights=None):
    """Curved trunk from (x, y) up h px; sway -1..1 bends the top and swings the fronds.
    lights: a list to collect fairy-light spots into (trunk spiral, front side only, + along the long fronds)."""
    lean = lean + sway * 0.04
    pts = [(x + lean * h * (i / 20) ** 2, y - h * i / 20) for i in range(21)]
    ring = lerp(trunk, (60, 40, 30), 0.4)
    for i in range(20):
        w = (14 - 6 * i / 20) * scale * S
        d.line([pts[i], pts[i + 1]], fill=trunk, width=int(w))
        if i % 2 == 0 and trunk != leaf:
            d.line([(pts[i][0] - w / 2, pts[i][1]), (pts[i][0] + w / 2, pts[i][1] - 2)], fill=ring, width=max(1, S))
    tx, ty = pts[-1]
    sw = sway * 7
    mids = []
    for k, (ang, ln, col) in enumerate([(-170, 1.0, leaf_d), (-10, 1.0, leaf_d), (-140, 0.9, leaf), (-40, 0.95, leaf),
                                        (-195, 0.75, leaf), (15, 0.8, leaf), (-95, 0.6, leaf), (-65, 0.7, leaf_d)]):
        mids.append(frond(d, tx, ty, ang + sw * (1 + 0.3 * (k % 3)), 110 * scale * S * ln, col))
    if lights is not None:
        turns = max(3, round(h / (34 * S)))
        n = turns * 6
        for i in range(n):
            u = 0.12 + 0.84 * i / n
            ph = u * turns * TAU
            if math.sin(ph) < -0.2:                  # behind the trunk
                continue
            px, py = trunk_point(x, y, h, lean, h * u)
            w = (14 - 6 * u) * scale * S
            lights.append((px + math.cos(ph) * w * 0.55, py + 3 * S * math.sin(ph) * 0.3))
        for m in mids[:4]:                           # the four long fronds: a few drooping bulbs each
            for j in (4, 7, 10):
                lights.append((m[j][0], m[j][1] + 2 * S))
    if coconuts:
        for dx, dy in [(-8, 10), (6, 12), (-1, 18)]:
            cx, cy, r = tx + dx * scale * S, ty + dy * scale * S, 7 * scale * S
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(92, 60, 36))
    return tx, ty


def trunk_point(x, y, h, lean, up):
    t = up / h
    return (x + lean * h * t * t, y - up)


def cloud(d, x, y, w, col):
    for dx, dy, r in [(0, 0, 0.22), (0.2, -0.12, 0.26), (0.45, -0.05, 0.22), (0.65, 0.02, 0.16), (-0.18, 0.05, 0.14)]:
        rr = r * w
        d.ellipse([x + dx * w - rr, y + dy * w - rr * 0.6, x + dx * w + rr, y + dy * w + rr * 0.6], fill=col)
    d.rectangle([x - 0.3 * w, y, x + 0.8 * w, y + 0.12 * w], fill=col)


def starfish(d, x, y, rad, col, rot=0.3):
    pts = []
    for k in range(10):
        a = rot + k * math.pi / 5
        rr = rad if k % 2 == 0 else rad * 0.45
        pts.append((x + math.cos(a) * rr, y + math.sin(a) * rr * 0.6))
    d.polygon(pts, fill=col)


def low_island(d, x, base, w, h, col):
    d.chord([x - w / 2, base - h, x + w / 2, base + h], 180, 360, fill=col)
    d.rectangle([x - w / 2, base - 1, x + w / 2, base + 2 * S], fill=col)


def star_crowns(d, x, y, size, col, spin):
    for k in range(5):
        a = k * TAU / 5 + spin
        d.line([(x, y), (x + math.cos(a) * size, y + math.sin(a) * size)], fill=col, width=S * 2)


def title(img, x, y, size, col=CREAM, shadow=(20, 10, 40), face="DejaVuSans-Bold.ttf", centre=False, sub=None,
          sub_col=None, sub_size=None):
    d = ImageDraw.Draw(img)
    f = font(face, size * S)
    txt = "MARA KEY"
    if centre:
        x = x - d.textlength(txt, font=f) / 2
    d.text((x + 3 * S, y + 3 * S), txt, font=f, fill=shadow)
    d.text((x, y), txt, font=f, fill=col)
    if sub:
        fs = font(face, (sub_size or int(size * 0.28)) * S)
        sx = x + d.textlength(txt, font=f) - d.textlength(sub, font=fs)        # right edge under the title's
        d.text((sx, y + size * S * 1.12), sub, font=fs, fill=sub_col or lerp(col, shadow, 0.3))


class Ripples:
    """Short water lines that shimmer (colour) and drift a little, seamless."""

    def __init__(self, rnd, y0, y1, n, col, stops, sea_y0, sea_y1, xr=(0, None)):
        self.items = []
        for _ in range(n):
            y = rnd.uniform(y0, y1)
            t = (y - y0) / max(1, y1 - y0)
            self.items.append((rnd.uniform(xr[0], xr[1] or W), y, (20 + 70 * t) * S, max(1, int(S * (1 + t))),
                               rnd.uniform(0, TAU), rnd.choice([1, 2])))
        self.col, self.stops, self.sy0, self.sy1 = col, stops, sea_y0, sea_y1

    def draw(self, d, t):
        for x, y, ln, w, ph, cyc in self.items:
            k = 0.5 + 0.5 * wave(t, cyc, ph)
            base = grad_at(self.stops, (y - self.sy0) / (self.sy1 - self.sy0))
            dx = 10 * S * wave(t, 1, ph)
            d.line([(x + dx, y), (x + dx + ln, y)], fill=lerp(base, self.col, 0.35 + 0.65 * k), width=w)


def glitter(d, rnd_seed, cx, y0, rows, step, max_w, col_a, col_b, t, grow=True):
    """Sun / moon path on the water: stacked lines whose widths breathe."""
    r = random.Random(rnd_seed)
    for i in range(rows):
        y = y0 + i * step
        f = (i / rows) if grow else (1 - i / (rows * 1.3))
        base = max_w * (0.15 + 0.85 * f) * r.uniform(0.6, 1.2)
        ph, cyc = r.uniform(0, TAU), r.choice([1, 2, 3])
        w = base * (0.75 + 0.25 * wave(t, cyc, ph))
        x = cx + 6 * S * wave(t, 1, ph)
        d.line([(x - w, y), (x + w, y)], fill=lerp(col_a, col_b, i / rows), width=S)


# ── holidays: small touches on the same scenes, never a costume change ─────────────────────────────
HOLIDAYS = ["newyear", "valentines", "stpatricks", "easter", "july4", "halloween", "thanksgiving", "christmas"]
WARM = (255, 232, 180)                   # "clear" fairy lights: warm white
GOLD = [(255, 214, 120), (255, 244, 214), (246, 186, 92)]
RWB = [(232, 64, 72), (250, 250, 250), (80, 120, 245)]
PASTELS = [(248, 186, 212), (186, 216, 250), (250, 238, 160), (196, 236, 196), (222, 198, 250)]
PUMPKIN = (236, 128, 40)
SHAMROCK = (60, 176, 90)
_GLOW = {}


def glow_dot(img, x, y, r, col, a=1.0):
    """A small light with a soft halo; brightness a 0..1 (sprites cached in 8 steps)."""
    lvl = max(1, min(8, round(a * 8)))
    r_ = max(1, round(r))
    key = (r_, col, lvl)
    g = _GLOW.get(key)
    if g is None:
        size = r_ * 12
        c = size / 2
        g = Image.new("RGBA", (size, size))
        ImageDraw.Draw(g).ellipse([c - r_ * 3, c - r_ * 3, c + r_ * 3, c + r_ * 3], fill=col + (int(110 * lvl / 8),))
        g = g.filter(ImageFilter.GaussianBlur(r_ * 1.5))
        ImageDraw.Draw(g).ellipse([c - r_, c - r_, c + r_, c + r_],
                                  fill=lerp(col, (255, 255, 255), 0.45) + (int(255 * (0.4 + 0.6 * lvl / 8)),))
        _GLOW[key] = g
    img.alpha_composite(g, (int(x - g.width / 2), int(y - g.height / 2)))


def fairy_lights(img, spots, t, col=WARM, r=1.6):
    """Twinkle: each bulb breathes on its own whole-cycle beat, so the loop stays seamless."""
    for i, (x, y) in enumerate(spots):
        ph = (i * 2.399) % TAU
        a = 0.55 + 0.45 * wave(t, 1 + i % 3, ph)
        glow_dot(img, x, y, r * S, col, a)


def star5(d, x, y, rad, col, rot=-math.pi / 2):
    d.polygon([(x + math.cos(rot + k * math.pi / 5) * (rad if k % 2 == 0 else rad * 0.42),
                y + math.sin(rot + k * math.pi / 5) * (rad if k % 2 == 0 else rad * 0.42)) for k in range(10)], fill=col)


def tree_star(img, x, y, t, size=9):
    """The soft star on top of the tallest palm."""
    glow_dot(img, x, y, 4 * S, (255, 226, 150), 0.7 + 0.3 * wave(t, 2))
    star5(ImageDraw.Draw(img), x, y, size * S, (255, 236, 170))


def bat(d, x, y, size, flap, col):
    """Tiny bat silhouette; flap -1..1 lifts / drops the wing tips."""
    s, f = size, flap * size * 0.35
    d.polygon([(x - s, y - f), (x - s * 0.55, y - s * 0.1), (x - s * 0.3, y + s * 0.15), (x, y - s * 0.05),
               (x + s * 0.3, y + s * 0.15), (x + s * 0.55, y - s * 0.1), (x + s, y - f), (x + s * 0.4, y + s * 0.35),
               (x, y + s * 0.3), (x - s * 0.4, y + s * 0.35)], fill=col)
    d.ellipse([x - s * 0.14, y - s * 0.2, x + s * 0.14, y + s * 0.3], fill=col)


def bats(d, cx, cy, rx, ry, t, col, n=3, size=9):
    """Bats looping around a point (figure eights, whole turns per loop)."""
    for k in range(n):
        ph = k * TAU / n + 0.4
        x = cx + rx * math.cos(TAU * t + ph)
        y = cy + ry * math.sin(2 * (TAU * t + ph))
        bat(d, x, y, size * S * (1 - 0.15 * k), wave(t, 18 + 4 * k, ph), col)


def pumpkin(img, x, base, r, body=PUMPKIN, lit=0.0):
    """Carved pumpkin sitting on `base`; lit 0..1 makes the face glow (night)."""
    d = ImageDraw.Draw(img)
    rx, ry = r, r * 0.78
    cy = base - ry
    for dx, k in [(-0.45, 0.62), (0.45, 0.62), (0, 0.7)]:
        d.ellipse([x + dx * rx - rx * k, cy - ry, x + dx * rx + rx * k, cy + ry], fill=lerp(body, (0, 0, 0), 0.12 if dx else 0),
                  outline=lerp(body, (0, 0, 0), 0.3), width=S)
    d.rectangle([x - r * 0.08, cy - ry - r * 0.3, x + r * 0.08, cy - ry + 2], fill=(70, 96, 40))
    face = lerp((60, 30, 10), (255, 200, 90), lit)
    for sx in (-1, 1):
        d.polygon([(x + sx * r * 0.42, cy - r * 0.05), (x + sx * r * 0.18, cy - r * 0.05), (x + sx * r * 0.3, cy - r * 0.3)], fill=face)
    d.polygon([(x - r * 0.45, cy + r * 0.15), (x - r * 0.2, cy + r * 0.3), (x, cy + r * 0.18), (x + r * 0.2, cy + r * 0.3),
               (x + r * 0.45, cy + r * 0.15), (x + r * 0.2, cy + r * 0.45), (x - r * 0.2, cy + r * 0.45)], fill=face)
    if lit:
        glow_dot(img, x, cy + r * 0.1, r * 0.35, (255, 170, 70), lit * 0.6)


def egg(d, x, base, r, col, stripe):
    """Half an egg showing above the sand line `base`."""
    d.chord([x - r * 0.75, base - r * 1.25, x + r * 0.75, base + r * 1.25], 180, 360, fill=col)
    d.arc([x - r * 0.75, base - r * 0.9, x + r * 0.75, base + r * 0.9], 200, 340, fill=stripe, width=max(1, int(r * 0.22)))


def heart(d, x, y, w, col):
    r = w * 0.27
    d.ellipse([x - 2 * r, y - r, x, y + r], fill=col)
    d.ellipse([x, y - r, x + 2 * r, y + r], fill=col)
    d.polygon([(x - 1.95 * r, y + r * 0.3), (x + 1.95 * r, y + r * 0.3), (x, y + w * 0.62)], fill=col)


def shamrock(d, x, y, r, col):
    for a in (-math.pi / 2, math.pi / 6, 5 * math.pi / 6):        # three round leaves, each a pair of lobes
        for side in (-0.5, 0.5):
            hx = x + math.cos(a) * r * 0.6 + math.cos(a + math.pi / 2) * side * r * 0.42
            hy = y + math.sin(a) * r * 0.6 + math.sin(a + math.pi / 2) * side * r * 0.42
            d.ellipse([hx - r * 0.36, hy - r * 0.36, hx + r * 0.36, hy + r * 0.36], fill=col)
    d.line([(x, y), (x + r * 0.35, y + r * 1.2)], fill=lerp(col, (0, 0, 0), 0.25), width=max(1, int(r * 0.2)))


def leaf(d, x, y, size, rot, col):
    pts = []
    for k in range(12):
        a = k * TAU / 12
        rr = size * (1 if k % 3 == 0 else 0.6)
        pts.append((x + math.cos(a + rot) * rr, y + math.sin(a + rot) * rr * 0.55))
    d.polygon(pts, fill=col)


def leaves_on_water(d, rnd_seed, x0, x1, y0, y1, n, t, scale=1.0):
    r = random.Random(rnd_seed)
    cols = [(220, 110, 40), (196, 70, 40), (236, 170, 60)]
    for i in range(n):
        x, y, ph = r.uniform(x0, x1), r.uniform(y0, y1), r.uniform(0, TAU)
        k = (y - y0) / max(1, y1 - y0)
        leaf(d, x + 8 * S * scale * wave(t, 1, ph), y + 1.5 * S * scale * wave(t, 3, ph), (4 + 5 * k) * S * scale,
             ph + 0.3 * wave(t, 1, ph),
             cols[i % 3])


def fireworks(img, bursts, t, dim=1.0, dot=1.4):
    """Far-off bursts: (x, y, start 0..1, radius, colour list). Each lives ~1/4 loop: up-trail, burst, droop, fade."""
    d = ImageDraw.Draw(img)
    for bi, (x, y, start, rad, cols) in enumerate(bursts):
        p = ((t - start) % 1.0) / 0.26
        if p >= 1:
            continue
        if p < 0.25:                                   # the rocket going up: a short faint streak
            q = p / 0.25
            yy = y + (1 - q) * 60 * S * (dot / 1.4)
            d.line([(x, yy), (x, yy + 10 * S * (dot / 1.4))], fill=lerp(cols[0], (255, 255, 255), 0.5), width=S)
            continue
        q = (p - 0.25) / 0.75
        rr = rad * (1 - (1 - q) ** 3)
        fade = (1 - q) ** 1.5 * dim
        for k in range(16):
            a = k * TAU / 16 + bi
            px, py = x + math.cos(a) * rr, y + math.sin(a) * rr * 0.9 + q * q * 14 * S * (dot / 1.4)
            glow_dot(img, px, py, dot * S, cols[k % len(cols)], fade)


def sparkles(img, rnd_seed, x0, x1, y0, y1, n, t, cols=GOLD, size=1.3):
    """Gold glints on the water that wink in and out."""
    r = random.Random(rnd_seed)
    for i in range(n):
        x, y, ph = r.uniform(x0, x1), r.uniform(y0, y1), r.uniform(0, TAU)
        a = max(0.0, wave(t, r.choice([2, 3, 4]), ph))
        if a > 0.15:
            glow_dot(img, x, y, size * S, cols[i % len(cols)], a)


def bunting(d, p1, p2, sag, t, cols=RWB, n=9):
    """A string of little pennants between two points, swinging a touch."""
    swing = 3 * S * wave(t, 1)
    pts = [(p1[0] + (p2[0] - p1[0]) * u + swing * math.sin(math.pi * u), p1[1] + (p2[1] - p1[1]) * u + math.sin(math.pi * u) * sag)
           for u in [i / (n * 2) for i in range(n * 2 + 1)]]
    d.line(pts, fill=(90, 70, 70), width=S)
    for k in range(n):
        a, b = pts[2 * k], pts[2 * k + 2]
        m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 + 11 * S)
        d.polygon([a, b, m], fill=cols[k % len(cols)])


# ── duck (optional helper, see module doc)───────────────────────────────────────────────────────────────
def duck_for(where):
    path = os.environ.get("MARA_ART_DUCK")
    if not path:
        return None, None
    sys.path.insert(0, path)
    import duck  # noqa: PLC0415
    d_ = duck.pick(random.Random(), where=where)
    return duck, d_


# ── scenes ────────────────────────────────────────────────────────────────────────────────────────────────
class Scene:
    name = ""

    def __init__(self, holiday=None):
        self.hol = holiday
        self.duckmod, self.duck = duck_for(f"mara-key-{self.name}")
        self.build()

    @property
    def out_name(self):
        return f"{self.name}@{self.hol}" if self.hol else self.name

    def lights(self):
        """A list for palm() to fill with fairy-light spots, only at Christmas."""
        return [] if self.hol == "christmas" else None

    def put_duck(self, img, x, y, length=13):
        if self.duck:
            self.duckmod.paste(img, self.duck, x, y, length * S, alpha=0.75)

    def frame(self, t):
        img = self.compose(t)
        return img.convert("RGB").reduce(S)


class Cay(Scene):
    name = "island-cay"
    SKY = [(0, (92, 60, 190)), (0.55, (170, 120, 230)), (1, (255, 196, 170))]
    SEA = [(0, (70, 80, 170)), (0.35, (40, 140, 170)), (1, (30, 90, 130))]

    def build(self):
        rnd = random.Random(1)
        self.hz = hz = int(H * 0.56)
        back = layer()
        vgrad(back, self.SKY, 0, hz)
        vgrad(back, self.SEA, hz, H)
        d = ImageDraw.Draw(back)
        d.ellipse([1500 * S, hz - 120 * S, 1620 * S, hz], fill=(255, 226, 170))
        d.rectangle([0, hz, W, hz + S], fill=(255, 220, 200))
        self.back = back
        self.clouds = []
        for c, x, y, w in [((235, 215, 250), 300, 70, 160), ((230, 205, 248), 1150, 55, 120), ((240, 220, 250), 1330, 34, 80)]:
            lay = Image.new("RGBA", (int(w * 1.4 * S), int(w * 0.6 * S)))
            if self.hol == "valentines" and x == 1150:      # one cloud drifts by in a heart shape
                heart(ImageDraw.Draw(lay), w * 0.7 * S, w * 0.2 * S, w * 0.5 * S, (250, 200, 226))
            else:
                cloud(ImageDraw.Draw(lay), w * 0.35 * S, w * 0.3 * S, w * S, c)
            self.clouds.append((lay, (x - w * 0.35) * S, (y - w * 0.3) * S, rnd.uniform(0, TAU)))
        self.ripples = Ripples(rnd, hz + 6 * S, H, 70, (120, 200, 220), self.SEA, hz, H)
        cx, cy = self.cx, self.cy = 1000 * S, hz + 70 * S

        def halo(hd):
            hd.ellipse([cx - 420 * S, cy - 40 * S, cx + 420 * S, cy + 70 * S], fill=LAGOON + (150,))
            hd.ellipse([cx - 330 * S, cy - 28 * S, cx + 330 * S, cy + 48 * S], fill=(150, 240, 225, 200))
        mid = blurred(halo, 14 * S)
        d = ImageDraw.Draw(mid)
        d.chord([cx - 250 * S, cy - 50 * S, cx + 250 * S, cy + 50 * S], 180, 360, fill=SAND)
        d.chord([cx - 250 * S, cy - 14 * S, cx + 250 * S, cy + 30 * S], 0, 180, fill=SAND_D)
        d.rectangle([cx - 250 * S, cy - 1 * S, cx + 250 * S, cy + 8 * S], fill=SAND_D)
        if self.hol == "stpatricks":                         # a shamrock where the starfish lies
            shamrock(d, cx - 160 * S, cy - 30 * S, 14 * S, SHAMROCK)
        else:
            starfish(d, cx - 160 * S, cy - 26 * S, 16 * S, (240, 120, 110))
        d.pieslice([cx + 170 * S, cy - 36 * S, cx + 192 * S, cy - 14 * S], 180, 360, fill=(250, 210, 220))

        def sand_y(dx):                                      # top of the sandbar at cx + dx
            return cy - 50 * S * math.sqrt(max(0.0, 1 - (dx / (250 * S)) ** 2))
        if self.hol == "easter":
            for k, dx in enumerate([-110, 25, 150]):
                egg(d, cx + dx * S, sand_y(dx * S) + 16 * S, 10 * S, PASTELS[k], PASTELS[k + 2])
        if self.hol == "halloween":
            pumpkin(mid, cx + 140 * S, sand_y(140 * S) + 14 * S, 15 * S)
        self.mid = mid
        self.front = layer()
        title(self.front, 70 * S, 110 * S, 92, sub="arcade island oasis")

    def compose(self, t):
        img = self.back.copy()
        for lay, x, y, ph in self.clouds:
            img.alpha_composite(lay, (int(x + 28 * S * wave(t, 1, ph)), int(y + 3 * S * wave(t, 2, ph))))
        d = ImageDraw.Draw(img)
        self.ripples.draw(d, t)
        glitter(d, 11, 1560 * S, self.hz + 6 * S, 16, 5 * S, 110 * S, (255, 214, 186), (255, 200, 176), t)
        if self.hol == "thanksgiving":
            leaves_on_water(d, 51, 300 * S, 1800 * S, self.hz + 30 * S, H - 30 * S, 9, t)
        if self.hol == "newyear":
            sparkles(img, 52, 400 * S, 1800 * S, self.hz + 10 * S, H - 20 * S, 26, t)
        img.alpha_composite(self.mid)
        d = ImageDraw.Draw(img)
        cx, cy = self.cx, self.cy
        lights = self.lights()
        top = palm(d, cx - 40 * S, cy - 30 * S, 200 * S, lean=0.35, scale=1.2, sway=wave(t, 2), lights=lights)
        palm(d, cx + 90 * S, cy - 28 * S, 130 * S, lean=-0.3, scale=0.85, sway=wave(t, 2, 1.3), lights=lights)
        if lights:
            fairy_lights(img, lights, t)
            tree_star(img, top[0], top[1] - 6 * S, t)
        if self.hol == "july4":
            sw = wave(t, 2)
            bunting(d, trunk_point(cx - 40 * S, cy - 30 * S, 200 * S, 0.35 + sw * 0.04, 96 * S),
                    trunk_point(cx + 90 * S, cy - 28 * S, 130 * S, -0.3 + wave(t, 2, 1.3) * 0.04, 80 * S), 16 * S, t)
        self.put_duck(img, cx + 300 * S + 6 * S * wave(t, 1), cy + 22 * S + 1.5 * S * wave(t, 3))
        img.alpha_composite(self.front)
        return img


class Chart(Scene):
    name = "island-chart"
    CAYS = [(640, 250, 150, 70, 4, False), (860, 175, 240, 150, 40, True), (1080, 230, 110, 50, 2, False),
            (1220, 160, 170, 80, 6, False), (1390, 215, 90, 40, 1, False), (1530, 150, 130, 60, 3, False),
            (1640, 255, 70, 34, 0, False)]
    ROUTE = [(160, 300), (300, 250), (430, 290), (560, 330), (760, 322), (980, 300), (1150, 300), (1310, 230),
             (1460, 280), (1528, 150)]

    def build(self):
        rnd = random.Random(2)
        back = layer()
        vgrad(back, [(0, (52, 34, 120)), (0.5, (36, 96, 150)), (1, (52, 34, 120))])
        d = ImageDraw.Draw(back)
        for x in range(0, W, 120 * S):
            d.line([(x, 0), (x, H)], fill=(80, 90, 170), width=S)
        for y in range(0, H, 120 * S):
            d.line([(0, y), (W, y)], fill=(80, 90, 170), width=S)
        self.back = back
        self.waves = [(rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(0, TAU)) for _ in range(60)]
        self.reef = []
        for i in range(80):
            t = i / 79
            self.reef.append(((560 + t * 1160) * S, (325 - 108 * math.sin(t * math.pi)) * S, rnd.uniform(0, TAU)))
        mid = layer()
        crowns = []
        for x, y, w, h, n, atoll in self.CAYS:
            x, y, w, h = x * S, y * S, w * S, h * S
            mid.alpha_composite(blurred(lambda g: g.ellipse([x - w * 0.95, y - h, x + w * 0.95, y + h], fill=LAGOON + (150,)), 16 * S))
            mid.alpha_composite(blurred(lambda g: g.ellipse([x - w * 0.72, y - h * 0.74, x + w * 0.72, y + h * 0.74],
                                                            fill=(140, 235, 220, 255)), 5 * S))
            d = ImageDraw.Draw(mid)
            pts = []
            for k in range(28):
                a, j = k * TAU / 28, rnd.uniform(0.88, 1.06)
                pts.append((x + math.cos(a) * w * 0.55 * j, y + math.sin(a) * h * 0.55 * j))
            d.polygon(pts, fill=SAND)
            if atoll:
                d.ellipse([x - w * 0.47, y - h * 0.47, x + w * 0.47, y + h * 0.47], fill=LEAF)
                d.ellipse([x - w * 0.3, y - h * 0.3, x + w * 0.3, y + h * 0.3], fill=(110, 225, 215))
                d.ellipse([x - w * 0.22, y - h * 0.22, x + w * 0.22, y + h * 0.22], fill=(60, 180, 190))
                self.lagoon = (x, y, w * 0.22, h * 0.22)
            for _ in range(n):
                if atoll:
                    a, rr = rnd.uniform(0, TAU), rnd.uniform(0.32, 0.44)
                    px, py = x + math.cos(a) * w * rr, y + math.sin(a) * h * rr
                else:
                    px, py = x + rnd.uniform(-0.3, 0.3) * w, y + rnd.uniform(-0.25, 0.25) * h
                crowns.append((px, py, rnd.uniform(6, 10) * S, LEAF_D if atoll else LEAF, px))
        if self.hol == "easter":                             # three eggs hidden on the atoll's sand ring
            d = ImageDraw.Draw(mid)
            x, y, w, h = 860 * S, 175 * S, 240 * S, 150 * S
            for k, a in enumerate([2.3, 3.6, 0.5]):
                ex, ey = x + math.cos(a) * w * 0.51, y + math.sin(a) * h * 0.51
                d.ellipse([ex - 5 * S, ey - 7 * S, ex + 5 * S, ey + 7 * S], fill=PASTELS[k], outline=PASTELS[k + 2], width=S)
        self.mid, self.crowns = mid, crowns
        self.route = [(x * S, y * S) for x, y in self.ROUTE]
        front = layer()
        d = ImageDraw.Draw(front)
        d.text((60 * S, 112 * S), "MARA KEY", font=font("DejaVuSerif-Bold.ttf", 54 * S), fill=CREAM)
        d.text((64 * S, 176 * S), "uncharted since insert coin", font=font("DejaVuSerif-Bold.ttf", 20 * S), fill=(200, 190, 240))
        self.front = front

    def dashes(self, d, t):
        dash, period = 16 * S, 32 * S
        off = (t * period * 3) % period          # marching dashes: whole periods per loop
        dist = 0.0
        for (x0, y0), (x1, y1) in zip(self.route, self.route[1:]):
            seg = math.hypot(x1 - x0, y1 - y0)
            s = (off - dist) % period - period
            while s < seg:
                a, b = max(0.0, s), min(seg, s + dash)
                if b > a:
                    col = RWB[int((dist + s - off) // period) % 3] if self.hol == "july4" else CREAM
                    d.line([(x0 + (x1 - x0) * a / seg, y0 + (y1 - y0) * a / seg),
                            (x0 + (x1 - x0) * b / seg, y0 + (y1 - y0) * b / seg)], fill=col, width=3 * S)
                s += period
            dist += seg

    def compose(self, t):
        img = self.back.copy()
        d = ImageDraw.Draw(img)
        for x, y, ph in self.waves:
            yy = y + 4 * S * wave(t, 1, ph)
            d.arc([x, yy, x + 24 * S, yy + 12 * S], 200, 340, fill=(110, 150, 210), width=S)
        reef_hi = (255, 222, 140) if self.hol == "newyear" else (190, 240, 245)   # New Year: the reef glints gold
        for x, y, ph in self.reef:
            k = 0.5 + 0.5 * wave(t, 2, ph)
            r = (1.5 + k) * S
            d.ellipse([x - r, y - r, x + r, y + r], fill=lerp((90, 150, 190), reef_hi, k))
        if self.hol == "thanksgiving":
            leaves_on_water(d, 53, 200 * S, 1800 * S, 20 * S, H - 20 * S, 10, t)
        img.alpha_composite(self.mid)
        d = ImageDraw.Draw(img)
        for px, py, sz, col, spin in self.crowns:
            star_crowns(d, px, py, sz, col, spin + 0.12 * wave(t, 2, spin))
        if self.hol == "christmas":                          # a light on each palm crown round the atoll
            fairy_lights(img, [(px, py) for px, py, sz, col, spin in self.crowns if col == LEAF_D], t, r=1.8)
        self.dashes(d, t)
        tx, ty = 1530 * S, 150 * S
        k = (12 + 3 * wave(t, 4)) * S
        if self.hol == "valentines":                         # X marks the spot ... as a heart
            heart(d, tx, ty - k * 0.5, k * 2.2, (230, 70, 110))
        elif self.hol == "stpatricks":
            shamrock(d, tx, ty - 2 * S, k * 1.1, SHAMROCK)
        elif self.hol == "halloween":
            pumpkin(img, tx, ty + k, k * 1.1)
        else:
            d.line([(tx - k, ty - k), (tx + k, ty + k)], fill=(230, 70, 90), width=6 * S)
            d.line([(tx - k, ty + k), (tx + k, ty - k)], fill=(230, 70, 90), width=6 * S)
        # compass rose, rocking gently
        ccx, ccy, rot = 500 * S, 150 * S, math.radians(5) * wave(t, 1)
        for i, ln in enumerate([60, 30] * 4):
            a = i * math.pi / 4 - math.pi / 2 + rot
            p = (ccx + math.cos(a) * ln * S, ccy + math.sin(a) * ln * S)
            q1 = (ccx + math.cos(a + 0.35) * 12 * S, ccy + math.sin(a + 0.35) * 12 * S)
            q2 = (ccx + math.cos(a - 0.35) * 12 * S, ccy + math.sin(a - 0.35) * 12 * S)
            d.polygon([p, q1, (ccx, ccy), q2], fill=CREAM if i % 2 == 0 else (190, 170, 240))
        d.text((ccx - 9 * S, ccy - 92 * S), "N", font=font("DejaVuSans-Bold.ttf", 24 * S), fill=CREAM)
        lx, ly, lw, lh = self.lagoon       # duck paddles around the atoll lagoon, facing right
        self.put_duck(img, lx + lw * 0.45 * wave(t, 1), ly + lh * 0.3 * wave(t, 1, math.pi / 2) + 4 * S, 11)
        img.alpha_composite(self.front)
        return img


class Night(Scene):
    name = "island-night"
    SKY = [(0, (14, 8, 38)), (0.6, (44, 24, 96)), (1, (96, 58, 160))]
    SEA = [(0, (40, 30, 100)), (1, (10, 14, 40))]
    SIL = (22, 14, 48)

    def build(self):
        rnd = random.Random(3)
        self.hz = hz = int(H * 0.6)
        back = layer()
        vgrad(back, self.SKY, 0, hz)
        vgrad(back, self.SEA, hz, H)
        moon, halo = (250, 244, 225), (200, 180, 255, 70)
        mr = 46 * S
        if self.hol == "halloween":                          # orange-tinted moon
            moon, halo = (255, 206, 150), (255, 150, 90, 70)
        elif self.hol == "thanksgiving":                     # harvest moon: bigger, amber
            moon, halo, mr = (255, 214, 150), (255, 180, 100, 80), 60 * S
        self.mx, self.my, self.mr = mx, my, _ = 820 * S, 90 * S, mr
        back.alpha_composite(blurred(lambda g: g.ellipse([mx - mr * 2.4, my - mr * 2.4, mx + mr * 2.4, my + mr * 2.4],
                                                         fill=halo), 30 * S))
        d = ImageDraw.Draw(back)
        d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=moon)
        d.ellipse([mx - mr * 0.2, my - mr * 0.5, mx + mr * 0.15, my - mr * 0.15], fill=lerp(moon, (0, 0, 0), 0.08))
        self.back = back
        self.stars = []
        for _ in range(260):
            x, y = rnd.uniform(0, W), rnd.uniform(0, hz - 10 * S)
            if math.hypot(x - mx, y - my) < mr * 1.6:
                continue
            self.stars.append((x, y, rnd.choice([1, 1, 1, 2, 2, 3]) * S / 2, rnd.uniform(0, TAU), rnd.choice([1, 2, 3]),
                               lerp((255, 250, 235), (120, 100, 180), rnd.uniform(0, 0.6))))
        self.ripples = Ripples(rnd, hz + 8 * S, H, 50, (80, 80, 165), self.SEA, hz, H)
        self.cx, self.cy = cx, cy = 1280 * S, hz + 26 * S
        mid = layer()
        d = ImageDraw.Draw(mid)
        d.chord([cx - 300 * S, cy - 44 * S, cx + 300 * S, cy + 44 * S], 180, 360, fill=self.SIL)
        d.rectangle([cx - 300 * S, cy - 1, cx + 300 * S, cy + 3 * S], fill=self.SIL)
        self.lx, self.ly = lx, ly = cx + 210 * S, cy - 40 * S
        d.line([(lx, ly), (lx, ly - 46 * S)], fill=self.SIL, width=5 * S)

        def ground(dx):                                      # top of the island silhouette at cx + dx
            return cy - 44 * S * math.sqrt(max(0.0, 1 - (dx / (300 * S)) ** 2))
        if self.hol == "easter":                             # eggs at the palms' feet, caught by the lantern light
            for k, dx in enumerate([-120, 40, 165]):
                egg(d, cx + dx * S, ground(dx * S) + 12 * S, 8 * S, lerp(PASTELS[k], self.SIL, 0.35),
                    lerp(PASTELS[k + 2], self.SIL, 0.35))
        self.ground = ground
        self.mid = mid
        # lantern colours: glow, dim body, bright body, reflection
        self.lamp = {"valentines": ((255, 140, 190), (200, 90, 140), (255, 205, 228), (210, 120, 170)),
                     "stpatricks": ((120, 230, 120), (70, 150, 80), (196, 255, 186), (110, 190, 110))}.get(
            self.hol, ((255, 190, 90), (200, 140, 70), (255, 222, 140), (200, 150, 90)))
        g = Image.new("RGBA", (180 * S, 160 * S))
        ImageDraw.Draw(g).ellipse([20 * S, 20 * S, 160 * S, 140 * S], fill=self.lamp[0] + (120,))
        self.glow = g.filter(ImageFilter.GaussianBlur(20 * S))
        self.glow_a = self.glow.getchannel("A")
        self.front = layer()
        d = ImageDraw.Draw(self.front)
        f = font("DejaVuSans-Bold.ttf", 78 * S)
        d.text((83 * S, 123 * S), "MARA KEY", font=f, fill=(10, 6, 30))
        d.text((80 * S, 120 * S), "MARA KEY", font=f, fill=(236, 226, 255))

    def compose(self, t):
        img = self.back.copy()
        d = ImageDraw.Draw(img)
        for x, y, r, ph, cyc, col in self.stars:
            k = 0.55 + 0.45 * wave(t, cyc, ph)
            c = lerp(grad_at(self.SKY, y / self.hz), col, k)
            d.ellipse([x - r, y - r, x + r, y + r], fill=c)
        # one shooting star per loop
        if 0.30 <= t < 0.36:
            p = (t - 0.30) / 0.06
            x0, y0 = (1500 - 500 * p) * S, (30 + 110 * p) * S
            for i in range(12):
                a = (1 - i / 12) * (1 - p * 0.7)
                d.line([(x0 + i * 9 * S, y0 - i * 2 * S), (x0 + (i + 1) * 9 * S, y0 - (i + 1) * 2 * S)],
                       fill=lerp(grad_at(self.SKY, y0 / self.hz), (255, 250, 235), a), width=2 * S)
        if self.hol in ("newyear", "july4"):                 # far-off fireworks just over the horizon
            cols = GOLD + [(220, 190, 255)] if self.hol == "newyear" else RWB
            fireworks(img, [(560 * S, self.hz - 80 * S, 0.0, 34 * S, cols), (1080 * S, self.hz - 120 * S, 0.3, 42 * S, cols),
                            (1720 * S, self.hz - 70 * S, 0.55, 30 * S, cols), (640 * S, self.hz - 130 * S, 0.9, 28 * S, cols)], t)
            d = ImageDraw.Draw(img)
        self.ripples.draw(d, t)
        mc = (255, 214, 160) if self.hol in ("halloween", "thanksgiving") else (250, 240, 220)
        glitter(d, 31, self.mx, self.hz + 4 * S, 40, 3.4 * S, 100 * S, mc, (90, 80, 170), t)
        if self.hol == "newyear":
            sparkles(img, 32, 300 * S, 1800 * S, self.hz + 10 * S, H - 16 * S, 22, t)
        img.alpha_composite(self.mid)
        d = ImageDraw.Draw(img)
        cx, cy, sil = self.cx, self.cy, self.SIL
        if self.hol == "halloween":
            bats(d, self.mx, self.my + 10 * S, 140 * S, 36 * S, t, (16, 8, 30))
        lights = self.lights()
        top = palm(d, cx - 30 * S, cy - 30 * S, 210 * S, lean=0.32, scale=1.2, sway=wave(t, 2), trunk=sil, leaf=sil, leaf_d=sil,
                   coconuts=False, lights=lights)
        palm(d, cx + 120 * S, cy - 24 * S, 140 * S, lean=-0.35, scale=0.9, sway=wave(t, 2, 1.1), trunk=sil, leaf=sil, leaf_d=sil,
             coconuts=False, lights=lights)
        p1 = trunk_point(cx - 30 * S, cy - 30 * S, 210 * S, 0.32, 70 * S)
        p2 = trunk_point(cx + 120 * S, cy - 24 * S, 140 * S, -0.35, 64 * S)
        swing = 6 * S * wave(t, 1)
        sag = [(p1[0] + (p2[0] - p1[0]) * u + swing * math.sin(math.pi * u),
                p1[1] + (p2[1] - p1[1]) * u + math.sin(math.pi * u) * 34 * S) for u in [i / 20 for i in range(21)]]
        d.line(sag, fill=sil, width=7 * S)
        d.line([(x, y - 5 * S) for x, y in sag[3:-3]], fill=(70, 50, 120), width=S)
        if lights:
            fairy_lights(img, lights, t)
            tree_star(img, top[0], top[1] - 6 * S, t)
        # lantern: flickers (a few whole cycles at different speeds, so it never looks regular)
        fl = 0.78 + 0.12 * wave(t, 7) + 0.07 * wave(t, 13, 1.0) + 0.03 * wave(t, 29, 2.0)
        g = self.glow.copy()
        g.putalpha(self.glow_a.point(lambda v: int(v * fl)))
        lx, ly = self.lx, self.ly
        img.alpha_composite(g, (int(lx - 90 * S), int(ly - 126 * S)))
        d = ImageDraw.Draw(img)
        _, dim, bright, refl = self.lamp
        d.rectangle([lx - 9 * S, ly - 68 * S, lx + 9 * S, ly - 46 * S], fill=lerp(dim, bright, fl),
                    outline=sil, width=2 * S)
        for i in range(10):
            y = self.hz + 36 * S + i * 6 * S
            w = (6 + i * 3) * S * (0.8 + 0.2 * wave(t, 2, i))
            d.line([(lx - w, y), (lx + w, y)], fill=lerp((90, 70, 120), refl, fl * (1 - i / 14)), width=S)
        if self.hol == "halloween":                          # carved pumpkin by the lantern, its face flickering too
            pumpkin(img, lx - 34 * S, self.ground(lx - 34 * S - cx) + 4 * S, 13 * S, body=lerp(PUMPKIN, sil, 0.45), lit=fl)
        self.put_duck(img, self.mx - 170 * S + 8 * S * wave(t, 1), self.hz + 70 * S + 1.5 * S * wave(t, 3), 12)
        img.alpha_composite(self.front)
        return img


class Sundown(Scene):
    name = "island-sundown"
    SKY = [(0, (60, 30, 130)), (0.45, (160, 70, 190)), (0.8, (250, 130, 150)), (1, (255, 200, 140))]
    SEA = [(0, (190, 100, 170)), (0.4, (90, 60, 150)), (1, (40, 30, 90))]
    SIL = (40, 18, 70)

    def build(self):
        rnd = random.Random(4)
        self.hz = hz = int(H * 0.62)
        self.base = hz + 2 * S
        self.sky = layer()
        vgrad(self.sky, self.SKY, 0, hz)
        self.sea = layer()
        vgrad(self.sea, self.SEA, hz, H)
        self.sx, self.sy, self.sr = 960 * S, hz - 10 * S, 120 * S
        self.clouds = []
        for c, x, y, w in [((230, 130, 190), 1560, 60, 110), ((210, 110, 190), 560, 50, 90)]:
            lay = Image.new("RGBA", (int(w * 1.4 * S), int(w * 0.6 * S)))
            if self.hol == "valentines" and x == 1560:
                heart(ImageDraw.Draw(lay), w * 0.7 * S, w * 0.2 * S, w * 0.5 * S, (240, 130, 180))
            else:
                cloud(ImageDraw.Draw(lay), w * 0.35 * S, w * 0.3 * S, w * S, c)
            self.clouds.append((lay, (x - w * 0.35) * S, (y - w * 0.3) * S, rnd.uniform(0, TAU)))
        land = layer()
        d = ImageDraw.Draw(land)
        base, sil = self.base, self.SIL
        low_island(d, 150 * S, base, 140 * S, 9 * S, lerp(sil, (160, 80, 150), 0.45))
        for x, w_, h_ in [(720, 200, 24), (1250, 300, 30), (1520, 120, 16), (1700, 160, 20), (1850, 70, 10)]:
            low_island(d, x * S, base, w_ * S, h_ * S, sil)
        d.polygon([(1590 * S, base), (1594 * S, base - 40 * S), (1602 * S, base - 58 * S), (1622 * S, base - 52 * S),
                   (1630 * S, base - 30 * S), (1634 * S, base)], fill=sil)
        if self.hol == "easter":                             # pastel eggs on the nearest key, the only colour on it
            for k, dx in enumerate([-40, -5, 30]):
                egg(d, (720 + dx) * S, base - 24 * S * math.sqrt(1 - (dx / 100) ** 2) + 9 * S, 7 * S, PASTELS[k], PASTELS[k + 2])
        self.land = land
        self.pennant = {"stpatricks": SHAMROCK, "easter": PASTELS[4], "july4": RWB[2]}.get(self.hol, (250, 150, 170))
        self.palms = [(690, 115, 0.3), (760, 85, -0.25), (1200, 130, 0.35), (1290, 95, -0.3), (1700, 70, 0.25)]
        self.front = layer()
        title(self.front, self.sx, 22 * S, 60, shadow=(40, 18, 70), centre=True)

    def sun(self, img, t):
        sx, sy, sr = self.sx, self.sy, self.sr
        lay = Image.new("RGBA", (2 * sr, 2 * sr))
        d = ImageDraw.Draw(lay)
        d.ellipse([0, 0, 2 * sr - 1, 2 * sr - 1], fill=(255, 214, 150))
        step = 14 * S
        top = sr - 60 * S                         # bands start 60 px above the centre, slide down one step per loop
        y = top + (t * step) - step
        while y < 2 * sr:
            th = (2 + (y - top) / step) * S
            if y + th > top and th > 0:
                d.rectangle([0, max(top, y), 2 * sr, y + th], fill=(0, 0, 0, 0))
            y += step
        img.alpha_composite(lay, (sx - sr, sy - sr))

    def compose(self, t):
        img = self.sky.copy()
        self.sun(img, t)
        if self.hol in ("newyear", "july4"):
            cols = GOLD + [(220, 190, 255)] if self.hol == "newyear" else RWB
            fireworks(img, [(470 * S, self.hz - 120 * S, 0.0, 32 * S, cols), (1420 * S, self.hz - 150 * S, 0.3, 40 * S, cols),
                            (1780 * S, self.hz - 100 * S, 0.55, 28 * S, cols), (280 * S, self.hz - 160 * S, 0.9, 26 * S, cols)], t)
        if self.hol == "halloween":                          # bats crossing the sun
            bats(ImageDraw.Draw(img), self.sx, self.sy - 50 * S, 170 * S, 30 * S, t, self.SIL, size=10)
        img.alpha_composite(self.sea)
        d = ImageDraw.Draw(img)
        if self.hol == "thanksgiving":
            leaves_on_water(d, 54, 200 * S, 1800 * S, self.hz + 40 * S, H - 20 * S, 9, t)
        glitter(d, 41, self.sx, self.hz + 4 * S, 26, 4.5 * S, self.sr * 0.9, (255, 190, 150), (255, 170, 150), t, grow=False)
        img.alpha_composite(self.land)
        d = ImageDraw.Draw(img)
        base, sil = self.base, self.SIL
        lights = self.lights()
        for i, (x, h_, lean) in enumerate(self.palms):
            tp = palm(d, x * S, base - 14 * S, h_ * S, lean=lean, scale=0.85, sway=wave(t, 2, i * 0.9),
                      trunk=sil, leaf=sil, leaf_d=sil, coconuts=False, lights=lights)
            if lights and i == 2:
                star_at = tp
        if lights:
            fairy_lights(img, lights, t, r=1.4)
            tree_star(img, star_at[0], star_at[1] - 5 * S, t, size=7)
        # sailboat bobbing, pennant fluttering
        bx0, by0 = 330 * S, base - 6 * S + 2.5 * S * wave(t, 2)
        tilt = 3 * S * wave(t, 2, 0.8)
        d.polygon([(bx0 - 46 * S, by0 - 14 * S - tilt), (bx0 + 50 * S, by0 - 14 * S + tilt), (bx0 + 34 * S, by0 + 2 * S),
                   (bx0 - 34 * S, by0 + 2 * S)], fill=sil)
        mt = (bx0 + tilt * 1.5, by0 - 120 * S)
        d.line([(bx0, by0 - 14 * S), mt], fill=sil, width=4 * S)
        d.polygon([(mt[0] + 4 * S, mt[1] + 4 * S), (bx0 + 4 * S, by0 - 22 * S), (bx0 + 62 * S, by0 - 22 * S)], fill=sil)
        d.polygon([(mt[0] - 4 * S, mt[1] + 24 * S), (bx0 - 4 * S, by0 - 22 * S), (bx0 - 44 * S, by0 - 22 * S)], fill=sil)
        fy = 4 * S * wave(t, 6)
        d.polygon([(mt[0], mt[1] - 12 * S), (mt[0] + 11 * S, mt[1] - 9 * S + fy * 0.5), (mt[0] + 22 * S, mt[1] - 6 * S + fy),
                   (mt[0] + 11 * S, mt[1] - 3 * S + fy * 0.5), (mt[0], mt[1])], fill=self.pennant)
        # reflection of everything above the waterline, rippling
        refl = img.crop((0, base - 200 * S, W, base)).transpose(Image.FLIP_TOP_BOTTOM)
        mask = Image.new("L", refl.size, 0)
        md = ImageDraw.Draw(mask)
        for y in range(refl.height):
            md.line([(0, y), (W, y)], fill=int(80 * (1 - y / refl.height)))
        band = 4 * S
        for y in range(0, refl.height, band):
            dx = int(3 * S * (y / refl.height + 0.3) * wave(t, 3, y * 0.08))
            img.paste(refl.crop((0, y, W, y + band)), (dx, base + y), mask.crop((0, y, W, y + band)))
        for lay, x, y, ph in self.clouds:
            img.alpha_composite(lay, (int(x + 24 * S * wave(t, 1, ph)), int(y + 3 * S * wave(t, 2, ph))))
        self.put_duck(img, 1760 * S + 5 * S * wave(t, 1), base + 30 * S + 1.5 * S * wave(t, 3), 12)
        img.alpha_composite(self.front)
        return img


SCENES = {"cay": Cay, "chart": Chart, "night": Night, "sundown": Sundown}


def render(cls, out, fps, secs, still, holiday=None, at=0.0):
    sc = cls(holiday)
    if sc.duck:
        print(f"{sc.out_name}: duck = {sc.duck}")
    if still:
        sc.frame(at).save(out / f"{sc.out_name}.png")
        return out / f"{sc.out_name}.png"
    n = int(round(fps * secs))
    path = out / f"{sc.out_name}.mp4"
    ff = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                           "-s", f"{W1}x{H1}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "slow",
                           "-tune", "fastdecode", "-crf", "20", "-g", str(fps * 2), "-pix_fmt", "yuv420p",
                           "-movflags", "+faststart", "-an", str(path)], stdin=subprocess.PIPE)
    for i in range(n):
        ff.stdin.write(sc.frame(i / n).tobytes())
    ff.stdin.close()
    if ff.wait():
        sys.exit(f"ffmpeg failed on {path}")
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="art/build", help="output folder (default art/build)")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--secs", type=float, default=12.0, help="loop length (keep the default: motion is tuned to it)")
    ap.add_argument("--only", default=",".join(SCENES), help="comma list of: " + ", ".join(SCENES))
    ap.add_argument("--still", action="store_true", help="write one frame as PNG instead of a video")
    ap.add_argument("--at", type=float, default=0.0, help="with --still: loop moment 0..1 (default 0)")
    ap.add_argument("--holiday", default="", help="comma list of: " + ", ".join(HOLIDAYS) + "; or all")
    a = ap.parse_args()
    hols = HOLIDAYS if a.holiday == "all" else [h.strip() for h in a.holiday.split(",") if h.strip()] or [None]
    bad = [h for h in hols if h and h not in HOLIDAYS]
    if bad:
        sys.exit(f"unknown holiday: {', '.join(bad)} (known: {', '.join(HOLIDAYS)})")
    if not a.still and not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is missing")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for hol in hols:
        for key in a.only.split(","):
            print(render(SCENES[key.strip()], out, a.fps, a.secs, a.still, hol, a.at))


if __name__ == "__main__":
    main()
