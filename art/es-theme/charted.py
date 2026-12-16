"""The "mara-key-charted" look: the marquee's island-chart world as an EmulationStation theme.

Sister of mara-key-islands (make_theme.py): same files, same per-system machine drawings (devices.py), other paint.
Built by `make_theme.py --look chart`; its theme.xml/_splash.xml live in integrations/batocera/theme-charted/.

  art/bg-system.jpg      night sea chart: grid paper, wave marks, compass rose, a dotted route through the three
                         carousel spots and a dashed gold ring round the middle one (the chosen system)
  art/bg-list.jpg        the same chart, dimmed, no route
  art/systems/<id>.png   a sand key seen from above with the machine standing on it (same size as the islands: 640x400)
  art/islands/<hw>.png   the same for the five machine kinds
  art/panel-list.png     parchment card for the game list
  art/selector.png       the pick in the list: a red X in front + a red underline (drawn 1:1 for the list width)
  art/panel-details.png, art/pill.png, menu frame/buttons/text inputs: deep sea with a sand rim

Pillow only. Art: CC BY-SA 4.0; code GPL-3.0.
"""
import math
import random

from PIL import Image, ImageDraw, ImageFilter

from islands import CREAM, LAGOON, LEAF, LEAF_D, S, SAND, SAND_D, TAU, duck_for, font, lerp, star_crowns, vgrad

NAME = "mara-key-charted"
SW, SH = 1920, 1080
GOLD, LILAC, CORAL = (244, 200, 110), (200, 190, 240), (230, 70, 90)
INK = (60, 40, 40)                         # ink on parchment
PARCH, PARCH_D = (238, 220, 176), (204, 178, 124)
DEEP = (22, 20, 60)                        # panels on the chart
GRID = (80, 90, 170)
# where ES puts the three carousel islands (theme.xml: carousel pos 0 0.42, size 1 0.4, logoSize 0.3 0.34,
# logoScale 1.35, 3 logos): spots at 1/6, 1/2, 5/6 of the width; a key's beach sits ~0.75 down its picture.
SPOTS = [(320, 770), (960, 790), (1600, 770)]
LIST_W, LIST_ROW = 780, 51                 # the game list's width + one row (detailed view, 15 lines) in px


def canvas(w=SW, h=SH):
    return Image.new("RGBA", (w * S, h * S))


def blur(size, draw_fn, radius):
    lay = Image.new("RGBA", size)
    draw_fn(ImageDraw.Draw(lay))
    return lay.filter(ImageFilter.GaussianBlur(radius))


def compass(d, cx, cy, k=1.0):
    for i, ln in enumerate([80, 40] * 4):
        a = i * math.pi / 4 - math.pi / 2
        p = ((cx + math.cos(a) * ln * k) * S, (cy + math.sin(a) * ln * k) * S)
        q1 = ((cx + math.cos(a + 0.35) * 16 * k) * S, (cy + math.sin(a + 0.35) * 16 * k) * S)
        q2 = ((cx + math.cos(a - 0.35) * 16 * k) * S, (cy + math.sin(a - 0.35) * 16 * k) * S)
        d.polygon([p, q1, (cx * S, cy * S), q2], fill=CREAM if i % 2 == 0 else LILAC)
    d.text((cx * S, (cy - 104 * k) * S), "N", font=font("DejaVuSerif-Bold.ttf", int(28 * k * S)), fill=CREAM,
           anchor="mm")


def dashes(d, pts, col=CREAM, dash=16, period=32, width=3):
    """A dashed line through pts (marching-ants style, as the marquee's chart route)."""
    dist = 0.0
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        seg = math.hypot(x1 - x0, y1 - y0)
        s = -(dist % period)
        while s < seg:
            a, b = max(0.0, s), min(seg, s + dash)
            if b > a:
                d.line([((x0 + (x1 - x0) * a / seg) * S, (y0 + (y1 - y0) * a / seg) * S),
                        ((x0 + (x1 - x0) * b / seg) * S, (y0 + (y1 - y0) * b / seg) * S)], fill=col, width=width * S)
            s += period
        dist += seg


def curve(pts, steps=24):
    """Smooth path through pts (Catmull-Rom), for the route."""
    out = []
    p = [pts[0]] + pts + [pts[-1]]
    for i in range(1, len(p) - 2):
        p0, p1, p2, p3 = p[i - 1], p[i], p[i + 1], p[i + 2]
        for k in range(steps):
            t = k / steps
            out.append(tuple(0.5 * ((2 * p1[j]) + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t * t
                                    + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t ** 3) for j in (0, 1)))
    out.append(pts[-1])
    return out


def chart_bg(dim=0, route=True, duck=False):
    rnd = random.Random(6)
    img = canvas()
    vgrad(img, [(0, (52, 34, 120)), (0.5, (36, 96, 150)), (1, (40, 28, 100))], 0, SH * S)
    d = ImageDraw.Draw(img)
    for x in range(0, SW + 1, 120):
        d.line([(x * S, 0), (x * S, SH * S)], fill=GRID, width=S)
    for y in range(0, SH + 1, 120):
        d.line([(0, y * S), (SW * S, y * S)], fill=GRID, width=S)
    for _ in range(90):
        x, y = rnd.uniform(0, SW), rnd.uniform(0, SH)
        d.arc([x * S, y * S, (x + 26) * S, (y + 12) * S], 200, 340, fill=(110, 150, 210), width=S)
    # a neat border, like a printed chart
    d.rectangle([18 * S, 18 * S, (SW - 18) * S, (SH - 18) * S], outline=SAND_D, width=2 * S)
    d.rectangle([26 * S, 26 * S, (SW - 26) * S, (SH - 26) * S], outline=SAND_D + (120,), width=S)
    if route:                                            # the list's panels would cover it: system view only
        compass(d, 1760, 960, 0.8)
    if route:
        # the route runs off the left edge, through each spot's key, off the right edge
        pts = [(-40, 820), (160, 800), SPOTS[0], (640, 720), SPOTS[1], (1280, 720), SPOTS[2], (1760, 800), (1960, 780)]
        dashes(d, curve(pts))
        # dashed gold ring round the middle key (the chosen system)
        cx, cy, rx, ry = SPOTS[1][0], SPOTS[1][1] - 4, 330, 104
        for k in range(48):
            a0 = k * 7.5
            d.arc([(cx - rx) * S, (cy - ry) * S, (cx + rx) * S, (cy + ry) * S], a0, a0 + 4.2, fill=GOLD, width=5 * S)
    if duck:
        duckmod, dk = duck_for(f"{NAME}-bg")
        if dk:
            duckmod.paste(img, dk, 1820 * S, 1010 * S, 13 * S, alpha=0.7)
    if dim:
        img.alpha_composite(Image.new("RGBA", img.size, (14, 10, 36, dim)))
    return img.convert("RGB").reduce(S)


def key_art(seed, kind=None, draw=None, emblems=None):
    """A sand key seen from above (halo, reef, sand, star-crown palms) with the machine drawing standing on it.
    640x400 transparent, the key's middle at y 300 (where islands' beach line is), so the carousel places both alike."""
    rnd = random.Random(seed)
    w, h, cx, cy = 640, 400, 320, 300
    img = canvas(w, h)
    x, y, kw, kh = cx * S, cy * S, 250 * S, 62 * S
    img.alpha_composite(blur(img.size, lambda g: g.ellipse([x - kw * 1.05, y - kh * 1.3, x + kw * 1.05, y + kh * 1.3],
                                                            fill=LAGOON + (140,)), 16 * S))
    img.alpha_composite(blur(img.size, lambda g: g.ellipse([x - kw * 0.86, y - kh * 0.95, x + kw * 0.86, y + kh * 0.95],
                                                            fill=(140, 235, 220, 255)), 5 * S))
    d = ImageDraw.Draw(img)
    pts = []
    for k in range(32):
        a, j = k * TAU / 32, rnd.uniform(0.9, 1.05)
        pts.append((x + math.cos(a) * kw * 0.7 * j, y + math.sin(a) * kh * 0.7 * j))
    d.polygon(pts, fill=SAND)
    d.chord([x - kw * 0.66, y - kh * 0.2, x + kw * 0.66, y + kh * 0.66], 20, 160, fill=SAND_D)
    for _ in range(5):                                   # palm crowns seen from above, at the ends of the key
        side = rnd.choice((-1, 1))
        px, py = x + side * rnd.uniform(0.42, 0.6) * kw, y + rnd.uniform(-0.3, 0.2) * kh
        star_crowns(d, px, py, rnd.uniform(9, 13) * S, rnd.choice((LEAF, LEAF_D)), rnd.uniform(0, TAU))
    lay = Image.new("RGBA", (int(320 * S), int(260 * S)))
    (draw or emblems[kind])(ImageDraw.Draw(lay), 160, 220)
    k = 1.25
    if draw:
        bx = lay.getbbox()
        bw, bh = (bx[2] - bx[0]) / S, (bx[3] - bx[1]) / S
        k = max(1.0, min(260 / bw, 200 / bh, 1.7))
    lay = lay.resize((int(lay.width * k), int(lay.height * k)), Image.LANCZOS)
    # a soft shadow on the sand, then the machine
    img.alpha_composite(blur(img.size, lambda g: g.ellipse([x - 120 * S, y - 10 * S, x + 120 * S, y + 22 * S],
                                                            fill=(120, 90, 50, 110)), 8 * S))
    img.alpha_composite(lay, (int(x - lay.width / 2), int(y + 6 * S - 220 * S * k)))
    return img.reduce(S)


def parchment(w, h, r=18, seed=3):
    """The game list's card: parchment with a darker rim and faint stains."""
    rnd = random.Random(seed)
    sup = 2
    img = Image.new("RGBA", (w * sup, h * sup))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w * sup - 1, h * sup - 1], radius=r * sup, fill=PARCH + (246,), outline=PARCH_D + (255,),
                        width=5 * sup)
    stains = Image.new("RGBA", img.size)
    sd = ImageDraw.Draw(stains)
    for _ in range(14):
        cx, cy, rr = rnd.uniform(0, w) * sup, rnd.uniform(0, h) * sup, rnd.uniform(30, 110) * sup
        sd.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=PARCH_D + (rnd.randint(10, 24),))
    stains = stains.filter(ImageFilter.GaussianBlur(24 * sup))
    mask = Image.new("L", img.size)
    ImageDraw.Draw(mask).rounded_rectangle([8 * sup, 8 * sup, (w - 8) * sup, (h - 8) * sup], radius=(r - 6) * sup, fill=255)
    img.paste(Image.alpha_composite(img, stains), (0, 0), mask)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([12 * sup, 12 * sup, (w - 12) * sup, (h - 12) * sup], radius=(r - 8) * sup,
                        outline=PARCH_D + (150,), width=sup)
    return img.reduce(sup)


def selector(w=LIST_W, h=LIST_ROW):
    """The pick: red X in front of the name, red underline under it. Drawn at the list's size: ES stretches it."""
    sup = 4
    img = Image.new("RGBA", (w * sup, h * sup))
    d = ImageDraw.Draw(img)
    cx, cy, k = 22, h / 2, 10
    for a, b in (((cx - k, cy - k), (cx + k, cy + k)), ((cx - k, cy + k), (cx + k, cy - k))):
        d.line([(a[0] * sup, a[1] * sup), (b[0] * sup, b[1] * sup)], fill=CORAL + (255,), width=5 * sup)
    d.line([(44 * sup, (h - 6) * sup), ((w - 40) * sup, (h - 6) * sup)], fill=CORAL + (200,), width=2 * sup)
    return img.reduce(sup)


def rounded(w, h, r, fill, outline=None, width=0, sup=4):
    img = Image.new("RGBA", (w * sup, h * sup))
    ImageDraw.Draw(img).rounded_rectangle([0, 0, w * sup - 1, h * sup - 1], radius=r * sup, fill=fill,
                                          outline=outline, width=width * sup)
    return img.reduce(sup)


def title():
    img = Image.new("RGBA", (1400, 260))
    d = ImageDraw.Draw(img)
    f = font("DejaVuSerif-Bold.ttf", 120)
    d.text((704, 106), "MARA KEY", font=f, fill=(20, 10, 40), anchor="mm")
    d.text((700, 100), "MARA KEY", font=f, fill=CREAM, anchor="mm")
    d.text((700, 205), "uncharted since insert coin", font=font("DejaVuSerif-Bold.ttf", 40), fill=LILAC, anchor="mm")
    return img


def build(out, hardware, emblems, systems, hardware_drawings=None):
    art = out / "art"
    (art / "islands").mkdir(parents=True, exist_ok=True)
    (art / "systems").mkdir()
    chart_bg(duck=True).save(art / "bg-system.jpg", quality=90)
    chart_bg(dim=70, route=False).save(art / "bg-list.jpg", quality=90)
    chart_bg(route=False).save(art / "bg-splash.jpg", quality=90)
    for i, (hw, kind) in enumerate(hardware.items()):
        key_art(100 + i, kind=kind, emblems=emblems).save(art / "islands" / f"{hw}.png", optimize=True)
    for i, (hw, draw) in enumerate((hardware_drawings or {}).items()):
        key_art(200 + i, draw=draw).save(art / "islands" / f"{hw}.png", optimize=True)
    for i, (sid, draw) in enumerate(systems.items()):
        key_art(i, draw=draw).save(art / "systems" / f"{sid}.png", optimize=True)
    parchment(830, 810).save(art / "panel-list.png", optimize=True)
    selector().save(art / "selector.png", optimize=True)
    rounded(890, 810, 18, DEEP + (225,), outline=SAND_D + (255,), width=4).save(art / "panel-details.png", optimize=True)
    rounded(560, 64, 32, DEEP + (190,), outline=SAND_D + (255,), width=2).save(art / "pill.png", optimize=True)
    rounded(64, 64, 18, DEEP + (248,), outline=SAND_D + (255,), width=3).save(art / "frame.png", optimize=True)
    rounded(48, 48, 12, (0, 0, 0, 0), outline=GOLD + (255,), width=3).save(art / "button.png", optimize=True)
    rounded(48, 48, 12, GOLD + (255,)).save(art / "button_filled.png", optimize=True)
    rounded(48, 48, 10, DEEP + (255,), outline=LILAC + (255,), width=2).save(art / "textinput.png", optimize=True)
    rounded(48, 48, 10, DEEP + (255,), outline=GOLD + (255,), width=3).save(art / "textinput_active.png", optimize=True)
    title().save(art / "title.png", optimize=True)
