"""Director: the only thing that decides what is on screen. Design: docs/DESIGN.md "Layers".

One thread reads an event queue (from the API, signals, timers) and owns all state, so there is no locking game.
Layers, highest wins: alert > cue > game > idle. Output: a Shot for the Renderer.
"""

import hashlib
import itertools
import os
import logging
import queue
import subprocess
import threading
import time

from . import art as art_mod
from . import clock as clock_mod
from . import config as config_mod
from . import holidays as holidays_mod
from . import pack as pack_mod
from . import pack_import
from . import systems as systems_mod
from . import widgets as widgets_mod
from .library import Library, kind_of
from .overlays import OverlayState, overlay_file, write_text_atomic
from .renderer import Renderer, Shot
from .weather import WeatherSource

log = logging.getLogger("marakey.director")
TICK = 0.05       # shortest sleep
CUE_POLL = 0.25  # how often a play-once cue is checked for its end
PREVIEW_S = 600  # an unsaved overlay-editor preview goes back to the saved look after this long
TICK_AFTER = 0.02  # the once-a-second tick runs this long after the wall-clock second turns (countdown in step with
                   # the clock overlay, which ffmpeg draws from the same clock)


def next_tick(now_mono, now_wall):
    """Monotonic time of the next tick: just after the next wall-clock second."""
    return now_mono + (1.0 - now_wall % 1.0) + TICK_AFTER


def overlays_for(cfg, layer):
    """All overlays allowed on a layer, as configured (no preset/hand switching: the director uses OverlayState)."""
    return [o for o in cfg["overlay"] if layer in o["on"]]


class Director:
    def __init__(self, cfg, runtime, config_path=None, renderer=None, state_file=None, settings_error=None,
                 sync=None, weather_get=None):
        self.cfg = cfg
        self.settings_error = settings_error   # the page's settings.toml was refused (config.toml alone is used)
        clock_mod.apply_zone(cfg["time"]["zone"])   # before any ffmpeg starts: drawtext's localtime reads TZ
        self.config_path = config_path
        self.runtime = runtime
        self.lib = Library(cfg)
        self.renderer = renderer or Renderer(cfg, runtime, on_give_up=self._gave_up)
        # ffmpeg 6.x drawtext cuts UTF-8 text from a file short by its extra bytes (fine in 8.0): pad it there
        self.ov = OverlayState(cfg, runtime, state_file, pad_utf8=getattr(self.renderer, "major", 0) == 6, sync=sync)
        self._game_id = None      # (system, rom) on the game layer last time: game-scoped text belongs to it
        self._expire_at = 0.0
        self.holiday = None       # {"name", "title", "until"} or None; checked once a minute
        self._hol_next = 0.0
        self.hol_preview = None   # {"name", "until" (monotonic)}: the Holidays card's Preview, dates untouched
        self.q = queue.Queue()
        self._ids = itertools.count(1)
        self.started = time.time()
        # layer state (only touched on the director thread)
        self.idle_scene = cfg["idle"]["scene"]
        self.idle_widget = None   # a widget as the idle screen (wins over idle_scene)
        self.rot = None           # rotation: {"items", "i", "left" (s), "since" (monotonic, None = covered/paused)}
        self.jukes = {}           # widget name -> Jukebox, for the idle layer (keeps its place across rotation turns)
        self._juke_on = None      # (Jukebox, path, kind, since, layer) of the jukebox file on screen now
        self._force = False       # show the next shot even if it equals the last (a jukebox moving to the same file)
        self._idle_from_cfg()
        self.game = None          # {"system", "rom", "how", "path", "match", "prefer_still", "fb"}
        self.pending = None       # {"system", "rom", "due"}
        self.alert = None         # {"name", "path", "until"}
        self.cue = None           # {"scene", "path", "then", "loop", "start_at", "started"}
        self.cue_waiting = None   # cue with a future start_at
        self.failed_paths = set() # shots the renderer gave up on (fall down a layer)
        # counters for /metrics
        self.lookups = {"exact": 0, "alias": 0, "pack": 0, "system_pick": 0, "system_default": 0, "default": 0,
                        "idle": 0}
        self.missing_logged = set()
        sf = state_file or cfg["state"]["file"]
        self.missing = art_mod.Missing(os.path.join(os.path.dirname(sf), "missing-art.json") if sf else None)
        # a marquee pack read in place (marakey/pack.py); titles the hook sent are kept next to the state file
        self.pack = pack_mod.Pack(cfg, os.path.join(os.path.dirname(sf), "pack-titles.json") if sf else None)
        # imports from a download link land in <pack folder>/imported/; the pack rescans after each
        self.pack_import = pack_import.Importer(cfg, on_done=self.pack.rescan)
        self.cue_late = 0.0
        self._snapshot = {}
        self.asked_game = None   # last game the API asked for (may still be queued)
        self.preview_until = None  # monotonic time an unsaved editor preview ends (None = showing the saved config)
        self._thread = threading.Thread(target=self._run, name="director", daemon=True)
        # built-in weather: its own thread; off = it sleeps and sends nothing
        self.weather = WeatherSource(cfg, self._weather_reading, get=weather_get)

    # -- called from other threads ---------------------------------------------------------------------------------

    def start(self):
        self._apply()
        self.renderer.warm([Shot(path="", kind="still", overlays=self.ov.for_shot("game", "still"))])
        self._thread.start()
        self.weather.start()

    def _weather_reading(self, oid, text, icon, forecast=None):
        """From the weather thread: same path as PUT /v1/overlay/<id>; the forecast feeds forecast overlays."""
        if forecast is not None:
            self.ov.set_forecast(forecast)
        if oid in self.ov.ovs:
            self.ov.set_text(oid, text, icon=icon)
        self.send("overlays")

    def send(self, kind, **data):
        eid = next(self._ids)
        if kind in ("select", "start"):
            self.asked_game = (data.get("system"), data.get("rom"))   # set before queueing: a score sent right
        elif kind in ("stop", "idle", "system_select"):               # after the select is never dropped
            self.asked_game = None
        self.q.put((kind, data, eid))
        return eid

    def snapshot(self):
        """Status for the API (a copy made on the director thread, so it is consistent)."""
        snap = dict(self._snapshot)
        end = snap.pop("_rot_end", None)
        rot = snap.get("layers", {}).get("idle", {}).get("rotation")
        if rot and end is not None:   # the snapshot is made when the screen changes: count the time left down now
            idle = dict(snap["layers"]["idle"], rotation=dict(rot, left_s=max(0, round(end - time.monotonic()))))
            snap["layers"] = dict(snap["layers"], idle=idle)
        snap["renderer"] = self.renderer.status()
        snap["uptime_s"] = int(time.time() - self.started)
        snap["weather"] = self.weather.status()
        return snap

    def stop(self):
        self.weather.stop()
        self.pack_import.cancel()                  # its temp file goes; a half-unpacked folder never shows
        self.q.put(("quit", {}, 0))
        self._thread.join(timeout=5)
        self.renderer.close()

    # -- director thread -------------------------------------------------------------------------------------------

    def _run(self):
        while True:
            try:
                kind, data, eid = self.q.get(timeout=self._next_wait())
            except queue.Empty:
                kind = None
            if kind == "quit":
                return
            try:
                if kind is not None:
                    self._handle(kind, data)
                if self._timers() or kind is not None:
                    self._apply()
            except Exception:  # never let one bad event stop the screen
                log.exception("director error on %s", kind)

    def _handle(self, kind, d):
        now = time.monotonic()
        if kind in ("select", "start") and d.get("title"):
            self.pack.remember(d["system"], d["rom"], d["title"])
        if kind == "select":
            self.pending = {"system": d["system"], "rom": d["rom"],
                            "due": now + self.cfg["game"]["select_delay_ms"] / 1000}
        elif kind == "system_select":   # a system picked in the frontend's carousel (rom None)
            if self.cfg["game"]["system_select"]:
                self.pending = {"system": d["system"], "rom": None, "collection": d.get("collection", False),
                                "due": now + self.cfg["game"]["select_delay_ms"] / 1000}
            else:                       # switched off on the page: the carousel shows the idle screen
                self.pending = None
                self.game = None
        elif kind == "start":
            self.pending = None
            self._set_game(d["system"], d["rom"], "start", d.get("prefer_still", False), d.get("test", False))
        elif kind == "stop":
            self.pending = None
            if self.cfg["game"]["on_stop"] == "idle":
                self.game = None
            elif self.game:
                self.game["how"] = "stopped"
        elif kind == "idle":
            self.pending = None
            self.game = None
        elif kind == "scene":
            self.idle_scene = d["name"]
            self.idle_widget, self.rot = None, None
            self.game = None if d.get("clear_game") else self.game
        elif kind == "widget":
            if d["name"] in self.cfg["widgets"]:
                self.idle_widget, self.rot = d["name"], None
        elif kind == "rotation":
            self._idle_from_cfg(keep_place=False)
        elif kind == "preview_widget":
            self.preview_until = now + PREVIEW_S
            draw, items = [], []   # its own items get ids of their own (a saved widget may have the same name)
            for o in d["w"]["draw"]:
                if o.get("_widget"):
                    o = dict(o, id="~preview~" + o["id"].rsplit("~", 1)[1])
                    items.append(o)
                draw.append(o)
            w = dict(d["w"], draw=draw)
            self.ov.set_preview_items(items)
            self._start_cue({"scene": None, "widget": d["name"], "w": w, "juke": self._juke_for(w),
                             "then": "idle", "loop": True, "start_at": None, "started": None, "preview": True})
        elif kind == "alert":
            hold = d.get("hold")
            self.alert = {"name": d["name"], "path": self.lib.alert(d["name"]),
                          "until": now + hold if hold else None}
        elif kind == "holiday_preview":   # "" = stop the preview
            self.hol_preview = {"name": d["name"], "until": now + PREVIEW_S} if d["name"] else None
            self._check_holiday(force=True)
        elif kind == "alert_clear":
            self.alert = None
        elif kind == "cue":
            cue = {"scene": d.get("scene"), "then": d.get("then", "idle"),
                   "loop": bool(d.get("loop", False)), "start_at": d.get("start_at"), "started": None}
            if d.get("widget"):
                w = self.cfg["widgets"].get(d["widget"])
                if w is None:
                    return
                cue.update(widget=d["widget"], w=w, juke=self._juke_for(w))
            else:
                cue["path"] = self.lib.scene(d["scene"])
            if cue["start_at"] and cue["start_at"] > time.time():
                self.cue_waiting = cue
            else:
                self._start_cue(cue)
        elif kind == "cue_clear":
            if self.cue and self.cue.get("preview"):
                self.preview_until = None
            self.cue = None
            self.cue_waiting = None
        elif kind == "reload":
            self.preview_until = None
            self._reload()
        elif kind == "preview":
            self.preview_until = time.monotonic() + PREVIEW_S
            self._use_cfg(d["cfg"], "overlay preview (not saved)")
        elif kind == "gave_up":
            self.failed_paths.add(d["path"])
        elif kind == "picks":   # after a reset/restore + its reload: the overlay picks that go with it
            self.ov.set_picks(d.get("preset"), d.get("hand"))
        elif kind == "overlays":
            pass  # OverlayState already changed (API thread): just re-decide the screen (a still may need a new graph)

    def _set_game(self, system, rom, how, prefer_still=False, test=False):
        still_only = self.cfg["game"]["media"] == "still"
        path, match, fb = self._lookup(system, rom, prefer_still or still_only)
        if still_only and path and kind_of(path) == "video":
            path = self._still_of(path)
        self.lookups[match] += 1
        if match not in ("exact", "alias", "pack") and not test and self.cfg.get("_own_art", True):
            self.missing.record(system, rom, match)   # (own art hidden: every game would look "missing")
        if match not in ("exact", "alias", "pack") and (system, rom) not in self.missing_logged:
            self.missing_logged.add((system, rom))
            log.info("no art for %s/%s: showing %s", system, rom, "its system's picture" if path else fb)
        self.game = {"system": system, "rom": rom, "how": how, "path": path, "match": match,
                     "prefer_still": prefer_still, "fb": fb, "test": test}

    def _set_system(self, system, collection=False):
        """the game layer shows a system: its own _default picture (or an alias's), else the generic system
        marquee (kind background + live name lines). Never listed as missing art."""
        path = None
        for s in [system] + list(self.cfg["game"]["aliases"].get(system, [])):
            path = self.lib.system_picture(s)
            if path:
                break
        self.game = {"system": system, "rom": None, "collection": collection, "how": "system", "path": path,
                     "match": "system_default" if path else "system", "prefer_still": False,
                     "fb": None if path else "system", "test": False}

    def _still_of(self, video):
        """game.media = still and the game only has a video: one frame of it (1 s in, else the first), made once
        into the runtime folder and reused. ffmpeg fails = the video itself."""
        try:
            st = os.stat(video)
        except OSError:
            return video
        key = hashlib.sha1(f"{video}|{st.st_mtime_ns}|{st.st_size}".encode()).hexdigest()[:16]
        d = os.path.join(self.runtime, "stills")
        out = os.path.join(d, key + ".jpg")
        if os.path.exists(out):
            return out
        os.makedirs(d, exist_ok=True)
        ff = self.cfg["output"]["ffmpeg"]
        for seek in (["-ss", "1"], []):
            argv = [ff, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *seek, "-i", video, "-frames:v", "1",
                    "-q:v", "3", out]
            try:
                subprocess.run(argv, capture_output=True, timeout=15)
            except (OSError, subprocess.SubprocessError) as e:
                log.warning("still from %s failed: %s", video, e)
                return video
            if os.path.exists(out) and os.path.getsize(out) > 0:
                if len(os.listdir(d)) > 500:          # keep the folder small (it's in RAM on most boxes)
                    for f in sorted(os.listdir(d), key=lambda f: os.path.getmtime(os.path.join(d, f)))[:100]:
                        os.unlink(os.path.join(d, f))
                return out
        log.warning("no still from %s: showing the video", video)
        return video

    def _lookup(self, system, rom, prefer_still=False):
        """(path, match, fb) for a game. Own art (exact/alias) -> the page's pick for the system (game.defaults,
        system or an alias) -> the system's _default picture -> game.default. fb = what to show without a path:
        system | scene:<n> | widget:<n> | idle."""
        path, match = self.lib.game(system, rom, prefer_still)
        if match in ("exact", "alias"):
            return path, match, None
        try:
            hit = self.pack.find(system, rom, prefer_still)
        except Exception:   # a broken pack folder must never stop a game marquee
            log.exception("pack lookup failed for %s/%s", system, rom)
            hit = None
        if hit:
            return hit, "pack", None
        g = self.cfg["game"]
        for s in [system] + list(g["aliases"].get(system, [])):
            if s in g["defaults"]:
                pick = g["defaults"][s]
                return None, ("idle" if pick == "idle" else "system_pick"), pick
        if match == "system_default":
            return path, match, None
        return None, ("idle" if g["default"] == "idle" else "default"), g["default"]

    def _start_cue(self, cue):
        if cue["start_at"]:
            self.cue_late = max(0.0, time.time() - cue["start_at"])
            if self.cue_late > 0.5:
                log.info("cue %s started %.2f s late", cue["scene"], self.cue_late)
        cue["started"] = time.monotonic()
        self.cue = cue
        self.cue_waiting = None

    def _next_wait(self):
        """Seconds until the next timer can fire, so the thread sleeps instead of ticking 20 times a second.
        Events (API, signals) wake it at once through the queue."""
        now = time.monotonic()
        due = [self._expire_at]
        if self.pending:
            due.append(self.pending["due"])
        if self.preview_until:
            due.append(self.preview_until)
        if self.alert and self.alert["until"]:
            due.append(self.alert["until"])
        if self.cue_waiting:
            due.append(now + self.cue_waiting["start_at"] - time.time())
        if self.cue and not self.cue["loop"]:
            due.append(now + CUE_POLL)   # a play-once cue: watch for its end
        if self.rot and self.rot["since"] is not None:
            due.append(self.rot["since"] + self.rot["left"])
        if self._juke_on:
            juke, _, kind, since, _ = self._juke_on
            due.append(since + juke.w["still_s"] if kind == "still" else now + CUE_POLL)
        return min(max(min(due) - now, TICK), 1.0)

    def _check_holiday(self, force=False):
        """Today's holiday (the box's local date) -> self.lib.holiday, so scenes find their @<holiday> files.
        True when it changed."""
        now = time.monotonic()
        if not force and now < self._hol_next:
            return False
        self._hol_next = now + 60
        p = self.hol_preview
        if p and now >= p["until"]:
            self.hol_preview = p = None
        if p:
            self._hol_next = min(self._hol_next, p["until"])
        if p:
            h = {"name": p["name"], "title": holidays_mod.title(p["name"], self.cfg["holidays"]), "until": None, "preview": True}
        else:
            try:
                h = holidays_mod.current(self.cfg["holidays"])
            except ValueError:
                h = None
        old = self.lib.holiday
        self.holiday = h
        self.lib.holiday = h["name"] if h else None
        if self.lib.holiday != old and not force:
            log.info("holiday: %s", h["title"] + " until " + h["until"] if h else "none")
        if self.lib.holiday != old:
            # a cue picked its file when it started: swap a running/waiting scene cue (and an alert) to
            # the new holiday's file, or a preview only shows at the next cue (a cabinet's screensaver re-cues each minute)
            for c in (self.cue, self.cue_waiting):
                if c and "w" not in c and c.get("scene"):
                    c["path"] = self.lib.scene(c["scene"]) or c.get("path")
            if self.alert:
                self.alert["path"] = self.lib.alert(self.alert["name"]) or self.alert["path"]
        return self.lib.holiday != old

    def _timers(self):
        """Fire due timers. True if anything changed (then the screen is re-decided)."""
        now = time.monotonic()
        changed = self._check_holiday()
        if now >= self._expire_at:   # countdowns, clock sync, stale fed text (max_age): files only, unless a
            self._expire_at = next_tick(now, time.time())   # countdown appears/goes (a still's graph changes)
            alerts, redecide = self.ov.tick()
            changed |= redecide
            for name, hold in alerts:
                path = self.lib.alert(name)
                if path:
                    self.alert = {"name": name, "path": path, "until": now + hold if hold else None}
                    changed = True
                else:
                    log.warning("countdown end alert %r: no such file in alerts/", name)
        if self.preview_until and now >= self.preview_until:
            log.info("preview not saved in %d min: back to the saved look", PREVIEW_S // 60)
            self.preview_until = None
            if self.cue and self.cue.get("preview"):
                self.cue = None
            self._reload()
            changed = True
        if self.pending and now >= self.pending["due"]:
            p, self.pending = self.pending, None
            if p["rom"] is None:
                self._set_system(p["system"], p.get("collection", False))
            else:
                self._set_game(p["system"], p["rom"], "select")
            changed = True
        if self.alert and self.alert["until"] and now >= self.alert["until"]:
            self.alert = None
            changed = True
        if self.cue_waiting and time.time() >= self.cue_waiting["start_at"]:
            self._start_cue(self.cue_waiting)
            changed = True
        cue_file = self._cue_once_file()
        if cue_file:
            st = self.renderer.status()
            showing = st["showing"]
            if st["done"] and showing and showing["file"] == cue_file and showing["layer"] == "cue":
                self.cue = None
                changed = True
        if self.rot and self.rot["since"] is not None and now >= self.rot["since"] + self.rot["left"]:
            r = self.rot
            r["i"] = self._rot_next(r["i"] + 1)
            r["left"], r["since"] = r["items"][r["i"]]["s"], now
            changed = True
        changed |= self._juke_step(now)
        return changed

    def _cue_once_file(self):
        """The video file whose end ends a play-once cue (then = idle), or None."""
        c = self.cue
        if not c or c["loop"] or c["then"] != "idle":
            return None
        if "w" not in c:
            return c["path"] if c["path"] and kind_of(c["path"]) == "video" else None
        if c["juke"] is not None and not c["juke"].single:
            return None   # a list: the jukebox step ends it after the last file
        path, kind = widgets_mod.shot_parts(self.cfg, c["w"], self.lib, self.runtime, c["juke"])
        return path if kind == "video" else None

    def _juke_step(self, now):
        """The jukebox file on screen is over (a video played once, a picture after still_s): next one."""
        if not self._juke_on:
            return False
        juke, path, kind, since, layer = self._juke_on
        if kind == "still":
            if now < since + juke.w["still_s"]:
                return False
        else:
            st = self.renderer.status()
            showing = st["showing"]
            if not (st["done"] and showing and showing["file"] == path and showing["layer"] == layer):
                return False
        if layer == "cue" and self.cue and not self.cue["loop"] and juke.i == len(juke.order) - 1:
            if self.cue["then"] == "idle":
                self.cue = None       # one pass of a play-once cue list is done
            else:
                self._juke_on = None  # then = hold: the last file stays
                return False
        else:
            juke.advance()
            self._force = juke.current() == path
        self._juke_on = None
        return True

    def _juke_for(self, w):
        return widgets_mod.Jukebox(w, self.lib) if (w["scene"] or w["scenes"]) and not w["color"] else None

    def _idle_from_cfg(self, keep_place=True):
        """The idle layer as configured: rotation > widget > scene. keep_place: an unchanged rotation keeps its turn
        (a settings save or an overlay preview reloads the config)."""
        idle = self.cfg["idle"]
        self.idle_scene = idle["scene"]
        self.idle_widget = idle["widget"] or None
        items = idle["rotation"]
        if not items:
            self.rot = None
        elif not (keep_place and self.rot and self.rot["items"] == items):
            self.rot = {"items": items, "i": 0, "left": items[0]["s"], "since": None}
            first = self._rot_next(0)
            self.rot.update(i=first, left=items[first]["s"])
        self.jukes = {}
        self._juke_on = None

    def _rot_ok(self, item):
        """Can this rotation turn show something? A missing scene, an unknown widget, a widget whose background scene
        is missing, or a weather widget (forecast items) while the built-in weather is off are skipped, so a stock
        rotation still runs on a box without the default art download or without weather."""
        if item.get("scene"):
            try:
                return bool(self.lib.scene(item["scene"]))
            except ValueError:
                return False
        w = self.cfg["widgets"].get(item.get("widget"))
        if w is None:
            return False
        if w["scene"]:
            try:
                if not self.lib.scene(w["scene"]):
                    return False
            except ValueError:
                return False
        return not (any(isinstance(i, dict) and i.get("forecast") for i in w["items"])
                    and not self.cfg["weather"]["provider"])

    def _rot_next(self, start):
        """The first turn from start on (wrapping) that can show something; start itself when none can."""
        items = self.rot["items"]
        for k in range(len(items)):
            i = (start + k) % len(items)
            if self._rot_ok(items[i]):
                return i
        return start % len(items)

    def _idle_item(self):
        """(scene, widget name) the idle layer shows now."""
        if self.rot:
            it = self.rot["items"][self.rot["i"]]
            return it.get("scene"), it.get("widget")
        if self.idle_widget:
            return None, self.idle_widget
        return self.idle_scene, None

    def _widget_shot(self, layer, name, w, juke, loop):
        """A Shot for a widget (None = nothing showable: fall down a layer)."""
        path, kind = widgets_mod.shot_parts(self.cfg, w, self.lib, self.runtime, juke)
        if not path or path in self.failed_paths:
            return None
        many = juke is not None and not juke.single
        label = f"widget {name}" + (f" {juke.i + 1}/{len(juke.order)}" if many else "")
        return Shot(path=path, kind=kind, loop=loop and not many, layer=layer, label=label,
                    overlays=self.ov.for_widget(w, kind))

    def _game_where(self):
        """The game layer's overlay place: a system's art standing in for the game = "system", else "game"."""
        return "game" if self.game and self.game.get("match") in ("exact", "alias") else "system"

    def _system_overlays(self, system):
        """The generic system marquee's two lines (name; maker · year), drawn live over its background."""
        info = systems_mod.info(system)
        W, H = self.cfg["panel"]["width"], self.cfg["panel"]["height"]
        out = []
        for part, text, size, y, color in (("name", info["name"], 0.28, "h*0.24", "#FFF6E4"),
                                           ("sub", info["sub"], 0.11, "h*0.64", "#F4DEAA")):
            if not text:
                continue
            # DejaVu Sans Bold is ~0.62 em per character: long names shrink to stay in the right 60 % of the panel
            px = min(H * size, W * 0.6 / max(1, 0.62 * len(text)))
            ov = config_mod._overlay({"id": "sysmarquee", "text": text, "x": "w*0.615-tw/2", "y": y,
                                      "size": max(8, int(px)), "color": color, "shadow": "#140A28@0.70",
                                      "font": "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"}, 0)
            fid = f"~sys~{system}~{part}"
            ov["id"] = ov["file_id"] = fid
            path = overlay_file(self.runtime, fid)
            try:
                with open(path, encoding="utf-8") as f:
                    same = f.read() == self.ov.file_text(text)
            except OSError:
                same = False
            if not same:
                write_text_atomic(path, self.ov.file_text(text))
            out.append(ov)
        return out, info["kind"]

    def _fallback_shot(self, g):
        """The game layer for a game with no art: generic system marquee, a scene or a widget (None = idle)."""
        fb = g.get("fb") or "idle"
        if fb == "system":
            ovs, kind = self._system_overlays(g["system"])
            if g.get("collection"):      # one the user made in the frontend: the collection picture
                kind = "collection"
            p = self.lib.system_background(kind, g["system"])
            if not p or p in self.failed_paths:
                w = {"color": "#3B2470", "gradient": "#1E6F7A", "direction": "horizontal"}
                p = widgets_mod.background_file(self.cfg, w, self.runtime)
            return Shot(path=p, kind=kind_of(p), loop=True, layer="game", label=f"system marquee {g['system']}",
                        overlays=self.ov.for_shot("system", kind_of(p)) + ovs)
        if fb.startswith("scene:"):
            try:
                p = self.lib.scene(fb[6:])
            except ValueError:
                p = None
            if p and p not in self.failed_paths:
                return Shot(path=p, kind=kind_of(p), loop=True, layer="game", label=f"default {fb}",
                            overlays=self.ov.for_shot("system", kind_of(p)))
            return None
        if fb.startswith("widget:") and fb[7:] in self.cfg["widgets"]:
            name = fb[7:]
            key = "~game~" + name
            if key not in self.jukes:
                self.jukes[key] = self._juke_for(self.cfg["widgets"][name])
            return self._widget_shot("game", name, self.cfg["widgets"][name], self.jukes[key], True)
        return None

    def _shot(self):
        """Top layer that has something showable."""
        cfg = self.cfg
        if self.alert and self.alert["path"] and self.alert["path"] not in self.failed_paths:
            p = self.alert["path"]
            return "alert", Shot(path=p, kind=kind_of(p), loop=True, layer="alert", label=f"alert {self.alert['name']}",
                                 overlays=self.ov.for_shot("alert", kind_of(p)))
        if self.cue and "w" in self.cue:
            shot = self._widget_shot("cue", self.cue["widget"], self.cue["w"], self.cue["juke"], self.cue["loop"])
            if shot:
                return "cue", shot
        elif self.cue and self.cue["path"] and self.cue["path"] not in self.failed_paths:
            p = self.cue["path"]
            return "cue", Shot(path=p, kind=kind_of(p), loop=self.cue["loop"], layer="cue",
                               label=f"cue {self.cue['scene']}", overlays=self.ov.for_shot("cue", kind_of(p)))
        if self.game and not self.game["path"] and self.game.get("fb"):
            shot = self._fallback_shot(self.game)
            if shot:
                return "game", shot
        if self.game and self.game["path"] and self.game["path"] not in self.failed_paths:
            p = self.game["path"]
            return "game", Shot(path=p, kind=kind_of(p), loop=cfg["game"]["video_loop"], layer="game",
                                label=(f"system {self.game['system']}" if self.game["rom"] is None
                                       else f"game {self.game['system']}/{self.game['rom']}"),
                                overlays=self.ov.for_shot(self._game_where(), kind_of(p)))
        scene, wname = self._idle_item()
        if wname and wname in cfg["widgets"]:
            w = cfg["widgets"][wname]
            if wname not in self.jukes:
                self.jukes[wname] = self._juke_for(w)
            shot = self._widget_shot("idle", wname, w, self.jukes[wname], True)
            if shot:
                return "idle", shot
            scene = self.idle_scene      # nothing showable in the widget: the idle scene, then the card
        try:
            p = self.lib.scene(scene)
        except ValueError:
            p = None
        if not p and scene != self.idle_scene:   # a rotation turn whose scene is gone: the idle scene
            scene = self.idle_scene
            try:
                p = self.lib.scene(scene)
            except ValueError:
                p = None
        if p and p not in self.failed_paths:
            return "idle", Shot(path=p, kind=kind_of(p), loop=True, layer="idle", label=f"scene {scene}",
                                overlays=self.ov.for_shot("idle", kind_of(p)))
        return "idle", Shot(path=None, layer="idle", label="fallback card", overlays=self.ov.for_shot("idle", "still"))

    def _apply(self):
        game_id = (self.game["system"], self.game["rom"]) if self.game else None
        if game_id != self._game_id:
            self._game_id = game_id
            self.ov.set_game(game_id)   # a high score belongs to the game it was read for (and shows only there)
        layer, shot = self._shot()
        self.renderer.show(shot, force=self._force)
        self._force = False
        now = time.monotonic()
        juke = self._visible_juke(layer)
        if juke is None:
            self._juke_on = None
        elif not (self._juke_on and self._juke_on[0] is juke and self._juke_on[1] == shot.path):
            self._juke_on = (juke, shot.path, shot.kind, now, layer)
        if self.rot:   # the rotation's clock runs only while the idle layer is on screen
            r = self.rot
            if layer == "idle" and r["since"] is None:
                r["since"] = now
            elif layer != "idle" and r["since"] is not None:
                r["left"], r["since"] = max(5.0, r["left"] - (now - r["since"])), None
        scene, wname = self._idle_item()
        self._snapshot = {
            "layer": layer,
            "holiday": self.holiday,   # {"name", "title", "until"} or None (+ "preview": true)
            "holiday_preview": None if not self.hol_preview else {
                "name": self.hol_preview["name"], "left_s": max(0, round(self.hol_preview["until"] - time.monotonic()))},
            "where": self._game_where() if layer == "game" else layer,   # what overlays' `on` is matched against
            "layers": {
                "alert": None if not self.alert else {"name": self.alert["name"], "found": bool(self.alert["path"])},
                "cue": None if not self.cue else {"scene": self.cue["scene"], "widget": self.cue.get("widget"),
                                                  "then": self.cue["then"], "loop": self.cue["loop"],
                                                  "preview": bool(self.cue.get("preview")),
                                                  "jukebox": self.cue["juke"].status()
                                                  if self.cue.get("juke") and not self.cue["juke"].single else None},
                "game": None if not self.game else {**{k: self.game[k] for k in ("system", "rom", "how", "match")},
                                                        "shows": self.game.get("fb")},
                "idle": {"scene": scene, "widget": wname,
                         "jukebox": self.jukes[wname].status() if wname and self.jukes.get(wname)
                         and not self.jukes[wname].single else None,
                         "rotation": None if not self.rot else {
                             "i": self.rot["i"], "of": len(self.rot["items"]), "item": self.rot["items"][self.rot["i"]],
                             "left_s": round(self.rot["left"] - (now - self.rot["since"] if self.rot["since"] else 0)),
                             "paused": self.rot["since"] is None}},
            },
            "cue_waiting": None if not self.cue_waiting else {"scene": self.cue_waiting["scene"] or
                                                              f"widget {self.cue_waiting.get('widget')}",
                                                              "start_at": self.cue_waiting["start_at"]},
            "preview": self.preview_until is not None,
            "pending_select": None if not self.pending else {"system": self.pending["system"],
                                                             "rom": self.pending["rom"]},
            "_rot_end": self.rot["since"] + self.rot["left"] if self.rot and self.rot["since"] is not None else None,
            "overlays": {"preset": self.ov.preset,
                         "on_screen": [o["id"] for o in shot.overlays if self.ov.switched_on(o["id"])]},
        }

    def _visible_juke(self, layer):
        """The jukebox behind the shot on screen, if it plays a list (None for one file or no list)."""
        juke = None
        if layer == "cue" and self.cue:
            juke = self.cue.get("juke")
        elif layer == "idle":
            _, wname = self._idle_item()
            juke = self.jukes.get(wname) if wname else None
        return juke if juke is not None and not juke.single else None

    def _gave_up(self, shot):
        # renderer thread: hand it to the director thread
        log.error("giving up on %s", shot.label or shot.path)
        self.send("gave_up", path=shot.path)

    def _reload(self):
        try:
            cfg = config_mod.load(self.config_path)
        except (config_mod.ConfigError, OSError) as e:
            log.error("reload refused, keeping the old config: %s", e)
            if isinstance(e, config_mod.SettingsError):
                self.settings_error = str(e)
            return
        self.settings_error = None
        self._use_cfg(cfg, "config reloaded")

    def _use_cfg(self, cfg, why):
        self.cfg = cfg
        clock_mod.apply_zone(cfg["time"]["zone"])   # the forced show below restarts ffmpeg with the new TZ
        self.lib = Library(cfg)
        self.pack.configure(cfg)
        self.pack_import.configure(cfg)
        self._check_holiday(force=True)
        self.renderer.cfg = cfg
        self.renderer.reset_standbys()
        self.ov.reconfigure(cfg)
        self.weather.reconfigure(cfg)
        self._idle_from_cfg()
        if self.cue and "w" in self.cue and not self.cue.get("preview"):   # a widget cue: its new version
            w = cfg["widgets"].get(self.cue["widget"])
            if w is None:
                self.cue = None
            else:
                self.cue.update(w=w, juke=self._juke_for(w))
        self.failed_paths.clear()
        if self.game and self.game["rom"] is None:
            self._set_system(self.game["system"], self.game.get("collection", False))
        elif self.game:
            self._set_game(self.game["system"], self.game["rom"], self.game["how"], self.game["prefer_still"],
                           self.game.get("test", False))
        log.info(why)
        layer, shot = self._shot()
        self.renderer.show(shot, force=True)
        self.renderer.warm([Shot(path="", kind="still", overlays=self.ov.for_shot("game", "still"))])
