"""Device drawings for the island theme: one picture per popular Batocera system, drawn from shapes.

Our own simple flat drawings of the kind of machine (shape + colours), never makers' logos, words or button symbols.
Each draw function takes (d, x, y) = an ImageDraw at S x scale and the base point on the sand (1x units), drawings
are about 200 wide and up to 190 tall. SYSTEMS maps Batocera system ids to (function, colours). Systems not listed
fall back to the island for their kind (art/systems.py emblems). Art CC BY-SA 4.0, code GPL-3.0.
"""
import math
import sys
from functools import partial
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from islands import CREAM, S  # noqa: E402

PURPLE, PURPLE_D, GOLD, INK = (124, 82, 200), (70, 40, 130), (244, 200, 110), (30, 18, 50)
GREY, GREY_D, GREY_L = (178, 176, 190), (120, 118, 136), (214, 212, 222)
DARK, BLACK, WHITE = (66, 60, 80), (38, 34, 46), (240, 238, 244)
RED, TEAL, GREEN, BLUE = (220, 64, 72), (80, 200, 200), (110, 196, 110), (72, 112, 212)
YELLOW, ORANGE, PINK, LILAC = (240, 200, 60), (240, 140, 50), (240, 120, 170), (170, 150, 220)
BEIGE, BEIGE_D, BROWN, WOOD = (226, 214, 186), (186, 172, 142), (128, 104, 86), (150, 96, 54)
SCREEN_G, SCREEN_B = (140, 200, 120), (90, 170, 220)


# ── primitives (1x coordinates) ───────────────────────────────────────────────────────────────────────────────
def rr(d, box, r, fill):
    d.rounded_rectangle([v * S for v in box], radius=r * S, fill=fill)


def ell(d, cx, cy, rx, ry, fill):
    d.ellipse([(cx - rx) * S, (cy - ry) * S, (cx + rx) * S, (cy + ry) * S], fill=fill)


def dot(d, cx, cy, r, fill):
    ell(d, cx, cy, r, r, fill)


def poly(d, pts, fill):
    d.polygon([(px * S, py * S) for px, py in pts], fill=fill)


def line(d, pts, fill, w):
    d.line([(px * S, py * S) for px, py in pts], fill=fill, width=int(w * S))


def dpad(d, cx, cy, n, fill):
    rr(d, (cx - n, cy - n / 3, cx + n, cy + n / 3), 1, fill)
    rr(d, (cx - n / 3, cy - n, cx + n / 3, cy + n), 1, fill)


def stick(d, cx, cy, r, base, top):
    dot(d, cx, cy, r, base)
    dot(d, cx, cy, r * 0.62, top)


def diamond(d, cx, cy, gap, r, cols):
    for (bx, by), col in zip(((0, -gap), (gap, 0), (0, gap), (-gap, 0)), cols):
        dot(d, cx + bx, cy + by, r, col)


# ── pads (consoles) ───────────────────────────────────────────────────────────────────────────────────────────
def pad_brick(d, x, y, body=GREY_L, face=BLACK, btn=RED, trim=GREY_D):
    """Flat rectangle pad, two round buttons (8-bit era)."""
    rr(d, (x - 96, y - 76, x + 96, y - 6), 6, body)
    rr(d, (x - 86, y - 62, x + 86, y - 18), 4, face)
    dpad(d, x - 58, y - 40, 15, body)
    rr(d, (x - 24, y - 44, x - 6, y - 37), 3, trim)
    rr(d, (x + 2, y - 44, x + 20, y - 37), 3, trim)
    dot(d, x + 46, y - 38, 10, btn)
    dot(d, x + 72, y - 38, 10, btn)


def pad_dogbone(d, x, y, body=GREY_L, mid=GREY, cols=(PURPLE, LILAC, PURPLE, LILAC), dp=DARK):
    """Rounded pad with four face buttons (16-bit era)."""
    rr(d, (x - 92, y - 70, x + 92, y - 14), 26, body)
    dot(d, x - 66, y - 37, 34, body)
    dot(d, x + 66, y - 37, 34, body)
    dot(d, x - 66, y - 37, 22, mid)
    dpad(d, x - 66, y - 37, 17, dp)
    diamond(d, x + 66, y - 37, 15, 8, cols)
    rr(d, (x - 20, y - 44, x - 6, y - 38), 3, GREY_D)
    rr(d, (x + 6, y - 44, x + 20, y - 38), 3, GREY_D)


def pad_crescent(d, x, y, body=BLACK, btn=RED, six=False, top=None):
    """Crescent pad, buttons in a curved row (3 or 6)."""
    d.chord([(x - 100) * S, (y - 110) * S, (x + 100) * S, (y + 10) * S], 180, 360, fill=body)
    rr(d, (x - 100, y - 54, x + 100, y - 10), 22, body)
    dot(d, x - 54, y - 50, 24, DARK)
    dpad(d, x - 54, y - 50, 17, (90, 84, 104))
    for k, bx in enumerate((28, 50, 72)):
        dot(d, x + bx, y - 40 - k * 4, 10, btn)
        if six:
            dot(d, x + bx - 4, y - 64 - k * 4, 7, top or btn)
    rr(d, (x - 6, y - 70, x + 14, y - 63), 3, (90, 84, 104))


def pad_grips(d, x, y, body=GREY_L, mid=GREY, cols=(TEAL, RED, BLUE, PINK), sticks=True, slot=False):
    """Pad with two handles down (disc era); slot = a memory screen in the middle."""
    for sx in (-1, 1):
        poly(d, [(x + sx * 40, y - 70), (x + sx * 98, y - 58), (x + sx * 92, y), (x + sx * 64, y + 4),
                 (x + sx * 40, y - 30)], body)
    rr(d, (x - 84, y - 84, x + 84, y - 26), 24, body)
    dpad(d, x - 58, y - 56, 15, mid)
    diamond(d, x + 58, y - 56, 14, 7, cols)
    if sticks:
        stick(d, x - 26, y - 30, 12, mid, DARK)
        stick(d, x + 26, y - 30, 12, mid, DARK)
    if slot:
        rr(d, (x - 20, y - 80, x + 20, y - 40), 4, DARK)
        rr(d, (x - 14, y - 74, x + 14, y - 58), 2, SCREEN_G)


def pad_trident(d, x, y, body=GREY, cols=(BLUE, GREEN, YELLOW)):
    """Three handles, stick in the middle one."""
    rr(d, (x - 96, y - 96, x + 96, y - 50), 22, body)
    for px in (-72, 0, 72):
        poly(d, [(x + px - 22, y - 60), (x + px + 22, y - 60), (x + px + 14, y + 2), (x + px - 14, y + 2)], body)
    dpad(d, x - 66, y - 74, 14, DARK)
    stick(d, x, y - 48, 10, GREY_D, DARK)
    dot(d, x + 50, y - 64, 8, cols[0])
    dot(d, x + 66, y - 78, 8, cols[1])
    for k in range(4):
        dot(d, x + 76 + (k % 2) * 12 - 6, y - 92 + k * 6, 4, cols[2])
    dot(d, x, y - 76, 6, RED)


def pad_big(d, x, y, body=BLACK, mid=DARK, cols=(YELLOW, RED, GREEN, BLUE), ring=None):
    """Chunky pad, offset sticks, four coloured buttons."""
    for sx in (-1, 1):
        poly(d, [(x + sx * 30, y - 70), (x + sx * 100, y - 60), (x + sx * 94, y), (x + sx * 62, y + 4),
                 (x + sx * 32, y - 30)], body)
    rr(d, (x - 86, y - 90, x + 86, y - 30), 28, body)
    stick(d, x - 56, y - 62, 14, mid, GREY_D)
    dpad(d, x - 26, y - 36, 11, mid)
    stick(d, x + 26, y - 36, 12, mid, GREY_D)
    diamond(d, x + 58, y - 62, 14, 7, cols)
    dot(d, x, y - 70, 10, ring or GREEN)


def cube(d, x, y, body=PURPLE, dark=PURPLE_D):
    """Small cube console with a handle and a round lid."""
    rr(d, (x - 30, y - 168, x + 30, y - 140), 8, dark)
    rr(d, (x - 22, y - 160, x + 22, y - 146), 4, (0, 0, 0, 0))
    poly(d, [(x - 70, y - 140), (x + 50, y - 140), (x + 90, y - 118), (x - 30, y - 118)], body)
    rr(d, (x - 70, y - 140, x + 50, y), 8, body)
    poly(d, [(x + 50, y - 140), (x + 90, y - 118), (x + 90, y - 20), (x + 50, y)], dark)
    dot(d, x - 10, y - 74, 30, dark)
    dot(d, x - 10, y - 74, 10, body)
    for k in range(4):
        rr(d, (x - 62 + k * 30, y - 24, x - 44 + k * 30, y - 12), 3, dark)


def remote(d, x, y, body=WHITE, mid=GREY_L, btn=BLUE):
    """Wand remote standing up, nunchuk beside it."""
    rr(d, (x - 28, y - 180, x + 28, y), 24, body)
    dpad(d, x, y - 150, 14, mid)
    dot(d, x, y - 112, 12, mid)
    for k in range(4):
        dot(d, x - 12 + (k % 2) * 24, y - 70 + (k // 2) * 20, 5, mid)
    for k in range(4):
        dot(d, x - 12 + k * 8, y - 16, 3, btn)
    ell(d, x + 64, y - 40, 22, 40, body)
    dot(d, x + 64, y - 58, 10, mid)
    line(d, [(x + 28, y - 120), (x + 50, y - 120), (x + 62, y - 80)], GREY, 3)


def tablet(d, x, y, body=WHITE, mid=GREY_L, scr=SCREEN_B):
    """Wide pad with a screen in the middle."""
    rr(d, (x - 104, y - 110, x + 104, y - 8), 30, body)
    rr(d, (x - 56, y - 98, x + 56, y - 22), 6, BLACK)
    rr(d, (x - 50, y - 92, x + 50, y - 28), 3, scr)
    stick(d, x - 80, y - 84, 11, mid, GREY)
    dpad(d, x - 80, y - 44, 11, DARK)
    stick(d, x + 80, y - 44, 11, mid, GREY)
    diamond(d, x + 80, y - 84, 10, 5, (DARK, DARK, DARK, DARK))


def joystick(d, x, y, base=BLACK, stick_c=BLACK, btn=RED, trim=WOOD):
    """Square joystick: base, stick, one button; wood trim below."""
    rr(d, (x - 70, y - 50, x + 70, y), 8, base)
    rr(d, (x - 70, y - 14, x + 70, y), 4, trim)
    line(d, [(x + 10, y - 40), (x + 10, y - 150)], stick_c, 16)
    dot(d, x + 10, y - 150, 12, stick_c)
    rr(d, (x - 4, y - 56, x + 24, y - 40), 6, base)
    dot(d, x - 44, y - 52, 13, btn)


def console_wood(d, x, y, body=BLACK, trim=WOOD):
    """Flat console with a wood front, switches on top, a joystick beside it."""
    rr(d, (x - 100, y - 70, x + 40, y), 6, body)
    poly(d, [(x - 100, y - 30), (x + 40, y - 30), (x + 40, y), (x - 100, y)], trim)
    for k in range(4):
        rr(d, (x - 84 + k * 22, y - 64, x - 72 + k * 22, y - 44), 2, GREY)
    rr(d, (x - 20, y - 80, x + 24, y - 66), 3, DARK)
    rr(d, (x + 52, y - 40, x + 104, y), 6, body)
    line(d, [(x + 80, y - 36), (x + 80, y - 110)], body, 10)
    dot(d, x + 80, y - 110, 9, body)
    dot(d, x + 62, y - 40, 7, RED)


def keypad(d, x, y, body=BLACK, keys=GREY_L, top=RED, disc=GOLD):
    """Tall keypad controller (two of them)."""
    for k, cx in enumerate((x - 46, x + 46)):
        rr(d, (cx - 34, y - 168, cx + 34, y), 10, body)
        if disc:
            dot(d, cx, y - 136, 20, disc)
            dot(d, cx, y - 136, 8, body)
        else:
            line(d, [(cx, y - 132), (cx, y - 166)], body, 10)
            dot(d, cx, y - 166, 10, top)
        for r_ in range(4):
            for c in range(3):
                rr(d, (cx - 22 + c * 16, y - 102 + r_ * 22, cx - 12 + c * 16, y - 88 + r_ * 22), 2, keys)


def vector(d, x, y, body=BLACK, glow=(120, 230, 230)):
    """Upright screen box with vector lines."""
    rr(d, (x - 66, y - 178, x + 66, y), 8, body)
    rr(d, (x - 56, y - 166, x + 56, y - 50), 4, (14, 10, 24))
    line(d, [(x - 30, y - 80), (x, y - 140), (x + 30, y - 80), (x - 30, y - 80)], glow, 3)
    line(d, [(x - 44, y - 64), (x + 44, y - 64)], glow, 2)
    dot(d, x + 34, y - 128, 4, glow)
    rr(d, (x - 50, y - 36, x + 50, y - 14), 4, DARK)


def goggles(d, x, y, body=RED, dark=BLACK):
    """Goggle console on two legs."""
    line(d, [(x - 30, y - 70), (x - 60, y)], dark, 8)
    line(d, [(x + 30, y - 70), (x + 60, y)], dark, 8)
    rr(d, (x - 92, y - 150, x + 92, y - 76), 26, body)
    rr(d, (x - 70, y - 136, x + 70, y - 96), 14, dark)
    dot(d, x - 34, y - 116, 14, (120, 20, 30))
    dot(d, x + 34, y - 116, 14, (120, 20, 30))


def arcade_stick(d, x, y, body=BLACK, cols=(RED, YELLOW, GREEN, BLUE), ball=RED):
    """Wide stick box with four buttons."""
    poly(d, [(x - 104, y - 60), (x + 104, y - 60), (x + 110, y), (x - 110, y)], body)
    rr(d, (x - 104, y - 66, x + 104, y - 50), 6, body)
    line(d, [(x - 62, y - 58), (x - 62, y - 130)], GREY_D, 8)
    dot(d, x - 62, y - 134, 18, ball)
    for k, col in enumerate(cols):
        dot(d, x + 4 + k * 28, y - 40 + (k % 2) * -8, 11, col)


def hucard(d, x, y, body=WHITE, card=ORANGE, disc=False):
    """Tiny console with a card sticking out of the front."""
    if disc:
        dot(d, x + 30, y - 90, 56, (200, 200, 216))
        dot(d, x + 30, y - 90, 12, (120, 120, 136))
    rr(d, (x - 80, y - 70, x + 40, y), 8, body)
    rr(d, (x - 70, y - 62, x + 30, y - 52), 3, GREY)
    rr(d, (x - 40, y - 100, x + 10, y - 60), 3, card)
    rr(d, (x - 34, y - 94, x + 4, y - 80), 2, CREAM)
    rr(d, (x + 50, y - 48, x + 106, y), 8, body)
    dpad(d, x + 64, y - 24, 9, DARK)
    dot(d, x + 94, y - 24, 6, RED)


def disc_console(d, x, y, body=BLACK, lid=DARK, light=GREEN):
    """Top-loader: box with a round lid."""
    rr(d, (x - 100, y - 70, x + 100, y), 10, body)
    dot(d, x - 20, y - 70, 52, lid)
    dot(d, x - 20, y - 70, 14, body)
    rr(d, (x - 100, y - 22, x + 100, y - 14), 2, lid)
    dot(d, x + 76, y - 42, 6, light)
    rr(d, (x + 40, y - 50, x + 64, y - 38), 3, lid)


def tower_box(d, x, y, body=BLACK, stripe=None, light=BLUE, slim=False):
    """Standing console (tower), optional stripe."""
    w = 40 if slim else 56
    rr(d, (x - w, y - 180, x + w, y), 10, body)
    if stripe:
        rr(d, (x - w, y - 120, x + w, y - 110), 0, stripe)
    rr(d, (x - w + 12, y - 160, x + w - 12, y - 150), 3, DARK)
    dot(d, x, y - 30, 7, light)


# ── handhelds ─────────────────────────────────────────────────────────────────────────────────────────────────
def hand_tall(d, x, y, body=GREY_L, scr=SCREEN_G, bezel=DARK, btn=(170, 40, 90)):
    """Upright pocket console."""
    rr(d, (x - 50, y - 170, x + 50, y), 12, body)
    rr(d, (x + 30, y - 22, x + 50, y), 4, body)
    rr(d, (x - 40, y - 158, x + 40, y - 92), 6, bezel)
    rr(d, (x - 28, y - 150, x + 28, y - 100), 2, scr)
    dpad(d, x - 24, y - 56, 13, DARK)
    dot(d, x + 18, y - 52, 9, btn)
    dot(d, x + 36, y - 62, 9, btn)
    for k in range(3):
        line(d, [(x + 14 + k * 8, y - 22), (x + 22 + k * 8, y - 12)], GREY_D, 2)


def hand_wide(d, x, y, body=PURPLE, scr=SCREEN_B, bezel=BLACK, btn=GREY_L, sticks=False, w=110, round_=30):
    """Landscape pocket console."""
    rr(d, (x - w, y - 110, x + w, y - 8), round_, body)
    sw = min(62, w - 46)
    rr(d, (x - sw, y - 100, x + sw, y - 18), 6, bezel)
    rr(d, (x - sw + 8, y - 92, x + sw - 8, y - 26), 3, scr)
    cx = (w + sw) / 2
    dpad(d, x - cx, y - 60, 12, DARK)
    diamond(d, x + cx, y - 60, 11, 6, (btn,) * 4)
    if sticks:
        stick(d, x - cx, y - 30, 8, DARK, GREY_D)
        stick(d, x + cx, y - 30, 8, DARK, GREY_D)


def clamshell(d, x, y, body=GREY_L, scr=SCREEN_B, bezel=DARK, top_scr=None):
    """Open clamshell, two screens."""
    rr(d, (x - 80, y - 186, x + 80, y - 102), 10, body)
    rr(d, (x - 56, y - 178, x + 56, y - 112), 4, bezel)
    rr(d, (x - 50, y - 172, x + 50, y - 118), 2, top_scr or scr)
    rr(d, (x - 80, y - 100, x + 80, y - 6), 10, body)
    rr(d, (x - 40, y - 92, x + 40, y - 30), 4, bezel)
    rr(d, (x - 34, y - 86, x + 34, y - 36), 2, scr)
    dpad(d, x - 60, y - 60, 10, DARK)
    diamond(d, x + 60, y - 60, 9, 5, (DARK,) * 4)


def gamewatch(d, x, y, body=GOLD, scr=(220, 214, 170)):
    """Two-screen gold pocket game."""
    clamshell(d, x, y, body=body, scr=scr, bezel=(150, 60, 40))
    for cx in (x - 20, x + 10):
        dot(d, cx, y - 150, 6, INK)
        line(d, [(cx, y - 144), (cx, y - 128)], INK, 3)


# ── arcade ────────────────────────────────────────────────────────────────────────────────────────────────────
def cabinet(d, x, y, side=PURPLE, dark=PURPLE_D, marquee=GOLD, scr=TEAL, btn=GOLD):
    """Upright arcade cabinet."""
    poly(d, [(x - 48, y), (x - 48, y - 150), (x - 32, y - 182), (x + 48, y - 182), (x + 48, y)], side)
    rr(d, (x - 42, y - 176, x + 42, y - 154), 3, marquee)
    rr(d, (x - 36, y - 146, x + 36, y - 92), 4, INK)
    rr(d, (x - 30, y - 140, x + 30, y - 98), 3, scr)
    poly(d, [(x - 48, y - 84), (x + 48, y - 84), (x + 54, y - 70), (x - 54, y - 70)], dark)
    line(d, [(x - 22, y - 80), (x - 22, y - 92)], INK, 3)
    dot(d, x - 22, y - 93, 5, RED)
    for bx in (8, 22, 36):
        dot(d, x + bx, y - 78, 4, btn)
    rr(d, (x - 14, y - 46, x + 14, y - 30), 2, dark)


def lightgun(d, x, y, body=ORANGE, dark=BROWN):
    """Toy light gun lying on the sand."""
    poly(d, [(x - 100, y - 90), (x + 70, y - 90), (x + 70, y - 60), (x - 30, y - 60), (x - 40, y - 4),
             (x - 80, y - 4), (x - 84, y - 60), (x - 100, y - 60)], body)
    rr(d, (x + 64, y - 86, x + 90, y - 64), 3, dark)
    line(d, [(x - 30, y - 60), (x - 20, y - 40), (x - 36, y - 34)], dark, 5)


def pinball(d, x, y, body=PURPLE, glass=(40, 30, 80), back=GOLD):
    """Pinball table with a backbox."""
    poly(d, [(x - 90, y - 40), (x + 60, y - 74), (x + 100, y - 40), (x - 40, y - 6)], body)
    poly(d, [(x - 82, y - 42), (x + 58, y - 70), (x + 88, y - 42), (x - 40, y - 14)], glass)
    rr(d, (x + 40, y - 170, x + 100, y - 70), 6, body)
    rr(d, (x + 48, y - 160, x + 92, y - 100), 3, back)
    for k in range(3):
        dot(d, x - 10 + k * 30, y - 48 + k * -6, 6, (240, 120, 160))
    for lx in (-80, 40, 90):
        line(d, [(x + lx, y - (8 if lx < 0 else 30)), (x + lx, y + 2)], body, 6)


# ── computers ─────────────────────────────────────────────────────────────────────────────────────────────────
def keyboard_box(d, x, y, body=BROWN, keys=(90, 76, 66), stripe=None, fkeys=None, w=110, h=56):
    """All-in-one keyboard computer."""
    poly(d, [(x - w, y), (x - w + 12, y - h), (x + w - 12, y - h), (x + w, y)], body)
    for r_ in range(3):
        for c in range(10):
            rr(d, (x - w + 26 + c * 16 + r_ * 4, y - h + 10 + r_ * 13, x - w + 38 + c * 16 + r_ * 4,
                   y - h + 20 + r_ * 13), 2, keys)
    rr(d, (x - 44, y - 12, x + 40, y - 6), 2, keys)
    if fkeys:
        for k in range(4):
            rr(d, (x + w - 30, y - h + 8 + k * 11, x + w - 18, y - h + 16 + k * 11), 2, fkeys)
    if stripe:
        for k, col in enumerate(stripe):
            poly(d, [(x + 30 + k * 10, y - 4), (x + 40 + k * 10, y - 4), (x + 60 + k * 10, y - h + 4),
                     (x + 50 + k * 10, y - h + 4)], col)


def crt(d, x, y, body=BEIGE, scr=(30, 60, 50), text=(120, 230, 150), w=60, h=104):
    rr(d, (x - w, y - h, x + w, y), 8, body)
    rr(d, (x - w + 10, y - h + 10, x + w - 10, y - 18), 4, scr)
    for k in range(3):
        line(d, [(x - w + 20, y - h + 24 + k * 14), (x - w + 20 + (w - k * 12), y - h + 24 + k * 14)], text, 3)


def desk_pc(d, x, y, body=BEIGE, dark=BEIGE_D):
    """Beige tower + monitor + keyboard."""
    rr(d, (x + 50, y - 150, x + 100, y - 6), 6, body)
    for k in range(2):
        rr(d, (x + 58, y - 136 + k * 18, x + 92, y - 126 + k * 18), 2, dark)
    dot(d, x + 75, y - 30, 5, GREEN)
    rr(d, (x - 50, y - 46, x - 20, y - 28), 2, dark)
    crt(d, x - 34, y - 46, body=body)
    rr(d, (x - 104, y - 20, x + 40, y - 2), 3, body)
    for k in range(8):
        rr(d, (x - 96 + k * 17, y - 15, x - 84 + k * 17, y - 9), 1, dark)


def all_in_one(d, x, y, body=BEIGE, dark=BEIGE_D):
    """Compact computer with its screen in the case."""
    rr(d, (x - 54, y - 170, x + 54, y - 20), 10, body)
    rr(d, (x - 42, y - 158, x + 42, y - 90), 6, dark)
    rr(d, (x - 36, y - 152, x + 36, y - 96), 3, (220, 226, 230))
    rr(d, (x + 8, y - 72, x + 36, y - 66), 2, dark)
    rr(d, (x - 54, y - 30, x + 54, y - 20), 2, dark)
    rr(d, (x - 70, y - 16, x + 70, y), 3, body)


def wedge_pc(d, x, y, body=BEIGE, dark=BEIGE_D, mon=BEIGE, scr=(40, 70, 170)):
    """Keyboard-case computer with a monitor on top of it."""
    crt(d, x, y - 56, body=mon, scr=scr, text=(240, 240, 255), w=56, h=96)
    keyboard_box(d, x, y, body=body, keys=dark, w=112, h=50)


def twin_tower(d, x, y, body=GREY, dark=GREY_D):
    """Two towers joined by a handle, monitor beside them."""
    for tx in (x + 30, x + 76):
        rr(d, (tx - 20, y - 150, tx + 20, y), 4, body)
        rr(d, (tx - 14, y - 140, tx + 14, y - 132), 2, dark)
    rr(d, (x + 30, y - 160, x + 76, y - 150), 3, dark)
    crt(d, x - 50, y, body=body, scr=(20, 30, 60), text=(255, 140, 180), w=50, h=96)


# ── odds and ends ─────────────────────────────────────────────────────────────────────────────────────────────
def cartridge(d, x, y, body=PINK, label=CREAM, art=PURPLE):
    """A chunky cartridge standing up (fantasy consoles)."""
    rr(d, (x - 60, y - 160, x + 60, y), 10, body)
    rr(d, (x - 60, y - 160, x - 30, y - 140), 0, (0, 0, 0, 0))
    rr(d, (x - 46, y - 130, x + 46, y - 50), 6, label)
    for k, col in enumerate((RED, ORANGE, YELLOW, GREEN, BLUE, PURPLE)):
        rr(d, (x - 40 + k * 14, y - 120 + (k % 3) * 18, x - 28 + k * 14, y - 108 + (k % 3) * 18), 1, col)
    for k in range(5):
        rr(d, (x - 40 + k * 18, y - 30, x - 30 + k * 18, y - 6), 2, art)


def pointer(d, x, y, body=WHITE, scroll=BEIGE):
    """Adventure games: a scroll with a big mouse pointer on it."""
    rr(d, (x - 90, y - 110, x + 90, y - 10), 8, scroll)
    dot(d, x - 90, y - 60, 14, BEIGE_D)
    dot(d, x + 90, y - 60, 14, BEIGE_D)
    for k in range(4):
        line(d, [(x - 66, y - 90 + k * 18), (x + 40 - k * 16, y - 90 + k * 18)], BROWN, 3)
    poly(d, [(x + 10, y - 150), (x + 10, y - 40), (x + 36, y - 64), (x + 56, y - 26), (x + 70, y - 34),
             (x + 50, y - 72), (x + 84, y - 72)], INK)
    poly(d, [(x + 16, y - 136), (x + 16, y - 54), (x + 36, y - 74), (x + 56, y - 36), (x + 62, y - 40),
             (x + 44, y - 78), (x + 70, y - 78)], body)


# ── collections + odd systems (a controller and fun icons) ─────────────────────────────────────────────────
def controller(d, x, y):
    """Any-system controller: our own purple pad with gold and teal buttons."""
    pad_grips(d, x, y, body=PURPLE, mid=PURPLE_D, cols=(GOLD, TEAL, PINK, CREAM))


def gold_star(d, x, y):
    """Favourites: a big gold star stuck in the sand, with a shine and two sparkles."""
    cx, cy, r = x, y - 92, 86
    rot = -math.pi / 2 + 0.18
    pts = [(cx + math.cos(rot + k * math.pi / 5) * (r if k % 2 == 0 else r * 0.45),
            cy + math.sin(rot + k * math.pi / 5) * (r if k % 2 == 0 else r * 0.45)) for k in range(10)]
    poly(d, pts, (214, 150, 50))
    inner = [(cx + (px - cx) * 0.84, cy + (py - cy) * 0.84 - 3) for px, py in pts]
    poly(d, inner, GOLD)
    poly(d, [(cx - 10, cy - 50), (cx + 2, cy - 30), (cx - 26, cy - 8)], (255, 236, 180))
    for sx, sy, s in ((x + 92, y - 150, 14), (x - 96, y - 120, 10)):
        poly(d, [(sx, sy - s), (sx + s * 0.25, sy - s * 0.25), (sx + s, sy), (sx + s * 0.25, sy + s * 0.25), (sx, sy + s),
                 (sx - s * 0.25, sy + s * 0.25), (sx - s, sy), (sx - s * 0.25, sy - s * 0.25)], CREAM)


def hourglass(d, x, y):
    """Last played: an hourglass of island sand, wood caps."""
    rr(d, (x - 56, y - 176, x + 56, y - 160), 5, WOOD)
    rr(d, (x - 56, y - 16, x + 56, y), 5, WOOD)
    for px in (-46, 46):
        line(d, [(x + px, y - 160), (x + px, y - 16)], BROWN, 6)
    glass = (200, 236, 240)
    poly(d, [(x - 36, y - 160), (x + 36, y - 160), (x + 6, y - 90), (x + 36, y - 16), (x - 36, y - 16), (x - 6, y - 90)], glass)
    sand = (240, 206, 130)
    poly(d, [(x - 24, y - 136), (x + 24, y - 136), (x + 4, y - 94), (x - 4, y - 94)], sand)
    line(d, [(x, y - 94), (x, y - 40)], sand, 3)
    poly(d, [(x - 34, y - 18), (x + 34, y - 18), (x + 8, y - 44), (x - 8, y - 44)], sand)


def anchor(d, x, y, iron=(84, 76, 120), rope=(214, 180, 120)):
    """Ports: a ship's anchor standing in the sand, rope wound round the shank."""
    line(d, [(x, y - 150), (x, y - 26)], iron, 16)
    line(d, [(x - 46, y - 128), (x + 46, y - 128)], iron, 12)
    d.arc([(x - 76) * S, (y - 110) * S, (x + 76) * S, (y - 6) * S], 20, 160, fill=iron, width=16 * S)
    for sx in (-1, 1):
        poly(d, [(x + sx * 70, y - 64), (x + sx * 94, y - 72), (x + sx * 80, y - 46)], iron)
    d.ellipse([(x - 18) * S, (y - 188) * S, (x + 18) * S, (y - 152) * S], outline=iron, width=9 * S)
    for k in range(5):
        line(d, [(x - 11, y - 110 + k * 12), (x + 11, y - 116 + k * 12)], rope, 5)
    d.arc([(x + 4) * S, (y - 62) * S, (x + 40) * S, (y - 20) * S], 270, 120, fill=rope, width=5 * S)


def steamboat(d, x, y):
    """Steam: a little paddle steamer puffing smoke."""
    poly(d, [(x - 104, y - 46), (x + 104, y - 46), (x + 84, y - 6), (x - 90, y - 6)], RED)
    rr(d, (x - 104, y - 52, x + 104, y - 42), 2, CREAM)
    rr(d, (x - 70, y - 98, x + 50, y - 52), 6, CREAM)
    for k in range(4):
        rr(d, (x - 58 + k * 26, y - 88, x - 42 + k * 26, y - 70), 3, (90, 170, 220))
    for sx in (-30, 10):
        rr(d, (x + sx - 9, y - 150, x + sx + 9, y - 98), 2, INK)
        rr(d, (x + sx - 11, y - 152, x + sx + 11, y - 144), 2, RED)
    for k, (px, py, r) in enumerate(((-34, -166, 12), (-44, -184, 16), (-60, -196, 12), (6, -168, 10), (0, -186, 13))):
        dot(d, x + px, y + py, r, (236, 232, 244))
    dot(d, x + 70, y - 52, 32, (150, 96, 54))
    dot(d, x + 70, y - 52, 22, CREAM)
    for k in range(4):
        a = k * math.pi / 4
        line(d, [(x + 70 - math.cos(a) * 30, y - 52 - math.sin(a) * 30), (x + 70 + math.cos(a) * 30, y - 52 + math.sin(a) * 30)],
             (150, 96, 54), 4)


def crate(d, x, y):
    """Flatpak: a wooden shipping crate, rope tied round it."""
    rr(d, (x - 78, y - 140, x + 78, y), 4, (196, 140, 80))
    for k in range(4):
        line(d, [(x - 78, y - 140 + k * 35 + 35), (x + 78, y - 140 + k * 35 + 35)], (150, 100, 54), 3)
    for px in (-78, 70):
        rr(d, (x + px, y - 140, x + px + 8, y), 1, (150, 100, 54))
    rr(d, (x - 78, y - 140, x + 78, y - 132), 1, (150, 100, 54))
    line(d, [(x - 72, y - 134), (x + 72, y - 6)], (150, 100, 54), 8)
    rope = (232, 210, 160)
    line(d, [(x - 2, y - 140), (x - 2, y)], rope, 6)
    line(d, [(x - 78, y - 70), (x + 78, y - 70)], rope, 6)
    d.arc([(x - 24) * S, (y - 160) * S, (x - 2) * S, (y - 140) * S], 90, 360, fill=rope, width=5 * S)
    d.arc([(x - 2) * S, (y - 160) * S, (x + 20) * S, (y - 140) * S], 180, 90, fill=rope, width=5 * S)


def spin_track(d, x, y):
    """Spinner + trackball games: a control panel with a big trackball and a knurled spinner knob."""
    poly(d, [(x - 104, y - 6), (x - 90, y - 70), (x + 90, y - 70), (x + 104, y - 6)], PURPLE)
    rr(d, (x - 104, y - 10, x + 104, y), 2, PURPLE_D)
    dot(d, x - 40, y - 64, 40, INK)
    dot(d, x - 40, y - 70, 34, RED)
    dot(d, x - 50, y - 84, 10, (250, 150, 150))
    dot(d, x + 56, y - 70, 30, GREY_D)
    rr(d, (x + 30, y - 110, x + 82, y - 72), 8, GREY_L)
    for k in range(7):
        line(d, [(x + 34 + k * 7.5, y - 106), (x + 34 + k * 7.5, y - 76)], GREY, 2)
    dot(d, x + 70, y - 100, 4, GOLD)


def bottle(d, x, y):
    """Your own collections: a message in a bottle washed up on the sand."""
    glass = (120, 200, 170)
    poly(d, [(x - 96, y - 30), (x + 40, y - 78), (x + 58, y - 30), (x - 80, y + 4)], glass)
    dot(d, x - 88, y - 13, 20, glass)
    dot(d, x + 49, y - 54, 25, glass)
    poly(d, [(x + 62, y - 70), (x + 104, y - 84), (x + 110, y - 66), (x + 70, y - 46)], glass)
    rr(d, (x + 102, y - 90, x + 120, y - 62), 3, (176, 120, 70))
    poly(d, [(x - 60, y - 34), (x + 20, y - 62), (x + 28, y - 44), (x - 52, y - 16)], (246, 232, 200))
    line(d, [(x - 10, y - 50), (x - 4, y - 32)], (210, 80, 90), 4)
    poly(d, [(x - 70, y - 40), (x + 10, y - 70), (x + 14, y - 66), (x - 66, y - 36)], (190, 240, 220))


def mini_pad(d, x, y, body, dark, k=1.0):
    """A small gamepad, about 94 wide and 48 tall (times k), base at (x, y)."""
    rr(d, (x - 40 * k, y - 48 * k, x + 40 * k, y - 10 * k), 16 * k, body)
    for sx in (-30, 30):
        ell(d, x + sx * k, y - 22 * k, 17 * k, 22 * k, body)
    dpad(d, x - 24 * k, y - 32 * k, 9 * k, INK)
    diamond(d, x + 24 * k, y - 32 * k, 8 * k, 4 * k, (CREAM, GOLD, CREAM, GOLD))
    rr(d, (x - 7 * k, y - 36 * k, x + 7 * k, y - 31 * k), 2, dark)


def pads_two(d, x, y):
    """2 players: two gamepads side by side."""
    mini_pad(d, x - 58, y, RED, (140, 30, 40), 1.2)
    mini_pad(d, x + 58, y, BLUE, (30, 50, 130), 1.2)


def pads_four(d, x, y):
    """4 players: two gamepads on a wooden box, two in front of it."""
    rr(d, (x - 104, y - 66, x + 104, y - 4), 4, WOOD)
    rr(d, (x - 108, y - 72, x + 108, y - 60), 3, (176, 120, 70))
    for px, py, col, dk in ((-52, -70, GREEN, (50, 120, 60)), (52, -70, YELLOW, (170, 130, 20)),
                            (-52, 4, RED, (140, 30, 40)), (52, 4, BLUE, (30, 50, 130))):
        mini_pad(d, x + px, y + py, col, dk)


def chest(d, x, y):
    """Never played: a treasure chest nobody has opened yet."""
    d.chord([(x - 88) * S, (y - 152) * S, (x + 88) * S, (y - 12) * S], 180, 360, fill=WOOD)
    rr(d, (x - 88, y - 82, x + 88, y), 4, (128, 80, 44))
    line(d, [(x - 86, y - 42), (x + 86, y - 42)], (104, 64, 34), 3)
    for px in (-62, 50):                                        # bands, over the lid too
        rr(d, (x + px, y - 136, x + px + 12, y), 2, GOLD)
    rr(d, (x - 90, y - 88, x + 90, y - 76), 3, GOLD)
    rr(d, (x - 17, y - 98, x + 17, y - 58), 6, GOLD)
    rr(d, (x - 12, y - 93, x + 12, y - 63), 4, (214, 150, 50))
    dot(d, x, y - 81, 5, INK)
    poly(d, [(x - 2, y - 80), (x + 2, y - 80), (x + 4, y - 67), (x - 4, y - 67)], INK)


def trophy(d, x, y):
    """RetroAchievements: a gold cup on a wood foot."""
    dark, shine = (214, 150, 50), (255, 236, 180)
    for sx in (-1, 1):                                          # handles
        cx = x + sx * 50
        d.ellipse([(cx - 28) * S, (y - 164) * S, (cx + 28) * S, (y - 104) * S], outline=dark, width=9 * S)
    poly(d, [(x - 54, y - 176), (x + 54, y - 176), (x + 46, y - 118), (x + 20, y - 84), (x - 20, y - 84), (x - 46, y - 118)], GOLD)
    rr(d, (x - 60, y - 184, x + 60, y - 170), 5, dark)
    poly(d, [(x - 40, y - 164), (x - 28, y - 164), (x - 24, y - 112), (x - 34, y - 122)], shine)
    poly(d, [(x - 9, y - 86), (x + 9, y - 86), (x + 14, y - 40), (x - 14, y - 40)], dark)
    rr(d, (x - 34, y - 46, x + 34, y - 32), 4, GOLD)
    rr(d, (x - 46, y - 32, x + 46, y), 4, WOOD)
    rr(d, (x - 22, y - 24, x + 22, y - 10), 2, GOLD)


def cabinet_tall(d, x, y):
    """Vertical arcade: a cabinet with its screen on end, a little ship at the bottom of it."""
    side, dark = TEAL, (30, 110, 120)
    poly(d, [(x - 44, y), (x - 44, y - 166), (x - 32, y - 188), (x + 44, y - 188), (x + 44, y)], side)
    rr(d, (x - 38, y - 183, x + 38, y - 168), 3, GOLD)
    rr(d, (x - 32, y - 162, x + 32, y - 68), 4, INK)
    rr(d, (x - 25, y - 156, x + 25, y - 74), 3, (44, 34, 110))
    poly(d, [(x, y - 94), (x + 9, y - 79), (x - 9, y - 79)], CREAM)
    for by in (104, 120, 136):
        line(d, [(x, y - by), (x, y - by - 7)], GOLD, 3)
    for ex in (-15, 0, 15):
        dot(d, x + ex, y - 150, 4, PINK)
    poly(d, [(x - 44, y - 62), (x + 44, y - 62), (x + 50, y - 48), (x - 50, y - 48)], dark)
    line(d, [(x - 20, y - 57), (x - 20, y - 70)], INK, 3)
    dot(d, x - 20, y - 71, 5, RED)
    for bx in (10, 26):
        dot(d, x + bx, y - 55, 4, GOLD)
    rr(d, (x - 13, y - 34, x + 13, y - 18), 2, dark)


def wheel(d, x, y):
    """Wheel games: a steering wheel on its column."""
    poly(d, [(x - 16, y - 88), (x + 16, y - 88), (x + 30, y), (x - 30, y)], GREY_D)
    rr(d, (x - 46, y - 10, x + 46, y), 4, DARK)
    cx, cy = x, y - 104
    d.ellipse([(cx - 80) * S, (cy - 80) * S, (cx + 80) * S, (cy + 80) * S], outline=BLACK, width=18 * S)
    for a in (90, 210, 330):
        line(d, [(cx, cy), (cx + math.cos(math.radians(a)) * 68, cy + math.sin(math.radians(a)) * 68)], GREY_L, 14)
    d.arc([(cx - 80) * S, (cy - 80) * S, (cx + 80) * S, (cy + 80) * S], 258, 282, fill=RED, width=18 * S)
    dot(d, cx, cy, 22, RED)
    dot(d, cx, cy, 11, GOLD)


def trackball(d, x, y):
    """Trackball games: one big ball in a control panel."""
    poly(d, [(x - 104, y - 6), (x - 86, y - 66), (x + 86, y - 66), (x + 104, y - 6)], PURPLE)
    rr(d, (x - 104, y - 10, x + 104, y), 2, PURPLE_D)
    ell(d, x, y - 58, 66, 22, INK)
    d.chord([(x - 56) * S, (y - 124) * S, (x + 56) * S, (y - 12) * S], 170, 370, fill=RED)
    ell(d, x, y - 59, 55, 15, RED)
    dot(d, x - 20, y - 98, 11, (250, 150, 150))
    for bx in (-82, 82):
        dot(d, x + bx, y - 24, 8, GOLD)


def spinner(d, x, y):
    """Spinner games: a knurled metal knob with turn arrows."""
    poly(d, [(x - 104, y - 6), (x - 86, y - 60), (x + 86, y - 60), (x + 104, y - 6)], PURPLE)
    rr(d, (x - 104, y - 10, x + 104, y), 2, PURPLE_D)
    ell(d, x, y - 50, 62, 18, INK)
    rr(d, (x - 46, y - 124, x + 46, y - 50), 8, GREY)
    ell(d, x, y - 52, 46, 12, GREY)
    for k in range(9):
        line(d, [(x - 40 + k * 10, y - 112), (x - 40 + k * 10, y - 48)], GREY_D, 3)
    ell(d, x, y - 122, 46, 13, GREY_L)
    dot(d, x + 26, y - 123, 5, RED)
    d.arc([(x - 72) * S, (y - 172) * S, (x + 72) * S, (y - 108) * S], 200, 340, fill=GOLD, width=7 * S)
    poly(d, [(x + 78, y - 132), (x + 56, y - 142), (x + 76, y - 158)], GOLD)
    poly(d, [(x - 78, y - 132), (x - 56, y - 142), (x - 76, y - 158)], GOLD)


def f(fn, **kw):
    return partial(fn, **kw)


# Batocera system id -> drawing. Order = roughly how popular; aliases share a drawing.
SYSTEMS = {
    # arcade
    "mame": f(cabinet, side=BLUE, dark=(30, 50, 130), marquee=GOLD, scr=TEAL),   # mame/arcade blue, fbneo red
    "arcade": f(cabinet, side=BLUE, dark=(30, 50, 130), marquee=GOLD, scr=TEAL),
    "fba": f(cabinet, side=BLUE, dark=(30, 50, 130), marquee=GOLD, scr=TEAL),   # FB Alpha (other frontends' id)
    "fbalpha": f(cabinet, side=BLUE, dark=(30, 50, 130), marquee=GOLD, scr=TEAL),
    "fbneo": f(cabinet, side=RED, dark=(140, 30, 40), marquee=YELLOW, scr=(250, 160, 80)),
    "neogeo": f(arcade_stick, cols=(RED, YELLOW, GREEN, BLUE)),
    "naomi": f(cabinet, side=BLUE, dark=(30, 50, 130), marquee=ORANGE, scr=(130, 220, 250)),
    "naomi2": f(cabinet, side=BLUE, dark=(30, 50, 130), marquee=ORANGE, scr=(130, 220, 250)),
    "atomiswave": f(cabinet, side=BLACK, dark=DARK, marquee=RED, scr=(250, 120, 160), btn=RED),
    "model2": f(cabinet, side=GREY, dark=GREY_D, marquee=BLUE, scr=SCREEN_B, btn=BLUE),
    "model3": f(cabinet, side=GREY_D, dark=DARK, marquee=ORANGE, scr=(250, 200, 120), btn=ORANGE),
    "daphne": f(cabinet, side=WOOD, dark=BROWN, marquee=GOLD, scr=(240, 120, 80)),
    "singe": f(cabinet, side=WOOD, dark=BROWN, marquee=GOLD, scr=(240, 120, 80)),
    "cave3rd": f(cabinet, side=BLACK, dark=DARK, marquee=PINK, scr=(240, 120, 170), btn=PINK),
    "triforce": f(cabinet, side=(60, 40, 140), dark=(30, 20, 80), marquee=TEAL, scr=TEAL),
    "lindbergh": f(cabinet, side=(40, 100, 160), dark=(20, 50, 90), marquee=CREAM, scr=SCREEN_B),
    "vpinball": f(pinball),
    # Nintendo-style
    "nes": f(pad_brick), "fds": f(pad_brick, body=(200, 50, 60), face=CREAM, btn=(200, 50, 60), trim=GOLD),
    "snes": f(pad_dogbone), "snes-msu1": f(pad_dogbone), "satellaview": f(pad_dogbone), "sufami": f(pad_dogbone),
    "sgb": f(pad_dogbone, cols=(RED, YELLOW, GREEN, BLUE)),
    "n64": f(pad_trident), "n64dd": f(pad_trident, body=GREY_D),
    "gamecube": f(cube), "wii": f(remote), "wiiu": f(tablet),
    "virtualboy": f(goggles),
    # Sega-style
    "mastersystem": f(pad_brick, body=BLACK, face=DARK, btn=RED, trim=GREY_D),
    "sg1000": f(pad_brick, body=WHITE, face=GREY, btn=RED, trim=GREY_D),
    "megadrive": f(pad_crescent), "megadrive-msu": f(pad_crescent),
    "megacd": f(disc_console, body=BLACK, lid=DARK, light=RED),
    "sega32x": f(pad_crescent, btn=YELLOW),
    "saturn": f(pad_crescent, body=GREY_D, btn=(110, 100, 200), six=True, top=GREY),
    "dreamcast": f(pad_grips, body=WHITE, mid=GREY_L, cols=(YELLOW, RED, BLUE, GREEN), sticks=False, slot=True),
    "gamegear": f(hand_wide, body=BLACK, btn=(110, 60, 160), w=112, round_=40),
    # disc era
    "psx": f(pad_grips), "ps2": f(pad_grips, body=BLACK, mid=DARK), "ps3": f(pad_grips, body=BLACK, mid=DARK),
    "xbox": f(pad_big), "xbox360": f(pad_big, body=WHITE, mid=GREY_L, ring=(110, 220, 110)),
    "3do": f(disc_console, body=BLACK, lid=DARK, light=ORANGE),
    "jaguar": f(keypad, body=BLACK, disc=None, top=RED), "jaguarcd": f(keypad, body=BLACK, disc=None, top=RED),
    "pcengine": f(hucard), "supergrafx": f(hucard, body=GREY, card=YELLOW),
    "pcenginecd": f(hucard, disc=True), "pcfx": f(tower_box, body=BLACK, stripe=PURPLE, light=RED, slim=True),
    "neogeocd": f(disc_console, body=BLACK, lid=(60, 60, 70), light=RED),
    "cdi": f(disc_console, body=GREY_D, lid=GREY, light=BLUE),
    # early consoles
    "atari2600": f(console_wood), "atari5200": f(joystick, trim=GREY_D, btn=ORANGE),
    "atari7800": f(console_wood, trim=GREY_D), "colecovision": f(keypad, body=BLACK, disc=None, top=RED),
    "intellivision": f(keypad, body=BROWN, keys=GOLD, disc=GOLD), "vectrex": f(vector),
    "odyssey2": f(keyboard_box, body=BLACK, keys=GREY_D, w=104),
    "channelf": f(joystick, base=(220, 200, 170), stick_c=BLACK, btn=ORANGE, trim=WOOD),
    # handhelds
    "gb": f(hand_tall), "gb2players": f(hand_tall),
    "gbc": f(hand_tall, body=(120, 210, 200), scr=(170, 220, 150), btn=PURPLE_D),
    "gbc2players": f(hand_tall, body=(120, 210, 200), scr=(170, 220, 150), btn=PURPLE_D),
    "gba": f(hand_wide), "nds": f(clamshell), "3ds": f(clamshell, body=BLUE, top_scr=(250, 190, 120)),
    "lynx": f(hand_wide, body=BLACK, w=120, round_=20, scr=(250, 200, 120)),
    "psp": f(hand_wide, body=BLACK, scr=(140, 150, 230), w=120, round_=40),
    "psvita": f(hand_wide, body=BLACK, scr=(140, 200, 240), w=120, round_=40, sticks=True),
    "ngp": f(hand_wide, body=GREY, scr=(200, 210, 180), btn=RED, w=104, round_=40),
    "ngpc": f(hand_wide, body=(80, 150, 220), scr=(200, 210, 180), btn=RED, w=104, round_=40),
    "wswan": f(hand_wide, body=WHITE, scr=(200, 210, 180), btn=GREY, w=110, round_=24),
    "wswanc": f(hand_wide, body=(250, 210, 90), scr=(170, 220, 150), btn=GREY, w=110, round_=24),
    "pokemini": f(hand_tall, body=(110, 140, 220), scr=(200, 210, 180), btn=RED),
    "gameandwatch": f(gamewatch), "lcdgames": f(gamewatch),
    "supervision": f(hand_wide, body=GREY_D, scr=(200, 210, 180), btn=GREY_L, w=104, round_=30),
    # computers
    "c64": f(keyboard_box, fkeys=GREY_L), "c20": f(keyboard_box, body=BEIGE, keys=BROWN, fkeys=GOLD),
    "c128": f(keyboard_box, body=BEIGE, keys=BEIGE_D, w=118),
    "amiga500": f(wedge_pc), "amiga1200": f(wedge_pc), "amigacd32": f(disc_console, body=BLACK, lid=DARK, light=RED),
    "atarist": f(wedge_pc, body=GREY_L, dark=GREY, mon=GREY_L, scr=(240, 240, 255)),
    "atari800": f(keyboard_box, body=BEIGE, keys=BROWN, w=104),
    "amstradcpc": f(wedge_pc, body=BLACK, dark=GREY_D, mon=GREY, scr=(30, 30, 140)),
    "zxspectrum": f(keyboard_box, body=BLACK, keys=GREY_D, stripe=(RED, YELLOW, GREEN, (80, 170, 240)), h=50),
    "zx81": f(keyboard_box, body=BLACK, keys=(200, 60, 60), w=92, h=46),
    "msx1": f(keyboard_box, body=BLACK, keys=GREY_D, fkeys=GREY), "msx2": f(keyboard_box, body=BLACK, keys=GREY_D,
                                                                             fkeys=GREY),
    "apple2": f(wedge_pc, body=BEIGE, dark=BEIGE_D, mon=BEIGE, scr=(20, 40, 20)),
    "macintosh": f(all_in_one), "bbcmicro": f(keyboard_box, body=BEIGE, keys=BLACK, fkeys=RED, w=118),
    "x68000": f(twin_tower), "pc98": f(desk_pc, body=GREY_L, dark=GREY),
    "dos": f(desk_pc), "windows": f(desk_pc, body=GREY_L, dark=GREY), "ti99": f(keyboard_box, body=BLACK,
                                                                                  keys=GREY_D, fkeys=GREY_L),
    "coco": f(keyboard_box, body=GREY_L, keys=BLACK, w=104),
    # fantasy, ports and the rest
    "pico8": f(cartridge), "tic80": f(cartridge, body=(80, 150, 220)),
    "scummvm": f(pointer),
    # collections (ES names them by theme: auto-*) and stores/launchers
    "auto-allgames": f(controller), "auto-favorites": f(gold_star), "auto-lastplayed": f(hourglass),
    "auto-at2players": f(pads_two), "auto-at4players": f(pads_four), "auto-neverplayed": f(chest),
    "auto-retroachievements": f(trophy), "auto-verticalarcade": f(cabinet_tall), "auto-wheel": f(wheel),
    "auto-trackball": f(trackball), "auto-spinner": f(spinner),
    "auto-lightgun": f(lightgun), "ports": f(anchor), "steam": f(steamboat), "flatpak": f(crate),
    "spintrack": f(spin_track),
}
# Batocera ${system.hardwareType} fallbacks drawn by this file (they replace art/systems.py emblems of the same name)
HARDWARE_DRAWINGS = {"arcade": f(cabinet, side=BLUE, dark=(30, 50, 130), marquee=GOLD, scr=TEAL), "other": f(controller), "port": f(anchor), "custom collection": f(bottle),
                     "auto collection": f(controller)}
LIGHTGUN = f(lightgun)
