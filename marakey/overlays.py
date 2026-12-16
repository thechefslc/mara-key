"""Overlay state: which overlays are switched on (preset + hand show/hide), fed text and its age, and the text file
each overlay's drawtext reads. Design: docs/DESIGN.md "Selectable overlays" + "Overlay positions".

How switching works without restarting ffmpeg: every overlay in a graph reads its own file in the runtime dir with
`reload=1` (re-read each frame). Switched off, stale or empty = blank file = nothing drawn. A clock's file holds the
drawtext clock expression (`%{localtime:...}`, expansion on), so it ticks by itself and can still be blanked.

Thread-safe: the API thread changes it, the director thread reads it. Kept over a restart in `state.file` (JSON):
active preset, hand overrides, fed texts with their time. Only the service writes that file.
"""

import json
import logging
import os
import threading
import time

from . import clock as clock_mod
from . import config as config_mod

log = logging.getLogger("marakey.overlays")
STATE_VERSION = 1   # later keys (countdowns, fired) are optional: an older file still loads


RAW = ".w"   # file id suffix: the overlay's text whatever the preset/hand switches say (widgets draw these)


def overlay_file(runtime, oid):
    return os.path.join(runtime, f"overlay-{oid}.txt")


def write_text_atomic(path, text):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


# HA weather state -> a word, and a symbol when no icons table is set (all in DejaVu Sans, which every box has)
COND = {"sunny": "Sunny", "clear-night": "Clear", "partlycloudy": "Partly cloudy", "cloudy": "Cloudy", "fog": "Fog",
        "rainy": "Rain", "pouring": "Heavy rain", "snowy": "Snow", "snowy-rainy": "Sleet", "hail": "Hail",
        "lightning": "Thunder", "lightning-rainy": "Thunderstorm", "windy": "Windy", "windy-variant": "Windy",
        "exceptional": "Warning"}
ICONS = {"sunny": "☀", "clear-night": "☾", "partlycloudy": "☁", "cloudy": "☁", "fog": "≋", "rainy": "☂",
         "pouring": "☂", "snowy": "❄", "snowy-rainy": "❄", "hail": "❄", "lightning": "⚡", "lightning-rainy": "⚡",
         "windy": "≋", "windy-variant": "≋", "exceptional": "⚡"}


def forecast_text(ov, fc, now, units="c", icons=None):
    """A forecast overlay's text from the weather source's forecast ({now, hourly, daily}, °C), or "" when there is
    nothing yet. daily start 0 = today (box's time zone); hourly start 0 = the first whole hour after now."""
    if not fc:
        return ""
    icons = icons or ICONS
    conv = (lambda c: int(round(c * 9 / 5 + 32))) if units == "f" else (lambda c: int(round(c)))
    unit = units.upper()

    def look(icon):
        return {"icon": icons.get(icon or "", ""), "cond": COND.get(icon or "", "")}

    kind, entry = ov["forecast"], ov["entry"]
    if kind == "now":
        n = fc.get("now")
        if not n:
            return ""
        today = next((d for d in fc.get("daily") or [] if d["date"] == time.strftime("%Y-%m-%d", time.localtime(now))), None)
        return entry.format(temp=conv(n["temp_c"]), unit=unit, hi=conv(today["hi_c"]) if today else "",
                            lo=conv(today["lo_c"]) if today else "", **look(n.get("icon"))).strip()
    out = []
    if kind == "daily":
        today = time.strftime("%Y-%m-%d", time.localtime(now))
        days = [d for d in fc.get("daily") or [] if d["date"] >= today][ov["start"]:ov["start"] + ov["count"]]
        for d in days:
            t = time.mktime(time.strptime(d["date"] + " 12", "%Y-%m-%d %H"))
            name = "Today" if d["date"] == today else time.strftime("%a", time.localtime(t))
            out.append(entry.format(day=name, dayname=time.strftime("%A", time.localtime(t)),
                                    date=str(int(d["date"][8:])), month=time.strftime("%b", time.localtime(t)),
                                    hi=conv(d["hi_c"]), lo=conv(d["lo_c"]), unit=unit, **look(d.get("icon"))))
    else:
        hours = {h["t"]: h for h in fc.get("hourly") or []}
        first = (int(now) // 3600 + 1) * 3600 + ov["start"] * 3600
        for k in range(ov["count"]):
            h = hours.get(first + k * ov["step"] * 3600)
            if h is None:
                break
            out.append(entry.format(time=time.strftime(ov["hour_format"], time.localtime(h["t"])),
                                    temp=conv(h["temp_c"]), unit=unit, **look(h.get("icon"))))
    return ov["sep"].join(out)


def clock_template(fmt):
    """strftime format -> drawtext expansion read from a FILE (one escaping level: ':' inside the function -> '\\:').
    '%H:%M' -> '%{localtime:%H\\:%M}'. Tested on ffmpeg 6.1 and 8.0."""
    if any(c in fmt for c in "'\\{}\n"):
        raise ValueError(f"clock format may not contain quotes, backslashes or braces: {fmt!r}")
    return "%{localtime:" + fmt.replace(":", "\\:") + "}"


class OverlayState:
    def __init__(self, cfg, runtime, state_file=None, pad_utf8=False, sync=None):
        self.runtime = runtime
        self.sync = sync if sync is not None else clock_mod.SyncCheck().synced   # () -> True / False / None
        self.synced = self.sync()
        self.pad_utf8 = pad_utf8  # add one space per extra UTF-8 byte (ffmpeg 6.x drawtext bug, see file_text)
        self.state_file = state_file if state_file is not None else cfg["state"]["file"]
        self._lock = threading.RLock()
        self._written = {}        # id -> text last written to its file
        self._save_warned = False
        self.preset = None        # active preset name (None = no presets configured)
        self.hand = {}            # id -> True/False: shown/hidden by hand, wins over the preset
        self.fed = {}             # id -> {"text", "icon", "t" (unix time), "system", "rom"}
        self.game = None          # (system, rom) on the game layer now: game-scoped text only shows on that game
        self.waiting = {}         # id -> entry for the game being scrolled to (moves into fed when it is on screen)
        self.timers = {}          # countdown id -> {"target": unix, "length": s or None}: started from the page/API
        self.fired = {}           # countdown id -> target whose end (text/alert) has been done: never twice
        self._cd_shown = {}       # countdown id -> had text at the last tick (a still's graph changes when it flips)
        self.forecast = None      # the built-in weather source's forecast (set_forecast)
        self.extra = {}           # overlays of an unsaved widget preview (id -> overlay)
        self._configure(cfg)
        self._load()
        self.write_files()

    # -- config ------------------------------------------------------------------------------------------------------

    def _configure(self, cfg):
        self.cfg = cfg
        self.ovs = {o["id"]: o for o in cfg["overlay"] + cfg.get("widget_items", [])}
        self.ovs.update(self.extra)
        self.presets = cfg["presets"]

    def reconfigure(self, cfg):
        """After a config reload: keep the pick where it still makes sense."""
        with self._lock:
            self._configure(cfg)
            if self.preset not in self.presets:
                self.preset = next(iter(self.presets), None)
            self.hand = {k: v for k, v in self.hand.items() if k in self.ovs}
            self.fed = {k: v for k, v in self.fed.items() if k in self.ovs and self.ovs[k]["file"]}
            self.timers = {k: v for k, v in self.timers.items() if k in self.ovs and self.ovs[k]["countdown"]}
            self.write_files()

    # -- questions ---------------------------------------------------------------------------------------------------

    def switched_on(self, oid):
        with self._lock:
            if oid in self.hand:
                return self.hand[oid]
            if self.preset is None:
                return True
            return oid in self.presets[self.preset]["on"]

    def placed(self, oid):
        """The overlay as configured, moved/resized by the active preset's place.<id> if it has one."""
        ov = self.ovs[oid]
        change = self.presets[self.preset]["place"].get(oid) if self.preset else None
        return config_mod.place(ov, change, f"preset {self.preset}") if change else ov

    def layers_of(self, oid):
        """Where the overlay shows now (config_mod.WHERE names): its own `on`, narrowed by the active preset's
        layers.<id> (only what's in both)."""
        lays = self.presets[self.preset]["layers"].get(oid) if self.preset else None
        on = self.ovs[oid]["on"]
        return on if lays is None else [w for w in on if w in lays]

    def for_shot(self, layer, kind):
        """Overlays a shot on `layer` (a config_mod.WHERE name: game marquees are "game" or "system") gets in its ffmpeg graph.
        Videos: every overlay the active preset allows on the layer (hand show/hide = blank file, the video never
        restarts; a preset that narrows layers changes the graph, so the video restarts once).
        Stills: only the switched-on ones that have something to show (a fed overlay without text, e.g. no high score
        for this game, is left out), so a still with nothing on stays a draw-once picture (0 % CPU); switching
        changes the graph, which costs nothing visible on a still (same picture, overlap switch)."""
        with self._lock:
            return [self.placed(o["id"]) for o in self.cfg["overlay"]
                    if layer in self.layers_of(o["id"]) and (kind == "video" or (self.switched_on(o["id"])
                                                                 and (not (o["file"] or o["countdown"])
                                                                      or self.display_text(o["id"]))))]

    def set_preview_items(self, items):
        """An unsaved widget's own items (ids _preview~n): drawn until the next preview replaces them."""
        with self._lock:
            for oid in self.extra:
                self.ovs.pop(oid, None)
            self.extra = {o["id"]: o for o in items}
            self.ovs.update(self.extra)
            self.write_files()

    def set_forecast(self, fc):
        with self._lock:
            self.forecast = fc
            self.write_files()

    def for_widget(self, w, kind):
        """Overlays a widget shot draws: the widget's own list and looks, from the RAW files (presets and hand
        show/hide don't reach into a widget). Stills: only the ones with something to show, as in for_shot."""
        with self._lock:
            return [dict(o, file_id=o["id"] + RAW) for o in w["draw"] if o["id"] in self.ovs
                    and (kind == "video" or self.display_text(o["id"], raw=True))]

    def _fresh(self, oid):
        f, ov = self.fed.get(oid), self.ovs[oid]
        if not f or not (f["text"] or ov["icons"].get(f.get("icon") or "")):   # an icon alone counts as something to show
            return False
        if ov["scope"] == "game" and (f.get("system"), f.get("rom")) != self.game:
            return False          # e.g. the score for the game you're scrolling to: kept, but not drawn on this one
        return not ov["max_age"] or time.time() - f["t"] <= ov["max_age"]

    def display_text(self, oid, raw=False):
        """What the overlay's file holds. raw = ignore the preset/hand switch (a widget's copy)."""
        ov = self.ovs[oid]
        if not raw and not self.switched_on(oid):
            return ""
        if ov["clock"]:
            if self.synced is False and self.cfg["time"]["hide_unsynced"]:
                return self.cfg["time"]["unsynced_text"]
            return clock_template(ov["clock"])
        if ov["countdown"]:
            return self.countdown_text(oid)
        if ov["forecast"]:
            w = self.cfg["weather"]
            main = self.ovs.get(w["overlay"])
            return forecast_text(ov, self.forecast, time.time(), w["units"], ov["icons"] or (main or {}).get("icons"))
        if ov["file"]:
            if not self._fresh(oid):
                return ""
            f = self.fed[oid]
            sym = ov["icons"].get(f.get("icon") or "")
            return f"{sym} {f['text']}".strip() if sym else f["text"]
        return ov["text"]

    def sample_text(self, ov, now=None):
        """What a (maybe unsaved) widget item or placed overlay would show now, as plain text, for the page's drag
        editor to size its box: clocks expanded, a timer that isn't running shown as 4:05 left, a fed overlay with
        nothing yet as its id. Never empty (an empty box can't be grabbed)."""
        now = time.time() if now is None else now
        with self._lock:
            if ov.get("clock"):
                return time.strftime(ov["clock"], time.localtime(now)) or ov["id"]
            if ov.get("countdown"):
                if ov["id"] in self.ovs and ov["id"] in self.timers:
                    return self.countdown_text(ov["id"], now) or ov.get("end_text") or ov["id"]
                target = clock_mod.target_time(ov["countdown"], now, ov.get("end_hold", 0))
                left = clock_mod.left_text(target - now if target and target > now else 245, ov.get("style", "auto"))
                return ov.get("template", "{left}").replace("{left}", left)
            if ov.get("forecast"):
                w = self.cfg["weather"]
                main = self.ovs.get(w["overlay"])
                t = forecast_text(ov, self.forecast, now, w["units"], ov.get("icons") or (main or {}).get("icons"))
                return t or ov.get("entry") or "weather"
            if ov.get("file"):
                return (self.display_text(ov["id"], raw=True) if ov["id"] in self.ovs else "") or ov["id"]
            return ov.get("text") or ov["id"]

    # -- countdowns --------------------------------------------------------------------------------------------------

    def target_of(self, oid, now=None):
        """Unix time the countdown runs to: a started timer wins over the config target. None = not running."""
        ov = self.ovs[oid]
        if oid in self.timers:
            return self.timers[oid]["target"]
        return clock_mod.target_time(ov["countdown"], time.time() if now is None else now, ov["end_hold"])

    def countdown_text(self, oid, now=None):
        ov, now = self.ovs[oid], time.time() if now is None else now
        if self.synced is False and self.cfg["time"]["hide_unsynced"]:
            return ""                               # a 1970 clock would count down from 57 years
        target = self.target_of(oid, now)
        if target is None:
            return ""
        if now < target:
            return ov["template"].replace("{left}", clock_mod.left_text(target - now, ov["style"]))
        return ov["end_text"] if now - target < ov["end_hold"] else ""

    def start_countdown(self, oid, target, length=None):
        with self._lock:
            if not self.ovs.get(oid, {}).get("countdown"):
                raise KeyError(oid)
            self.timers[oid] = {"target": float(target), "length": length}
            self.fired.pop(oid, None)
            self._changed()

    def stop_countdown(self, oid):
        """Drop a started timer: a 'timer' countdown hides, a dated one goes back to its config target."""
        with self._lock:
            if not self.ovs.get(oid, {}).get("countdown"):
                raise KeyError(oid)
            self.timers.pop(oid, None)
            self._changed()

    def countdowns(self):
        with self._lock:
            now, out = time.time(), []
            for oid, ov in self.ovs.items():
                if not ov["countdown"] or oid.startswith("~"):   # an unsaved preview's items: not listed
                    continue
                t = self.target_of(oid, now)
                tm = self.timers.get(oid)
                wname = ov.get("_widget")
                label = oid if not wname else f"{wname} (widget)" if sum(
                    1 for o in self.ovs.values() if o.get("_widget") == wname and o["countdown"]) == 1 \
                    else f"{wname} (widget, item {oid.rsplit('~', 1)[1]})"
                out.append({"id": oid, "label": label, "widget": wname, "countdown": ov["countdown"], "target": t,
                            "left_s": None if t is None else max(0, round(t - now, 1)),
                            "started": tm is not None, "length": tm["length"] if tm else None,
                            "text": self.countdown_text(oid, now), "switched_on": self.switched_on(oid),
                            "template": ov["template"], "style": ov["style"], "end_text": ov["end_text"],
                            "end_hold": ov["end_hold"], "end_alert": ov["end_alert"] or None})
            return out

    def tick(self, now=None):
        """Once a second (the director, just after the wall-clock second turns): sync state, countdown text, fed text
        that went stale. Returns (alerts to fire, redecide): end alerts that are due, and whether a still's graph
        changes (a countdown appeared or went away)."""
        with self._lock:
            now = time.time() if now is None else now
            synced = self.sync()
            if synced != self.synced:
                log.info("clock %s", "synced" if synced else "NOT synced" if synced is False else "sync unknown")
                self.synced = synced
            alerts, dirty = [], False
            for oid, ov in self.ovs.items():
                if not ov["countdown"]:
                    continue
                t = self.target_of(oid, now)
                if t is not None and now >= t and self.fired.get(oid) != t and self.synced is not False:
                    self.fired[oid] = t
                    dirty = True
                    late = now - t
                    if late <= max(ov["end_hold"], 5):     # came up long after the end (box was off): no alert
                        log.info("countdown %s reached zero", oid)
                        if ov["end_alert"]:
                            alerts.append((ov["end_alert"], ov["end_hold"] or None))
                if oid in self.timers and now - self.timers[oid]["target"] >= ov["end_hold"] \
                        and (self.timers[oid]["length"] is None or ov["countdown"] != "timer"):
                    # over: a one-off target, or any timer on a dated countdown (back to its date); a "timer"
                    # countdown keeps one with a length, for Reset
                    del self.timers[oid]
                    dirty = True
            redecide = False
            for oid, ov in self.ovs.items():
                if ov["countdown"]:
                    text = bool(self.countdown_text(oid, now))
                    for key, shown in ((oid, text and self.switched_on(oid)), (oid + RAW, text)):
                        redecide |= self._cd_shown.get(key, shown) != shown
                        self._cd_shown[key] = shown
            if dirty:
                self._save()
            self.write_files()
            return alerts, redecide

    def status(self):
        with self._lock:
            out = []
            for oid, ov in self.ovs.items():
                if ov.get("_widget"):
                    continue
                f = self.fed.get(oid)
                p = self.placed(oid)
                out.append({
                    "id": oid, "on_layers": self.layers_of(oid), "switched_on": self.switched_on(oid),
                    "by_hand": self.hand.get(oid), "kind": {"file": "fed"}.get(config_mod.kind_of(ov), config_mod.kind_of(ov)),
                    "text": f["text"] if f else (ov["text"] or None), "icon": f.get("icon") if f else None, "age_s": int(time.time() - f["t"]) if f else None,
                    "stale": bool(ov["file"] and f and f["text"] and not self._fresh(oid)),
                    "pos": p["pos"] or None, "x": p["x"], "y": p["y"], "align": p["align"], "size": p["size"],
                })
            return {"preset": self.preset, "presets": list(self.presets), "overlays": out}

    # -- changes (each returns quickly; caller tells the director to re-decide the screen) ---------------------------

    def set_preset(self, name):
        with self._lock:
            if name not in self.presets:
                raise KeyError(name)
            self.preset = name
            self.hand = {}          # a preset means exactly its overlays
            self._changed()

    def picks(self):
        """The page's overlay picks (kept in the state file, not settings.toml): for snapshots."""
        with self._lock:
            return {"preset": self.preset, "hand": dict(self.hand)}

    def set_picks(self, preset=None, hand=None):
        """Put picks back (a snapshot) or, with no preset, go to the first preset and no hand choices (the defaults).
        Names the config doesn't have any more are dropped."""
        with self._lock:
            self.preset = preset if preset in self.presets else next(iter(self.presets), None)
            self.hand = {k: bool(v) for k, v in (hand or {}).items() if k in self.ovs}
            self._changed()

    def show(self, oid, on=True):
        with self._lock:
            if oid not in self.ovs:
                raise KeyError(oid)
            self.hand[oid] = on
            self._changed()

    def set_text(self, oid, text, system=None, rom=None, icon=None):
        with self._lock:
            entry = {"text": text, "icon": icon, "t": time.time(), "system": system, "rom": rom}
            if self.ovs[oid]["scope"] == "game" and (system, rom) != self.game:
                self.waiting[oid] = entry   # for the next game: the one on screen keeps its own line (no redraw)
                return
            self.fed[oid] = entry
            self._changed()

    def clear_text(self, oid):
        with self._lock:
            if self.fed.pop(oid, None) is not None:
                self._changed()

    def set_game(self, game_id):
        """The director's game layer changed: drop game-scoped text for other games, show the one for this game."""
        with self._lock:
            self.game = game_id
            for oid, e in list(self.waiting.items()):
                if (e["system"], e["rom"]) == game_id:
                    self.fed[oid] = e
            self.waiting.clear()
            self.clear_scope("game", keep=game_id)
            self._save()
            self.write_files()

    def clear_scope(self, scope, keep=None):
        """E.g. the game changed: game-scoped text (high score) belongs to the old game. keep = (system, rom) whose
        text stays (it was sent while that game was still the pending select)."""
        with self._lock:
            gone = [k for k in self.fed if self.ovs[k]["scope"] == scope
                    and (self.fed[k].get("system"), self.fed[k].get("rom")) != keep]
            for k in gone:
                del self.fed[k]
            if gone:
                self._changed()

    def expire(self):
        """Blank fed text that has gone stale (max_age), without the countdown/sync work of tick()."""
        with self._lock:
            self.write_files()

    # -- files -------------------------------------------------------------------------------------------------------

    def _changed(self):
        self.write_files()
        self._save()

    def write_files(self):
        with self._lock:
            for oid in self.ovs:
                for fid, text in ((oid, self.display_text(oid)), (oid + RAW, self.display_text(oid, raw=True))):
                    if self._written.get(fid) != text or not os.path.exists(overlay_file(self.runtime, fid)):
                        write_text_atomic(overlay_file(self.runtime, fid), self.file_text(text))
                        self._written[fid] = text

    def file_text(self, text):
        """What goes in the file. ffmpeg 6.1 drawtext reads the file but drops as many characters from the END as the
        text has extra UTF-8 bytes ("❄ -3° snow" shows "❄ -3° s"); trailing spaces take that loss and don't count in
        the text width, so right-aligned text still lines up. Tested on ffmpeg 6.1; ffmpeg 8.0 doesn't need it."""
        if not self.pad_utf8:
            return text
        return text + " " * (len(text.encode("utf-8")) - len(text))

    def _save(self):
        if not self.state_file:
            return
        data = {"version": STATE_VERSION, "preset": self.preset, "hand": self.hand, "fed": self.fed,
                "countdowns": self.timers, "fired": self.fired}
        try:
            os.makedirs(os.path.dirname(self.state_file) or ".", exist_ok=True)
            write_text_atomic(self.state_file, json.dumps(data, indent=1))
        except OSError as e:
            if not self._save_warned:
                log.warning("can't keep overlay state in %s (%s): picks are lost on restart", self.state_file, e)
                self._save_warned = True

    def _load(self):
        self.preset = next(iter(self.presets), None)
        if not self.state_file:
            return
        try:
            with open(self.state_file, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return
        except (OSError, ValueError) as e:
            log.warning("ignoring overlay state %s: %s", self.state_file, e)
            return
        if not isinstance(data, dict) or data.get("version") != STATE_VERSION:
            return
        if data.get("preset") in self.presets:
            self.preset = data["preset"]
        self.hand = {k: bool(v) for k, v in (data.get("hand") or {}).items() if k in self.ovs}
        for k, v in (data.get("fed") or {}).items():
            if k in self.ovs and self.ovs[k]["file"] and isinstance(v, dict) and isinstance(v.get("text"), str):
                self.fed[k] = {"text": v["text"][:200], "icon": v.get("icon") if isinstance(v.get("icon"), str) else None,
                               "t": float(v.get("t", 0)),
                               "system": v.get("system"), "rom": v.get("rom")}
        for k, v in (data.get("countdowns") or {}).items():
            if k in self.ovs and self.ovs[k]["countdown"] and isinstance(v, dict) \
                    and isinstance(v.get("target"), (int, float)):
                n = v.get("length")
                self.timers[k] = {"target": float(v["target"]), "length": n if isinstance(n, (int, float)) else None}
        for k, v in (data.get("fired") or {}).items():
            if k in self.ovs and isinstance(v, (int, float)):
                self.fired[k] = float(v)
