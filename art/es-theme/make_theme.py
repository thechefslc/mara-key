#!/usr/bin/env python3
"""Build the Mara Key EmulationStation themes for Batocera: art + theme.xml + splash, one folder each.

    python3 art/es-theme/make_theme.py --out art/build/theme                 # -> art/build/theme/mara-key-islands/
    python3 art/es-theme/make_theme.py --out art/build/theme --look chart    # -> art/build/theme/mara-key-charted/

The chart look is drawn by charted.py (its own docstring); everything below is the islands look.

The look is the marquee's lagoon world (art/islands.py "cay"): purple sky, lagoon water, sand keys, gold highlight.
theme.xml and _splash.xml come from integrations/batocera/theme/; this script draws the pictures they use:

  art/bg-system.jpg      system carousel background (sky + lagoon, no islands: the carousel brings those)
  art/bg-list.jpg        game list background (the same, dimmed)
  art/systems/<id>.png   popular systems: an island with a drawing of that machine (devices.py)
  art/islands/<hw>.png   everything else: one island + emblem per machine kind, picked by Batocera's ${system.hardwareType}:
                         arcade, console, portable, computer, other (= fallback for everything else)
  art/panel-list.png, art/panel-details.png, art/pill.png
  art/frame.png, art/button.png, art/button_filled.png, art/textinput.png, art/textinput_active.png  (menus)
  fonts/DejaVuSans*.ttf  copied from the system (DejaVu fonts licence, see fonts/LICENSE)

Pillow only. Art: CC BY-SA 4.0 (art/LICENSE); code GPL-3.0. Hidden duck: MARA_ART_DUCK, as for islands.py.
"""
import argparse
import random
import shutil
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from islands import (CREAM, FONT_DIRS, LAGOON, LEAF, LEAF_D, S, SAND, SAND_D, cloud, duck_for, font, glitter, lerp,  # noqa: E402
                     palm, starfish, vgrad)
from systems import EMBLEMS  # noqa: E402

import devices  # noqa: E402  (art/es-theme/devices.py)

NAME = "mara-key-islands"
XML = HERE.parent.parent / "integrations" / "batocera" / "theme"
SW, SH = 1920, 1080
HZ = 640                                 # horizon on the system view (0.593 of the screen)
GOLD, INK, LILAC = (244, 200, 110), (30, 18, 50), (205, 184, 240)
PANEL = (40, 22, 80)
# Batocera hardwareType -> our emblem kind (art/systems.py)
HARDWARE = {"arcade": "arcade", "console": "console", "portable": "handheld", "computer": "computer", "other": "other"}


def canvas(w=SW, h=SH):
    return Image.new("RGBA", (w * S, h * S))


def blur(size, draw_fn, radius):
    lay = Image.new("RGBA", size)
    draw_fn(ImageDraw.Draw(lay))
    return lay.filter(ImageFilter.GaussianBlur(radius))


def ripples(img, rnd, y0, y1, n, col, base):
    d = ImageDraw.Draw(img)
    for _ in range(n):
        y = rnd.uniform(y0, y1)
        t = (y - y0) / (y1 - y0)
        x, ln = rnd.uniform(0, SW), 30 + 110 * t
        d.line([(x * S, y * S), ((x + ln) * S, y * S)], fill=lerp(base, col, 0.5), width=max(1, int(S * (1 + t))))


def lagoon(dim=0, duck=False, sun=True):
    """Sky + sun + clouds + lagoon. dim = alpha of a purple veil, sun=False (game lists: the sun
    would peek out between the two panels). The sun is centred: it sets behind
    the carousel's middle island (the faded side islands are see-through, a sun there shows through them)."""
    rnd = random.Random(5)
    img = canvas()
    vgrad(img, [(0, (80, 50, 170)), (0.6, (160, 110, 220)), (1, (250, 190, 170))], 0, HZ * S)
    if sun:
        img.alpha_composite(blur(img.size, lambda g: g.ellipse([820 * S, (HZ - 210) * S, 1100 * S, (HZ + 70) * S],
                                                            fill=(255, 210, 170, 110)), 30 * S))
    d = ImageDraw.Draw(img)
    if sun:
        d.ellipse([880 * S, (HZ - 150) * S, 1040 * S, (HZ + 10) * S], fill=(255, 226, 170))
    vgrad(img, [(0, (60, 110, 180)), (0.4, (40, 140, 170)), (1, (24, 70, 120))], HZ * S, SH * S)  # sea over sun
    for x, y, w in ((260, 150, 200), (1180, 110, 150), (1420, 70, 100), (640, 60, 90)):
        cloud(d, x * S, y * S, w * S, (236, 218, 250))
    d.rectangle([0, HZ * S, SW * S, (HZ + 1) * S], fill=(210, 180, 240))
    ripples(img, rnd, HZ + 6, SH, 140, (140, 210, 230), (40, 120, 170))
    if sun:
        glitter(d, 11, 960 * S, (HZ + 6) * S, 22, 6 * S, 90 * S, (255, 226, 186), (255, 200, 176), 0.0)  # sun path
    if duck:
        duckmod, dk = duck_for(f"{NAME}-bg")
        if dk:
            duckmod.paste(img, dk, 1820 * S, 1000 * S, 14 * S, alpha=0.7)
    if dim:
        img.alpha_composite(Image.new("RGBA", img.size, (24, 14, 48, dim)))
    return img.convert("RGB").reduce(S)


def island_art(kind=None, draw=None):
    """One key with palms and the kind's emblem (or draw(d, x, y), a devices.py drawing), transparent around it. 640x400, the beach line at y 300."""
    w, h, cx, base = 640, 400, 320, 300
    img = canvas(w, h)
    x, y, ww = cx * S, base * S, 520 * S
    img.alpha_composite(blur(img.size, lambda g: g.ellipse([x - ww * 0.55, y - 40 * S, x + ww * 0.55, y + 70 * S],
                                                            fill=LAGOON + (150,)), 16 * S))
    d = ImageDraw.Draw(img)
    d.chord([x - ww / 2, y - 50 * S, x + ww / 2, y + 50 * S], 180, 360, fill=SAND)
    d.chord([x - ww / 2, y - 16 * S, x + ww / 2, y + 28 * S], 0, 180, fill=SAND_D)
    palm(d, x - 170 * S, y - 26 * S, 220 * S, lean=0.3, scale=1.2, leaf=LEAF, leaf_d=LEAF_D)
    palm(d, x + 190 * S, y - 22 * S, 160 * S, lean=-0.28, scale=0.95, leaf=LEAF, leaf_d=LEAF_D)
    starfish(d, x + 120 * S, y - 14 * S, 12 * S, (240, 120, 110))
    lay = Image.new("RGBA", (int(320 * S), int(260 * S)))
    (draw or EMBLEMS[kind])(ImageDraw.Draw(lay), 160, 220)
    k = 1.25
    if draw:                                    # devices: scale each to fill the key evenly (flat pads grow more)
        bx = lay.getbbox()
        bw, bh = (bx[2] - bx[0]) / S, (bx[3] - bx[1]) / S
        k = max(1.0, min(270 / bw, 205 / bh, 1.75))
    lay = lay.resize((int(lay.width * k), int(lay.height * k)), Image.LANCZOS)
    img.alpha_composite(lay, (int(x + 10 * S - lay.width / 2), int(y - 18 * S - 220 * S * k)))
    return img.reduce(S)


def rounded(w, h, r, fill, outline=None, width=0, sup=4):
    """A rounded box drawn at 4x and reduced (smooth corners)."""
    img = Image.new("RGBA", (w * sup, h * sup))
    ImageDraw.Draw(img).rounded_rectangle([0, 0, w * sup - 1, h * sup - 1], radius=r * sup, fill=fill,
                                          outline=outline, width=width * sup)
    return img.reduce(sup)


def splash_title():
    """The splash's "Mara Key" word picture (ES text has no drop shadow on every build)."""
    img = Image.new("RGBA", (1400, 200))
    d = ImageDraw.Draw(img)
    f = font("DejaVuSans-Bold.ttf", 120)
    d.text((704, 106), "MARA KEY", font=f, fill=(20, 10, 40), anchor="mm")
    d.text((700, 100), "MARA KEY", font=f, fill=CREAM, anchor="mm")
    return img


def fonts(out, names=("DejaVuSans.ttf", "DejaVuSans-Bold.ttf")):
    (out / "fonts").mkdir(parents=True, exist_ok=True)
    for name in names:
        src = next((Path(d) / name for d in FONT_DIRS if (Path(d) / name).exists()), None)
        if not src:
            sys.exit(f"font {name} not found in {FONT_DIRS}: install the DejaVu fonts (fonts-dejavu-core)")
        shutil.copyfile(src, out / "fonts" / name)
    (out / "fonts" / "LICENSE").write_text(
        "DejaVu fonts: https://dejavu-fonts.github.io/\n"
        "Fonts are (c) Bitstream (see below). DejaVu changes are in public domain.\n"
        "Bitstream Vera Fonts Copyright (c) 2003 by Bitstream, Inc. All Rights Reserved. Bitstream Vera is a\n"
        "trademark of Bitstream, Inc. The fonts may be copied, distributed, embedded, modified and sold together\n"
        "with other software, under the Bitstream Vera licence: https://dejavu-fonts.github.io/License.html\n")


def icons(out):
    """Controller-activity icons (top right: one per connected pad / light gun / wheel), white shapes ES tints."""
    (out / "art" / "icons").mkdir(parents=True, exist_ok=True)
    for name in ("gamepad.svg", "lightgun.svg", "wheel.svg"):
        shutil.copyfile(XML.parent / "icons" / name, out / "art" / "icons" / name)


def build(out):
    art = out / "art"
    (art / "islands").mkdir(parents=True, exist_ok=True)
    lagoon(duck=True).save(art / "bg-system.jpg", quality=90)
    lagoon(dim=120, sun=False).save(art / "bg-list.jpg", quality=90)
    for hw, kind in HARDWARE.items():
        island_art(kind).save(art / "islands" / f"{hw}.png", optimize=True)
    for hw, draw in devices.HARDWARE_DRAWINGS.items():      # controller fallback, ports, collections
        island_art(draw=draw).save(art / "islands" / f"{hw}.png", optimize=True)
    (art / "systems").mkdir()
    for sid, draw in devices.SYSTEMS.items():
        island_art(draw=draw).save(art / "systems" / f"{sid}.png", optimize=True)
    rounded(830, 810, 26, PANEL + (205,)).save(art / "panel-list.png", optimize=True)
    rounded(890, 810, 22, (20, 12, 44, 215), outline=GOLD + (255,), width=3).save(art / "panel-details.png",
                                                                                     optimize=True)
    rounded(560, 64, 32, PANEL + (175,)).save(art / "pill.png", optimize=True)
    rounded(64, 64, 22, (34, 20, 68, 245), outline=GOLD + (255,), width=3).save(art / "frame.png", optimize=True)
    rounded(48, 48, 14, (0, 0, 0, 0), outline=GOLD + (255,), width=3).save(art / "button.png", optimize=True)
    rounded(48, 48, 14, GOLD + (255,)).save(art / "button_filled.png", optimize=True)
    rounded(48, 48, 10, (20, 12, 44, 255), outline=LILAC + (255,), width=2).save(art / "textinput.png", optimize=True)
    rounded(48, 48, 10, (20, 12, 44, 255), outline=GOLD + (255,), width=3).save(art / "textinput_active.png",
                                                                                 optimize=True)
    splash_title().save(art / "title.png", optimize=True)
    fonts(out)
    icons(out)
    shutil.copyfile(XML / "theme.xml", out / "theme.xml")
    shutil.copyfile(XML / "_splash.xml", out / "_splash.xml")
    shutil.copyfile(XML / "_splash.xml", out / "splash.xml")      # newer Batocera reads splash.xml
    shutil.copyfile(XML / "README.txt", out / "README.txt")
    shutil.copyfile(HERE.parent / "LICENSE", out / "LICENSE-art")


def build_chart(out):
    import charted
    charted.build(out, HARDWARE, EMBLEMS, devices.SYSTEMS, devices.HARDWARE_DRAWINGS)
    fonts(out, ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSerif.ttf", "DejaVuSerif-Bold.ttf"))
    src = XML.parent / "theme-charted"
    icons(out)
    shutil.copyfile(src / "theme.xml", out / "theme.xml")
    shutil.copyfile(src / "_splash.xml", out / "_splash.xml")
    shutil.copyfile(src / "_splash.xml", out / "splash.xml")
    shutil.copyfile(src / "README.txt", out / "README.txt")
    shutil.copyfile(HERE.parent / "LICENSE", out / "LICENSE-art")


LOOKS = {"islands": (NAME, build), "chart": ("mara-key-charted", build_chart)}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="art/build/theme", help="folder to put the theme folder in")
    ap.add_argument("--look", default="islands", choices=sorted(LOOKS), help="islands (default) or chart")
    a = ap.parse_args()
    name, fn = LOOKS[a.look]
    out = Path(a.out) / name
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    fn(out)
    print(out)


if __name__ == "__main__":
    main()
