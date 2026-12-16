#!/usr/bin/env python3
"""Mara Key default cards: alert screens, a demo game marquee and widget backgrounds, 1920x360 stills drawn from code.

    python3 art/cards.py [--out DIR] [--only NAME,...] [--sheet FILE] [--holiday NAME[,NAME..]|all]

Output (one PNG each, file name = where it goes on install, see scripts/get-art.py):
  alert-shutdown.png     alerts/shutdown     "Lights out": night island, the lantern string dark
  alert-starting.png     alerts/starting     "Setting sail": dawn, a boat leaving the island
  alert-ahoy.png         alerts/ahoy         a general alert card: "Ahoy!" with a message in a bottle
  demo-island-hopper.png demo/island-hopper  a made-up game marquee for trying the game layer
                                             (POST /v1/game/start?system=demo&rom=island-hopper)
  bg-lagoon.png          scenes/bg-lagoon    widget background, day: calm middle, keys at both ends
  bg-night.png           scenes/bg-night     widget background, night: stars, low islands at both ends
  bg-chart.png           scenes/bg-chart     widget background, sea chart: grid, coast at both ends

The backgrounds keep the middle of the screen plain, because the widget's clock or forecast goes there.
--sheet writes one preview sheet of everything (backgrounds shown with a sample clock on them).
--holiday adds that holiday's small touches (same as art/islands.py: fairy lights on the palms, a pumpkin on the
sand, ...) and names the files <card>@<holiday>.png; the player shows them while that holiday is on. The demo
marquee has none (it's a game's own art).
Needs Pillow (not on the marquee box). The art is CC BY-SA 4.0 (art/LICENSE), this script GPL-3.0.
Hidden duck: MARA_ART_DUCK, as for islands.py.
"""
import argparse
import math
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import islands as isl  # noqa: E402
from islands import (CREAM, LAGOON, LEAF, LEAF_D, S, SAND, SAND_D, TAU, H, W, Ripples, blurred, duck_for,  # noqa: E402
                     font, layer, lerp, low_island, starfish, vgrad)

PURPLE, PURPLE_D, GOLD, INK, CORAL = (124, 82, 200), (70, 40, 130), (244, 200, 110), (30, 18, 50), (230, 80, 90)
LILAC = (205, 184, 240)


# ── holidays: one card's touches, from the spots the card names ────────────────────────────────────────
HOL = None                 # the holiday being drawn (set by render), or None
_LIGHTS, _TOPS = [], []    # fairy-light spots + palm tops collected while a card draws its palms


def palm(d, x, y, h, **kw):
    """islands.palm, collecting light spots (Christmas) and tops (for the star) for touch()."""
    top = isl.palm(d, x, y, h, lights=_LIGHTS if HOL == "christmas" else None, **kw)
    _TOPS.append((top, h))
    return top


def touch(img, sand=(), water=(), sky=None, dark=False, pair=None, unlit=False, extra_lights=(), fw=None):
    """Draw HOL's touches. 1x coordinates: sand = [(x, sand line y)], water = [(x0, x1, y0, y1)], sky = (x, y) for a
    heart / bats, fw = where fireworks go (default sky), pair = two (x, y) points, unlit = Christmas without lit bulbs (Lights out)."""
    if not HOL:
        return
    d = ImageDraw.Draw(img)
    k = lambda v: v * S   # noqa: E731
    dim = (lambda c: lerp(c, (20, 13, 44), 0.35)) if dark else (lambda c: c)
    t = 0.12                                                   # the loop moment the stills show (as the preview)
    if HOL == "christmas":
        if not unlit:
            isl.fairy_lights(img, list(_LIGHTS) + [(k(x), k(y)) for x, y in extra_lights], t)
        if _TOPS:
            (tx, ty), _ = max(_TOPS, key=lambda th: th[1])
            isl.tree_star(img, tx, ty - 6 * S, t, size=8)
    elif HOL == "newyear":
        for x0, x1, y0, y1 in water:
            isl.sparkles(img, int(x0 + y0), k(x0), k(x1), k(y0), k(y1), 10, t)
        if dark and sky:
            burst(img, fw or sky, isl.GOLD + [(220, 190, 255)], t)
    elif HOL == "valentines" and sky:
        x, y = fw or sky
        for dx, dy, sz, c in ((0, 0, 52, (246, 150, 196)), (-62, 26, 28, (236, 110, 160)), (54, 30, 22, (250, 190, 215))):
            isl.heart(d, k(x + dx), k(y + dy), sz * S, dim(c))
    elif HOL == "stpatricks" and sand:
        for (x, y), sz in zip(sand[:2], (18, 13)):
            isl.shamrock(d, k(x), k(y) - 12 * S, sz * S, dim(isl.SHAMROCK))
    elif HOL == "easter":
        for i, (x, y) in enumerate(sand[:3]):
            isl.egg(d, k(x), k(y) + 6 * S, 13 * S, dim(isl.PASTELS[i]), dim(isl.PASTELS[i + 2]))
    elif HOL == "july4":
        if sky:
            burst(img, fw or sky, isl.RWB, t)
        for x0, x1, y0, y1 in water:
            isl.sparkles(img, int(x0 + y0), k(x0), k(x1), k(y0), k(y1), 10, t, cols=isl.RWB)
    elif HOL == "halloween":
        if sand:
            x, y = sand[-1]
            isl.pumpkin(img, k(x), k(y) + 4 * S, 20 * S, body=dim(isl.PUMPKIN), lit=0.9 if dark else 0.5)
        if sky:
            isl.bats(ImageDraw.Draw(img), k(sky[0]), k(sky[1]), 90 * S, 24 * S, t, (16, 8, 30), n=3, size=14)
    elif HOL == "thanksgiving":
        cols = [dim(c) for c in ((220, 110, 40), (196, 70, 40), (236, 170, 60))]
        for x0, x1, y0, y1 in water:                          # bigger than the scenes' leaves: a still has to read
            r = random.Random(int(x0 + y0))
            for i in range(9):
                isl.leaf(d, k(r.uniform(x0, x1)), k(r.uniform(y0, y1)), r.uniform(9, 14) * S, r.uniform(0, 6.3), cols[i % 3])


def burst(img, sky, cols, t):
    """Three fireworks in full bloom, drawn as bold rays (the scenes' moving dots read as faint rings in a still)."""
    d = ImageDraw.Draw(img)
    x, y = sky
    for bi, (sx, sy, r) in enumerate([(x, y, 46), (x - 125, y + 42, 32), (x + 115, y + 30, 28)]):
        for k in range(18):
            a = k * TAU / 18 + bi * 0.4
            c = cols[(k + bi) % len(cols)]
            ca, sa = math.cos(a), math.sin(a) * 0.92
            d.line([((sx + ca * r * 0.32) * S, (sy + sa * r * 0.32) * S), ((sx + ca * r) * S, (sy + sa * r) * S)],
                   fill=lerp(c, (20, 13, 44), 0.25), width=max(1, int(1.6 * S)))
            isl.glow_dot(img, (sx + ca * r) * S, (sy + sa * r) * S, 2.2 * S, c, 1.0)


# ── helpers ──────────────────────────────────────────────────────────────────────────────────────────────
def text(img, x, y, msg, size, col=CREAM, face="DejaVuSans-Bold.ttf", anchor="lm", shadow=(20, 10, 40)):
    """Text at 1x coordinates; anchor as Pillow (lm = left-middle, mm = centre)."""
    d = ImageDraw.Draw(img)
    f = font(face, int(size * S))
    if shadow:
        d.text(((x + 3) * S, (y + 3) * S), msg, font=f, fill=shadow, anchor=anchor)
    d.text((x * S, y * S), msg, font=f, fill=col, anchor=anchor)


def stars(d, rnd, n, y1, keep_out=None, col=(255, 250, 235), fade=(120, 100, 180)):
    for _ in range(n):
        x, y = rnd.uniform(0, W), rnd.uniform(0, y1)
        if keep_out and keep_out(x / S, y / S):
            continue
        r = rnd.choice([1, 1, 1, 2, 2, 3]) * S / 2
        d.ellipse([x - r, y - r, x + r, y + r], fill=lerp(col, fade, rnd.uniform(0, 0.6)))


def sea(img, rnd, hz, sky, water, ripple_col, n=60):
    vgrad(img, sky, 0, hz)
    vgrad(img, water, hz, H)
    d = ImageDraw.Draw(img)
    Ripples(rnd, hz + 6 * S, H, n, ripple_col, water, hz, H).draw(d, 0.0)
    return d


def islet(img, cx, base, w, palms=1, sand=SAND, sand_d=SAND_D, halo=LAGOON, leaf=LEAF, leaf_d=LEAF_D, trunk=None,
          h=150):
    """A small sandy key with palms; cx/base/w at 1x."""
    x, y, ww = cx * S, base * S, w * S
    if halo:
        img.alpha_composite(blurred(lambda g: g.ellipse([x - ww * 0.7, y - 22 * S, x + ww * 0.7, y + 34 * S],
                                                        fill=halo + (120,)), 10 * S))
    d = ImageDraw.Draw(img)
    d.chord([x - ww / 2, y - 26 * S, x + ww / 2, y + 26 * S], 180, 360, fill=sand)
    d.chord([x - ww / 2, y - 8 * S, x + ww / 2, y + 14 * S], 0, 180, fill=sand_d)
    kw = {"trunk": trunk} if trunk else {}
    for k in range(palms):
        px = x + (k - (palms - 1) / 2) * ww * 0.32
        palm(d, px, y - 14 * S, (h - 30 * k) * S, lean=0.3 if k % 2 == 0 else -0.28, scale=0.8 - 0.1 * k,
             leaf=leaf, leaf_d=leaf_d, **kw)
    return d


def bulbs(d, x0, y0, x1, y1, n, lit, sag=26):
    """A string of lantern bulbs hanging between two points (1x); lit=False draws them dark."""
    pts = []
    for i in range(n + 1):
        t = i / n
        pts.append(((x0 + (x1 - x0) * t) * S, (y0 + (y1 - y0) * t + sag * math.sin(math.pi * t)) * S))
    d.line(pts, fill=(60, 44, 90), width=2 * S)
    for i, (x, y) in enumerate(pts[1:-1]):
        col = [GOLD, CORAL, LAGOON, LILAC][i % 4] if lit else (58, 46, 84)
        d.ellipse([x - 5 * S, y, x + 5 * S, y + 13 * S], fill=col)


def put_duck(img, key, x, y, length=12):
    mod, dk = duck_for(f"mara-key-{key}")
    if dk:
        mod.paste(img, dk, x * S, y * S, length * S, alpha=0.75)


# ── alerts ───────────────────────────────────────────────────────────────────────────────────────────────
def alert_shutdown():
    rnd = random.Random(21)
    img = layer()
    hz = int(H * 0.64)
    mx, my = 1690, 92
    d = sea(img, rnd, hz, [(0, (8, 5, 24)), (0.7, (30, 16, 66)), (1, (58, 34, 110))],
            [(0, (26, 18, 66)), (1, (6, 8, 26))], (60, 60, 120), 50)
    stars(d, rnd, 200, hz - 10 * S, keep_out=lambda x, y: math.hypot(x - mx, y - my) < 70)
    img.alpha_composite(blurred(lambda g: g.ellipse([(mx - 90) * S, (my - 90) * S, (mx + 90) * S, (my + 90) * S],
                                                    fill=(180, 160, 255, 50)), 24 * S))
    d = ImageDraw.Draw(img)
    d.ellipse([(mx - 34) * S, (my - 34) * S, (mx + 34) * S, (my + 34) * S], fill=(240, 234, 216))
    d.ellipse([(mx - 20) * S, (my - 42) * S, (mx + 42) * S, (my + 22) * S], fill=(16, 10, 40))   # crescent
    for i in range(14):                                                    # faint moon path
        y = hz + 4 * S + i * 6 * S
        w = (12 + i * 3) * S * rnd.uniform(0.6, 1.1)
        d.line([(mx * S - w, y), (mx * S + w, y)], fill=lerp((120, 110, 170), (40, 36, 80), i / 14), width=S)
    sil = (18, 12, 40)                                                     # island silhouette, palms + dark lanterns
    islet(img, 1240, hz / S + 30, 420, palms=0, sand=sil, sand_d=sil, halo=None)
    d = ImageDraw.Draw(img)
    a = palm(d, 1110 * S, (hz / S + 12) * S, 190 * S, lean=0.32, scale=1.1, trunk=sil, leaf=sil, leaf_d=sil,
             coconuts=False)
    b = palm(d, 1380 * S, (hz / S + 14) * S, 150 * S, lean=-0.3, scale=0.9, trunk=sil, leaf=sil, leaf_d=sil,
             coconuts=False)
    bulbs(d, a[0] / S + 14, a[1] / S + 34, b[0] / S - 8, b[1] / S + 30, 11, lit=False)
    sb = hz / S + 30 - 22
    touch(img, sand=[(1170, sb), (1240, sb - 3), (1310, sb)], water=[(1450, 1900, hz / S + 14, 340)], sky=(mx, my + 8),
          dark=True, unlit=True, fw=(mx - 260, my + 30))
    text(img, 120, 150, "Lights out", 104)
    text(img, 126, 236, "See you next time", 40, col=LILAC)
    put_duck(img, "alert-shutdown", 1520, hz / S + 30, 11)
    return img


def sailboat(d, x, y, k=1.0, sail=PURPLE, hull=(120, 70, 50)):
    d.polygon([((x - 60 * k) * S, y * S), ((x + 60 * k) * S, y * S), ((x + 44 * k) * S, (y + 18 * k) * S),
               ((x - 44 * k) * S, (y + 18 * k) * S)], fill=hull)
    d.line([(x * S, y * S), (x * S, (y - 120 * k) * S)], fill=(70, 50, 40), width=int(4 * k * S))
    d.polygon([((x + 4 * k) * S, (y - 116 * k) * S), ((x + 4 * k) * S, (y - 8 * k) * S),
               ((x + 66 * k) * S, (y - 8 * k) * S)], fill=sail)
    d.polygon([((x - 4 * k) * S, (y - 100 * k) * S), ((x - 4 * k) * S, (y - 8 * k) * S),
               ((x - 50 * k) * S, (y - 8 * k) * S)], fill=CREAM)
    d.polygon([(x * S, (y - 120 * k) * S), ((x + 26 * k) * S, (y - 112 * k) * S), (x * S, (y - 104 * k) * S)],
              fill=GOLD)


def alert_starting():
    rnd = random.Random(22)
    img = layer()
    hz = int(H * 0.62)
    sx = 1500
    d = sea(img, rnd, hz, [(0, (70, 46, 150)), (0.55, (190, 120, 200)), (1, (255, 190, 150))],
            [(0, (120, 90, 170)), (0.4, (60, 110, 160)), (1, (30, 60, 110))], (255, 200, 170), 60)
    img.alpha_composite(blurred(lambda g: g.ellipse([(sx - 220) * S, hz - 220 * S, (sx + 220) * S, hz + 60 * S],
                                                    fill=(255, 210, 160, 120)), 30 * S))
    d = ImageDraw.Draw(img)
    d.pieslice([(sx - 90) * S, hz - 90 * S, (sx + 90) * S, hz + 90 * S], 180, 360, fill=(255, 220, 160))
    for i in range(16):                                                    # sun path
        y = hz + 4 * S + i * 6 * S
        w = (70 - i * 2) * S * rnd.uniform(0.6, 1.15)
        d.line([(sx * S - w, y), (sx * S + w, y)], fill=lerp((255, 214, 170), (200, 140, 150), i / 16), width=S)
    islet(img, 1110, hz / S + 30, 300, palms=2)
    sb = hz / S + 30 - 22
    tops = [t_ for t_, _ in _TOPS[-2:]]
    touch(img, sand=[(1060, sb), (1110, sb - 3), (1170, sb)], water=[(820, 1400, hz / S + 40, 345)], sky=(1290, 70), fw=(1340, 62),
          pair=[(tops[0][0] / S, tops[0][1] / S + 60), (tops[1][0] / S, tops[1][1] / S + 50)] if len(tops) == 2 else None)
    d = ImageDraw.Draw(img)
    sailboat(d, 1700, hz / S + 40, 0.8)
    for i in range(5):                                                     # wake behind the boat
        d.line([((1640 - i * 26) * S, (hz / S + 58 + i * 2) * S), ((1622 - i * 26) * S, (hz / S + 58 + i * 2) * S)],
               fill=(250, 230, 220), width=2 * S)
    text(img, 120, 150, "Setting sail", 104)
    text(img, 126, 236, "Starting up, back in a moment", 40, col=(255, 226, 200))
    put_duck(img, "alert-starting", 1250, hz / S + 46, 11)
    return img


def alert_ahoy():
    rnd = random.Random(23)
    img = layer()
    hz = int(H * 0.6)
    d = sea(img, rnd, hz, [(0, (60, 36, 140)), (1, (140, 96, 210))], [(0, (40, 110, 160)), (1, (24, 50, 100))],
            (130, 200, 230), 70)
    for x0, x1 in ((0, 360), (1560, 1920)):                                 # bunting along the top edge
        n = 9
        for i in range(n):
            x = x0 + (x1 - x0) * (i + 0.5) / n
            y = 18 + 14 * math.sin(math.pi * (i + 0.5) / n)
            col = [GOLD, CORAL, LAGOON, CREAM][i % 4]
            d.polygon([((x - 15) * S, y * S), ((x + 15) * S, y * S), (x * S, (y + 30) * S)], fill=col)
        d.line([(x0 * S, 18 * S), (x1 * S, 18 * S)], fill=(60, 40, 100), width=S)
    bx, by = 1420, hz / S + 34                                              # message in a bottle, bobbing
    d.rounded_rectangle([(bx - 70) * S, (by - 22) * S, (bx + 40) * S, (by + 22) * S], radius=18 * S,
                        fill=(140, 220, 200))
    d.rectangle([(bx + 40) * S, (by - 10) * S, (bx + 70) * S, (by + 10) * S], fill=(140, 220, 200))
    d.rectangle([(bx + 66) * S, (by - 12) * S, (bx + 82) * S, (by + 12) * S], fill=(150, 100, 60))
    d.rounded_rectangle([(bx - 54) * S, (by - 12) * S, (bx + 20) * S, (by + 12) * S], radius=6 * S,
                        fill=(250, 240, 214))
    d.line([((bx - 44) * S, by * S), ((bx + 10) * S, by * S)], fill=CORAL, width=2 * S)
    d.line([((bx - 80) * S, (by + 22) * S), ((bx + 90) * S, (by + 22) * S)], fill=(120, 190, 220), width=2 * S)
    islet(img, 300, hz / S + 30, 260, palms=1)
    sb = hz / S + 30 - 22
    touch(img, sand=[(250, sb), (300, sb - 3), (355, sb)], water=[(60, 560, hz / S + 40, 345)], sky=(470, 90), fw=(560, 78))
    text(img, 960, 140, "Ahoy!", 128, anchor="mm")
    text(img, 960, 250, "a message from the arcade", 40, col=LILAC, anchor="mm")
    put_duck(img, "alert-ahoy", 1560, hz / S + 40, 11)
    return img


# ── demo game marquee ────────────────────────────────────────────────────────────────────────────────────
def frog(d, x, y, k=1.0):
    g, gd = (110, 200, 90), (60, 140, 60)
    d.ellipse([(x - 34 * k) * S, (y - 26 * k) * S, (x + 34 * k) * S, (y + 22 * k) * S], fill=g)
    for ex in (-16, 16):
        d.ellipse([(x + ex * k - 11 * k) * S, (y - 40 * k) * S, (x + ex * k + 11 * k) * S, (y - 18 * k) * S], fill=g)
        d.ellipse([(x + ex * k - 6 * k) * S, (y - 35 * k) * S, (x + ex * k + 6 * k) * S, (y - 23 * k) * S],
                  fill=CREAM)
        d.ellipse([(x + ex * k - 3 * k) * S, (y - 32 * k) * S, (x + ex * k + 3 * k) * S, (y - 26 * k) * S], fill=INK)
    d.arc([(x - 16 * k) * S, (y - 14 * k) * S, (x + 16 * k) * S, (y + 4 * k) * S], 20, 160, fill=gd, width=int(3 * S))
    for fx in (-30, 30):
        d.ellipse([(x + fx * k - 12 * k) * S, (y + 12 * k) * S, (x + fx * k + 12 * k) * S, (y + 24 * k) * S], fill=gd)


def logo(img, x, y, msg, size):
    """Chunky arcade logo: dark outline, gold-to-coral fill, centred on (x, y) at 1x."""
    f = font("DejaVuSans-Bold.ttf", int(size * S))
    mask = Image.new("L", img.size)
    md = ImageDraw.Draw(mask)
    md.text((x * S, y * S), msg, font=f, anchor="mm", fill=255)
    fill = Image.new("RGBA", img.size)
    top, bot = y * S - size * S * 0.4, y * S + size * S * 0.4
    fd = ImageDraw.Draw(fill)
    for yy in range(int(top), int(bot) + 1):
        fd.line([(0, yy), (img.width, yy)], fill=lerp((255, 236, 150), CORAL, (yy - top) / (bot - top)))
    d = ImageDraw.Draw(img)
    d.text(((x + 6) * S, (y + 7) * S), msg, font=f, anchor="mm", fill=(20, 10, 40), stroke_width=9 * S,
           stroke_fill=(20, 10, 40))
    d.text((x * S, y * S), msg, font=f, anchor="mm", fill=PURPLE_D, stroke_width=9 * S, stroke_fill=PURPLE_D)
    img.paste(fill, (0, 0), mask)


def demo_island_hopper():
    rnd = random.Random(24)
    img = layer()
    hz = int(H * 0.66)
    d = sea(img, rnd, hz, [(0, (80, 150, 230)), (1, (190, 220, 250))], [(0, (40, 170, 190)), (1, (20, 90, 140))],
            (180, 240, 240), 70)
    keys = [(120, 260, 1), (330, 150, 0), (1590, 150, 0), (1800, 240, 1)]
    for cx, w, p in keys:
        islet(img, cx, hz / S + 40, w, palms=p, h=130)
    d = ImageDraw.Draw(img)
    route = [(120, hz / S + 4), (330, hz / S + 6), (1590, hz / S + 6), (1800, hz / S + 4)]
    for (x0, y0), (x1, y1) in zip(route, route[1:]):                        # dotted hop arcs
        for i in range(1, 24):
            t = i / 24
            hx, hy = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t - math.sin(math.pi * t) * (60 + (x1 - x0) * 0.05)
            if 380 < hx < 1540 and hy < 240:
                continue                                                    # keep the logo clear
            d.ellipse([(hx - 3) * S, (hy - 3) * S, (hx + 3) * S, (hy + 3) * S], fill=CREAM)
    frog(d, 1590, hz / S - 6, 0.9)
    logo(img, 960, 150, "ISLAND HOPPER", 118)
    text(img, 960, 266, "DEMO MARQUEE  ·  MARA KEY", 30, col=CREAM, anchor="mm")
    put_duck(img, "demo-island-hopper", 1000, hz / S + 70, 11)
    return img


# ── widget backgrounds (calm middle) ─────────────────────────────────────────────────────────────────────
def bg_lagoon():
    rnd = random.Random(31)
    img = layer()
    hz = int(H * 0.7)
    sea(img, rnd, hz, [(0, (74, 46, 150)), (0.7, (130, 90, 200)), (1, (200, 150, 220))],
        [(0, (50, 120, 170)), (1, (28, 62, 112))], (120, 190, 220), 50)
    islet(img, 150, hz / S + 34, 280, palms=2, h=170)
    islet(img, 1790, hz / S + 34, 240, palms=1, h=150)
    d = ImageDraw.Draw(img)
    starfish(d, 1840 * S, (hz / S + 26) * S, 10 * S, (240, 120, 110))
    sb = hz / S + 34 - 22
    tops = [t_ for t_, _ in _TOPS[:2]]
    touch(img, sand=[(90, sb), (205, sb), (1750, sb)], water=[(20, 420, hz / S + 30, 350), (1520, 1900, hz / S + 30, 350)],
          sky=(1640, 120), fw=(1560, 110), pair=[(tops[0][0] / S, tops[0][1] / S + 60), (tops[1][0] / S, tops[1][1] / S + 50)])
    put_duck(img, "bg-lagoon", 330, hz / S + 46, 10)
    return img


def bg_night():
    rnd = random.Random(32)
    img = layer()
    hz = int(H * 0.72)
    d = sea(img, rnd, hz, [(0, (14, 8, 38)), (0.7, (40, 22, 88)), (1, (80, 48, 140))],
            [(0, (32, 24, 84)), (1, (10, 12, 36))], (70, 70, 140), 40)
    stars(d, rnd, 170, hz - 10 * S, keep_out=lambda x, y: 420 < x < 1500 and 60 < y < 300 and rnd.random() < 0.75)
    sil = (20, 13, 44)
    for cx, w, p in ((140, 300, 2), (1790, 260, 1)):
        islet(img, cx, hz / S + 30, w, palms=0, sand=sil, sand_d=sil, halo=None)
        d = ImageDraw.Draw(img)
        for k in range(p):
            palm(d, (cx - 40 + k * 90) * S, (hz / S + 12) * S, (150 - 30 * k) * S, lean=0.3 if k == 0 else -0.3,
                 scale=0.85, trunk=sil, leaf=sil, leaf_d=sil, coconuts=False)
    d = ImageDraw.Draw(img)
    sb = hz / S + 30 - 22
    touch(img, sand=[(70, sb), (200, sb), (1760, sb)], water=[(20, 420, hz / S + 20, 350), (1520, 1900, hz / S + 20, 350)],
          sky=(1630, 130), dark=True, fw=(1560, 120))
    d = ImageDraw.Draw(img)
    for x, y in ((80, hz / S - 6), (230, hz / S - 2)):                      # two lit windows of a hut
        d.rectangle([(x - 4) * S, (y - 6) * S, (x + 4) * S, (y + 4) * S], fill=(255, 210, 130))
    put_duck(img, "bg-night", 1660, hz / S + 36, 10)
    return img


def bg_chart():
    rnd = random.Random(33)
    img = layer()
    vgrad(img, [(0, (44, 30, 104)), (0.5, (32, 74, 124)), (1, (44, 30, 104))])
    d = ImageDraw.Draw(img)
    for x in range(0, W, 120 * S):
        d.line([(x, 0), (x, H)], fill=(66, 76, 150), width=S)
    for y in range(0, H, 120 * S):
        d.line([(0, y), (W, y)], fill=(66, 76, 150), width=S)
    for _ in range(40):                                                     # little wave marks
        x, y = rnd.uniform(0, W), rnd.uniform(0, H)
        if 500 * S < x < 1420 * S:
            continue
        d.arc([x, y, x + 22 * S, y + 10 * S], 200, 340, fill=(96, 130, 196), width=S)
    for side in (0, 1):                                                     # coastline creeping in from each end
        pts = []
        for i in range(41):
            y = i * H / 40
            depth = 120 + 40 * math.sin(i * 0.3 + side * 2) + 12 * math.sin(i * 0.9 + side)
            pts.append((depth * S if side == 0 else W - depth * S, y))
        edge = [(0, 0)] + pts + [(0, H)] if side == 0 else [(W, 0)] + pts + [(W, H)]
        img.alpha_composite(blurred(lambda g, e=edge: g.polygon(e, fill=LAGOON + (150,)), 10 * S))
        d = ImageDraw.Draw(img)
        inner = [((x - 26 * S) if side == 0 else (x + 26 * S), y) for x, y in pts]
        d.polygon(([(0, 0)] + inner + [(0, H)]) if side == 0 else ([(W, 0)] + inner + [(W, H)]), fill=(196, 170, 122))
    coast = [(150 + 40 * math.sin(i * 0.3) - 26, i * 360 / 40) for i in range(4, 37, 4)] + \
            [(1920 - (150 + 40 * math.sin(i * 0.3 + 2)) + 26, i * 360 / 40) for i in range(4, 37, 4)]
    touch(img, sand=[(60, 170), (70, 230), (1860, 200)], water=[(170, 460, 40, 330), (1460, 1750, 40, 330)],
          sky=(330, 120), extra_lights=coast)
    d = ImageDraw.Draw(img)
    cx, cy = 1810, 290                                                      # small compass rose, bottom right
    for i, ln in enumerate([44, 22] * 4):
        a = i * math.pi / 4 - math.pi / 2
        p = ((cx + math.cos(a) * ln) * S, (cy + math.sin(a) * ln) * S)
        q1 = ((cx + math.cos(a + 0.35) * 9) * S, (cy + math.sin(a + 0.35) * 9) * S)
        q2 = ((cx + math.cos(a - 0.35) * 9) * S, (cy + math.sin(a - 0.35) * 9) * S)
        d.polygon([p, q1, (cx * S, cy * S), q2], fill=PURPLE_D if i % 2 == 0 else (120, 90, 60))
    k = 10
    d.line([((110 - k) * S, (70 - k) * S), ((110 + k) * S, (70 + k) * S)], fill=CORAL, width=5 * S)
    d.line([((110 - k) * S, (70 + k) * S), ((110 + k) * S, (70 - k) * S)], fill=CORAL, width=5 * S)
    put_duck(img, "bg-chart", 70, 200, 10)
    return img


CARDS = {
    "alert-shutdown": alert_shutdown, "alert-starting": alert_starting, "alert-ahoy": alert_ahoy,
    "demo-island-hopper": demo_island_hopper,
    "bg-lagoon": bg_lagoon, "bg-night": bg_night, "bg-chart": bg_chart,
}


def render(name, holiday=None):
    global HOL
    HOL = holiday
    _LIGHTS.clear(), _TOPS.clear()
    try:
        return CARDS[name]().convert("RGB").reduce(S)
    finally:
        HOL = None


def sheet(images, path):
    """All cards stacked at half size; backgrounds get a sample clock so you can judge how text reads on them."""
    rows = []
    for name, im in images:
        im = im.copy()
        if name.startswith("bg-"):
            d = ImageDraw.Draw(im)
            f = font("DejaVuSans-Bold.ttf", 220)
            d.text((963, 183), "14:21", font=f, anchor="mm", fill=(0, 0, 0))
            d.text((960, 180), "14:21", font=f, anchor="mm", fill=(243, 234, 211))
        im = im.resize((960, 180))
        lab = Image.new("RGB", (960, 26), (250, 246, 238))
        ImageDraw.Draw(lab).text((8, 4), name + ("  (sample clock drawn on top)" if name.startswith("bg-") else ""),
                                 font=font("DejaVuSans-Bold.ttf", 15), fill=(60, 40, 100))
        rows += [lab, im]
    out = Image.new("RGB", (960, sum(r.height for r in rows)), "white")
    y = 0
    for r in rows:
        out.paste(r, (0, y))
        y += r.height
    out.save(path)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="art/build", help="output folder (default art/build)")
    ap.add_argument("--only", default=",".join(CARDS), help="comma list of: " + ", ".join(CARDS))
    ap.add_argument("--sheet", help="also write a preview sheet of everything to this PNG")
    ap.add_argument("--holiday", default="", help="comma list of: " + ", ".join(isl.HOLIDAYS) + "; or all")
    a = ap.parse_args()
    hols = isl.HOLIDAYS if a.holiday == "all" else [h.strip() for h in a.holiday.split(",") if h.strip()] or [None]
    if any(h and h not in isl.HOLIDAYS for h in hols):
        sys.exit(f"unknown holiday (known: {', '.join(isl.HOLIDAYS)})")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    made = []
    for hol in hols:
        for name in a.only.split(","):
            name = name.strip()
            if hol and name.startswith("demo-"):
                continue                                         # a game's own art: no holiday version
            im = render(name, hol)
            label = f"{name}@{hol}" if hol else name
            p = out / f"{label}.png"
            im.save(p, optimize=True)
            made.append((label, im))
            print(p, f"{p.stat().st_size // 1024} KB")
    if a.sheet:
        sheet(made, a.sheet)
        print(a.sheet)


if __name__ == "__main__":
    main()
