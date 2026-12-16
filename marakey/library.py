"""Art lookup: plain filesystem checks, no index to go stale.

Layout (docs/CONFIG.md): art/scenes/<name>.*, art/alerts/<name>.*, art/<system>/<rom>.* and flat art/<system>-<rom>.*.
Names match case-insensitively. Directory listings are cached per directory mtime.
Three roots, same layout: the page's upload folder (art.uploads) first, then art.root (hand-placed), then Mara Key's
own default art (art.defaults, filled by install.sh). In defaults mode (Reset to defaults) the default art goes first.
"""

import os
import threading

VIDEO_EXT = {"mp4", "webm", "mkv", "mov", "avi", "gif"}


class BadName(ValueError):
    pass


def check_name(name):
    """A plain name, never a path: refuse separators, '..', leading dots, control characters."""
    if not isinstance(name, str) or not name or len(name) > 255:
        raise BadName("empty or too long")
    if "/" in name or "\\" in name or name.startswith(".") or "\x00" in name:
        raise BadName(f"not a plain name: {name!r}")
    if any(ord(c) < 32 for c in name):
        raise BadName("control characters")
    return name


def kind_of(path):
    ext = path.rsplit(".", 1)[-1].lower()
    return "video" if ext in VIDEO_EXT else "still"


class Library:
    def __init__(self, cfg):
        self.root = cfg["art"]["root"]
        self.uploads = cfg["art"].get("uploads") or ""
        self.defaults = cfg["art"].get("defaults") or ""
        # uploads first: an upload replaces a hand-placed file; Mara Key's default art last (first in defaults mode)
        order = (self.defaults, self.uploads, self.root) if cfg.get("_defaults_mode") else \
            (self.uploads, self.root, self.defaults)
        if not cfg.get("_own_art", True):   # defaults mode with own art hidden: a fresh install's look
            order = (self.defaults,)
        self.roots = [r for r in order if r]
        self.exts = [e.lower() for e in cfg["art"]["extensions"]]
        self.aliases = cfg["game"]["aliases"]
        self.system_default = cfg["game"]["system_default"]
        self.holiday = None  # name of the holiday on now (the director sets it), or None
        self._cache = {}  # dir -> (mtime, {lowercase stem: {ext: real name}})
        self._lock = threading.Lock()  # API and director threads both look things up

    def _listing(self, d):
        with self._lock:
            return self._listing_locked(d)

    def _listing_locked(self, d):
        try:
            mtime = os.stat(d).st_mtime_ns
        except OSError:
            return {}
        hit = self._cache.get(d)
        if hit and hit[0] == mtime:
            return hit[1]
        table = {}
        try:
            names = os.listdir(d)
        except OSError:
            names = []
        for n in names:
            if n.startswith(".") or "." not in n:
                continue
            stem, ext = n.rsplit(".", 1)
            table.setdefault(stem.lower(), {})[ext.lower()] = n
        self._cache[d] = (mtime, table)
        return table

    def _find(self, d, stem, prefer_still=False):
        found = self._listing(d).get(stem.lower())
        if not found:
            return None
        order = self.exts
        if prefer_still:
            order = [e for e in self.exts if e not in VIDEO_EXT] + [e for e in self.exts if e in VIDEO_EXT]
        for ext in order:
            if ext in found:
                return os.path.join(d, found[ext])
        return None

    def clear(self):
        self._cache.clear()

    def _first(self, sub, stem, prefer_still=False):
        for r in self.roots:
            hit = self._find(os.path.join(r, sub) if sub else r, stem, prefer_still)
            if hit:
                return hit
        return None

    def scene(self, name):
        """A scene's file; while a holiday is on (self.holiday, set by the director) its variant <name>@<holiday>
        wins when there is one."""
        check_name(name)
        if self.holiday and "@" not in name:
            hit = self._first("scenes", f"{name}@{self.holiday}")
            if hit:
                return hit
        return self._first("scenes", name)

    def system_picture(self, system):
        """The system's own _default picture (art/<system>/_default.* or art/<system>-_default.*), or None."""
        return self._first(check_name(system), "_default") or self._first("", f"{system}-_default")

    def system_background(self, kind, system=None):
        """The generic system marquee's background: the system's own (art/_systems/<system>.*, e.g. fbneo's red
        cabinet), else its kind's (art/_systems/<kind>.*), else _systems/other.*."""
        own = self._first("_systems", check_name(system)) if system else None
        return own or self._first("_systems", check_name(kind)) or self._first("_systems", "other")

    def alert(self, name):
        """An alert card's file; a holiday's <name>@<holiday> variant wins, like scene()."""
        check_name(name)
        if self.holiday and "@" not in name:
            hit = self._first("alerts", f"{name}@{self.holiday}")
            if hit:
                return hit
        return self._first("alerts", name)

    def _names(self, sub):
        out = set()
        for r in self.roots:
            out.update(next(iter(exts.values())).rsplit(".", 1)[0] for exts in self._listing(os.path.join(r, sub)).values())
        return sorted(out, key=str.lower)

    def holiday_scenes(self, holiday):
        """Scene names that have a <name>@<holiday> variant (the Holidays card shows what a holiday changes)."""
        tail = "@" + holiday
        return [n[: -len(tail)] for n in self._names("scenes") if n.endswith(tail)]

    def scenes(self):
        return [n for n in self._names("scenes") if "@" not in n]   # holiday variants follow their scene

    def alerts(self):
        return [n for n in self._names("alerts") if "@" not in n]

    def games(self):
        """{system: [rom, ...]} from art/<system>/<rom>.* and flat art/<system>-<rom>.* (system = before the first -),
        both roots. For the page's test picker; _default files are left out."""
        out = {}
        for r, items in self.files().items():
            for it in items:
                if it["folder"] not in ("scenes", "alerts") and not it["folder"].startswith("_") \
                        and it["name"] != "_default":   # _systems/ = the system marquee backgrounds, not a system
                    out.setdefault(it["folder"], set()).add(it["name"])
        return {s: sorted(r, key=str.lower) for s, r in out.items()}

    def files(self):
        """Every art file, per root: {root: [{folder, name, file, rel, size, kind}]}. folder = scenes | alerts | a
        system; rel = path inside the root. Flat <system>-<rom>.* files count as folder <system>."""
        out = {}
        for root in self.roots:
            items = out.setdefault(root, [])
            try:
                entries = sorted(os.listdir(root))
            except OSError:
                continue
            for e in entries:
                if e.startswith("."):
                    continue
                full = os.path.join(root, e)
                if os.path.isdir(full):
                    for exts in self._listing(full).values():
                        for f in exts.values():
                            stem, ext = f.rsplit(".", 1)
                            if ext.lower() in self.exts:
                                items.append(self._item(root, e, stem, f, f"{e}/{f}"))
                elif "." in e and "-" in e:
                    stem, ext = e.rsplit(".", 1)
                    system, rom = stem.split("-", 1)
                    if ext.lower() in self.exts and system and rom:
                        items.append(self._item(root, system, rom, e, e))
        return out

    @staticmethod
    def _item(root, folder, name, f, rel):
        try:
            size = os.stat(os.path.join(root, rel)).st_size
        except OSError:
            size = 0
        return {"folder": folder, "name": name, "file": f, "rel": rel, "size": size, "kind": kind_of(f)}

    def game(self, system, rom, prefer_still=False):
        """Return (path, match) where match is exact|alias|system_default, or (None, 'idle')."""
        check_name(system)
        check_name(rom)
        systems = [system] + [a for a in self.aliases.get(system, []) if a != system]
        for i, s in enumerate(systems):
            check_name(s)
            hit = self._first(s, rom, prefer_still) or self._first("", f"{s}-{rom}", prefer_still)
            if hit:
                return hit, ("exact" if i == 0 else "alias")
        if self.system_default:
            for s in systems:
                hit = self._first(s, "_default", prefer_still) or self._first("", f"{s}-_default", prefer_still)
                if hit:
                    return hit, "system_default"
        return None, "idle"
