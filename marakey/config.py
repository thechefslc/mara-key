"""Config: /etc/mara-key/config.toml merged over built-in defaults.

Every key has a default. Unknown keys are an error that names the key, so typos never fail silently.
"""

import copy
import os
import re
import tomllib

from . import clock as clock_mod
from . import holidays as holidays_mod
from . import pack as pack_mod

DEFAULTS = {
    "api": {"bind": "0.0.0.0", "port": 8090, "token": ""},
    "panel": {"device": "/dev/fb0", "width": 1920, "height": 360, "x": 0, "y": 0},
    "output": {
        "max_fps": 30,
        "fit": "fill",                 # fill | fit | stretch
        "switch": "kill-first",        # kill-first (old stopped, its last frame waits ~0.3 s) | overlap (video -> video
                                       # only: no freeze, but both draw for a moment = a visible flap, measured)
        "overlap_ms": 350,             # how long old + new run together (new video's first frame ~290 ms)
        "still_fps": 4,                # stills with overlays: frames per second (first frame after ~1/still_fps s)
        "ffmpeg": "ffmpeg",
    },
    "art": {
        "root": "/var/lib/mara-key/art",
        "extensions": ["mp4", "webm", "mkv", "png", "jpg", "jpeg", "gif"],
        "uploads": "/var/lib/mara-key/uploads",   # the page's uploads (same layout as root, looked at first); "" = off
        "defaults": "/var/lib/mara-key/default-art",   # Mara Key's own default art (install.sh fills it, looked at
                                                       # last; first in defaults mode); "" = none
        "max_upload_mb": 500,
    },
    "idle": {
        "scene": "default",
        "widget": "",          # a widget as the idle screen (wins over scene)
        "rotation": [],        # [{scene = "x", s = 120}, {widget = "big-clock", s = 30}]: cycles (wins over both)
    },
    "game": {
        "select_delay_ms": 400,
        "on_stop": "keep",
        "system_select": True,  # a system picked in the cabinet's menu shows that system (off = the idle screen)
        "system_default": True,
        "video_loop": True,
        "media": "video",      # video = a game's video when it has one; still = pictures only (a video-only game
                               # shows one frame of its video)
        "aliases": {},
        "default": "system",   # a game with no art: idle | system (generic system marquee) | scene:<name> | widget:<name>
        "defaults": {},        # per system, the same values; wins over the system's _default picture
    },
    "compat": {"enabled": True, "port": 0},
    "shutdown": {"scene": ""},
    "fallback": {"color": "#2B1B3D", "text": "Mara Key"},
    "state": {"file": "/var/lib/mara-key/state/state.json"},   # preset + hand show/hide + fed text, kept over a reboot
    "web": {                                                   # the config page on the API port (docs/WEB.md)
        "enabled": True,
        "settings": "/var/lib/mara-key/state/settings.toml",   # the page's changes, read on top of config.toml
        "password_file": "/var/lib/mara-key/state/password",   # scrypt hash; none = page is read-only
        "session_hours": 12,
    },
    "holidays": {                                              # scene X plays X@<holiday> while one is on
        "on": True,
        "skip": [],                # e.g. ["easter"]
        "dates": {},               # move one: christmas = "12-10..12-26" (MM-DD..MM-DD, the box's local date)
        "custom": {},              # your own: [holidays.custom.game-day] title = "Game day", dates = "03-04..03-04"
    },
    "pack": {                                                  # a marquee pack read in place, by game title
        "on": False,
        "folder": "/var/lib/mara-key/pack",   # config.toml only: where you put the pack (any layout, subfolders too)
        "systems": [],             # systems that may use it; [] = every arcade system (marakey/systems.py kind arcade)
        "min_score": 0.86,         # how sure an automatic title match must be (0.5..1)
        "matches": {},             # hand picks from the page: "system/rom" = "file inside the folder" ("" = none)
        "import_max_gb": 20,       # config.toml only: biggest download the page may import; 0 = imports off
    },
    "time": {                                                  # docs/CONFIG.md "Time"
        "zone": "",                # e.g. "America/New_York"; empty = the box's own
        "hide_unsynced": True,     # clocks + countdowns show unsynced_text until the box's clock is synced (NTP)
        "unsynced_text": "",       # e.g. "--:--"; empty = nothing
    },
    "weather": {                                               # built-in weather (docs/weather.md); config.toml only
        "provider": "",            # "" = off (nothing is ever fetched) | open-meteo | met-norway
        "overlay": "weather",      # the fed overlay (file = true) it writes into; PUT to it is refused while on
        "latitude": 0.0,           # your location: only here, never on the page or in status
        "longitude": 0.0,
        "units": "c",              # c | f
        "refresh_min": 15,
        "template": "{temp}°",     # {temp} = whole degrees, {unit} = C or F
        "contact": "",             # met-norway: your email or web site, sent in the User-Agent (their rule)
        "terms_accepted": False,   # met-norway: true once you have read https://api.met.no/doc/TermsOfService
    },
    "overlay": [],
    "presets": {},
    "widgets": {},             # name -> widget (docs/CONFIG.md "Widgets")
}

WIDGET_DEFAULTS = {
    "color": "",          # background: one colour ...
    "gradient": "",       # ... fading to this one
    "direction": "horizontal",   # horizontal (left -> right) | vertical (top -> bottom)
    "scene": "",          # or a scene (picture or video) as the background
    "scenes": [],         # or several, played one after another (a video jukebox)
    "shuffle": False,     # scenes: a new random order every round
    "still_s": 10,        # scenes: seconds a picture in the list stays
    "overlays": [],       # overlay ids drawn on it (from [[overlay]]); the widget alone decides, presets don't hide them
    "place": {},          # id -> {pos, margin, x, y, size, align, color, font, shadow, box}: the overlay's look here
    "items": [],          # the widget's own overlays (clock, text, countdown, forecast), as [[overlay]] without id/on
    "design": "",         # the built-in design it was made from (for the page), if any
}
ITEM_KINDS = ("text", "clock", "countdown", "forecast")
WIDGET_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
WIDGET_STYLE_KEYS = ("color", "font", "shadow", "box")
DIRECTIONS = ("horizontal", "vertical")

OVERLAY_DEFAULTS = {
    "id": None,
    "text": "",           # fixed text, drawtext expansion off
    "clock": "",          # strftime-style format, e.g. "%H:%M" -> live clock
    "file": False,        # text comes from the API
    "countdown": "",      # "YYYY-MM-DD HH:MM", yearly "MM-DD HH:MM", or "timer" (started from the page/API)
    "template": "{left}", # countdown text, e.g. "New Year in {left}"
    "style": "auto",      # auto (18 d 4 h -> 2:14:05 -> 4:05) | hms | dhm | days
    "end_text": "",       # shown at zero for end_hold seconds
    "end_hold": 10,
    "end_alert": "",      # alerts/<name> fired once at zero (held end_hold seconds)
    "font": "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "size": 40,
    "color": "#FFFFFF",
    "pos": "",           # shortcut instead of x/y: top-left, top, top-right, left, center, right, bottom-left, ...
    "margin": 24,         # px from the edge for pos
    "align": "left",      # with a pixel x: x is the text's left edge, middle (center) or right edge, so it grows from there
    "x": "w-tw-24",
    "y": "20",
    "shadow": "",         # e.g. "#000000@0.6"
    "box": "",            # e.g. "#000000@0.4" = box behind the text
    "on": ["idle", "cue"],
    "max_age": 0,
    "scope": "",
    "icons": {},          # fed overlays: icon name the feeder sends -> symbol drawn before the text (same font)
    "forecast": "",       # now | daily | hourly: text made from the built-in weather source's forecast
    "entry": "",          # forecast: one entry's text, e.g. "{day} {icon} {hi}°/{lo}°" (empty = a default per kind)
    "start": 0,           # forecast: first entry (daily: 0 = today; hourly: 0 = the next whole hour)
    "count": 1,           # forecast: how many entries
    "step": 1,            # hourly: hours between entries
    "sep": "   ",         # forecast: between entries ("\n" = one under the other)
    "hour_format": "%H:%M",   # hourly: how {time} looks (strftime)
    "text_align": "",     # several lines: left | center | right (each line inside the block)
}
FORECASTS = ("now", "daily", "hourly")
FORECAST_FIELDS = {"now": ("temp", "icon", "cond", "hi", "lo", "unit"),
                   "daily": ("day", "dayname", "date", "month", "icon", "cond", "hi", "lo", "unit"),
                   "hourly": ("time", "icon", "cond", "temp", "unit")}
FORECAST_ENTRY = {"now": "{icon} {temp}°", "daily": "{day} {icon} {hi}°/{lo}°", "hourly": "{time} {icon} {temp}°"}
TEXT_ALIGNS = ("", "left", "center", "right")

ICON_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")

POSITIONS = {  # pos -> (x, y) drawtext formulas; {m} = margin
    "top-left": ("{m}", "{m}"), "top": ("(w-tw)/2", "{m}"), "top-right": ("w-tw-{m}", "{m}"),
    "left": ("{m}", "(h-th)/2"), "center": ("(w-tw)/2", "(h-th)/2"), "right": ("w-tw-{m}", "(h-th)/2"),
    "bottom-left": ("{m}", "h-th-{m}"), "bottom": ("(w-tw)/2", "h-th-{m}"), "bottom-right": ("w-tw-{m}", "h-th-{m}"),
}
PLACE_KEYS = ("pos", "margin", "x", "y", "size", "align")   # what a preset may change per overlay
ALIGNS = {"left": "", "center": "-tw/2", "right": "-tw"}     # align -> what drawtext x gets after a pixel x
FITS = ("fill", "fit", "stretch")
SWITCHES = ("overlap", "kill-first")
LAYERS = ("alert", "cue", "game", "idle")
# Where an overlay can show (its `on`): the layers, with game marquees split in two: "game" = a game's own marquee
# (or an alias's), "system" = a system's art standing in for a game that has none (<system>/_default.*).
WHERE = ("idle", "game", "system", "cue", "alert")


class ConfigError(ValueError):
    pass


class SettingsError(ConfigError):
    """settings.toml (the page's changes) is bad: the caller keeps config.toml alone (or the old config)."""


SETTINGS_FORBIDDEN = ("api", "web", "state", "art")   # security + where files live: config.toml only, never the page
# settings.toml: sections the page may set, besides [overlays.<id>] (editor), [idle] and [time] (their own cards).
# The forms are built from this: key -> (type, label, help, extra). Anything else in these sections is refused,
# so a hand-edited settings.toml can't set e.g. output.ffmpeg (a program) or panel.device either.
PAGE_FORMS = {
    "panel": ("Panel", "The marquee screen. Size = the picture Mara Key draws; x/y = where it sits on the framebuffer.", {
        "width": ("int", "Width (px)", "", {"min": 16, "max": 7680}),
        "height": ("int", "Height (px)", "", {"min": 16, "max": 4320}),
        "x": ("int", "x offset (px)", "", {"min": 0, "max": 7680}),
        "y": ("int", "y offset (px)", "", {"min": 0, "max": 4320}),
    }),
    "output": ("Output", "How pictures and videos are drawn.", {
        "max_fps": ("int", "Max frames per second", "Videos faster than this are slowed down to it (CPU).", {"min": 1, "max": 60}),
        "fit": ("choice", "Fit", "fill = cover the screen (crops), fit = whole picture (bars), stretch = distort.",
                {"choices": ["fill", "fit", "stretch"]}),
        "switch": ("choice", "Switch", "kill-first = old stops first (a short freeze); overlap = video to video with no freeze, "
                   "both draw for a moment.", {"choices": ["kill-first", "overlap"]}),
        "overlap_ms": ("int", "Overlap (ms)", "With switch = overlap: how long old and new run together.", {"min": 0, "max": 3000}),
        "still_fps": ("int", "Still frame rate", "Pictures with overlays: frames per second (a clock with seconds needs 2+).",
                      {"min": 1, "max": 30}),
    }),
    "game": ("Games", "What happens when the cabinet picks a game.", {
        "select_delay_ms": ("int", "Scroll delay (ms)", "Wait this long after a select before showing it, so scrolling "
                            "through a list doesn't flicker.", {"min": 0, "max": 10000}),
        "on_stop": ("choice", "When a game stops", "keep = its marquee stays; idle = back to the idle scene.",
                    {"choices": ["keep", "idle"]}),
        "system_select": ("bool", "Show the system in the menu", "When the cabinet's menu lands on a system, show "
                          "that system: its _default picture, else a card with its name, maker and year. Off = the "
                          "idle screen. (The cabinet's hook must send it: Batocera ON_SYSTEM_LIST = \"system\".)", {}),
        "system_default": ("bool", "System default", "No marquee for the game: show the system's _default picture.", {}),
        "video_loop": ("bool", "Loop game videos", "", {}),
        "media": ("choice", "Game marquees", "video = play a game's video when it has one (else its picture); still = "
                  "pictures only, also from a marquee pack (a game with only a video shows one frame of it): less CPU.",
                  {"choices": ["video", "still"]}),
        "aliases": ("aliases", "Aliases", "System name the cabinet sends -> other art folders to try, in order.", {}),
        "default": ("show", "No marquee: show", "A game with no art of its own (set on the Art card, Defaults).",
                    {"own_ui": True}),
        "defaults": ("showmap", "Per system", "Per system, wins over its _default picture (Art card, Defaults).",
                     {"own_ui": True}),
    }),
    "compat": ("Pixelcade URLs", "The stock player's URLs (/arcade/stream/..., /v2/info) for old hooks.", {
        "enabled": ("bool", "Answer Pixelcade URLs", "", {}),
        "port": ("int", "Extra port", "Also listen here (8080 = the stock player's); 0 = only the main port. "
                 "Needs a restart: sudo systemctl restart mara-key.", {"min": 0, "max": 65535, "restart": True}),
    }),
    "shutdown": ("Shutdown screen", "Shown when Mara Key is stopped (the box powering off).", {
        "scene": ("alert", "Alert to show", "A picture in alerts/; empty = none.", {}),
    }),
    "fallback": ("Fallback card", "Drawn when there is nothing to show (missing art).", {
        "color": ("color", "Colour", "", {}),
        "text": ("text", "Text", "", {"max": 60}),
    }),
}
SETTINGS_SECTIONS = ("overlays", "idle", "time", "widgets", "base", "holidays", "pack") + tuple(PAGE_FORMS)

# Defaults mode (settings.toml [base] defaults = true, set by "Reset to defaults" on the page): the box runs on the
# stock example config instead of config.toml, except these sections, which describe the machine, not the look.
# game.aliases is kept too (it says where YOUR marquees are). The default art is looked at first in this mode.
DEFAULTS_KEEP = ("panel", "output", "art", "api", "web", "compat", "state", "time", "weather", "pack")
EXAMPLE_CONFIG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config",
                              "config.example.toml")


def defaults_base(user, example=None):
    """The config used in defaults mode: the example config + the machine sections of the user's config.toml."""
    try:
        ex = _read_toml(example or EXAMPLE_CONFIG)
    except (OSError, tomllib.TOMLDecodeError) as e:
        raise SettingsError(f"defaults mode: can't read the stock config ({e}); run install.sh again") from e
    base = {k: v for k, v in ex.items() if k not in DEFAULTS_KEEP}
    for k in DEFAULTS_KEEP:
        if k in user:
            base[k] = copy.deepcopy(user[k])
    aliases = (user.get("game") or {}).get("aliases")
    if aliases:
        base["game"] = {**(base.get("game") or {}), "aliases": copy.deepcopy(aliases)}
    return base
# settings.toml only: [overlays.<id>] = look/place changes to a config overlay, by id (the overlay editor)
EDIT_KEYS = ("font", "size", "color", "pos", "margin", "x", "y", "align", "shadow", "box", "on")
KIND_EDIT_KEYS = {"clock": ("clock",), "countdown": ("countdown", "template", "style", "end_text", "end_hold", "end_alert"),
                  "forecast": ("forecast", "entry", "start", "count", "step", "sep", "hour_format", "text_align")}
KINDS = ("text", "clock", "file", "countdown", "forecast")
FONT_DIRS = ("/usr/share/fonts/", "/usr/local/share/fonts/")
EDIT_COLOR = re.compile(r"#[0-9A-Fa-f]{6}(@(0(\.[0-9]{1,3})?|1(\.0{1,3})?))?")


def _merge(defaults, user, path):
    out = copy.deepcopy(defaults)
    for key, value in user.items():
        where = f"{path}.{key}" if path else key
        if key not in defaults:
            raise ConfigError(f"unknown config key: {where}")
        if isinstance(defaults[key], dict) and key not in ("aliases", "presets", "icons", "widgets", "place", "defaults",
                                                                                "dates", "matches", "custom"):
            if not isinstance(value, dict):
                raise ConfigError(f"{where} must be a table")
            out[key] = _merge(defaults[key], value, where)
        else:
            out[key] = value
    return out


def _overlay(raw, n):
    if not isinstance(raw, dict):
        raise ConfigError(f"overlay #{n} must be a table")
    ov = _merge(OVERLAY_DEFAULTS, raw, f"overlay[{n}]")
    if not ov["id"] or not str(ov["id"]).replace("-", "").replace("_", "").isalnum():
        raise ConfigError(f"overlay #{n} needs an id (letters, digits, - and _)")
    if sum(bool(ov[k]) for k in KINDS) != 1:
        raise ConfigError(f"overlay {ov['id']}: set exactly one of text, clock, file, countdown, forecast")
    _check_kind(ov)
    _check_on(ov["on"], f"overlay {ov['id']}: on")
    for name, sym in ov["icons"].items():
        if not ICON_NAME.fullmatch(str(name)) or not isinstance(sym, str) or not 0 < len(sym) <= 8:
            raise ConfigError(f"overlay {ov['id']}: icons.{name} must be a short text (1-8 characters)")
    return place(ov, {k: raw[k] for k in PLACE_KEYS if k in raw}, f"overlay {ov['id']}")


def _check_on(on, where):
    if not isinstance(on, list) or len(set(map(str, on))) != len(on) or not set(on) <= set(WHERE):
        raise ConfigError(f"{where} must be a list of {', '.join(WHERE)} (each once)")


def kind_of(ov):
    return next(k for k in KINDS if ov[k])


def _check_kind(ov):
    where = f"overlay {ov['id']}"
    try:
        if ov["clock"]:
            clock_mod.check_format(ov["clock"])
        if ov["countdown"]:
            clock_mod.check_target(ov["countdown"])
    except ValueError as e:
        raise ConfigError(f"{where}: {e}") from e
    t = ov["template"]
    if not isinstance(t, str) or "{left}" not in t or len(t) > 120 or "\n" in t:
        raise ConfigError(f"{where}: template must contain {{left}} (up to 120 characters, one line)")
    if ov["style"] not in clock_mod.STYLES:
        raise ConfigError(f"{where}: style must be one of {', '.join(clock_mod.STYLES)}")
    if not isinstance(ov["end_text"], str) or len(ov["end_text"]) > 120 or "\n" in ov["end_text"]:
        raise ConfigError(f"{where}: end_text must be one line, up to 120 characters")
    if not isinstance(ov["end_hold"], int) or isinstance(ov["end_hold"], bool) or not 0 <= ov["end_hold"] <= 86400:
        raise ConfigError(f"{where}: end_hold must be whole seconds 0..86400")
    if ov["end_alert"] and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._ -]{0,99}", str(ov["end_alert"])):
        raise ConfigError(f"{where}: end_alert must be an alert name")
    if ov["text_align"] not in TEXT_ALIGNS:
        raise ConfigError(f"{where}: text_align must be left, center or right")
    if ov["forecast"]:
        _check_forecast(ov, where)


def _check_forecast(ov, where):
    kind = ov["forecast"]
    if kind not in FORECASTS:
        raise ConfigError(f"{where}: forecast must be one of {', '.join(FORECASTS)}")
    if not ov["entry"]:
        ov["entry"] = FORECAST_ENTRY[kind]
    e = ov["entry"]
    try:
        ok = isinstance(e, str) and len(e) <= 120 and e.format(**{k: "x" for k in FORECAST_FIELDS[kind]}) is not None
    except (KeyError, IndexError, ValueError):
        ok = False
    if not ok:
        raise ConfigError(f"{where}: entry: up to 120 characters using {{{'}, {'.join(FORECAST_FIELDS[kind])}}} "
                          f"(a forecast = {kind})")
    for k, lo, hi in (("start", 0, 240), ("count", 1, 24), ("step", 1, 24)):
        if isinstance(ov[k], bool) or not isinstance(ov[k], int) or not lo <= ov[k] <= hi:
            raise ConfigError(f"{where}: {k} must be a whole number {lo}..{hi}")
    if not isinstance(ov["sep"], str) or len(ov["sep"]) > 10:
        raise ConfigError(f"{where}: sep: up to 10 characters")
    try:
        clock_mod.check_format(ov["hour_format"])
    except ValueError as err:
        raise ConfigError(f"{where}: hour_format: {err}") from err


def place(ov, change, where):
    """ov with a placement change applied (pos/margin/x/y/size); pos becomes x/y. Raises ConfigError."""
    bad = [k for k in change if k not in PLACE_KEYS]
    if bad:
        raise ConfigError(f"{where}: can't change {', '.join(bad)} (only {', '.join(PLACE_KEYS)})")
    if "pos" in change and ("x" in change or "y" in change):
        raise ConfigError(f"{where}: use pos or x/y, not both")
    out = dict(ov)
    out.update(change)
    if "size" in change and (not isinstance(change["size"], int) or not 4 <= change["size"] <= 400):
        raise ConfigError(f"{where}: size must be a whole number 4..400")
    if not isinstance(out["margin"], int) or not 0 <= out["margin"] <= 2000:
        raise ConfigError(f"{where}: margin must be a whole number >= 0")
    if out["align"] not in ALIGNS:
        raise ConfigError(f"{where}: align must be one of {', '.join(ALIGNS)}")
    if out["pos"] and ("pos" in change or "margin" in change):
        if out["pos"] not in POSITIONS:
            raise ConfigError(f"{where}: unknown pos {out['pos']!r} (one of {', '.join(POSITIONS)})")
        x, y = POSITIONS[out["pos"]]
        out["x"], out["y"] = x.format(m=out["margin"]), y.format(m=out["margin"])
    elif "x" in change or "y" in change:
        out["pos"] = ""
    for k in ("x", "y"):
        if not isinstance(out[k], (str, int)) or "'" in str(out[k]) or "\n" in str(out[k]):
            raise ConfigError(f"{where}: bad {k}")
        out[k] = str(out[k])
    return out


def draw_x(ov):
    """drawtext x: a pixel x is the left edge, middle or right edge (align); a formula (pos, w-tw-24) is used as is."""
    x = str(ov["x"]).strip()
    return x + ALIGNS.get(ov.get("align"), "") if re.fullmatch(r"-?\d+", x) else x


def _presets(raw, ovs):
    """Presets: name -> list of ids (on) or a table {on = [...], place.<id> = {pos/margin/x/y/size},
    layers.<id> = [...]}. `layers` narrows where an overlay shows while the preset is picked (a subset of its own `on`),
    e.g. the clock on idle + cue but not on game marquees. Normalised to name -> {"on": [...], "place": {id: change},
    "layers": {id: [layer, ...]}}; order kept (the first is the default)."""
    out = {}
    for name, value in raw.items():
        if isinstance(value, list):
            value = {"on": value}
        if not isinstance(value, dict):
            raise ConfigError(f"preset {name}: a list of overlay ids or a table")
        extra = set(value) - {"on", "place", "layers"}
        if extra:
            raise ConfigError(f"preset {name}: unknown key {sorted(extra)[0]}")
        on, places, layers = value.get("on", []), value.get("place", {}), value.get("layers", {})
        if not isinstance(layers, dict):
            raise ConfigError(f"preset {name}: layers must be a table")
        for m in list(on) + list(places) + list(layers):
            if m not in ovs:
                raise ConfigError(f"preset {name}: unknown overlay {m!r}")
        for oid, change in places.items():
            if not isinstance(change, dict):
                raise ConfigError(f"preset {name}: place.{oid} must be a table")
            place(ovs[oid], change, f"preset {name} place.{oid}")  # check now, not when someone picks it
        for oid, lays in layers.items():
            _check_on(lays, f"preset {name}: layers.{oid}")   # narrows the overlay's own on (what's in both shows)
        out[name] = {"on": list(on), "place": {k: dict(v) for k, v in places.items()},
                     "layers": {k: list(v) for k, v in layers.items()}}
    return out


def _read_toml(path):
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except FileNotFoundError:
        return {}


def _deep(base, over):
    """Raw TOML tables merged (over wins); lists and values are replaced whole."""
    out = dict(base)
    for k, v in over.items():
        out[k] = _deep(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) else v
    return out


def read_settings(path):
    """The page's overrides as a raw table ({} when there are none). Raises SettingsError."""
    try:
        raw = _read_toml(path) if path else {}
    except (tomllib.TOMLDecodeError, OSError, UnicodeDecodeError) as e:
        raise SettingsError(f"settings file {path}: {e}") from e
    bad = [k for k in raw if k in SETTINGS_FORBIDDEN]
    if bad:
        raise SettingsError(f"settings file {path}: [{bad[0]}] can only be set in config.toml")
    return raw


ALIAS_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
HEX_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")


SHOW = re.compile(r"idle|system|(scene|widget):[^/\\\x00-\x1f]{1,128}")


def check_show(v, where):
    """What a game with no art shows: idle | system | scene:<name> | widget:<name>."""
    if not isinstance(v, str) or not SHOW.fullmatch(v) or v.split(":", 1)[-1].startswith("."):
        raise SettingsError(f"{where}: idle, system, scene:<name> or widget:<name>")
    return v


def check_field(section, key, v):
    """One page form value against PAGE_FORMS. Returns it (normalised). Raises SettingsError."""
    where = f"{section}.{key}"
    try:
        kind, _label, _help, extra = PAGE_FORMS[section][2][key]
    except KeyError:
        raise SettingsError(f"{where} can't be set on the page (config.toml only)") from None
    if kind == "int":
        if isinstance(v, bool) or not isinstance(v, int) or not extra["min"] <= v <= extra["max"]:
            raise SettingsError(f"{where}: a whole number {extra['min']}..{extra['max']}")
    elif kind == "bool":
        if not isinstance(v, bool):
            raise SettingsError(f"{where}: true or false")
    elif kind == "choice":
        if v not in extra["choices"]:
            raise SettingsError(f"{where}: one of {', '.join(extra['choices'])}")
    elif kind == "color":
        if not isinstance(v, str) or not HEX_COLOR.fullmatch(v):
            raise SettingsError(f"{where}: a colour like #2B1B3D")
    elif kind in ("text", "alert"):
        if not isinstance(v, str) or len(v) > extra.get("max", 255) or any(ord(c) < 32 for c in v) \
                or (kind == "alert" and v and ("/" in v or "\\" in v or v.startswith("."))):
            raise SettingsError(f"{where}: one line of text" + (f", up to {extra['max']} characters" if "max" in extra else ""))
    elif kind == "show":
        check_show(v, where)
    elif kind == "showmap":
        if not isinstance(v, dict) or len(v) > 300:
            raise SettingsError(f"{where}: a table of system = what to show")
        for k, x in v.items():
            if not ALIAS_NAME.fullmatch(str(k)):
                raise SettingsError(f"{where}.{k}: a system name (letters, digits, - _ .)")
            check_show(x, f"{where}.{k}")
    elif kind == "aliases":
        if not isinstance(v, dict) or len(v) > 200:
            raise SettingsError(f"{where}: a table of system = [other systems]")
        for k, lst in v.items():
            if not ALIAS_NAME.fullmatch(str(k)) or not isinstance(lst, list) or len(lst) > 20 \
                    or not all(isinstance(x, str) and ALIAS_NAME.fullmatch(x) for x in lst):
                raise SettingsError(f"{where}.{k}: a list of system names (letters, digits, - _ .)")
    return v


def check_page_settings(settings):
    """settings.toml: only known sections, and in the form sections only the form's keys + values."""
    for sec, table in settings.items():
        if sec not in SETTINGS_SECTIONS:
            raise SettingsError(f"[{sec}] can't be set on the page (config.toml only)")
        if sec == "base":
            if not isinstance(table, dict) or set(table) - {"defaults", "own_art"} \
                    or not isinstance(table.get("defaults"), bool) or not isinstance(table.get("own_art", True), bool):
                raise SettingsError("[base] takes only defaults = true/false and own_art = true/false")
        if sec == "widgets":
            if not isinstance(table, dict):
                raise SettingsError("[widgets] must be a table of widget names")
            for name, w in table.items():
                for oid, look in ((w or {}).get("place") or {}).items() if isinstance(w, dict) else ():
                    f = look.get("font") if isinstance(look, dict) else None
                    if f is not None and not (isinstance(f, str) and f.startswith(FONT_DIRS) and ".." not in f
                                              and f.lower().endswith((".ttf", ".otf", ".ttc"))):
                        raise SettingsError(f"widgets.{name}.place.{oid}.font: a font file under "
                                            f"{' or '.join(FONT_DIRS)}")
        if sec == "holidays":                          # the Holidays card (on, skip, dates)
            if not isinstance(table, dict) or set(table) - {"on", "skip", "dates", "custom"}:
                raise SettingsError("[holidays] takes only on, skip, dates and custom")
            try:
                holidays_mod.check(table)
            except ValueError as e:
                raise SettingsError(str(e)) from e
        if sec == "pack":                              # the Marquee pack card (the folder stays config.toml only)
            if not isinstance(table, dict) or set(table) - {"on", "systems", "min_score", "matches"}:
                raise SettingsError("[pack] takes only on, systems, min_score and matches (folder: config.toml)")
            try:
                pack_mod.check(table)
            except ValueError as e:
                raise SettingsError(str(e)) from e
        if sec in PAGE_FORMS:
            if not isinstance(table, dict):
                raise SettingsError(f"[{sec}] must be a table")
            for k, v in table.items():
                check_field(sec, k, v)


def find_fonts(dirs=FONT_DIRS):
    """Font files the overlay editor may pick: .ttf/.otf/.ttc under the system font folders."""
    out = []
    for d in dirs:
        for root, _, files in os.walk(d):
            out += [os.path.join(root, f) for f in files if f.lower().endswith((".ttf", ".otf", ".ttc"))]
    return sorted(out, key=lambda p: os.path.basename(p).lower())


def _check_edit(oid, e, kind=None):
    if not isinstance(e, dict):
        raise SettingsError(f"overlays.{oid} must be a table")
    allowed = EDIT_KEYS + KIND_EDIT_KEYS.get(kind, ())
    bad = [k for k in e if k not in allowed]
    if bad:
        raise SettingsError(f"overlays.{oid}: can't change {bad[0]} here (only {', '.join(allowed)})")
    if "on" in e:
        try:
            _check_on(e["on"], f"overlays.{oid}.on")
        except ConfigError as err:
            raise SettingsError(str(err))
    if "pos" in e and ("x" in e or "y" in e):
        raise SettingsError(f"overlays.{oid}: use pos or x/y, not both")
    for k in ("color", "shadow", "box"):
        if k in e and not (isinstance(e[k], str) and (EDIT_COLOR.fullmatch(e[k]) or (k != "color" and e[k] == ""))):
            raise SettingsError(f"overlays.{oid}.{k}: a colour like #RRGGBB or #RRGGBB@0.6"
                                + ("" if k == "color" else ", or empty = off"))
    if "align" in e and e["align"] not in ALIGNS:
        raise SettingsError(f"overlays.{oid}.align: one of {', '.join(ALIGNS)}")
    for k in ("x", "y"):
        if k in e and not (isinstance(e[k], int) and -4000 <= e[k] <= 8000):
            raise SettingsError(f"overlays.{oid}.{k}: a whole number of pixels")
    if "font" in e:
        f = e["font"]
        if not (isinstance(f, str) and f.startswith(FONT_DIRS) and ".." not in f and os.path.isfile(f)
                and f.lower().endswith((".ttf", ".otf", ".ttc"))):
            raise SettingsError(f"overlays.{oid}.font: a font file under {' or '.join(FONT_DIRS)}")


def _apply_edits(user, edits):
    """settings.toml [overlays.<id>] onto the raw [[overlay]] list (before the normal checks run)."""
    if not isinstance(edits, dict):
        raise SettingsError("overlays must be a table of overlay ids")
    raws = list(user.get("overlay") or [])
    ids = [o.get("id") if isinstance(o, dict) else None for o in raws]
    for oid, e in edits.items():
        if oid not in ids:
            _check_edit(oid, e)
            raise SettingsError(f"overlays.{oid}: no overlay with that id in config.toml")
        i = ids.index(oid)
        _check_edit(oid, e, next((k for k in KINDS if raws[i].get(k)), None))
        raw = dict(raws[i])
        if "pos" in e:
            raw.pop("x", None), raw.pop("y", None)
        if "x" in e or "y" in e:
            raw.pop("pos", None)
            raw.setdefault("x", "0"), raw.setdefault("y", "0")
        raw.update(e)
        raws[i] = raw
    return {**user, "overlay": raws}


def load(path=None, text=None, settings=None):
    """Load config from a file path (missing file = all defaults) or a TOML string.

    settings: the page's overrides on top: None = read web.settings when loading from a file (not for text), a dict =
    use these, False = none. A bad override raises SettingsError (config.toml itself is fine then); see load_safe.
    The overrides used end up in cfg["_settings"] (raw table, {} = none)."""
    try:
        user = _read_toml(path) if text is None and path is not None else tomllib.loads(text or "")
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path or 'config'}: {e}") from e
    cfg = _build(user)
    if settings is None:
        settings = read_settings(cfg["web"]["settings"]) if text is None and path is not None else {}
    if settings:
        bad = [k for k in settings if k in SETTINGS_FORBIDDEN]
        if bad:
            raise SettingsError(f"[{bad[0]}] can only be set in config.toml")
        check_page_settings(settings)
        rest = {k: v for k, v in settings.items() if k not in ("overlays", "widgets", "base")}
        if (settings.get("base") or {}).get("defaults"):
            user = defaults_base(user)
        try:
            merged = _deep(user, rest)
            if "widgets" in settings:   # a page widget replaces config.toml's of the same name whole
                merged["widgets"] = {**(user.get("widgets") or {}), **settings["widgets"]}
            if "overlays" in settings:
                merged = _apply_edits(merged, settings["overlays"])
            cfg = _build(merged)
        except SettingsError:
            raise
        except ConfigError as e:
            raise SettingsError(f"settings: {e}") from e
    cfg["_settings"] = settings or {}
    base = (settings or {}).get("base") or {}
    cfg["_defaults_mode"] = bool(base.get("defaults"))
    cfg["_own_art"] = not (cfg["_defaults_mode"] and base.get("own_art") is False)   # False: only the default art
    return cfg


def load_safe(path):
    """(cfg, settings_error): a bad settings.toml is skipped (logged by the caller), config.toml alone is used."""
    try:
        return load(path), None
    except SettingsError as e:
        return load(path, settings=False), str(e)


def _build(user):
    cfg = _merge(DEFAULTS, user, "")
    cfg["overlay"] = [_overlay(o, i + 1) for i, o in enumerate(cfg["overlay"])]
    ids = [o["id"] for o in cfg["overlay"]]
    if len(ids) != len(set(ids)):
        raise ConfigError("overlay ids must be unique")
    if cfg["output"]["fit"] not in FITS:
        raise ConfigError(f"output.fit must be one of {', '.join(FITS)}")
    if cfg["output"]["switch"] not in SWITCHES:
        raise ConfigError(f"output.switch must be one of {', '.join(SWITCHES)}")
    if cfg["game"]["on_stop"] not in ("keep", "idle"):
        raise ConfigError("game.on_stop must be keep or idle")
    if cfg["game"]["media"] not in ("video", "still"):
        raise ConfigError("game.media must be video or still")
    check_field("game", "default", cfg["game"]["default"])
    try:
        holidays_mod.check(cfg["holidays"])
    except ValueError as e:
        raise ConfigError(str(e)) from e
    check_field("game", "defaults", cfg["game"]["defaults"])
    try:
        pack_mod.check(cfg["pack"])
    except ValueError as e:
        raise ConfigError(str(e)) from e
    if not isinstance(cfg["pack"]["folder"], str) or not os.path.isabs(cfg["pack"]["folder"] or "/"):
        raise ConfigError("pack.folder must be an absolute folder path")
    g = cfg["pack"]["import_max_gb"]
    if isinstance(g, bool) or not isinstance(g, (int, float)) or not 0 <= g <= 10000:
        raise ConfigError("pack.import_max_gb must be 0..10000 (0 = no imports from the page)")
    cfg["presets"] = _presets(cfg["presets"], {o["id"]: o for o in cfg["overlay"]})
    if not isinstance(cfg["output"]["still_fps"], int) or not 1 <= cfg["output"]["still_fps"] <= 30:
        raise ConfigError("output.still_fps must be a whole number 1..30")
    for k in ("width", "height", "x", "y"):
        if not isinstance(cfg["panel"][k], int) or cfg["panel"][k] < 0:
            raise ConfigError(f"panel.{k} must be a whole number >= 0")
    if not isinstance(cfg["web"]["session_hours"], (int, float)) or not 0 < cfg["web"]["session_hours"] <= 24 * 30:
        raise ConfigError("web.session_hours must be 0..720")
    _check_time(cfg["time"])
    ovs = {o["id"]: o for o in cfg["overlay"]}
    if not isinstance(cfg["widgets"], dict):
        raise ConfigError("widgets must be a table of name = {...}")
    cfg["widgets"] = {name: widget(name, w, ovs) for name, w in cfg["widgets"].items()}
    cfg["widget_items"] = [o for w in cfg["widgets"].values() for o in w["draw"] if o.get("_widget")]
    _check_idle(cfg["idle"], cfg["widgets"])
    for where, v in [("game.default", cfg["game"]["default"])] + [(f"game.defaults.{k}", x) for k, x in
                                                                    cfg["game"]["defaults"].items()]:
        if v.startswith("widget:") and v[7:] not in cfg["widgets"]:
            raise ConfigError(f"{where}: no widget named {v[7:]!r}")
    _check_weather(cfg["weather"], {o["id"]: o for o in cfg["overlay"]})
    a = cfg["art"]
    if not isinstance(a["uploads"], str) or (a["uploads"] and not os.path.isabs(a["uploads"])):
        raise ConfigError("art.uploads must be an absolute folder path, or \"\" for no uploads")
    if a["uploads"]:
        up, root = os.path.normpath(a["uploads"]), os.path.normpath(a["root"])
        if os.path.commonpath([up, root]) in (up, root):
            raise ConfigError("art.uploads must be its own folder, not inside art.root or around it "
                              "(hand-placed art stays read-only)")
        if any(c.isspace() for c in up) or "\\" in up:
            raise ConfigError("art.uploads: no spaces or backslashes in the path")
    if isinstance(a["max_upload_mb"], bool) or not isinstance(a["max_upload_mb"], int) or not 1 <= a["max_upload_mb"] <= 20000:
        raise ConfigError("art.max_upload_mb must be a whole number 1..20000")
    return cfg


def widget(name, raw, ovs):
    """One widget, checked and normalised; draw = the overlay dicts as placed on it. Raises ConfigError."""
    where = f"widget {name}"
    if not isinstance(name, str) or not WIDGET_NAME.fullmatch(name):
        raise ConfigError(f"{where}: name = lower-case letters, digits, - and _ (up to 32)")
    if not isinstance(raw, dict):
        raise ConfigError(f"{where} must be a table")
    w = _merge(WIDGET_DEFAULTS, raw, f"widgets.{name}")
    if sum(bool(w[k]) for k in ("color", "scene", "scenes")) != 1:
        raise ConfigError(f"{where}: set exactly one background: color, scene or scenes")
    for k in ("color", "gradient"):
        if w[k] and not (isinstance(w[k], str) and HEX_COLOR.fullmatch(w[k])):
            raise ConfigError(f"{where}: {k} must be a colour like #2B1B3D")
    if w["gradient"] and not w["color"]:
        raise ConfigError(f"{where}: gradient needs color (the colour it starts from)")
    if w["direction"] not in DIRECTIONS:
        raise ConfigError(f"{where}: direction must be one of {', '.join(DIRECTIONS)}")
    names = [w["scene"]] if w["scene"] else w["scenes"]
    if not isinstance(names, list) or len(names) > 100 or not all(_plain(n) for n in names):
        raise ConfigError(f"{where}: scene/scenes = scene names (plain names, up to 100)")
    if not isinstance(w["shuffle"], bool):
        raise ConfigError(f"{where}: shuffle must be true or false")
    if isinstance(w["still_s"], bool) or not isinstance(w["still_s"], int) or not 1 <= w["still_s"] <= 3600:
        raise ConfigError(f"{where}: still_s must be whole seconds 1..3600")
    if not isinstance(w["overlays"], list) or len(set(w["overlays"])) != len(w["overlays"]):
        raise ConfigError(f"{where}: overlays must be a list of overlay ids (each once)")
    if not isinstance(w["place"], dict):
        raise ConfigError(f"{where}: place must be a table of overlay ids")
    for oid in list(w["overlays"]) + list(w["place"]):
        if oid not in ovs:
            raise ConfigError(f"{where}: unknown overlay {oid!r}")
        if ovs[oid]["scope"] == "game":
            raise ConfigError(f"{where}: overlay {oid} belongs to games (scope = game), it can't go on a widget")
    draw = []
    for oid in w["overlays"]:
        look = w["place"].get(oid) or {}
        if not isinstance(look, dict):
            raise ConfigError(f"{where}: place.{oid} must be a table")
        style = {k: look[k] for k in WIDGET_STYLE_KEYS if k in look}
        for k in ("color", "shadow", "box"):
            if k in style and not (isinstance(style[k], str) and (EDIT_COLOR.fullmatch(style[k])
                                                                  or (k != "color" and style[k] == ""))):
                raise ConfigError(f"{where}: place.{oid}.{k} must be a colour like #RRGGBB or #RRGGBB@0.6")
        if "font" in style and not (isinstance(style["font"], str) and style["font"]
                                    and "'" not in style["font"] and "\n" not in style["font"]):
            raise ConfigError(f"{where}: place.{oid}.font must be a font file path")
        ov = place(ovs[oid], {k: v for k, v in look.items() if k not in WIDGET_STYLE_KEYS}, f"{where} place.{oid}")
        ov.update(style)
        draw.append(ov)
    if not isinstance(w["items"], list) or len(w["items"]) > 40:
        raise ConfigError(f"{where}: items must be a list (up to 40)")
    for i, raw_item in enumerate(w["items"], 1):
        draw.append(_item(name, i, raw_item))
    if not isinstance(w["design"], str) or len(w["design"]) > 40:
        raise ConfigError(f"{where}: design must be a short name")
    w["draw"] = draw
    return w


def _item(wname, i, raw):
    """A widget's own overlay: the [[overlay]] keys minus id/on/file/scope/max_age/icons. Id = '<widget>~<n>' (a ~
    can't be in a config overlay's id, so they never clash)."""
    where = f"widget {wname} item {i}"
    if not isinstance(raw, dict):
        raise ConfigError(f"{where} must be a table")
    bad = [k for k in raw if k in ("id", "on", "file", "scope", "max_age", "icons") or k not in OVERLAY_DEFAULTS]
    if bad:
        raise ConfigError(f"{where}: {bad[0]} can't be set on a widget item")
    try:
        ov = _overlay(dict(raw, id="item"), i)
    except ConfigError as e:
        raise ConfigError(str(e).replace("overlay item", where).replace(f"overlay #{i}", where)) from None
    if kind_of(ov) not in ITEM_KINDS:
        raise ConfigError(f"{where}: one of text, clock, countdown, forecast")
    ov["id"], ov["on"], ov["_widget"] = f"{wname}~{i}", [], wname
    return ov


def _plain(n):
    return isinstance(n, str) and 0 < len(n) <= 255 and "/" not in n and "\\" not in n and not n.startswith(".") \
        and not any(ord(c) < 32 for c in n)


def _check_idle(idle, widgets):
    if not _plain(idle["scene"]):
        raise ConfigError("idle.scene must be a scene name")
    if idle["widget"] and idle["widget"] not in widgets:
        raise ConfigError(f"idle.widget: no widget {idle['widget']!r} in [widgets]")
    rot = idle["rotation"]
    if not isinstance(rot, list) or len(rot) > 50:
        raise ConfigError("idle.rotation must be a list (up to 50 items)")
    out = []
    for i, item in enumerate(rot, 1):
        where = f"idle.rotation item {i}"
        if not isinstance(item, dict) or set(item) - {"scene", "widget", "s"} or ("scene" in item) == ("widget" in item):
            raise ConfigError(f"{where}: {{scene = \"name\", s = seconds}} or {{widget = \"name\", s = seconds}}")
        s = item.get("s")
        if isinstance(s, bool) or not isinstance(s, int) or not 5 <= s <= 86400:
            raise ConfigError(f"{where}: s = whole seconds 5..86400")
        if "widget" in item and item["widget"] not in widgets:
            raise ConfigError(f"{where}: no widget {item['widget']!r} in [widgets]")
        if "scene" in item and not _plain(item["scene"]):
            raise ConfigError(f"{where}: scene must be a scene name")
        out.append(dict(item))
    idle["rotation"] = out


def _check_time(t):
    try:
        clock_mod.check_zone(t["zone"])
    except ValueError as e:
        raise ConfigError(f"time.zone: {e}") from e
    if not isinstance(t["hide_unsynced"], bool):
        raise ConfigError("time.hide_unsynced must be true or false")
    u = t["unsynced_text"]
    if not isinstance(u, str) or len(u) > 32 or any(c in u for c in "%'\\{}\n"):
        raise ConfigError("time.unsynced_text: up to 32 characters, no % ' \\ { } or newline")


WEATHER_PROVIDERS = ("open-meteo", "met-norway")


def _check_weather(w, ovs):
    if w["provider"] not in ("",) + WEATHER_PROVIDERS:
        raise ConfigError(f"weather.provider must be \"\" (off) or one of {', '.join(WEATHER_PROVIDERS)}")
    for k, lim in (("latitude", 90), ("longitude", 180)):
        v = w[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not -lim <= v <= lim:
            raise ConfigError(f"weather.{k} must be a number -{lim}..{lim}")
        w[k] = float(v)
    if w["units"] not in ("c", "f"):
        raise ConfigError("weather.units must be c or f")
    r = w["refresh_min"]
    if isinstance(r, bool) or not isinstance(r, int) or not 5 <= r <= 360:
        raise ConfigError("weather.refresh_min must be a whole number 5..360")
    t = w["template"]
    try:
        ok = isinstance(t, str) and "{temp}" in t and len(t) <= 40 and "\n" not in t \
            and t.format(temp=-12, unit="C") is not None
    except (KeyError, IndexError, ValueError):
        ok = False
    if not ok:
        raise ConfigError("weather.template must contain {temp} (and maybe {unit}), one line, up to 40 characters")
    c = w["contact"]
    if not isinstance(c, str) or len(c) > 100 or any(ord(ch) < 32 or ord(ch) > 126 for ch in c):
        raise ConfigError("weather.contact: up to 100 plain characters (an email or a web address)")
    if not isinstance(w["terms_accepted"], bool):
        raise ConfigError("weather.terms_accepted must be true or false")
    if not w["provider"]:
        return
    ov = ovs.get(w["overlay"])
    if ov is None or not ov["file"] or ov["scope"] == "game":
        raise ConfigError(f"weather.overlay: needs an overlay with that id, file = true and no game scope "
                          f"(got {w['overlay']!r})")
    if w["latitude"] == 0 and w["longitude"] == 0:
        raise ConfigError("weather: set latitude and longitude (your location)")
    if w["provider"] == "met-norway":
        if not c.strip():
            raise ConfigError("weather.contact is required for met-norway (MET Norway asks for an email or web "
                              "address in every request)")
        if not w["terms_accepted"]:
            raise ConfigError("met-norway: read https://api.met.no/doc/TermsOfService, then set "
                              "weather.terms_accepted = true")


def _toml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return '"' + "".join(c if c not in '"\\' and 32 <= ord(c) != 127 else f"\\u{ord(c):04x}" for c in v) + '"'
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    if isinstance(v, dict):   # inline table (only inside lists, e.g. idle.rotation items)
        return "{ " + ", ".join(f"{_toml_key(k)} = {_toml_value(x)}" for k, x in v.items()) + " }"
    raise TypeError(f"can't write {type(v).__name__} to TOML")


def _toml_key(k):
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else _toml_value(k)


FOLDER_KEYS = {"art": ("art", "root"), "uploads": ("art", "uploads"), "pack": ("pack", "folder")}


def media_paths(cfg):
    """Where the media lives: {art, uploads, defaults, pack} -> folder ("" = off)."""
    return {"art": cfg["art"]["root"], "uploads": cfg["art"]["uploads"], "defaults": cfg["art"]["defaults"],
            "pack": cfg["pack"]["folder"]}


def set_folder(path, which, folder):
    """Write one media folder into config.toml in place (install.sh's ART_DIR/UPLOADS_DIR/PACK_DIR), keeping the
    rest of the file and its comments: the key's line in its table is replaced, or added under the table's header,
    or the table is added at the end. The result must load, else the file is left as it was."""
    if which not in FOLDER_KEYS:
        raise ConfigError(f"which folder? one of {', '.join(FOLDER_KEYS)}")
    folder = str(folder)
    if which == "uploads" and folder == "":
        pass                                             # uploads off
    elif not os.path.isabs(folder) or any(c in folder for c in '"\\\n\r') or "/../" in folder + "/":
        raise ConfigError(f"{folder!r}: an absolute folder path, no quotes, backslashes or '..'")
    table, key = FOLDER_KEYS[which]
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().split("\n")
    except FileNotFoundError:
        lines = []
    line = f'{key} = "{folder}"'
    head, where = None, None
    for n, ln in enumerate(lines):
        t = ln.strip()
        if t.startswith("["):                            # [table] or [[array]]: a new table starts
            head = t.split("#")[0].strip()
            if head == f"[{table}]":
                where = n
        elif head == f"[{table}]" and re.match(rf"{key}\s*=", t):   # (a commented-out line is left alone)
            lines[n] = line
            break
    else:
        if where is not None:
            lines.insert(where + 1, line)
        else:
            lines += ["", f"[{table}]", line]
    text = "\n".join(lines)
    load(text=text)                                      # refuse a result that doesn't load
    tmp = f"{path}.new"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text if text.endswith("\n") else text + "\n")
    os.replace(tmp, path)


def dump_settings(table):
    """A small TOML writer for the page's overrides: tables of scalars/lists (all the page ever writes)."""
    lines = ["# Mara Key: changes made on the web page, read on top of config.toml. Delete = page's Reset.", ""]
    plain = {k: v for k, v in table.items() if not isinstance(v, dict)}
    for k, v in plain.items():
        lines.append(f"{k} = {_toml_value(v)}")

    def section(name, t):
        scalars = {k: v for k, v in t.items() if not isinstance(v, dict)}
        if scalars or not t:
            lines.extend(["", f"[{name}]"] + [f"{_toml_key(k)} = {_toml_value(v)}" for k, v in scalars.items()])
        for k, v in t.items():
            if isinstance(v, dict):
                section(f"{name}.{_toml_key(k)}", v)
    for k, v in table.items():
        if isinstance(v, dict):
            section(_toml_key(k), v)
    return "\n".join(lines).strip() + "\n"
