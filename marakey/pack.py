"""Marquee pack: read a folder of marquee pictures named by game TITLE, in place, and match them to games.

The user copies a pack they got themselves into [pack] folder (config.toml only; default /var/lib/mara-key/pack) and
turns it on (page: Art -> Marquee pack). Mara Key only reads that folder: it never downloads, renames, moves or
changes a file there, and ships no pack art.

Layout doesn't matter: every picture/video under the folder counts, subfolders too. Two kinds of file are offered in
the page's picker but never matched by themselves: anything inside a folder whose name says "alt" (alternate
versions), and files whose name ends in a variant suffix (_2p _3p _4p _lightgun _daphne ...).

Matching: the frontend knows a game's title (its game list), the cabinet's hook sends it with game/select, and we
keep it per system/rom (pack-titles.json next to the state file) so game/start and a restart know it too. Title and
file names are cleaned the same way (case, accents, punctuation, "the/a/an", roman numerals -> digits, notes like
"(Arcade)"/"(USA)", a trailing " 1"); a pack's series prefix ("Series 3 - Game Name") also answers to the part after
the dash. The best key wins with a score 0..1; under [pack] min_score = no match. Per game, the page can pick a file
by hand or say "none" ([pack.matches] "system/rom" = "rel/path.jpg" or ""), which always wins.
"""
import difflib
import json
import logging
import os
import re
import threading
import time
import unicodedata

from . import systems as systems_mod
from .library import VIDEO_EXT

log = logging.getLogger("marakey.pack")

ROMAN = {"ii": "2", "iii": "3", "iv": "4", "vi": "6", "vii": "7", "viii": "8", "ix": "9"}   # not v / x: "X-Men", "v" = vs
ORDINAL = {"1st": "first", "2nd": "second", "3rd": "third", "4th": "fourth", "5th": "fifth", "6th": "sixth",
           "7th": "seventh", "8th": "eighth", "9th": "ninth", "10th": "tenth"}
NOTE = re.compile(r"arcade|prototype|proto|english|usa|us|world|japan|jp|europe|eu|rev|set|alt|bootleg|hack|clone|ver")
# a variant of a game (players, light gun, laserdisc, alternate): "_4p", "_Lightgun", " 2p" ("Space Gun" is a game)
VARIANT = re.compile(r"(?:_(?:2p|3p|4p|lightgun|gun|daphne|alt\d*)|[ _-](?:2p|3p|4p))$", re.I)
ALT_DIR = re.compile(r"\balt", re.I)
SERIES = re.compile(r"\s+-\s*|\s*-\s+")   # "Series 3 - Game", "Darkstalkers 3 -Vampire Savior"; not "Spider-Man"
MAX_FILES = 200000
# Packs named by ROM end in a system tag: "<rom> (MAME).jpg", "<No-Intro name> (SNES).png". Tag -> the frontend's
# system ids it is for ("@arcade" = every arcade system). A file with a tag we don't know matches no rom.
TAGS = {
    "MAME": "@arcade", "GUN": "@arcade", "FBN": "@arcade", "FBNEO": "@arcade", "ARCADE": "@arcade",
    "NES": ("nes", "famicom", "fds"), "FAM": ("famicom", "nes", "fds"), "FDS": ("fds",),
    "SNES": ("snes", "sfc", "satellaview", "snes-msu1", "sufami"), "SV": ("satellaview",),
    "N64": ("n64", "n64dd"), "NDS": ("nds",), "GB": ("gb", "sgb", "gb2players"), "GBC": ("gbc", "gbc2players"),
    "GBA": ("gba",), "PKM": ("pokemini",), "VB": ("virtualboy",),
    "GEN": ("megadrive", "genesis", "megadrive-msu"), "MD": ("megadrive", "genesis"), "SMSU": ("megadrive-msu", "megadrive"),
    "SMS": ("mastersystem",), "GG": ("gamegear",), "SSG": ("sg1000",), "SG1000": ("sg1000",), "32X": ("sega32x",),
    "SCD": ("segacd", "megacd"), "SAT": ("saturn",), "DC": ("dreamcast",),
    "PSX": ("psx",), "PSP": ("psp",), "PSPM": ("psp",), "PS2": ("ps2",),
    "NGCD": ("neogeocd",), "NGP": ("ngp", "ngpc"), "NGPC": ("ngpc", "ngp"), "3DO": ("3do",), "SVM": ("scummvm",),
    "MAGO2": ("odyssey2", "videopacplus"), "PCE": ("pcengine", "tg16"), "TG16": ("tg16", "pcengine"),
    "LYNX": ("lynx",), "JAG": ("jaguar",), "A2600": ("atari2600",), "A7800": ("atari7800",),
}
TAG_AT_END = re.compile(r"\s*\(([A-Za-z0-9]{1,8})\)$")
# loose rom names: these trailing tags are dropped on both sides when the exact name finds nothing
# ("Zelda (USA) (Rev A)" -> "Zelda (USA)", "Tekken 2 (USA) (v1.1)", "(En,Ja)", "(Disc 1)")
LOOSE_TAG = re.compile(r"\s*\((?:rev\s*[\w.]+|v\s?\d[\w.]*|disc\s*\d+|(?:[a-z]{2}(?:\+[a-z]{2})?)(?:,[a-z]{2}(?:\+[a-z]{2})?)+)\)$",
                       re.I)


def _loose(name):
    while True:
        cut = LOOSE_TAG.sub("", name)
        if cut == name:
            return name.lower()
        name = cut
RESCAN_S = 60          # look for changed folders at most this often
MAX_TITLES = 20000
SUGGEST = .70          # under the cut but at least this: offered as a suggestion on the page


def _year(m):
    y = int(m.group(1))
    return str(1900 + y if y >= 70 else 2000 + y)


def norm(s):
    """A title or file name -> the key both are compared on."""
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\(([^)]*)\)", lambda m: " " if NOTE.search(m.group(1)) else " " + m.group(1) + " ", s)
    s = re.sub(r"\[[^\]]*\]", " ", s)
    s = re.sub(r"(?<=\b[a-z])\.(?=[a-z]\b)", "", s)          # T.V. -> TV
    s = re.sub(r"['\u2019](\d\d)\b", _year, s)                 # '98 -> 1998
    s = s.replace("&", " and ").replace("'", "").replace("\u2019", "")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    words = [ROMAN.get(w, ORDINAL.get(w, w)) for w in s.split() if w not in ("the", "a", "an")]
    words = ["vs" if w == "v" else w for w in words]
    if len(words) > 1 and words[-1] in ("1", "arcade"):        # "Galaga 1" = "Galaga", "Gauntlet Arcade"
        words = words[:-1]
    return " ".join(words)


def _extra(key, w, keys, title=False):
    """Two more ways to compare a key: its words sorted ("mortal kombat 3 ultimate" = "ultimate mortal kombat 3")
    and with no spaces ("x men" = "xmen")."""
    if " " in key:
        keys.setdefault("~" + " ".join(sorted(key.split())), w * (.95 if title else .93))
        keys.setdefault("=" + key.replace(" ", ""), w * (1.0 if title else .97))


def _file_keys(stem):
    """Keys a pack file answers to, with a weight: its whole name, the part after a series prefix ("Pac 3 - Ms.
    Pac-Man"; a one-word part is weaker: "Tapper 3 - Simpsons" is not "The Simpsons"), 'aka' names, and (weaker) the
    part before the first dash. A variant file ("The Simpsons 2p") answers for its game a bit weaker than a plain one."""
    weight = 1.0
    if VARIANT.search(stem):
        stem, weight = VARIANT.sub("", stem), .96
    full = norm(stem)
    keys = {full: weight}
    _extra(full, weight, keys)
    parts = SERIES.split(stem)
    if len(parts) > 1:
        tail = norm(" - ".join(parts[1:]))
        keys.setdefault(tail, weight * (.97 if " " in tail else .90))
        _extra(tail, weight * .97, keys)
        keys.setdefault(norm(parts[0]), weight * .80)
    for p in re.split(r"\baka\b", stem, flags=re.I)[1:]:
        keys.setdefault(norm(p), weight * .97)
    keys.pop("", None)
    return keys


def _title_keys(title):
    full = norm(title)
    keys = {full: 1.0}
    _extra(full, 1.0, keys, title=True)
    parts = SERIES.split(str(title))
    if len(parts) > 2:                                        # "SF III - 3rd Strike - Fight for the Future"
        two = norm(" - ".join(parts[:2]))
        keys.setdefault(two, .90)
        _extra(two, .90, keys, title=True)
    if len(parts) > 1:
        keys.setdefault(norm(parts[0]), .85)
        keys.setdefault(norm(" - ".join(parts[1:])), .80)
    keys.pop("", None)
    return keys


class Index:
    """The pack folder's files: rel path -> stem, plus key -> (weight, rel) for matching. Built by walking the
    folder; rebuilt when a folder in it changed (checked at most every RESCAN_S)."""

    def __init__(self, folder, exts):
        self.folder, self.exts = folder, set(exts)
        self.files = []            # rel paths, sorted
        self.auto = set()          # rels that may be matched by themselves (not alternates/variants)
        self.keys = {}
        self.plain = []            # keys for close matching (not the sorted/compact ones)
        self.siblings = {}
        self.roms = {}
        self.loose = {}
        self.stems = {}            # rel -> its cleaned name (search)
        self.sig = None
        self.checked = 0.0
        self.error = None
        self.scanned_at = None

    def _signature(self):
        """(dir, mtime) of every folder under the pack: a file added/removed/renamed changes one."""
        out = []
        for dirpath, dirnames, _ in os.walk(self.folder, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            try:
                out.append((dirpath, os.stat(dirpath).st_mtime_ns))
            except OSError:
                pass
            if len(out) > 5000:
                break
        return tuple(out)

    def fresh(self, force=False):
        now = time.monotonic()
        if not force and self.sig is not None and now - self.checked < RESCAN_S:
            return
        self.checked = now
        if not os.path.isdir(self.folder):
            self.files, self.auto, self.keys, self.plain, self.stems, self.sig = [], set(), {}, [], {}, ()
            self.error = "folder not found"
            return
        sig = self._signature()
        if sig == self.sig and not force:
            return
        self._build()
        self.sig = sig

    def _build(self):
        files = []
        root = self.folder
        self.error = None
        for dirpath, dirnames, names in os.walk(root, followlinks=False):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            rel_dir = os.path.relpath(dirpath, root)
            for n in sorted(names):
                if n.startswith(".") or "." not in n or n.rsplit(".", 1)[1].lower() not in self.exts:
                    continue
                files.append(n if rel_dir == "." else os.path.join(rel_dir, n))
                if len(files) >= MAX_FILES:
                    break
            if len(files) >= MAX_FILES:
                self.error = f"stopped at {MAX_FILES} files"
                break
        self.index_files(files)
        log.info("pack %s: %d files, %d matchable", root, len(files), len(self.auto))

    def index_files(self, files):
        """Build the match keys from rel paths (the walk above; tests feed a list)."""
        auto, keys = set(), {}
        for rel in files:
            d, n = os.path.split(rel)
            if d and any(ALT_DIR.search(p) for p in d.split(os.sep)):
                continue                                  # alternates: pick-only
            auto.add(rel)
            for k, w in _file_keys(n.rsplit(".", 1)[0]).items():
                # equal weight: the shorter path wins (a top-level copy over one deep in a maker folder)
                old = keys.get(k)
                if old is None or w > old[0] or (w == old[0] and len(rel) < len(old[1])):
                    keys[k] = (w, rel)
        roms, loose = {}, {}       # lowercase rom name -> [(tag or None, rel)], tag None = no system tag
        for rel in auto:
            stem = os.path.basename(rel).rsplit(".", 1)[0]
            m = TAG_AT_END.search(stem)
            tag = m.group(1).upper() if m else None
            if tag and tag not in TAGS:
                continue                                  # "(USA)" etc. is part of the name; unknown tags: no rom match
            base = stem[: m.start()] if tag else stem
            roms.setdefault(base.lower(), []).append((tag, rel))
            loose.setdefault(_loose(base), []).append((tag, rel))
        self.roms, self.loose = roms, loose
        self.files, self.auto, self.keys = sorted(files, key=str.lower), auto, keys
        self.siblings = {}         # "dir/stem" (lower) -> {ext: rel}: a game's picture + video side by side
        for rel in files:
            stem, ext = rel.rsplit(".", 1)
            self.siblings.setdefault(stem.lower(), {})[ext.lower()] = rel
        self.plain = [k for k in keys if k[:1] not in "~="]
        self.stems = {r: norm(os.path.basename(r).rsplit(".", 1)[0]) for r in self.files}
        self.scanned_at = time.time()

    def match(self, title, cut):
        """(rel or None, score, best): best = the best file even under the cut (a suggestion), or None."""
        best_s, best = 0.0, None
        for tk, tw in _title_keys(title).items():
            hit = self.keys.get(tk)
            if hit and hit[0] * tw > best_s:
                best_s, best = hit[0] * tw, hit[1]
            if tk[:1] in "~=":
                continue                                  # sorted/compact keys: exact only
            for k in difflib.get_close_matches(tk, self.plain, 3, .88):
                w, rel = self.keys[k]
                s = w * tw * difflib.SequenceMatcher(None, tk, k).ratio()
                if s > best_s:
                    best_s, best = s, rel
        best_s = round(best_s, 3)
        return (best if best_s >= cut else None), best_s, (best if best_s >= SUGGEST else None)

    def by_rom(self, system, rom, untagged_ok, video=False):
        """A file named by the game's rom: tagged for this system first, then (untagged_ok) one without a tag; the
        exact name before the loose one. Pictures first, videos first with video (they may sit in other folders,
        "Static/" + "Animated/")."""
        rom = str(rom)
        return self._by_rom(self.roms.get(rom.lower()), system, untagged_ok, video) or \
            self._by_rom(self.loose.get(_loose(rom)), system, untagged_ok, video)

    @staticmethod
    def _by_rom(hits, system, untagged_ok, video):
        if not hits:
            return None
        arcade = systems_mod.info(system)["kind"] == "arcade"
        tagged = [rel for tag, rel in hits if tag and (system in TAGS[tag] if TAGS[tag] != "@arcade" else arcade)]
        plain = [rel for tag, rel in hits if not tag] if untagged_ok else []
        for group in (tagged, plain):
            if group:
                return min(group, key=lambda r: ((r.rsplit(".", 1)[1].lower() in VIDEO_EXT) != video, len(r), r))
        return None

    def search(self, q, limit=30):
        """Files for the page's picker: name contains the words of q (cleaned), else the closest names."""
        k = norm(q)
        if not k:
            return self.files[:limit]
        words = k.split()
        hits = [r for r in self.files if all(w in self.stems[r] for w in words)]
        if len(hits) < limit:
            by_stem = {}
            for r in self.files:
                by_stem.setdefault(self.stems[r], r)
            for s in difflib.get_close_matches(k, list(by_stem), limit, .6):
                if by_stem[s] not in hits:
                    hits.append(by_stem[s])
        return hits[:limit]


class Pack:
    """[pack] on the box: on/off, which systems, the hand picks; the folder's index; the titles we were told."""

    def __init__(self, cfg, titles_file=None):
        self._lock = threading.Lock()
        self.titles_file = titles_file
        self.titles = self._load_titles()
        self._cache = {}           # title -> (rel, score), for the current index
        self.index = None
        self.configure(cfg)

    def configure(self, cfg):
        p = cfg["pack"]
        with self._lock:
            self.on = p["on"]
            self.systems = list(p["systems"])
            self.min_score = p["min_score"]
            self.picks = dict(p["matches"])
            exts = [e.lower() for e in cfg["art"]["extensions"]]
            if self.index is None or self.index.folder != p["folder"] or self.index.exts != set(exts):
                self.index = Index(p["folder"], exts)
                self._cache = {}

    # -- titles -------------------------------------------------------------------------------------------------

    def _load_titles(self):
        try:
            with open(self.titles_file, encoding="utf-8") as f:
                t = json.load(f)
            return {str(k): str(v) for k, v in t.items()} if isinstance(t, dict) else {}
        except (OSError, ValueError, TypeError):
            return {}

    def remember(self, system, rom, title):
        """The hook told us a game's title: keep it (system/rom -> title), written only when it changes."""
        title = " ".join(str(title or "").split())[:200]
        if not title or not rom:
            return
        key = f"{system}/{rom}"
        with self._lock:
            if self.titles.get(key) == title:
                return
            self.titles[key] = title
            if len(self.titles) > MAX_TITLES:
                self.titles.pop(next(iter(self.titles)))
            data = dict(self.titles)
        if self.titles_file:
            tmp = self.titles_file + ".tmp"
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=0, sort_keys=True)
                os.replace(tmp, self.titles_file)
            except OSError as e:
                log.warning("can't save pack titles: %s", e)

    def title(self, system, rom):
        return self.titles.get(f"{system}/{rom}")

    # -- lookup -------------------------------------------------------------------------------------------------

    def covers(self, system):
        """Title matching (and untagged rom-named files): the systems list, or every arcade system. Tagged rom-named
        files work on their own systems too, unless a systems list is set."""
        if self.systems:
            return system in self.systems
        return systems_mod.info(system)["kind"] == "arcade"

    def _auto(self, title):
        idx = self.index
        idx.fresh()
        if idx.scanned_at != self._cache.get(None):
            self._cache = {None: idx.scanned_at}
        hit = self._cache.get(title)
        if hit is None:
            hit = self._cache[title] = idx.match(title, self.min_score)
        return hit

    def _path(self, rel):
        """A rel path from the index (never a raw name from a request) -> the file, if it is still there."""
        full = os.path.join(self.index.folder, rel)
        return full if os.path.isfile(full) else None

    def resolve(self, system, rom):
        """{rel, score, how: picked|none|rom|auto|no-match|no-title} for one game. Order: a hand pick, a file named
        by the rom (tagged for this system; untagged only on a covered system), the title's best match (covered
        systems only)."""
        key = f"{system}/{rom}"
        if key in self.picks:
            rel = self.picks[key]
            return {"rel": rel or None, "score": None, "how": "picked" if rel else "none"}
        self.index.fresh()
        covered = self.covers(system)
        rel = self.index.by_rom(system, rom, covered)
        if rel:
            return {"rel": rel, "score": 1.0, "how": "rom"}
        if not covered:
            return {"rel": None, "score": None, "how": "no-match"}
        title = self.title(system, rom)
        if not title:
            return {"rel": None, "score": None, "how": "no-title"}
        rel, score, best = self._auto(title)
        out = {"rel": rel, "score": score, "how": "auto" if rel else "no-match"}
        if not rel and best:
            out["suggest"] = best
        return out

    def find(self, system, rom, prefer_still=False):
        """The pack's file for a game, or None (pack off, system not covered, no match). A picture and a video with
        the same name: the video, or the picture with prefer_still (game.media = still)."""
        if not self.on or not rom or (self.systems and system not in self.systems):
            return None
        r = self.resolve(system, rom)
        if not r["rel"]:
            return None
        self.index.fresh()
        if r["how"] == "picked" and r["rel"] not in self.index.files:
            return None
        rel = r["rel"]
        if r["how"] == "rom":
            return self._path(self.index.by_rom(system, rom, self.covers(system), video=not prefer_still) or rel)
        side = self.index.siblings.get(rel.rsplit(".", 1)[0].lower(), {})
        videos = [x for e, x in side.items() if e in VIDEO_EXT]
        stills = [x for e, x in side.items() if e not in VIDEO_EXT]
        if prefer_still and stills:
            rel = stills[0]
        elif not prefer_still and videos:
            rel = videos[0]
        return self._path(rel)

    def file(self, rel):
        """A file the page asked for (thumbnail): only one the index listed."""
        self.index.fresh()
        return self._path(rel) if rel in self.index.files else None

    # -- page -----------------------------------------------------------------------------------------------------

    def status(self):
        idx = self.index
        idx.fresh()
        return {"on": self.on, "folder": idx.folder, "found": os.path.isdir(idx.folder), "files": len(idx.files),
                "matchable": len(idx.auto), "error": idx.error, "scanned_at": idx.scanned_at,
                "systems": self.systems, "min_score": self.min_score, "picks": len(self.picks)}

    def games(self):
        """Every game we know a title for (or picked by hand), with its match, for the page's list."""
        keys = set(self.titles) | set(self.picks)
        out = []
        for key in sorted(keys, key=lambda k: (self.titles.get(k) or k).lower()):
            system, _, rom = key.partition("/")
            r = self.resolve(system, rom)
            out.append({"system": system, "rom": rom, "title": self.titles.get(key),
                        "covered": self.covers(system) or r["how"] == "rom", **r})
        return out

    def search(self, q, limit=30):
        self.index.fresh()
        return self.index.search(q, limit)

    def rescan(self):
        self.index.fresh(force=True)
        self._cache = {}


def check(table, where="pack"):
    """[pack] from config.toml or the page: raises ValueError."""
    if not isinstance(table.get("on", False), bool):
        raise ValueError(f"{where}.on must be true or false")
    s = table.get("systems", [])
    if not isinstance(s, list) or not all(isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9_.+-]{1,64}", x) for x in s):
        raise ValueError(f"{where}.systems must be a list of system ids")
    m = table.get("min_score", .86)
    if isinstance(m, bool) or not isinstance(m, (int, float)) or not .5 <= m <= 1:
        raise ValueError(f"{where}.min_score must be 0.5..1")
    picks = table.get("matches", {})
    if not isinstance(picks, dict):
        raise ValueError(f"{where}.matches must be a table of \"system/rom\" = \"file\"")
    for k, v in picks.items():
        if not isinstance(k, str) or k.count("/") < 1 or k.startswith("/") or len(k) > 300:
            raise ValueError(f"{where}.matches: {k!r} is not system/rom")
        if not isinstance(v, str) or len(v) > 500 or v.startswith("/") or "\\" in v or "\x00" in v \
                or ".." in v.split("/"):
            raise ValueError(f"{where}.matches.{k}: a file inside the pack folder, or \"\" for none")
