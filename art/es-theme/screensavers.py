#!/usr/bin/env python3
"""Mara Key screensaver loops: the four island scenes as 16:9 videos for the cabinet screen.

    python3 art/es-theme/screensavers.py [--out DIR] [--fps 30] [--secs 60] [--only cay,chart,sundown,night]
                                         [--still] [--sheet] [--jobs 4] [--holiday NAME,...|all]

Each video is the "big screen" partner of the marquee scene with the same name (island-cay.mp4 <-> island-cay),
so the screensaver sync (ON_SCREENSAVER="match") puts the matching scene on the marquee while it plays.
The motion is a seamless 12 s loop (same beats as art/islands.py); the file repeats it to --secs (default 60, which
matches EmulationStation's usual video swap time) without re-encoding. Light encode (x264 fastdecode, 1080p30) so
small cabinet boxes play it easily. --still writes frame 0 per scene, --sheet one preview sheet with 4 moments per
scene. Needs Pillow + ffmpeg on the machine that renders.

Art: CC BY-SA 4.0 (art/LICENSE); this script GPL-3.0. Hidden duck: MARA_ART_DUCK as in art/islands.py.
"""
import argparse
import math
import random
import shutil
import subprocess
import sys
import tempfile
from multiprocessing import Pool
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from islands import (CREAM, GOLD, HOLIDAYS, LAGOON, LEAF, LEAF_D, PASTELS, PUMPKIN, RWB, S, SAND, SAND_D,  # noqa: E402
                     SHAMROCK, TAU, Ripples, bats, bunting, cloud, duck_for, egg, fairy_lights, fireworks, glitter,
                     glow_dot, grad_at, heart, leaves_on_water, lerp, palm, pumpkin, shamrock, sparkles, starfish,
                     tree_star, trunk_point, vgrad, wave)

SW, SH = 1920, 1080
W, H = SW * S, SH * S
LOOP = 12.0                         # seconds of motion before it repeats (motion tuned to it)
CORAL, LILAC = (230, 80, 90), (205, 184, 240)


def layer():
    return Image.new("RGBA", (W, H))


def blurred(draw_fn, radius):
    lay = layer()
    draw_fn(ImageDraw.Draw(lay))
    return lay.filter(ImageFilter.GaussianBlur(radius))


PENNANT = {"july4": (80, 120, 245), "stpatricks": SHAMROCK, "halloween": PUMPKIN, "christmas": (232, 64, 72)}


def heart_layer(w, col=(250, 200, 226)):
    """Valentine's: a cloud drifting by in a heart shape (same box as cloud_layer)."""
    lay = Image.new("RGBA", (int(w * 1.4 * S), int(w * 0.6 * S)))
    heart(ImageDraw.Draw(lay), w * 0.7 * S, w * 0.2 * S, w * 0.5 * S, col)
    return lay


def cloud_layer(w, col):
    lay = Image.new("RGBA", (int(w * 1.4 * S), int(w * 0.6 * S)))
    cloud(ImageDraw.Draw(lay), w * 0.35 * S, w * 0.3 * S, w * S, col)
    return lay


class Scene:
    name = ""

    def __init__(self, holiday=None):
        self.hol = holiday                     # a holiday's touches, same ideas as the marquee scene's
        self.duckmod, self.duck = duck_for(f"mara-key-ss-{self.name}")
        self.build()

    @property
    def out_name(self):
        return f"{self.name}@{self.hol}" if self.hol else self.name

    def lights(self):
        """A list for palm() to fill with fairy-light spots, only at Christmas."""
        return [] if self.hol == "christmas" else None

    def twinkle(self, img, lights, top, t):
        if lights:
            fairy_lights(img, lights, t, r=2.6)
            tree_star(img, top[0], top[1] - 10 * S, t, size=16)

    def put_duck(self, img, x, y, length=22):
        if self.duck:
            self.duckmod.paste(img, self.duck, x, y, length * S, alpha=0.75)

    def frame(self, t):
        return self.compose(t).convert("RGB").reduce(S)


# ── day: the lagoon island (marquee island-cay) ──────────────────────────────────────────────────────────────
class Cay(Scene):
    name = "island-cay"
    SKY = [(0, (80, 50, 170)), (0.6, (160, 110, 220)), (1, (250, 190, 170))]
    SEA = [(0, (60, 110, 180)), (0.4, (40, 140, 170)), (1, (24, 70, 120))]

    def build(self):
        rnd = random.Random(5)
        self.hz = hz = 640 * S
        back = layer()
        vgrad(back, self.SKY, 0, hz)
        vgrad(back, self.SEA, hz, H)
        d = ImageDraw.Draw(back)
        d.ellipse([1560 * S, hz - 150 * S, 1720 * S, hz + 10 * S], fill=(255, 226, 170))
        d.rectangle([0, hz, W, hz + S], fill=(255, 220, 200))
        self.back = back
        self.clouds = [(heart_layer(w) if self.hol == "valentines" and x == 1180 else cloud_layer(w, c),
                        (x - w * 0.35) * S, (y - w * 0.3) * S, rnd.uniform(0, TAU))
                       for c, x, y, w in [((236, 218, 250), 260, 150, 200), ((230, 208, 248), 1180, 110, 150),
                                          ((240, 222, 250), 1420, 70, 100)]]
        self.ripples = Ripples(rnd, hz + 8 * S, H, 140, (140, 210, 230), self.SEA, hz, H, xr=(0, W))
        self.cx, self.base = cx, base = 900 * S, 800 * S
        ww = 760 * S

        def halo(g):
            g.ellipse([cx - ww * 0.75, base - 40 * S, cx + ww * 0.75, base + 60 * S], fill=LAGOON + (130,))
            g.ellipse([cx - ww * 0.6, base - 30 * S, cx + ww * 0.6, base + 44 * S], fill=(150, 240, 225, 170))
        mid = blurred(halo, 16 * S)
        d = ImageDraw.Draw(mid)
        d.chord([cx - ww / 2, base - 46 * S, cx + ww / 2, base + 46 * S], 180, 360, fill=SAND)
        d.chord([cx - ww / 2, base - 14 * S, cx + ww / 2, base + 26 * S], 0, 180, fill=SAND_D)
        if self.hol == "stpatricks":                         # a shamrock where the starfish lies
            shamrock(d, 700 * S, 768 * S, 24 * S, SHAMROCK)
        else:
            starfish(d, 700 * S, 770 * S, 22 * S, (240, 120, 110))
        d.pieslice([1080 * S, 762 * S, 1112 * S, 794 * S], 180, 360, fill=(250, 210, 220))

        def sand_y(dx):                                      # top of the sandbar at cx + dx
            return base - 46 * S * math.sqrt(max(0.0, 1 - (dx / (ww / 2)) ** 2))
        if self.hol == "easter":
            for k, dx in enumerate([-250, 30, 250]):
                egg(d, cx + dx * S, sand_y(dx * S) + 26 * S, 17 * S, PASTELS[k], PASTELS[k + 2])
        if self.hol == "halloween":
            pumpkin(mid, cx + 250 * S, sand_y(250 * S) + 30 * S, 44 * S)
        self.mid = mid

    def compose(self, t):
        img = self.back.copy()
        for lay, x, y, ph in self.clouds:
            img.alpha_composite(lay, (int(x + 40 * S * wave(t, 1, ph)), int(y + 4 * S * wave(t, 2, ph))))
        d = ImageDraw.Draw(img)
        self.ripples.draw(d, t)
        glitter(d, 11, 1640 * S, self.hz + 8 * S, 30, 7 * S, 120 * S, (255, 214, 186), (255, 200, 176), t)
        if self.hol == "thanksgiving":
            leaves_on_water(d, 51, 100 * S, 1820 * S, self.hz + 40 * S, H - 40 * S, 14, t, scale=2.2)
        if self.hol == "newyear":
            sparkles(img, 52, 100 * S, 1820 * S, self.hz + 20 * S, H - 30 * S, 40, t, size=2.4)
        if self.hol in ("newyear", "july4"):                 # fireworks over the far horizon
            cols = GOLD + [(220, 190, 255)] if self.hol == "newyear" else RWB
            fireworks(img, [(300 * S, 330 * S, 0.0, 90 * S, cols), (1500 * S, 260 * S, 0.33, 110 * S, cols),
                            (650 * S, 200 * S, 0.66, 80 * S, cols)], t, dot=3.0)
        if self.hol == "halloween":                          # bats crossing the low sun
            bats(d, 1640 * S, self.hz - 160 * S, 180 * S, 50 * S, t, (40, 20, 60), size=34)
        img.alpha_composite(self.mid)
        d = ImageDraw.Draw(img)
        cx, base = self.cx, self.base
        lights = self.lights()
        top = palm(d, cx - 133 * S, base - 24 * S, 330 * S, lean=0.3, scale=1.25, sway=wave(t, 2), lights=lights)
        palm(d, cx + 133 * S, base - 24 * S, 280 * S, lean=-0.28, scale=1.05, sway=wave(t, 2, 1.3), lights=lights)
        self.twinkle(img, lights, top, t)
        if self.hol == "july4":
            bunting(d, trunk_point(cx - 133 * S, base - 24 * S, 330 * S, 0.3 + wave(t, 2) * 0.04, 170 * S),
                    trunk_point(cx + 133 * S, base - 24 * S, 280 * S, -0.28 + wave(t, 2, 1.3) * 0.04, 150 * S), 34 * S, t,
                    n=9)
        self.put_duck(img, cx + 470 * S + 10 * S * wave(t, 1), base + 70 * S + 2 * S * wave(t, 3))
        return img


# ── chart: the sea chart (marquee island-chart) ──────────────────────────────────────────────────────────────
class Chart(Scene):
    name = "island-chart"
    KEYS = [(300, 640, 200, 90), (640, 480, 300, 170), (980, 620, 160, 70), (1220, 420, 220, 100),
            (1500, 600, 150, 60), (1700, 380, 170, 80)]
    ROUTE = [(160, 900), (300, 640), (640, 480), (980, 620), (1220, 420), (1500, 600), (1700, 380)]
    ATOLL = 1

    def build(self):
        rnd = random.Random(6)
        back = layer()
        vgrad(back, [(0, (40, 28, 100)), (0.5, (30, 72, 124)), (1, (40, 28, 100))])
        d = ImageDraw.Draw(back)
        for x in range(0, W, 120 * S):
            d.line([(x, 0), (x, H)], fill=(62, 72, 146), width=S)
        for y in range(0, H, 120 * S):
            d.line([(0, y), (W, y)], fill=(62, 72, 146), width=S)
        self.back = back
        self.waves = [(rnd.uniform(0, W), rnd.uniform(0, H), rnd.uniform(0, TAU)) for _ in range(90)]
        mid = layer()
        crowns = []
        for i, (x, y, w, h) in enumerate(self.KEYS):
            r2 = random.Random(i + 10)
            x, y, w, h = x * S, y * S, w * S, h * S
            mid.alpha_composite(blurred(lambda g: g.ellipse([x - w, y - h, x + w, y + h], fill=LAGOON + (150,)), 18 * S))
            d = ImageDraw.Draw(mid)
            pts = []
            for k in range(30):
                a, j = k * TAU / 30, r2.uniform(0.86, 1.06)
                pts.append((x + math.cos(a) * w * 0.62 * j, y + math.sin(a) * h * 0.62 * j))
            d.polygon(pts, fill=SAND)
            atoll = i == self.ATOLL
            if atoll:
                d.ellipse([x - w * 0.47, y - h * 0.47, x + w * 0.47, y + h * 0.47], fill=LEAF)
                d.ellipse([x - w * 0.36, y - h * 0.36, x + w * 0.36, y + h * 0.36], fill=(110, 225, 215))
                d.ellipse([x - w * 0.25, y - h * 0.25, x + w * 0.25, y + h * 0.25], fill=(60, 180, 190))
                self.lagoon = (x, y, w * 0.25, h * 0.25)
                if self.hol == "easter":                     # three eggs on the atoll's sand ring
                    for k, a in enumerate((2.4, 3.6, 0.5)):
                        egg(d, x + math.cos(a) * w * 0.55, y + math.sin(a) * h * 0.55 + 12 * S, 15 * S, PASTELS[k],
                            PASTELS[k + 2])
            for _ in range(12 if atoll else max(1, int(w / S / 50))):
                if atoll:
                    a, rr = r2.uniform(0, TAU), r2.uniform(0.39, 0.46)
                    px, py = x + math.cos(a) * w * rr, y + math.sin(a) * h * rr
                else:
                    px, py = x + r2.uniform(-0.3, 0.3) * w, y + r2.uniform(-0.25, 0.25) * h
                crowns.append((px, py, r2.uniform(9, 14) * S, LEAF_D if atoll else LEAF, px))
        self.mid, self.crowns = mid, crowns
        self.route = [(x * S, y * S) for x, y in self.ROUTE]
        self.reef = []                          # a curving reef of dots below the chain, like the marquee's
        for i in range(120):
            u = i / 119
            self.reef.append(((420 + u * 1420) * S, (900 - 190 * math.sin(u * math.pi)) * S, rnd.uniform(0, TAU)))

    def dashes(self, d, t):
        dash, period = 22 * S, 44 * S
        off = (t * period * 3) % period
        dist = 0.0
        for (x0, y0), (x1, y1) in zip(self.route, self.route[1:]):
            seg = math.hypot(x1 - x0, y1 - y0)
            s = (off - dist) % period - period
            while s < seg:
                a, b = max(0.0, s), min(seg, s + dash)
                if b > a:
                    col = RWB[int((dist + s - off) // period) % 3] if self.hol == "july4" else CREAM
                    d.line([(x0 + (x1 - x0) * a / seg, y0 + (y1 - y0) * a / seg),
                            (x0 + (x1 - x0) * b / seg, y0 + (y1 - y0) * b / seg)], fill=col,
                           width=(5 if col != CREAM else 4) * S)
                s += period
            dist += seg

    def compose(self, t):
        from islands import star_crowns
        img = self.back.copy()
        d = ImageDraw.Draw(img)
        for x, y, ph in self.waves:
            yy = y + 6 * S * wave(t, 1, ph)
            d.arc([x, yy, x + 26 * S, yy + 12 * S], 200, 340, fill=(96, 130, 196), width=S)
        for x, y, ph in self.reef:
            k = 0.5 + 0.5 * wave(t, 2, ph)
            r = (2 + 1.5 * k) * S
            hi = (255, 222, 140) if self.hol == "newyear" else (190, 240, 245)   # New Year: the reef glints gold
            d.ellipse([x - r, y - r, x + r, y + r], fill=lerp((70, 120, 180), hi, k))
        if self.hol == "thanksgiving":
            leaves_on_water(d, 61, 100 * S, 1820 * S, 60 * S, H - 60 * S, 16, t, scale=2.2)
        img.alpha_composite(self.mid)
        d = ImageDraw.Draw(img)
        for px, py, sz, col, spin in self.crowns:
            star_crowns(d, px, py, sz, col, spin + 0.12 * wave(t, 2, spin))
        if self.hol == "christmas":                          # a light on each palm crown round the atoll
            fairy_lights(img, [(px, py) for px, py, _, col, _ in self.crowns if col == LEAF_D], t, r=3.2)
        self.dashes(d, t)
        tx, ty = 1700 * S, 380 * S
        k = (20 + 5 * wave(t, 4)) * S
        if self.hol == "valentines":                         # X marks the spot ... as a heart
            heart(d, tx, ty - k * 0.6, k * 3.2, (246, 120, 170))
        elif self.hol == "stpatricks":
            shamrock(d, tx, ty - 4 * S, k * 1.3, SHAMROCK)
        elif self.hol == "halloween":
            pumpkin(img, tx, ty + k, k * 1.5)
        else:
            d.line([(tx - k, ty - k), (tx + k, ty + k)], fill=CORAL, width=9 * S)
            d.line([(tx - k, ty + k), (tx + k, ty - k)], fill=CORAL, width=9 * S)
        ccx, ccy, rot = 150 * S, 930 * S, math.radians(5) * wave(t, 1)
        for i, ln in enumerate([80, 40] * 4):
            a = i * math.pi / 4 - math.pi / 2 + rot
            p = (ccx + math.cos(a) * ln * S, ccy + math.sin(a) * ln * S)
            q1 = (ccx + math.cos(a + 0.35) * 16 * S, ccy + math.sin(a + 0.35) * 16 * S)
            q2 = (ccx + math.cos(a - 0.35) * 16 * S, ccy + math.sin(a - 0.35) * 16 * S)
            d.polygon([p, q1, (ccx, ccy), q2], fill=CREAM if i % 2 == 0 else LILAC)
        lx, ly, lw, lh = self.lagoon
        self.put_duck(img, lx + lw * 0.45 * wave(t, 1), ly + lh * 0.3 * wave(t, 1, math.pi / 2) + 4 * S, 18)
        return img


# ── sundown: striped sun over the keys (marquee island-sundown) ──────────────────────────────────────────────
class Sundown(Scene):
    name = "island-sundown"
    SKY = [(0, (60, 30, 120)), (0.5, (190, 90, 170)), (1, (255, 170, 120))]
    SEA = [(0, (150, 80, 150)), (1, (40, 24, 80))]
    SIL = (40, 20, 60)

    def build(self):
        rnd = random.Random(7)
        self.hz = hz = 640 * S
        self.sky = layer()
        vgrad(self.sky, self.SKY, 0, hz)
        self.sea = layer()
        vgrad(self.sea, self.SEA, hz, H)
        self.sx, self.sr = 960 * S, 260 * S
        self.clouds = [(heart_layer(w, (240, 140, 200)) if self.hol == "valentines" and x == 1560 else cloud_layer(w, c),
                        (x - w * 0.35) * S, (y - w * 0.3) * S, rnd.uniform(0, TAU))
                       for c, x, y, w in [((230, 130, 190), 1560, 140, 180), ((210, 110, 190), 420, 110, 150),
                                          ((220, 120, 190), 1180, 60, 90)]]
        land = layer()
        d = ImageDraw.Draw(land)
        sil = self.SIL
        for x, w in ((360, 420), (1500, 520), (1840, 200)):
            d.chord([(x - w / 2) * S, hz - 50 * S, (x + w / 2) * S, hz + 50 * S], 180, 360, fill=sil)
        d.rectangle([0, hz - S, W, hz + S], fill=lerp(sil, (255, 170, 120), 0.25))
        if self.hol == "easter":                             # pastel eggs on the nearest key, the only colour on it
            for k, x in enumerate((1420, 1520, 1640)):
                top = hz - 50 * S * math.sqrt(max(0.0, 1 - ((x - 1500) / 260) ** 2))
                egg(d, x * S, top + 22 * S, 15 * S, lerp(PASTELS[k], sil, 0.2), lerp(PASTELS[k + 2], sil, 0.2))
        self.land = land
        self.palms = [(300, 260, 0.3), (420, 200, -0.3), (1460, 280, 0.3), (1580, 220, -0.3), (1830, 120, 0.25)]
        self.ripples = Ripples(rnd, hz + 10 * S, H, 120, (255, 190, 170), self.SEA, hz, H, xr=(0, W))

    def sun(self, img, t):
        sx, sy, sr = self.sx, self.hz, self.sr
        lay = Image.new("RGBA", (2 * sr, 2 * sr))
        d = ImageDraw.Draw(lay)
        d.ellipse([0, 0, 2 * sr - 1, 2 * sr - 1], fill=(255, 214, 150))
        step = 34 * S                             # bands slide down one step per loop and thicken as they go
        top = sr - 210 * S
        y = top + t * step - step
        while y < 2 * sr:
            th = (6 + 10 * (y - top) / step) * S / 2
            if y + th > top and th > 0:
                d.rectangle([0, max(top, y), 2 * sr, y + th], fill=(0, 0, 0, 0))
            y += step
        lay = lay.crop((0, 0, 2 * sr, sr))       # only the top half shows above the sea
        img.alpha_composite(lay, (sx - sr, sy - sr))

    def compose(self, t):
        img = self.sky.copy()
        self.sun(img, t)
        for lay, x, y, ph in self.clouds:
            img.alpha_composite(lay, (int(x + 36 * S * wave(t, 1, ph)), int(y + 4 * S * wave(t, 2, ph))))
        img.alpha_composite(self.sea)
        d = ImageDraw.Draw(img)
        self.ripples.draw(d, t)
        glitter(d, 41, self.sx, self.hz + 8 * S, 44, 9 * S, self.sr * 0.85, (255, 190, 150), (255, 150, 150), t,
                grow=False)
        if self.hol == "thanksgiving":
            leaves_on_water(d, 71, 100 * S, 1820 * S, self.hz + 40 * S, H - 40 * S, 14, t, scale=2.2)
        if self.hol in ("newyear", "july4"):                 # fireworks over the far keys
            cols = GOLD + [(220, 190, 255)] if self.hol == "newyear" else RWB
            fireworks(img, [(330 * S, 260 * S, 0.0, 90 * S, cols), (1600 * S, 220 * S, 0.33, 110 * S, cols),
                            (1250 * S, 120 * S, 0.66, 80 * S, cols)], t, dot=3.0)
        if self.hol == "halloween":                          # bats crossing the sun
            bats(d, self.sx, self.hz - 170 * S, 260 * S, 60 * S, t, self.SIL, size=34)
        img.alpha_composite(self.land)
        d = ImageDraw.Draw(img)
        sil, hz = self.SIL, self.hz
        lights, top = self.lights(), None
        for i, (x, h_, lean) in enumerate(self.palms):
            tp = palm(d, x * S, hz - 20 * S, h_ * S, lean=lean, scale=1.1, sway=wave(t, 2, i * 0.9),
                      trunk=sil, leaf=sil, leaf_d=sil, coconuts=False, lights=lights)
            if h_ == 280:
                top = tp
        self.twinkle(img, lights, top, t)
        # sailboat drifting a little, bobbing, pennant fluttering
        bx = (1180 + 14 * wave(t, 1)) * S
        by = hz + 40 * S + 4 * S * wave(t, 2)
        tilt = 5 * S * wave(t, 2, 0.8)
        d.polygon([(bx - 70 * S, by - tilt), (bx + 70 * S, by + tilt), (bx + 50 * S, by + 22 * S),
                   (bx - 50 * S, by + 22 * S)], fill=sil)
        mt = (bx + 4 * S + tilt * 1.5, by - 150 * S)
        d.line([(bx + 4 * S, by), mt], fill=sil, width=5 * S)
        d.polygon([(mt[0] + 4 * S, mt[1] + 6 * S), (bx + 8 * S, by - 8 * S), (bx + 84 * S, by - 8 * S)], fill=sil)
        d.polygon([(mt[0] - 4 * S, mt[1] + 34 * S), (bx - 2 * S, by - 8 * S), (bx - 56 * S, by - 8 * S)], fill=sil)
        fy = 6 * S * wave(t, 6)
        d.polygon([(mt[0], mt[1] - 18 * S), (mt[0] + 16 * S, mt[1] - 13 * S + fy * 0.5), (mt[0] + 32 * S, mt[1] - 9 * S + fy),
                   (mt[0] + 16 * S, mt[1] - 4 * S + fy * 0.5), (mt[0], mt[1])], fill=PENNANT.get(self.hol, (250, 150, 170)))
        for i in range(8):                         # the boat's wobbly reflection
            y = by + 26 * S + i * 7 * S
            w = (60 - i * 6) * S * (0.8 + 0.2 * wave(t, 3, i))
            d.line([(bx - w + 4 * S * wave(t, 2, i), y), (bx + w + 4 * S * wave(t, 2, i), y)],
                   fill=lerp(grad_at(self.SEA, (y - hz) / (H - hz)), sil, 0.6), width=2 * S)
        self.put_duck(img, 1760 * S + 8 * S * wave(t, 1), hz + 120 * S + 2 * S * wave(t, 3))
        return img


# ── night: moon, hammock, lantern (marquee island-night) ─────────────────────────────────────────────────────
class Night(Scene):
    name = "island-night"
    SKY = [(0, (12, 8, 34)), (0.6, (42, 22, 92)), (1, (90, 54, 150))]
    SEA = [(0, (36, 26, 92)), (1, (8, 10, 30))]
    SIL = (20, 13, 44)

    def build(self):
        rnd = random.Random(8)
        self.hz = hz = 700 * S
        back = layer()
        vgrad(back, self.SKY, 0, hz)
        vgrad(back, self.SEA, hz, H)
        moon, halo, mr, hr = (250, 244, 225), (200, 180, 255, 70), 90 * S, 200 * S
        craters = (232, 226, 210), (236, 230, 214)
        if self.hol == "halloween":                          # orange-tinted moon
            moon, halo = (255, 206, 150), (255, 150, 90, 70)
        elif self.hol == "thanksgiving":                     # harvest moon: bigger, amber
            moon, halo, mr, hr = (255, 214, 150), (255, 180, 100, 80), 118 * S, 260 * S
        if self.hol in ("halloween", "thanksgiving"):
            craters = lerp(moon, (0, 0, 0), 0.07), lerp(moon, (0, 0, 0), 0.05)
        self.mx, self.my = mx, my = 640 * S, 230 * S
        back.alpha_composite(blurred(lambda g: g.ellipse([mx - hr, my - hr, mx + hr, my + hr], fill=halo), 40 * S))
        d = ImageDraw.Draw(back)
        d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=moon)
        d.ellipse([mx - mr * 0.2, my - mr * 0.5, mx + mr * 0.15, my - mr * 0.15], fill=craters[0])
        d.ellipse([mx + mr * 0.3, my + mr * 0.2, mx + mr * 0.55, my + mr * 0.45], fill=craters[1])
        self.back = back
        self.stars = []
        for _ in range(420):
            x, y = rnd.uniform(0, W), rnd.uniform(0, hz - 20 * S)
            if math.hypot(x - mx, y - my) < mr * 1.8:
                continue
            self.stars.append((x, y, rnd.choice([1, 1, 2, 2, 3, 4]) * S / 2, rnd.uniform(0, TAU), rnd.choice([1, 2, 3]),
                               lerp((255, 250, 235), (120, 100, 180), rnd.uniform(0, 0.6))))
        self.ripples = Ripples(rnd, hz + 10 * S, H, 90, (120, 110, 190), self.SEA, hz, H, xr=(0, W))
        sil = self.SIL
        self.cx, self.cy = cx, cy = 1300 * S, hz + 40 * S
        mid = layer()
        d = ImageDraw.Draw(mid)
        d.chord([cx - 350 * S, cy - 46 * S, cx + 350 * S, cy + 46 * S], 180, 360, fill=sil)
        d.rectangle([cx - 350 * S, cy - S, cx + 350 * S, cy + 3 * S], fill=sil)
        self.lx, self.ly = lx, ly = 1640 * S, hz - 60 * S
        d.line([(lx, ly + 14 * S), (lx, hz + 20 * S)], fill=sil, width=5 * S)

        def ground(dx):                                      # top of the island silhouette at cx + dx
            return cy - 46 * S * math.sqrt(max(0.0, 1 - (dx / (350 * S)) ** 2))
        if self.hol == "easter":                             # eggs at the palms' feet, caught by the lantern light
            for k, dx in enumerate([-240, 60, 250]):
                egg(d, cx + dx * S, ground(dx * S) + 20 * S, 15 * S, lerp(PASTELS[k], sil, 0.35),
                    lerp(PASTELS[k + 2], sil, 0.35))
        self.ground = ground
        self.mid = mid
        # lantern colours: glow, dim body, bright body, reflection
        self.lamp = {"valentines": ((255, 140, 190), (200, 90, 140), (255, 205, 228), (210, 120, 170)),
                     "stpatricks": ((120, 230, 120), (70, 150, 80), (196, 255, 186), (110, 190, 110))}.get(
            self.hol, ((255, 190, 90), (200, 140, 70), (255, 222, 140), (200, 150, 90)))
        g = Image.new("RGBA", (260 * S, 240 * S))
        ImageDraw.Draw(g).ellipse([30 * S, 30 * S, 230 * S, 210 * S], fill=self.lamp[0] + (130,))
        self.glow = g.filter(ImageFilter.GaussianBlur(26 * S))
        self.glow_a = self.glow.getchannel("A")

    def compose(self, t):
        img = self.back.copy()
        d = ImageDraw.Draw(img)
        for x, y, r, ph, cyc, col in self.stars:
            k = 0.55 + 0.45 * wave(t, cyc, ph)
            c = lerp(grad_at(self.SKY, y / self.hz), col, k)
            d.ellipse([x - r, y - r, x + r, y + r], fill=c)
        if 0.30 <= t < 0.36:                                 # one shooting star per loop
            p = (t - 0.30) / 0.06
            x0, y0 = (1700 - 700 * p) * S, (60 + 200 * p) * S
            for i in range(14):
                a = (1 - i / 14) * (1 - p * 0.7)
                d.line([(x0 + i * 14 * S, y0 - i * 4 * S), (x0 + (i + 1) * 14 * S, y0 - (i + 1) * 4 * S)],
                       fill=lerp(grad_at(self.SKY, y0 / self.hz), (255, 250, 235), a), width=3 * S)
        if self.hol in ("newyear", "july4"):                 # far-off fireworks just over the horizon
            cols = GOLD + [(220, 190, 255)] if self.hol == "newyear" else RWB
            fireworks(img, [(260 * S, self.hz - 220 * S, 0.0, 90 * S, cols), (1000 * S, self.hz - 330 * S, 0.33, 110 * S, cols),
                            (1750 * S, self.hz - 260 * S, 0.66, 80 * S, cols)], t, dot=3.0)
        self.ripples.draw(d, t)
        glitter(d, 31, self.mx, self.hz + 6 * S, 50, 7 * S, 130 * S, (250, 240, 220), (90, 80, 170), t)
        if self.hol == "newyear":
            sparkles(img, 32, 100 * S, 1820 * S, self.hz + 20 * S, H - 30 * S, 36, t, size=2.4)
        if self.hol == "halloween":
            bats(d, self.mx, self.my + 20 * S, 300 * S, 80 * S, t, (16, 8, 30), size=34)
        img.alpha_composite(self.mid)
        d = ImageDraw.Draw(img)
        sil, cx, cy = self.SIL, self.cx, self.cy
        a = (cx - 170 * S, cy - 30 * S, 330 * S, 0.3)
        b = (cx + 170 * S, cy - 30 * S, 270 * S, -0.3)
        lights = self.lights()
        top = palm(d, a[0], a[1], a[2], lean=a[3], scale=1.3, sway=wave(t, 2), trunk=sil, leaf=sil, leaf_d=sil,
                   coconuts=False, lights=lights)
        palm(d, b[0], b[1], b[2], lean=b[3], scale=1.1, sway=wave(t, 2, 1.1), trunk=sil, leaf=sil, leaf_d=sil,
             coconuts=False, lights=lights)
        p1 = trunk_point(a[0], a[1], a[2], a[3], 110 * S)
        p2 = trunk_point(b[0], b[1], b[2], b[3], 100 * S)
        swing = 9 * S * wave(t, 1)
        sag = [(p1[0] + (p2[0] - p1[0]) * u + swing * math.sin(math.pi * u),
                p1[1] + (p2[1] - p1[1]) * u + math.sin(math.pi * u) * 56 * S) for u in [i / 24 for i in range(25)]]
        d.line(sag, fill=sil, width=10 * S)
        d.line([(x, y - 7 * S) for x, y in sag[3:-3]], fill=(70, 50, 120), width=2 * S)
        fl = 0.78 + 0.12 * wave(t, 7) + 0.07 * wave(t, 13, 1.0) + 0.03 * wave(t, 29, 2.0)
        g = self.glow.copy()
        g.putalpha(self.glow_a.point(lambda v: int(v * fl)))
        lx, ly = self.lx, self.ly
        img.alpha_composite(g, (int(lx - 130 * S), int(ly - 120 * S)))
        d = ImageDraw.Draw(img)
        d.rectangle([lx - 12 * S, ly - 16 * S, lx + 12 * S, ly + 16 * S], fill=lerp(self.lamp[1], self.lamp[2], fl),
                    outline=sil, width=3 * S)
        d.polygon([(lx - 16 * S, ly - 16 * S), (lx + 16 * S, ly - 16 * S), (lx, ly - 30 * S)], fill=sil)
        for i in range(14):                                  # the lantern's light on the water
            y = self.hz + 50 * S + i * 9 * S
            w = (8 + i * 4) * S * (0.8 + 0.2 * wave(t, 2, i))
            d.line([(lx - w, y), (lx + w, y)], fill=lerp((60, 46, 110), self.lamp[3], fl * (1 - i / 18)), width=2 * S)
        if self.hol == "halloween":                          # carved pumpkin by the lantern, its face flickering too
            pumpkin(img, lx - 70 * S, self.ground(lx - 70 * S - cx) + 10 * S, 30 * S, body=lerp(PUMPKIN, sil, 0.3),
                    lit=0.6 + 0.4 * fl)
        self.twinkle(img, lights, top, t)
        self.put_duck(img, self.mx - 260 * S + 12 * S * wave(t, 1), self.hz + 120 * S + 2 * S * wave(t, 3))
        return img


SCENES = {"cay": Cay, "chart": Chart, "sundown": Sundown, "night": Night}
_SCENE = None


def _init(cls, holiday=None):
    global _SCENE
    _SCENE = cls(holiday)


def _frame(t):
    return _SCENE.frame(t).tobytes()


def render(cls, out, fps, secs, jobs, holiday=None):
    n = int(round(fps * LOOP))
    path = out / f"{cls.name}@{holiday}.mp4" if holiday else out / f"{cls.name}.mp4"
    with tempfile.TemporaryDirectory() as tmp:
        one = Path(tmp) / "loop.mp4"
        ff = subprocess.Popen(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                               "-s", f"{SW}x{SH}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "slow",
                               "-tune", "fastdecode", "-profile:v", "high", "-level", "4.1", "-crf", "22",
                               "-g", str(fps * 2), "-pix_fmt", "yuv420p", "-an", str(one)], stdin=subprocess.PIPE)
        with Pool(jobs, initializer=_init, initargs=(cls, holiday)) as pool:
            for buf in pool.imap(_frame, [i / n for i in range(n)], chunksize=4):
                ff.stdin.write(buf)
        ff.stdin.close()
        if ff.wait():
            sys.exit(f"ffmpeg failed on {path}")
        reps = max(1, int(round(secs / LOOP)))
        lst = Path(tmp) / "list.txt"
        lst.write_text(f"file '{one}'\n" * reps)
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                        "-c", "copy", "-movflags", "+faststart", str(path)], check=True)
    return path


def sheet(out, keys, holiday=None):
    cols = [0.0, 0.25, 0.5, 0.75]
    tw, th = 640, 360
    img = Image.new("RGB", (tw * len(cols) + 16 * (len(cols) + 1), (th + 16) * len(keys) + 16), (24, 16, 44))
    for r, key in enumerate(keys):
        sc = SCENES[key](holiday)
        for c, t in enumerate(cols):
            img.paste(sc.frame(t).resize((tw, th), Image.LANCZOS), (16 + c * (tw + 16), 16 + r * (th + 16)))
    path = out / (f"screensaver-sheet@{holiday}.png" if holiday else "screensaver-sheet.png")
    img.save(path)
    return path


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="art/build", help="output folder (default art/build)")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--secs", type=float, default=60.0, help="file length; the 12 s loop repeats to fill it")
    ap.add_argument("--only", default=",".join(SCENES), help="comma list of: " + ", ".join(SCENES))
    ap.add_argument("--still", action="store_true", help="frame 0 per scene as PNG instead of videos")
    ap.add_argument("--sheet", action="store_true", help="one preview sheet (4 moments per scene) instead of videos")
    ap.add_argument("--jobs", type=int, default=4, help="frames drawn at once (default 4)")
    ap.add_argument("--holiday", default="", help="comma list of: " + ", ".join(HOLIDAYS) + "; or all "
                    "(writes <scene>@<holiday>.mp4 only)")
    a = ap.parse_args()
    hols = HOLIDAYS if a.holiday == "all" else [h.strip() for h in a.holiday.split(",") if h.strip()] or [None]
    if any(h and h not in HOLIDAYS for h in hols):
        sys.exit(f"unknown holiday (known: {', '.join(HOLIDAYS)})")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    keys = [k.strip() for k in a.only.split(",")]
    if a.sheet:
        for h in hols:
            print(sheet(out, keys, h))
        return
    if a.still:
        for h in hols:
            for k in keys:
                sc = SCENES[k](h)
                sc.frame(0.0).save(out / f"{sc.out_name}.png")
                print(out / f"{sc.out_name}.png")
        return
    if not shutil.which("ffmpeg"):
        sys.exit("ffmpeg is missing")
    for h in hols:
        for k in keys:
            print(render(SCENES[k], out, a.fps, a.secs, a.jobs, h))


if __name__ == "__main__":
    main()
