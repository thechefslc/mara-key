#!/usr/bin/env python3
"""Mara Key generic system marquee backgrounds: one 1920x360 picture per kind of system, drawn from code.

    python3 art/systems.py [--out DIR] [--only arcade,console,handheld,computer,other]

Mara Key shows one when a game has no marquee of its own (game.default = "system") and draws the system's name and
"maker · year" over it live, centred at 61.5 % of the width. So the right two thirds stay calm (text area), the
island with the kind's emblem sits on the left, and the corners stay clear for the stock overlays.
Output: system-<kind>.png (install them as art/_systems/<kind>.png). Needs Pillow (not on the marquee box).

Kinds: arcade (an upright cabinet), console (a gamepad), handheld (a pocket console), computer (a monitor + keyboard),
other (a controller). The art is CC BY-SA 4.0 (art/LICENSE), this script GPL-3.0.
Hidden duck: MARA_ART_DUCK, as for islands.py.
"""
import argparse
import random
import sys
from pathlib import Path

from PIL import ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from islands import (CREAM, LAGOON, LEAF, LEAF_D, S, SAND, SAND_D, H, W, Ripples, blurred, duck_for,  # noqa: E402
                     layer, lerp, palm, starfish, vgrad)

KINDS = ("arcade", "console", "handheld", "computer", "other")
SKY = [(0, (40, 22, 92)), (0.6, (88, 52, 160)), (1, (150, 96, 196))]
SEA = [(0, (40, 70, 140)), (0.5, (26, 92, 128)), (1, (22, 50, 92))]
PURPLE, PURPLE_D, GOLD, INK = (124, 82, 200), (70, 40, 130), (244, 200, 110), (30, 18, 50)
BLUE, BLUE_D = (72, 112, 212), (30, 50, 130)     # arcade cabinet: blue (mame/arcade blue, fbneo red)


def _device(name, **kw):
    """A drawing from the ES theme's devices.py (same (d, x, y) convention)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent / "es-theme"))
    import devices  # noqa: PLC0415
    return lambda d, x, y: getattr(devices, name)(d, x, y, **kw)


# Systems with a background of their own (art/_systems/<id>.png; the player tries it before the kind's)
OWN = {"fbneo": ("arcade", _device("cabinet", side=(220, 64, 72), dark=(140, 30, 40), marquee=(240, 200, 60),
                                   scr=(250, 160, 80)))}
# the frontend's collections + the odd systems people see beside them: the ES theme's drawings on the marquee too.
# "collection" = your own collections (the cabinet hook says when a system is one)
OWN.update({sid: ("other", _device(fn)) for sid, fn in {
    "all": "controller", "favorites": "gold_star", "recent": "hourglass", "neverplayed": "chest", "2players": "pads_two",
    "4players": "pads_four", "retroachievements": "trophy", "vertical": "cabinet_tall", "lightgun": "lightgun",
    "wheel": "wheel", "trackball": "trackball", "spinner": "spinner", "collection": "bottle", "ports": "anchor",
    "steam": "steamboat", "flatpak": "crate", "spintrack": "spin_track"}.items()})


def rr(d, box, r, fill):
    d.rounded_rectangle([v * S for v in box], radius=r * S, fill=fill)


def emblem_arcade(d, x, y):
    """Upright cabinet, base at (x, y)."""
    d.polygon([((x - 46) * S, y * S), ((x - 46) * S, (y - 150) * S), ((x - 30) * S, (y - 178) * S),
               ((x + 46) * S, (y - 178) * S), ((x + 46) * S, y * S)], fill=BLUE)
    rr(d, (x - 40, y - 172, x + 40, y - 152), 3, GOLD)                     # marquee
    rr(d, (x - 34, y - 145, x + 34, y - 92), 4, INK)                       # screen
    rr(d, (x - 28, y - 139, x + 28, y - 98), 3, (80, 200, 200))
    d.polygon([((x - 46) * S, (y - 84) * S), ((x + 46) * S, (y - 84) * S), ((x + 52) * S, (y - 70) * S),
               ((x - 52) * S, (y - 70) * S)], fill=BLUE_D)                 # control panel
    d.line([((x - 20) * S, (y - 80) * S), ((x - 20) * S, (y - 92) * S)], fill=INK, width=3 * S)
    d.ellipse([(x - 25) * S, (y - 98) * S, (x - 15) * S, (y - 88) * S], fill=(230, 80, 90))
    for bx in (8, 22, 36):
        d.ellipse([(x + bx - 4) * S, (y - 82) * S, (x + bx + 4) * S, (y - 74) * S], fill=GOLD)
    rr(d, (x - 14, y - 46, x + 14, y - 30), 2, BLUE_D)                     # coin door


def emblem_console(d, x, y):
    """Gamepad resting on the sand at (x, y)."""
    rr(d, (x - 92, y - 70, x + 92, y - 14), 26, PURPLE)
    d.ellipse([(x - 100) * S, (y - 66) * S, (x - 40) * S, y * S], fill=PURPLE)
    d.ellipse([(x + 40) * S, (y - 66) * S, (x + 100) * S, y * S], fill=PURPLE)
    cx, cy = x - 58, y - 38
    d.rectangle([(cx - 16) * S, (cy - 5) * S, (cx + 16) * S, (cy + 5) * S], fill=INK)
    d.rectangle([(cx - 5) * S, (cy - 16) * S, (cx + 5) * S, (cy + 16) * S], fill=INK)
    for bx, by, col in ((58, -48, GOLD), (72, -36, (230, 80, 90)), (44, -36, (80, 200, 200)), (58, -24, CREAM)):
        d.ellipse([(x + bx - 7) * S, (y + by - 7) * S, (x + bx + 7) * S, (y + by + 7) * S], fill=col)
    rr(d, (x - 16, y - 44, x - 4, y - 38), 2, PURPLE_D)
    rr(d, (x + 4, y - 44, x + 16, y - 38), 2, PURPLE_D)


def emblem_handheld(d, x, y):
    """Pocket console standing up, base at (x, y)."""
    rr(d, (x - 44, y - 150, x + 44, y), 12, PURPLE)
    rr(d, (x - 34, y - 140, x + 34, y - 82), 5, INK)
    rr(d, (x - 28, y - 134, x + 28, y - 88), 3, (130, 200, 120))
    cx, cy = x - 18, y - 48
    d.rectangle([(cx - 12) * S, (cy - 4) * S, (cx + 12) * S, (cy + 4) * S], fill=INK)
    d.rectangle([(cx - 4) * S, (cy - 12) * S, (cx + 4) * S, (cy + 12) * S], fill=INK)
    for bx, by in ((18, -54), (30, -44)):
        d.ellipse([(x + bx - 7) * S, (y + by - 7) * S, (x + bx + 7) * S, (y + by + 7) * S], fill=GOLD)
    for k in range(3):
        d.line([((x + 14 + k * 7) * S, (y - 20) * S), ((x + 20 + k * 7) * S, (y - 12) * S)], fill=PURPLE_D, width=2 * S)


def emblem_computer(d, x, y):
    """Monitor on a box + keyboard, base at (x, y)."""
    rr(d, (x - 70, y - 40, x + 70, y - 12), 4, PURPLE_D)                    # case
    rr(d, (x - 58, y - 150, x + 58, y - 46), 8, PURPLE)                    # monitor
    rr(d, (x - 48, y - 140, x + 48, y - 58), 4, INK)
    for k in range(4):
        d.line([((x - 38) * S, (y - 126 + k * 14) * S), ((x - 38 + (60 - k * 12)) * S, (y - 126 + k * 14) * S)],
               fill=(120, 230, 150), width=3 * S)
    rr(d, (x - 80, y - 10, x + 80, y + 6), 3, CREAM)                        # keyboard
    for k in range(9):
        d.line([((x - 70 + k * 17) * S, (y - 4) * S), ((x - 62 + k * 17) * S, (y - 4) * S)], fill=PURPLE_D, width=3 * S)


def emblem_other(d, x, y):
    """Any other system: our purple controller (the ES theme's fallback drawing), base at (x, y)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent / "es-theme"))
    import devices  # noqa: PLC0415  (art/es-theme/devices.py; it imports only islands)
    devices.controller(d, x, y)


EMBLEMS = {"arcade": emblem_arcade, "console": emblem_console, "handheld": emblem_handheld,
           "computer": emblem_computer, "other": emblem_other}


def render(kind, emblem=None, name=None):
    rnd = random.Random(KINDS.index(kind) + 10)
    hz = int(H * 0.62)
    img = layer()
    vgrad(img, SKY, 0, hz)
    vgrad(img, SEA, hz, H)
    d = ImageDraw.Draw(img)
    for _ in range(70):                                                     # a few stars, upper sky only
        sx, sy = rnd.uniform(0, W), rnd.uniform(0, hz * 0.7)
        r = rnd.choice([1, 1, 2]) * S
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=lerp(CREAM, SKY[1][1], rnd.uniform(0, 0.6)))
    d.rectangle([0, hz, W, hz + S], fill=(190, 150, 230))
    Ripples(rnd, hz + 6 * S, H, 60, (110, 170, 220), SEA, hz, H).draw(d, 0.0)
    cx, cy = 300 * S, hz + 52 * S                                           # the island, left
    img.alpha_composite(blurred(lambda g: g.ellipse([cx - 300 * S, cy - 40 * S, cx + 300 * S, cy + 60 * S],
                                                     fill=LAGOON + (130,)), 14 * S))
    d = ImageDraw.Draw(img)
    d.chord([cx - 230 * S, cy - 46 * S, cx + 230 * S, cy + 46 * S], 180, 360, fill=SAND)
    d.chord([cx - 230 * S, cy - 12 * S, cx + 230 * S, cy + 26 * S], 0, 180, fill=SAND_D)
    d.rectangle([cx - 230 * S, cy - S, cx + 230 * S, cy + 7 * S], fill=SAND_D)
    palm(d, cx - 150 * S, cy - 24 * S, 165 * S, lean=0.3, scale=1.0, leaf=LEAF, leaf_d=LEAF_D)
    starfish(d, cx + 160 * S, cy - 18 * S, 13 * S, (240, 120, 110))
    (emblem or EMBLEMS[kind])(d, cx // S + 30, cy // S - 18)
    duckmod, duck = duck_for(f"mara-key-system-{name or kind}")
    if duck:
        duckmod.paste(img, duck, cx + 250 * S, cy + 18 * S, 12 * S, alpha=0.75)
    return img.convert("RGB").reduce(S)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default="art/build", help="output folder (default art/build)")
    ap.add_argument("--only", default=",".join(KINDS + tuple(OWN)), help="comma list of: " + ", ".join(KINDS + tuple(OWN)))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for name in a.only.split(","):
        name = name.strip()
        p = out / f"system-{name}.png"
        (render(*OWN[name], name=name) if name in OWN else render(name)).save(p, optimize=True)
        print(p)


if __name__ == "__main__":
    main()
