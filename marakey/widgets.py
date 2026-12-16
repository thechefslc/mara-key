"""Widgets: a named screen made from a background + overlays (docs/DESIGN.md "Widgets", docs/CONFIG.md "Widgets").

A colour/gradient background is drawn ONCE into a PNG in the runtime folder, so a widget is just a still (or a video)
to the renderer: no new ffmpeg mode, the standbys work as for any picture, and a widget with nothing that ticks is a
draw-once picture (0 % CPU). A list of scenes (the jukebox) is played one after another by the director.
"""

import hashlib
import os
import random
import struct
import zlib

from .library import kind_of


def _rgb(hex_color):
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def png_bytes(width, height, color, gradient="", direction="horizontal"):
    """A width x height RGB PNG: one colour, or a straight fade from color to gradient. Stdlib only (zlib)."""
    a = _rgb(color)
    b = _rgb(gradient) if gradient else a

    def mix(t):
        return bytes(round(a[i] + (b[i] - a[i]) * t) for i in range(3))

    if direction == "vertical":
        rows = [b"\x00" + mix(y / max(1, height - 1)) * width for y in range(height)]
    else:
        row = b"\x00" + b"".join(mix(x / max(1, width - 1)) for x in range(width))
        rows = [row] * height
    raw = b"".join(rows)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def background_file(cfg, w, runtime):
    """Path of the widget's colour background PNG (made on first use; the name is a hash of what it looks like, so a
    changed colour is a new file and an unchanged one is never redrawn)."""
    p = cfg["panel"]
    spec = f"{p['width']}x{p['height']} {w['color']} {w['gradient']} {w['direction']}"
    path = os.path.join(runtime, f"widget-bg-{hashlib.sha1(spec.encode()).hexdigest()[:12]}.png")
    if not os.path.exists(path):
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(png_bytes(max(1, p["width"]), max(1, p["height"]), w["color"], w["gradient"], w["direction"]))
        os.replace(tmp, path)
    return path


def summary(name, w, source):
    """A widget for the API/page: its settings (no internals) + where it comes from."""
    out = {k: v for k, v in w.items() if k != "draw"}
    out["name"] = name
    out["source"] = source
    out["background"] = "color" if w["color"] else "scene" if w["scene"] else "scenes"
    return out


class Jukebox:
    """A widget's scene list played in turn: the director asks for the current file and moves on when it is done
    (a video played once, or a picture after still_s). Missing scenes are skipped. One list = that file looping."""

    def __init__(self, w, lib, rng=None):
        self.w = w
        self.rng = rng or random.Random()
        self.paths = []
        for n in w["scenes"] or [w["scene"]]:
            try:
                p = lib.scene(n)
            except ValueError:
                p = None
            if p:
                self.paths.append(p)
        self.order = list(self.paths)
        self.i = 0
        self.rounds = 0     # full passes done (a play-once cue ends after one)
        self._shuffle()

    def _shuffle(self):
        if self.w["shuffle"] and len(self.order) > 1:
            last = self.order[-1]
            self.rng.shuffle(self.order)
            if self.order[0] == last:      # never the same file twice in a row across rounds
                self.order.append(self.order.pop(0))

    @property
    def single(self):
        return len(self.order) <= 1

    def current(self):
        return self.order[self.i] if self.order else None

    def advance(self):
        self.i += 1
        if self.i >= len(self.order):
            self.i = 0
            self.rounds += 1
            self._shuffle()

    def status(self):
        return {"i": self.i, "of": len(self.order), "file": os.path.basename(self.current() or "") or None,
                "rounds": self.rounds}


def shot_parts(cfg, w, lib, runtime, juke=None):
    """(path, kind) of what the widget draws now: its colour PNG, its scene, or the jukebox's current file."""
    if w["color"]:
        return background_file(cfg, w, runtime), "still"
    path = juke.current() if juke is not None else None
    if juke is None:
        try:
            path = lib.scene(w["scene"] or w["scenes"][0])
        except (ValueError, IndexError):
            path = None
    return path, (kind_of(path) if path else "still")
