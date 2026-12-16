"""HTTP API v1 + Pixelcade-compatible routes. Spec: docs/API.md.

Thin: parse, validate, hand an event to the Director, answer 202 at once. Never touches ffmpeg (except the screenshot).
"""

import hmac
import json
import logging
import math
import os
import subprocess
import threading
import time
import tomllib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from . import __version__
from . import art as art_mod
from . import clock as clock_mod
from . import config as config_mod
from . import designs as designs_mod
from . import snapshots
from . import setup as setup_mod
from . import systems as systems_mod
from . import holidays as holidays_mod
from . import pack as pack_mod
from . import pack_import
from . import web
from . import widgets as widgets_mod
from .config import ICON_NAME
from .library import BadName, check_name
from .renderer import panel_problem

log = logging.getLogger("marakey.api")
MAX_BODY = 16 * 1024
MAX_TEXT = 200
# readable by anyone on the LAN (the page's view); everything else is a change and needs the token or a login
PUBLIC_GET = {"/v1/status", "/metrics", "/v1/screenshot.jpg", "/v1/scene-still.jpg", "/v1/scenes", "/v1/library", "/v1/library/games",
              "/v1/overlays", "/v1/system", "/v1/log", "/v1/session", "/v1/settings", "/v1/fonts",
              "/v1/overlays/editor", "/v1/time", "/v1/time/sample", "/v1/time/zones", "/v1/countdowns",
              "/v1/art", "/v1/art/missing", "/v1/widgets", "/v1/widgets/designs", "/v1/setup",
              "/v1/settings/snapshots", "/v1/holidays", "/v1/pack", "/v1/pack/search", "/v1/pack/thumb.jpg"}
# what a cabinet's hooks call: the setup page shows when the marquee last heard from one (not the page's own buttons)
HOOK_PATHS = ("/v1/game/select", "/v1/game/start", "/v1/game/stop", "/v1/system/select", "/v1/idle", "/v1/cue")
# like settings + art: the page's login or the token even when no token is set (open LAN hooks never need these): an
# import downloads from the internet onto the box's disk
STRICT_PATHS = ("/v1/pack/import", "/v1/pack/imported")
UPLOAD_PATH = "/v1/art/upload"   # the body is the file itself, streamed to disk (not parsed)
DRAIN_MAX = 8 << 20              # a refused upload up to this size is read + dropped, so the client sees the answer


class _Body:
    """The request body as a stream that counts what was read (an upload refused early gets drained)."""

    def __init__(self, f, length):
        self.f, self.left = f, length

    def read(self, n):
        chunk = self.f.read(min(n, self.left)) if self.left > 0 else b""
        self.left -= len(chunk)
        return chunk

    def drain(self):
        if 0 < self.left <= DRAIN_MAX:
            while self.read(1 << 16):
                pass
PAGE_HEADER = "X-Mara-Key"    # the page sends it on changes: a form on another site can't (CSRF), cookie is SameSite
SHOT_MIN_AGE = 1.0            # screenshots: one ffmpeg grab at a time, reused for this long (many open pages = 1 grab)


class ApiError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status, self.msg = status, msg


def _bool(v):
    if isinstance(v, bool):
        return v
    return str(v).lower() in ("1", "true", "yes", "on")


def _name(params, key, required=True):
    v = params.get(key)
    if v is None or v == "":
        if required:
            raise ApiError(400, f"missing {key}")
        return None
    try:
        return check_name(str(v))
    except BadName as e:
        raise ApiError(400, f"bad {key}: {e}")


def pack_mod_defaults():
    return config_mod.DEFAULTS["pack"]


def _title(params):
    """A game's title from the hook (optional): plain text, one line, MAX_TEXT long at most."""
    t = params.get("title")
    if t is None:
        return None
    t = " ".join("".join(c for c in str(t) if c.isprintable()).split())
    return t[:MAX_TEXT] or None


class App:
    """Route table + handlers; shared by the native and the compat server."""

    def __init__(self, director, reload_cb=None, sysinfo=None, sessions=None, ring=None):
        self.d = director
        self.reload_cb = reload_cb
        self._501_logged = set()
        self.sysinfo = sysinfo or web.SysInfo()
        self.sessions = sessions or web.Sessions()
        self.ring = ring if ring is not None else web.RING
        self._shot_lock = threading.Lock()
        self._stills = {}         # (scene path, mtime) -> jpg: the widget editor's backgrounds
        self._shot = (0.0, b"")      # (monotonic time, jpeg)
        self.uploads = art_mod.Uploads()
        self.cabinet = None          # {"at", "from", "what"}: the last hook call from a cabinet
        self._setup_lock = threading.Lock()

    @property
    def cfg(self):
        return self.d.cfg

    # -- dispatch ---------------------------------------------------------------------------------------------------

    def handle(self, method, path, params, headers, client=""):
        """Return (status, content_type, body_bytes) or (status, content_type, body_bytes, extra_headers)."""
        web_on = self.cfg["web"]["enabled"]
        if headers.get(PAGE_HEADER) != "page" and (path in HOOK_PATHS or path.startswith(("/arcade/", "/v2/"))):
            what = path if not params.get("rom") else f"{path} {params.get('system', '')}/{params.get('rom')}"
            self.cabinet = {"at": time.time(), "from": client, "what": f"{method} {what}"}
        if web_on and path.startswith("/setup"):
            return self._setup_files(method, path, headers)
        if web_on and (method, path) == ("GET", "/v1/setup"):
            return self._setup_status(headers)
        if web_on and method == "GET" and (path == "/" or path.startswith("/ui/")):
            f = web.page_file("index.html" if path == "/" else path[4:])
            if f is None:
                raise ApiError(404, "no such page file")
            return 200, f[0], f[1]
        if web_on and path in ("/v1/login", "/v1/logout", "/v1/session", "/v1/settings") \
                or path.startswith("/v1/settings/"):
            if not web_on:
                raise ApiError(404, "web page is off (web.enabled)")
            return self._web(method, path, params, headers, client)
        if path == "/v1/art" or path.startswith("/v1/art/"):
            if method != "GET" and not self._strict_ok(method, headers):
                raise ApiError(401, "log in on the page (or send the api token) to change art")
            if method == "GET" and not web_on and not self._auth_ok(method, headers):
                raise ApiError(401, "token missing or wrong")
            return self._art(method, path, params)
        if path in STRICT_PATHS and not self._strict_ok(method, headers):
            raise ApiError(401, "log in on the page (or send the api token) to import marquees")
        if path.startswith("/v1/") or path == "/metrics":
            public = method == "GET" and (path in PUBLIC_GET if web_on else path in ("/v1/status", "/metrics"))
            if not public and not self._auth_ok(method, headers):
                raise ApiError(401, "token missing or wrong (or log in on the page)")
            return self._native(method, path, params)
        if self.cfg["compat"]["enabled"]:
            return self._compat(method, path, params)
        raise ApiError(404, "unknown route")

    def _token_ok(self, headers):
        token = self.cfg["api"]["token"]
        got = headers.get("Authorization", "")
        return bool(token) and hmac.compare_digest(got.encode(), f"Bearer {token}".encode())

    def _session_ok(self, method, headers):
        """A logged-in page. Changes also need the page's header (a cross-site form can't send it)."""
        if not self.cfg["web"]["enabled"] or not self.sessions.valid(web.cookie_token(headers)):
            return False
        return method == "GET" or headers.get(PAGE_HEADER) == "page"

    def _auth_ok(self, method, headers):
        if not self.cfg["api"]["token"]:
            return True   # no token = open LAN API, as before (the cabinet's hooks); the page itself asks for a login
        return self._token_ok(headers) or self._session_ok(method, headers)

    def _strict_ok(self, method, headers):
        """Settings: the token or a login, never just 'no token set' (no password + no token = read-only page)."""
        return self._token_ok(headers) or self._session_ok(method, headers)

    # -- web page: login, settings ----------------------------------------------------------------------------------

    def _password(self):
        return web.read_password(self.cfg["web"]["password_file"])

    def _web(self, method, path, p, headers, client):
        route = (method, path)
        if route == ("GET", "/v1/session"):
            return self._json({"password_set": self._password() is not None,
                               "logged_in": self._session_ok("GET", headers),
                               "token_set": bool(self.cfg["api"]["token"]),
                               "set_hint": "sudo python3 -m marakey --set-password (in /opt/mara-key)"})
        if route == ("POST", "/v1/login"):
            stored = self._password()
            if stored is None:
                raise ApiError(409, "no password set: the page is read-only. Set one on the box with: "
                                    "cd /opt/mara-key && sudo python3 -m marakey --set-password")
            if self.sessions.blocked(client):
                raise ApiError(429, "too many wrong passwords: wait 5 minutes")
            if not web.CHECKS.acquire(timeout=2):
                raise ApiError(429, "busy checking other logins: try again in a moment")
            try:
                ok = web.check_password(str(p.get("password", ""))[:1024], stored)
            finally:
                web.CHECKS.release()
            if not ok:
                self.sessions.failed(client)
                log.info("wrong page password from %s", client)
                time.sleep(0.5)
                raise ApiError(401, "wrong password")
            self.sessions.cleared(client)
            hours = self.cfg["web"]["session_hours"]
            tok = self.sessions.new(hours)
            log.info("page login from %s", client)
            cookie = f"{web.COOKIE}={tok}; Path=/; HttpOnly; SameSite=Strict; Max-Age={int(hours * 3600)}"
            return 200, "application/json", b'{"ok": true}', [("Set-Cookie", cookie)]
        if route == ("POST", "/v1/logout"):
            self.sessions.drop(web.cookie_token(headers))
            return 200, "application/json", b'{"ok": true}', [("Set-Cookie", f"{web.COOKIE}=; Path=/; Max-Age=0")]
        if route == ("GET", "/v1/settings"):
            return self._json({"file": self.cfg["web"]["settings"], "settings": self.cfg.get("_settings", {}),
                               "error": getattr(self.d, "settings_error", None)})
        if route == ("GET", "/v1/settings/forms"):
            return self._json(self._forms())
        if route == ("GET", "/v1/settings/snapshots"):
            return self._json({"defaults_mode": bool(self.cfg.get("_defaults_mode")),
                               "own_art": bool(self.cfg.get("_own_art", True)),
                               "keep": list(config_mod.DEFAULTS_KEEP) + ["game.aliases"],
                               "snapshots": snapshots.listing(self.cfg)})
        if not self._strict_ok(method, headers):
            raise ApiError(401, "log in on the page (or send the api token) to change settings")
        if route == ("POST", "/v1/settings/cabinet"):
            return self._setup_remote(p, headers)
        if route == ("PUT", "/v1/settings/overlays"):
            edits = self._edits(p)
            return self._save_settings({"overlays": edits}, replace=True)
        if route == ("PUT", "/v1/settings/holidays"):   # the whole table from the Holidays card
            change = {"on": _bool(p.get("on", True)), "skip": p.get("skip") or [], "dates": p.get("dates") or {},
                      "custom": p.get("custom") or {}}
            if not isinstance(change["skip"], list) or not isinstance(change["dates"], dict):
                raise ApiError(400, "skip = a list of names, dates = {name: \"MM-DD..MM-DD\"}")
            try:
                holidays_mod.check(change)
            except ValueError as e:
                raise ApiError(400, str(e))
            if not change["custom"]:
                del change["custom"]
            if change == {"on": True, "skip": [], "dates": {}}:
                change = {}                              # all default: nothing in settings.toml
            return self._save_settings({"holidays": change}, replace=True)
        if route == ("PUT", "/v1/settings/pack"):   # the Marquee pack card: the whole table (folder: config.toml)
            change = {"on": _bool(p.get("on", False)), "systems": p.get("systems") or [],
                      "min_score": p.get("min_score", pack_mod_defaults()["min_score"]), "matches": p.get("matches") or {}}
            try:
                pack_mod.check(change)
            except ValueError as e:
                raise ApiError(400, str(e))
            dflt = pack_mod_defaults()
            change = {k: v for k, v in change.items() if v != dflt[k]}   # only what differs from the default
            return self._save_settings({"pack": change}, replace=True)
        if route == ("PUT", "/v1/settings/time"):
            change = {}
            for k in ("zone", "hide_unsynced", "unsynced_text"):
                if k in p:
                    change[k] = _bool(p[k]) if k == "hide_unsynced" else str(p[k])
            if not change:
                raise ApiError(400, "send zone, hide_unsynced and/or unsynced_text")
            return self._save_settings({"time": change})
        if method == "PUT" and path.startswith("/v1/settings/form/"):
            sec = path[len("/v1/settings/form/"):]
            if sec not in config_mod.PAGE_FORMS:
                raise ApiError(404, f"no settings form {sec!r}")
            return self._save_form(sec, p)
        if route == ("PUT", "/v1/settings/idle"):
            return self._save_idle(p)
        if path.startswith("/v1/settings/widgets/") and method in ("PUT", "DELETE"):
            return self._save_widget(method, path[len("/v1/settings/widgets/"):], p)
        if route == ("DELETE", "/v1/settings"):
            try:
                snap = snapshots.drop(self.cfg, self.d.ov.picks())
            except OSError as e:
                raise ApiError(500, f"can't reset the page settings: {e}")
            log.info("page settings reset (snapshot %s)", snap)
            return self._accepted(self.d.send("reload"), snapshot=snap)
        if route == ("POST", "/v1/settings/reset-defaults"):
            own_art = _bool(p.get("own_art", True))
            try:
                config_mod.load(self.d.config_path, settings={"base": {"defaults": True, "own_art": own_art}})
            except config_mod.ConfigError as e:
                raise ApiError(409, f"can't switch to the defaults: {e}")
            try:
                snap = snapshots.reset(self.cfg, self.d.ov.picks(), own_art)
            except OSError as e:
                raise ApiError(500, f"can't reset: {e}")
            log.info("reset to defaults (snapshot %s)", snap)
            eid = self.d.send("reload")
            self.d.send("picks")             # the stock preset (the first one), nothing shown/hidden by hand
            return self._accepted(eid, snapshot=snap)
        if route == ("POST", "/v1/settings/restore"):
            name = str(p.get("name") or "")
            try:
                raw, table = snapshots.read(self.cfg, name)
                config_mod.load(self.d.config_path, settings=table)   # refuses one that doesn't fit config.toml now
            except ValueError as e:   # ConfigError is a ValueError too
                raise ApiError(409 if isinstance(e, config_mod.ConfigError) else 400, f"can't restore: {e}")
            try:
                snap = snapshots.restore(self.cfg, name, raw, self.d.ov.picks())
            except OSError as e:
                raise ApiError(500, f"can't restore: {e}")
            log.info("settings restored from %s (snapshot of before: %s)", name, snap)
            eid = self.d.send("reload")
            picks = snapshots.picks_of(raw)
            self.d.send("picks", preset=(picks or {}).get("preset"), hand=(picks or {}).get("hand"))   # none: stock
            return self._accepted(eid, snapshot=snap)
        raise ApiError(404, "unknown route")

    def _save_idle(self, p):
        """The idle screen, saved: {scene} or {widget} or {rotation: [{scene|widget, s}, ...]}. Exactly one; the
        other two are cleared, so what you pick is what plays."""
        given = [k for k in ("scene", "widget", "rotation") if p.get(k) not in (None, "", [])]
        if len(given) != 1:
            raise ApiError(400, "send one of scene, widget or rotation")
        try:   # the saved files, not the live config: a widget saved a moment ago may not be reloaded yet; and a
            # broken settings.toml is never overwritten (fix it or Reset), even though idle is replaced whole
            saved = config_mod.load(settings=config_mod.read_settings(self.cfg["web"]["settings"]),
                                    **({"path": self.d.config_path} if self.d.config_path else {"text": ""}))
        except config_mod.ConfigError as e:
            raise ApiError(400, f"refused: {e} (fix the file or use Reset)")
        idle = {"scene": self.cfg["idle"]["scene"], "widget": "", "rotation": []}
        if given == ["scene"]:
            name = _name(p, "scene")
            if not self.d.lib.scene(name):
                raise ApiError(409, f"no scene {name!r} in scenes/")
            idle["scene"] = name
        elif given == ["widget"]:
            name = str(p["widget"])
            if name not in saved["widgets"]:
                raise ApiError(409, f"no widget {name!r}")
            idle["widget"] = name
        else:
            rot = p["rotation"]
            if not isinstance(rot, list):
                raise ApiError(400, "rotation must be a list of {scene or widget, s}")
            for i, it in enumerate(rot, 1):
                if isinstance(it, dict) and it.get("scene") and not self.d.lib.scene(_name(it, "scene")):
                    raise ApiError(409, f"rotation item {i}: no scene {it['scene']!r} in scenes/")
            idle["rotation"] = rot
        try:   # write only what differs from config.toml (an empty widget/rotation only to switch config.toml's off)
            base = config_mod.load(self.d.config_path, settings=False)["idle"] if self.d.config_path else {}
        except config_mod.ConfigError:
            base = {}
        keep = {k: v for k, v in idle.items() if v or base.get(k)}
        if given != ["scene"] and keep.get("scene") == base.get("scene", keep.get("scene")):
            keep.pop("scene", None)
        return self._save_settings({"idle": keep}, replace=True)

    def _widget_raw(self, p):
        w = p.get("widget", p)
        if not isinstance(w, dict):
            raise ApiError(400, "send the widget as a table: {color | scene | scenes, overlays, place, ...}")
        return {k: v for k, v in w.items() if k not in ("name", "source", "background", "draw")}

    def _save_widget(self, method, name, p):
        """PUT: the widget into settings.toml (replaces a config.toml widget of the same name); DELETE: the page's
        copy goes (a config.toml widget of that name comes back). Checked as a whole config before it is written."""
        if not config_mod.WIDGET_NAME.fullmatch(name or ""):
            raise ApiError(400, "widget name: lower-case letters, digits, - and _ (up to 32)")
        try:
            current = config_mod.read_settings(self.cfg["web"]["settings"])
        except config_mod.ConfigError as e:
            raise ApiError(400, f"refused: {e} (fix the file or use Reset)")
        page = dict(current.get("widgets") or {})
        if method == "DELETE":
            if name not in page:
                raise ApiError(404, f"no page widget {name!r} (config.toml widgets are changed there)")
            del page[name]
        else:
            page[name] = self._widget_raw(p)
        return self._save_settings({"widgets": page}, replace=True)

    def _widgets(self):
        page = (self.cfg.get("_settings") or {}).get("widgets") or {}
        out = [widgets_mod.summary(n, w, "page" if n in page else "config.toml")
               for n, w in self.cfg["widgets"].items()]
        ovs = [{"id": o["id"], "kind": config_mod.kind_of(o), "pos": o["pos"], "size": o["size"], "color": o["color"]}
               for o in self.cfg["overlay"] if o["scope"] != "game"]
        return {"widgets": out, "idle": self.cfg["idle"], "overlays": ovs, "scenes": self.d.lib.scenes(),
                "positions": list(config_mod.POSITIONS)}

    def _forms(self):
        """The settings forms (docs/WEB.md "Settings"): per field its type, help, the value in use, config.toml's
        value and the page's (null = not changed on the page)."""
        try:
            base = config_mod.load(self.d.config_path, settings=False) if self.d.config_path else self.cfg
        except config_mod.ConfigError:
            base = self.cfg
        saved = self.cfg.get("_settings") or {}
        out = []
        for sec, (title, help_, fields) in config_mod.PAGE_FORMS.items():
            rows = []
            for key, (kind, label, fhelp, extra) in fields.items():
                rows.append({"key": key, "type": kind, "label": label, "help": fhelp,
                             **{k: v for k, v in extra.items()},
                             "value": self.cfg[sec][key], "base": base[sec][key],
                             "page": saved.get(sec, {}).get(key)})
            out.append({"section": sec, "title": title, "help": help_, "fields": rows})
        return {"forms": out, "alerts": self.d.lib.alerts(), "settings_file": self.cfg["web"]["settings"]}

    def _save_form(self, sec, p):
        """PUT {key: value}: set on the page; {key: null}: back to config.toml. The whole form's section is
        rewritten (so a key dropped here is gone from settings.toml), checked, then reloaded."""
        fields = config_mod.PAGE_FORMS[sec][2]
        bad = [k for k in p if k not in fields]
        if bad:
            raise ApiError(400, f"{sec}.{bad[0]} can't be set on the page")
        try:
            current = dict(config_mod.read_settings(self.cfg["web"]["settings"]).get(sec, {}))
        except config_mod.ConfigError as e:
            raise ApiError(400, f"refused: {e} (fix the file or use Reset)")
        for k, v in p.items():
            if v is None:
                current.pop(k, None)
            else:
                try:
                    current[k] = config_mod.check_field(sec, k, v)
                except config_mod.ConfigError as e:
                    raise ApiError(400, str(e))
        restart = [k for k in p if fields[k][3].get("restart")]
        out = self._save_settings({sec: current}, replace=True)
        if restart:
            body = json.loads(out[2]); body["restart"] = restart
            return out[0], out[1], json.dumps(body).encode()
        return out

    # -- art: listing, uploads, missing marquees ---------------------------------------------------------------

    def _art(self, method, path, p):
        d, cfg = self.d, self.cfg
        route = (method, path)
        try:
            if route == ("GET", "/v1/art"):
                files = d.lib.files()
                up = art_mod.uploads_dir(cfg)
                items = []
                shadow = {}
                for root in d.lib.roots:   # in lookup order: a later file with the same name is hidden by the first
                    where = "upload" if root == up else "default" if root == d.lib.defaults else "art folder"
                    for it in files.get(root, []):
                        key = (it["folder"].lower(), it["name"].lower())
                        it["uploaded"] = root == up
                        it["where"] = where
                        if key in shadow:
                            it["hidden_by"] = shadow[key]
                        else:
                            shadow[key] = f"{where} {it['rel']}"
                        items.append(it)
                return self._json({"uploads": art_mod.status(cfg), "root": cfg["art"]["root"], "items": items,
                                   "defaults": d.lib.defaults, "defaults_mode": bool(cfg.get("_defaults_mode")),
                                   "own_art": bool(cfg.get("_own_art", True))})
            if route == ("GET", "/v1/art/missing"):
                games = d.missing.listing(d.lib)
                for g in games:   # what it shows now: its system's picture, or the default it falls back to
                    if g.get("now") != "system_default":
                        g["shows"] = d._lookup(g["system"], g["rom"])[2] or "idle"
                return self._json({"games": games})
            if route == ("GET", "/v1/art/defaults"):
                return self._json(self._defaults())
            if route == ("DELETE", "/v1/art/missing"):
                if p.get("system"):
                    d.missing.drop(_name(p, "system"), _name(p, "rom"))
                else:
                    d.missing.drop()
                return self._json({"ok": True})
            if route == ("POST", UPLOAD_PATH):
                saved = self.uploads.save(cfg, p.get("folder"), p.get("name"), p.get("ext"), p.get("_stream"),
                                          p.get("_length") or 0, _bool(p.get("replace", False)))
                d.lib.clear()
                return self._json({"ok": True, **saved}, 201)
            if route == ("POST", "/v1/art/rename"):
                r = self.uploads.rename(cfg, p.get("file"), p.get("folder"), p.get("name"))
                d.lib.clear()
                return self._json({"ok": True, **r})
            if route == ("DELETE", "/v1/art/file"):
                self.uploads.delete(cfg, p.get("file"))
                d.lib.clear()
                return self._json({"ok": True})
        except art_mod.ArtError as e:
            raise ApiError(e.status, e.msg)
        raise ApiError(404, "unknown route")

    @staticmethod
    def _edits(p):
        edits = p.get("overlays")
        if not isinstance(edits, dict):
            raise ApiError(400, "send {\"overlays\": {\"<id>\": {...}}}")
        return {k: v for k, v in edits.items() if v}   # an empty table = that overlay back to config.toml

    def _save_settings(self, change, replace=False):
        """Merge a change into settings.toml: checked against config.toml first, then written atomically + reload.
        replace=True: the change's top-level tables replace the file's (the editor sends all its overlays)."""
        path_ = self.cfg["web"]["settings"]
        try:
            current = config_mod.read_settings(path_)
            new = {**current, **change} if replace else config_mod._deep(current, change)
            new = {k: v for k, v in new.items() if v != {}}
            config_mod.load(self.d.config_path, settings=new)
        except config_mod.ConfigError as e:   # a broken file is never overwritten: fix it or Reset
            raise ApiError(400, f"refused: {e} (fix the file or use Reset)")
        tmp = f"{path_}.new"
        text = config_mod.dump_settings(new) if new else ""
        if new and tomllib.loads(text) != new:   # what was checked must be what is read back
            raise ApiError(500, "can't write those settings as TOML (nothing changed)")
        try:
            if new:
                with open(tmp, "w") as f:
                    f.write(text)
                os.replace(tmp, path_)
            elif os.path.exists(path_):
                os.unlink(path_)
        except OSError as e:
            raise ApiError(500, f"can't write {path_}: {e}")
        log.info("page settings saved: %s", json.dumps(change))
        return self._accepted(self.d.send("reload"))

    def _accepted(self, eid, **extra):
        return 202, "application/json", json.dumps({"ok": True, "id": eid, **extra}).encode()

    def _defaults(self):
        """The Art card's Defaults tab: the overall default, the per-system picks, and every system worth listing
        (art folders, the Missing list, picks), with its name, kind and whether it has its own _default picture."""
        d, g = self.d, self.cfg["game"]
        saved = (self.cfg.get("_settings") or {}).get("game", {})
        ids = set(d.lib.games()) | {it["system"] for it in d.missing.listing(d.lib)} | set(g["defaults"])
        rows = []
        for s in sorted(ids, key=str.lower):
            info = systems_mod.info(s)
            rows.append({"id": s, **info, "pick": g["defaults"].get(s),
                         "picture": bool(d.lib.system_picture(s)) and g["system_default"]})
        return {"default": g["default"], "page_default": saved.get("default"), "defaults_page": saved.get("defaults"),
                "systems": rows, "scenes": d.lib.scenes(), "widgets": sorted(self.cfg["widgets"]),
                "known": {k: v[0] for k, v in systems_mod.SYSTEMS.items()}}

    # -- setup page (docs/WEB.md "Setup") -------------------------------------------------------------------------------

    @staticmethod
    def _base_url(headers):
        host = headers.get("Host", "")
        return "http://" + host if host and setup_mod.URL.fullmatch("http://" + host) else ""

    def _setup_files(self, method, path, headers):
        if method != "GET":
            raise ApiError(405, "GET only")
        if path in ("/setup", "/setup/"):
            f = web.page_file("setup.html")
            return 200, f[0], f[1]
        try:
            if path == "/setup/batocera.tar":
                return 200, "application/gzip", setup_mod.kit_tar()
            if path == "/setup/batocera.sh":
                url = self._base_url(headers)
                if not url:
                    raise ApiError(400, "can't tell this marquee's address from the request")
                return 200, "text/plain; charset=utf-8", setup_mod.shell_script(url).encode()
        except setup_mod.SetupError as e:
            raise ApiError(404, str(e))
        raise ApiError(404, "no such setup file")

    def _setup_status(self, headers):
        snap = self.d.snapshot()
        cab = dict(self.cabinet, ago_s=round(time.time() - self.cabinet["at"])) if self.cabinet else None
        return self._json({
            "password_set": self._password() is not None, "logged_in": self._session_ok("GET", headers),
            "url": self._base_url(headers), "kit": setup_mod.kit_ok(),
            "time": {"zone": self.cfg["time"]["zone"], "synced": self.d.ov.synced},
            "idle": snap.get("layers", {}).get("idle"), "weather": bool(self.cfg["weather"]["provider"]),
            "cabinet": cab})

    def _setup_remote(self, p, headers):
        if not self._setup_lock.acquire(blocking=False):
            raise ApiError(409, "a cabinet install is already running")
        try:
            ok, out = setup_mod.remote(p.get("host"), p.get("user") or "root", p.get("password"),
                                       p.get("url") or self._base_url(headers), hiscore=_bool(p.get("hiscore", False)),
                                       islands=_bool(p.get("islands", False)), action=p.get("action") or "install",
                                       known_hosts=os.path.join(os.path.dirname(self.cfg["web"]["settings"]),
                                                                "cabinet_known_hosts"))
        except setup_mod.SetupError as e:
            raise ApiError(400, str(e))
        finally:
            self._setup_lock.release()
        log.info("cabinet %s on %s: %s", p.get("action") or "install", p.get("host"), "ok" if ok else "failed")
        return self._json({"ok": ok, "output": out}, 200 if ok else 502)

    def _json(self, obj, status=200):
        return status, "application/json", json.dumps(obj).encode()

    # -- native /v1 -------------------------------------------------------------------------------------------------

    def _native(self, method, path, p):
        d = self.d
        route = (method, path)
        if route == ("POST", "/v1/game/select"):
            return self._accepted(d.send("select", system=_name(p, "system"), rom=_name(p, "rom"), title=_title(p)))
        if route == ("POST", "/v1/system/select"):   # carousel stop -> that system's marquee (debounced)
            return self._accepted(d.send("system_select", system=_name(p, "system"),
                                         collection=_bool(p.get("collection", False))))
        if route == ("POST", "/v1/game/start"):
            return self._accepted(d.send("start", system=_name(p, "system"), rom=_name(p, "rom"), title=_title(p),
                                         test=_bool(p.get("test", False))))   # test = not listed as missing art
        if route == ("POST", "/v1/game/stop"):
            _name(p, "system", False), _name(p, "rom", False)
            return self._accepted(d.send("stop"))
        if route == ("POST", "/v1/idle"):
            return self._accepted(d.send("idle"))
        if route == ("POST", "/v1/scene"):
            name = _name(p, "name")
            if not d.lib.scene(name):
                raise ApiError(409, f"no scene {name!r} in scenes/")
            return self._accepted(d.send("scene", name=name))
        if route == ("GET", "/v1/widgets"):
            return self._json(self._widgets())
        if route == ("GET", "/v1/widgets/designs"):
            return self._json({"designs": designs_mod.listing(lambda n: bool(d.lib.scene(n))), "weather_on": bool(self.cfg["weather"]["provider"])})
        if route == ("POST", "/v1/widget"):
            name = str(p.get("name") or "")
            if name not in self.cfg["widgets"]:
                raise ApiError(409, f"no widget {name!r}")
            return self._accepted(d.send("widget", name=name))
        if route == ("POST", "/v1/rotation"):
            if not self.cfg["idle"]["rotation"]:
                raise ApiError(409, "no rotation set (idle.rotation)")
            return self._accepted(d.send("rotation"))
        if route == ("POST", "/v1/widgets/preview"):
            raw = self._widget_raw(p)
            try:
                config_mod.check_page_settings({"widgets": {"preview": raw}})
                w = config_mod.widget("preview", raw, {o["id"]: o for o in self.cfg["overlay"]})
            except config_mod.ConfigError as e:
                raise ApiError(400, str(e))
            return self._accepted(d.send("preview_widget", name=str(p.get("name") or "preview")[:32], w=w))
        if route == ("POST", "/v1/widgets/texts"):
            # the page's drag editor: what each overlay + item of an (unsaved) widget shows now, to size its box
            raw = self._widget_raw(p)
            try:
                config_mod.check_page_settings({"widgets": {"preview": raw}})
                w = config_mod.widget("preview", raw, {o["id"]: o for o in self.cfg["overlay"]})
            except config_mod.ConfigError as e:
                raise ApiError(400, str(e))
            now = time.time()
            return self._json({"panel": {"width": self.cfg["panel"]["width"], "height": self.cfg["panel"]["height"]},
                               "texts": [{"id": o["id"], "text": d.ov.sample_text(o, now), "font": o["font"],
                                          "size": o["size"], "x": str(o["x"]), "y": str(o["y"]),
                                          "align": o.get("align", "left"), "text_align": o.get("text_align", "")}
                                         for o in w["draw"]]})
        if route == ("GET", "/v1/scenes"):
            return self._json({"scenes": d.lib.scenes()})
        if route == ("GET", "/v1/library"):
            games = d.lib.games()
            return self._json({"scenes": d.lib.scenes(), "alerts": d.lib.alerts(),
                               "systems": {s: len(r) for s, r in sorted(games.items())}})
        if route == ("GET", "/v1/library/games"):
            system = _name(p, "system")
            return self._json({"system": system, "roms": d.lib.games().get(system, [])})
        if route == ("GET", "/v1/system"):
            rs = d.renderer.status()
            info = self.sysinfo.sample(rs.get("pid"))
            info.update(uptime_s=int(time.time() - d.started), version=__version__,
                        settings_error=getattr(d, "settings_error", None), time=self._time())
            return self._json(info)
        if route == ("GET", "/v1/holidays"):
            h = self.cfg["holidays"]
            st = self.d.snapshot()
            return self._json({"on": h["on"], "now": st.get("holiday"), "preview": st.get("holiday_preview"),
                               "holidays": holidays_mod.listing(h),
                               "variants": {n: self.d.lib.holiday_scenes(n) for n in holidays_mod.names(h)}})
        if route == ("POST", "/v1/holidays/preview"):   # play a holiday's variants for a while (dates untouched)
            name = str(p.get("name") or "")
            if name and name not in holidays_mod.names(self.cfg["holidays"]):
                raise ApiError(400, f"unknown holiday {name!r}")
            return self._accepted(self.d.send("holiday_preview", name=name))
        if route == ("GET", "/v1/pack"):           # the marquee pack: folder, counts, every game we know a title for
            return self._json({**d.pack.status(), "games": d.pack.games()})
        if route == ("GET", "/v1/pack/search"):
            return self._json({"files": d.pack.search(str(p.get("q", ""))[:MAX_TEXT], 40)})
        if route == ("GET", "/v1/pack/thumb.jpg"):
            f = d.pack.file(str(p.get("file", "")))
            if not f:
                raise ApiError(404, "no such file in the pack")
            return 200, "image/jpeg", self._scene_still(f)
        if route == ("GET", "/v1/pack/import"):    # the running/last import + the imported folders
            return self._json(d.pack_import.state())
        if route == ("POST", "/v1/pack/import"):   # download a link into <pack>/imported/<name>/ in the background
            try:
                d.pack_import.start(p.get("url"), str(p["name"])[:80] if p.get("name") else None)
            except pack_import.ImportError_ as e:
                raise ApiError(409 if "already running" in str(e) else 400, str(e))
            return self._json({"ok": True, **d.pack_import.state()}, 202)
        if route == ("DELETE", "/v1/pack/import"):  # cancel the running import
            return self._json({"ok": d.pack_import.cancel()})
        if route == ("DELETE", "/v1/pack/imported"):   # delete one imported folder (?name=)
            try:
                d.pack_import.delete(str(p.get("name", "")))
            except pack_import.ImportError_ as e:
                raise ApiError(400, str(e))
            return self._json({"ok": True})
        if route == ("POST", "/v1/pack/rescan"):
            d.pack.rescan()
            return self._json({"ok": True, **d.pack.status()})
        if route == ("GET", "/v1/time"):
            return self._json(self._time())
        if route == ("GET", "/v1/time/sample"):
            fmt = str(p.get("format", ""))
            try:
                return self._json({"format": fmt, "sample": clock_mod.sample(fmt)})
            except ValueError as e:
                raise ApiError(400, str(e))
        if route == ("GET", "/v1/time/zones"):
            return self._json({"zones": clock_mod.zones()})
        if route == ("GET", "/v1/countdowns"):
            return self._json({"countdowns": d.ov.countdowns()})
        if path.startswith("/v1/countdown/"):
            return self._countdown(method, path, p)
        if route == ("GET", "/v1/fonts"):
            return self._json({"fonts": [{"path": f, "name": os.path.basename(f).rsplit(".", 1)[0]}
                                         for f in config_mod.find_fonts()]})
        if route == ("GET", "/v1/log"):
            try:
                n = max(1, min(int(p.get("n", 50)), 200))
            except ValueError:
                raise ApiError(400, "n must be a number")
            return self._json({"lines": self.ring.tail(n)})
        if route == ("POST", "/v1/alert"):
            name = _name(p, "name")
            if not d.lib.alert(name):
                raise ApiError(409, f"no alert {name!r} in alerts/")
            hold = p.get("hold")
            try:
                hold = float(hold) if hold not in (None, "") else None
            except ValueError:
                raise ApiError(400, "hold must be seconds")
            if hold is not None and not 0 < hold <= 86400:
                raise ApiError(400, "hold must be 0..86400 s")
            return self._accepted(d.send("alert", name=name, hold=hold))
        if route == ("DELETE", "/v1/alert"):
            return self._accepted(d.send("alert_clear"))
        if route == ("POST", "/v1/cue"):
            widget = str(p.get("widget") or "")
            scene = None if widget else _name(p, "scene")
            if widget and widget not in self.cfg["widgets"]:
                raise ApiError(409, f"no widget {widget!r}")
            if scene and not d.lib.scene(scene):
                raise ApiError(409, f"no scene {scene!r} in scenes/")
            start_at = p.get("start_at")
            if start_at not in (None, ""):
                try:
                    start_at = float(start_at)
                except ValueError:
                    raise ApiError(400, "start_at must be Unix seconds")
                if start_at > time.time() + 3600:
                    raise ApiError(400, "start_at more than 1 h ahead")
            else:
                start_at = None
            then = p.get("then", "idle")
            if then not in ("idle", "hold"):
                raise ApiError(400, "then must be idle or hold")
            return self._accepted(d.send("cue", scene=scene, widget=widget or None, start_at=start_at, then=then,
                                         loop=_bool(p.get("loop", False))))
        if route == ("DELETE", "/v1/cue"):
            return self._accepted(d.send("cue_clear"))
        if path.startswith("/v1/overlay/") or path == "/v1/overlays" or path.startswith("/v1/overlays/"):
            return self._overlay(method, path, p)
        if route == ("GET", "/v1/status"):
            snap = d.snapshot()
            snap["version"] = __version__
            return self._json(snap)
        if route == ("GET", "/v1/screenshot.jpg"):
            return 200, "image/jpeg", self._screenshot()
        if route == ("GET", "/v1/scene-still.jpg"):
            path = d.lib.scene(_name(p, "name"))
            if not path:
                raise ApiError(404, "no such scene")
            return 200, "image/jpeg", self._scene_still(path)
        if route == ("GET", "/metrics"):
            return 200, "text/plain; version=0.0.4", self._metrics().encode()
        if route == ("POST", "/v1/reload"):
            return self._accepted(d.send("reload"))
        raise ApiError(404, "unknown route")

    def _overlay(self, method, path, p):
        ov_state = self.d.ov
        if (method, path) == ("GET", "/v1/overlays/editor"):
            return self._json(self._editor())
        if (method, path) == ("POST", "/v1/overlays/preview"):
            path_ = self.cfg["web"]["settings"]
            try:
                saved = config_mod.read_settings(path_)
                cfg = config_mod.load(self.d.config_path, settings={**saved, "overlays": self._edits(p)})
            except config_mod.ConfigError as e:
                raise ApiError(400, f"refused: {e}")
            cfg["_settings"] = saved
            return self._accepted(self.d.send("preview", cfg=cfg))
        if (method, path) == ("DELETE", "/v1/overlays/preview"):
            return self._accepted(self.d.send("reload"))
        parts = path.split("/")   # ['', 'v1', 'overlay', id, (show|hide)] or ['', 'v1', 'overlays', ('preset')]
        if (method, path) == ("GET", "/v1/overlays"):
            return self._json(ov_state.status())
        if (method, path) == ("POST", "/v1/overlays/preset"):
            name = p.get("name")
            if not name:
                raise ApiError(400, "missing name")
            try:
                ov_state.set_preset(str(name))
            except KeyError:
                raise ApiError(409, f"no preset {name!r} in config (have: {', '.join(ov_state.presets) or 'none'})")
            return self._accepted(self.d.send("overlays"))
        if len(parts) < 4 or parts[2] != "overlay" or len(parts) > 5:
            raise ApiError(404, "unknown route")
        oid = parts[3]
        ov = ov_state.ovs.get(oid)
        if ov is None:
            raise ApiError(404, f"no overlay {oid!r} in config")
        if len(parts) == 5:
            if method != "POST" or parts[4] not in ("show", "hide"):
                raise ApiError(404, "unknown route")
            ov_state.show(oid, parts[4] == "show")
            return self._accepted(self.d.send("overlays"))
        if not ov["file"]:
            raise ApiError(409, f"overlay {oid!r} is not fed (needs file = true in config)")
        w = self.cfg["weather"]
        if w["provider"] and w["overlay"] == oid:
            raise ApiError(409, f"overlay {oid!r} is fed by the built-in weather ({w['provider']}); "
                                "set weather.provider = \"\" to push it from outside")
        if method == "DELETE":
            ov_state.clear_text(oid)
            return self._accepted(self.d.send("overlays"))
        if method != "PUT":
            raise ApiError(404, "unknown route")
        text = str(p.get("text", ""))
        if len(text) > MAX_TEXT:
            raise ApiError(400, f"text longer than {MAX_TEXT}")
        icon = p.get("icon")
        if icon is not None:
            icon = str(icon)
            if not ICON_NAME.fullmatch(icon):
                raise ApiError(400, "icon must be a short name (a-z, 0-9, - and _)")
            if icon not in ov["icons"]:
                log.info("overlay %s: no symbol for icon %r in config (text shown without one)", oid, icon)
        system, rom = p.get("system"), p.get("rom")
        if ov["scope"] == "game":
            snap = self.d.snapshot()
            game = (snap["layers"] or {}).get("game") or {}
            pending = snap.get("pending_select") or {}
            ok = ((game.get("system"), game.get("rom")), (pending.get("system"), pending.get("rom")), self.d.asked_game)
            if (system, rom) not in ok:
                return self._accepted(0, dropped=True)   # not the game on screen or about to be: never a wrong score
        ov_state.set_text(oid, text, system, rom, icon)
        return self._accepted(self.d.send("overlays"))   # a still gains/loses the line: re-decide the graph

    def _time(self):
        zone, abbr = clock_mod.zone_now()
        t = self.cfg["time"]
        synced = self.d.ov.synced
        return {"zone": zone, "abbr": abbr, "setting": t["zone"], "now": time.time(),
                "local": time.strftime("%Y-%m-%d %H:%M:%S"), "synced": synced,
                "service": clock_mod.SyncCheck.service(), "hide_unsynced": t["hide_unsynced"],
                "unsynced_text": t["unsynced_text"],
                "hidden": synced is False and t["hide_unsynced"]}

    def _countdown(self, method, path, p):
        parts = path.split("/")   # ['', 'v1', 'countdown', id, ('reset')]
        if len(parts) not in (4, 5) or (len(parts) == 5 and parts[4] != "reset"):
            raise ApiError(404, "unknown route")
        oid, ov_state = parts[3], self.d.ov
        ov = ov_state.ovs.get(oid)
        if ov is None or not ov["countdown"]:
            raise ApiError(404, f"no countdown overlay {oid!r} in config")
        if method == "DELETE" and len(parts) == 4:
            ov_state.stop_countdown(oid)
            return self._accepted(self.d.send("overlays"))
        if method != "POST":
            raise ApiError(404, "unknown route")
        now = time.time()
        if len(parts) == 5:
            tm = ov_state.timers.get(oid)
            if not tm or not tm.get("length"):
                raise ApiError(409, "nothing to reset: start it with minutes or seconds first")
            ov_state.start_countdown(oid, math.ceil(now) + tm["length"], tm["length"])
            return self._accepted(self.d.send("overlays"))
        given = [k for k in ("minutes", "seconds", "until") if p.get(k) not in (None, "")]
        if len(given) != 1:
            raise ApiError(400, "send one of minutes, seconds or until")
        try:
            if given[0] == "until":
                target, length = clock_mod.parse_until(p["until"]), None
            else:
                length = float(p[given[0]]) * (60 if given[0] == "minutes" else 1)
                target = math.ceil(now) + length   # ends on a whole second: changes together with the clock
        except (ValueError, TypeError) as e:
            raise ApiError(400, f"bad {given[0]}: {e}")
        if not now < target <= now + 366 * 86400:
            raise ApiError(400, "the end must be in the future, at most a year ahead")
        if ov_state.synced is False:
            log.info("countdown %s started while the clock isn't synced: it shows once it is", oid)
        ov_state.start_countdown(oid, target, length)
        return self._accepted(self.d.send("overlays"), target=target)

    def _editor(self):
        """Everything the overlay editor needs: each overlay's look now, its config.toml look, the saved edits."""
        d, cfg = self.d, self.cfg
        try:
            base = {o["id"]: o for o in config_mod.load(d.config_path, settings=False)["overlay"]} if d.config_path \
                else {}
        except config_mod.ConfigError:
            base = {}
        saved = (cfg.get("_settings") or {}).get("overlays", {})
        st = {o["id"]: o for o in d.ov.status()["overlays"]}
        out = []
        for ov in cfg["overlay"]:
            oid, s = ov["id"], st.get(ov["id"], {})
            look_keys = config_mod.EDIT_KEYS + config_mod.KIND_EDIT_KEYS.get(config_mod.kind_of(ov), ())
            placed = d.ov.placed(oid)
            if ov["clock"]:
                sample = clock_mod.sample(ov["clock"])
            elif ov["countdown"]:
                sample = d.ov.countdown_text(oid) or ov["template"].replace("{left}", "1:23:45")
            elif ov["file"]:
                sym = ov["icons"].get(s.get("icon") or "")
                sample = f"{sym} {s.get('text') or ''}".strip() if (sym or s.get("text")) else ""
            else:
                sample = ov["text"]
            out.append({"id": oid, "kind": s.get("kind"), "on": ov["on"], "on_layers": s.get("on_layers"),
                        "preset_layers": d.ov.presets[d.ov.preset]["layers"].get(oid) if d.ov.preset else None,
                        "switched_on": s.get("switched_on"), "by_hand": s.get("by_hand"), "sample": sample,
                        "look": {k: placed[k] for k in look_keys},
                        "moved_by_preset": placed is not ov,
                        "base": {k: base[oid][k] for k in look_keys} if oid in base else None,
                        "saved": saved.get(oid, {})})
        snap = d.snapshot()
        return {"panel": {"width": cfg["panel"]["width"], "height": cfg["panel"]["height"]},
                "preset": d.ov.preset, "presets": list(d.ov.presets), "layer": snap.get("where", snap.get("layer")),
                "where": list(config_mod.WHERE),
                "preview": snap.get("preview", False), "overlays": out, "alerts": d.lib.alerts()}

    def _screenshot(self):
        """One grab at a time; a grab younger than SHOT_MIN_AGE is reused (each one is an ffmpeg start)."""
        with self._shot_lock:
            at, jpg = self._shot
            if jpg and time.monotonic() - at < SHOT_MIN_AGE:
                return jpg
            jpg = self._grab()
            self._shot = (time.monotonic(), jpg)
            return jpg

    def _scene_still(self, path):
        """One frame of a scene (1 s in for a video), 960 px wide, for the widget drag editor's background. Cached by
        file + mtime (a few dozen KB each); one ffmpeg at a time, like the screenshot."""
        key = (path, os.path.getmtime(path))
        with self._shot_lock:
            if key in self._stills:
                return self._stills[key]
            seek = [] if os.path.splitext(path)[1].lower() in (".png", ".jpg", ".jpeg", ".gif", ".webp") else ["-ss", "1"]
            argv = [self.cfg["output"]["ffmpeg"], "-hide_banner", "-loglevel", "error", "-nostdin", *seek, "-i", path,
                    "-frames:v", "1", "-vf", "scale=960:-2", "-f", "mjpeg", "-q:v", "5", "-"]
            try:
                r = subprocess.run(argv, capture_output=True, timeout=15)
            except (OSError, subprocess.SubprocessError) as e:
                raise ApiError(500, f"still failed: {e}")
            if r.returncode != 0 or not r.stdout:
                raise ApiError(500, "still failed: " + r.stderr.decode(errors="replace")[-200:])
            if len(self._stills) >= 32:
                self._stills.pop(next(iter(self._stills)))
            self._stills[key] = r.stdout
            return r.stdout

    def _grab(self):
        pnl = self.cfg["panel"]
        problem = panel_problem(pnl)
        if problem:   # ffmpeg would only say "Invalid argument"
            raise ApiError(500, "no screenshot: " + problem)
        argv = [self.cfg["output"]["ffmpeg"], "-hide_banner", "-loglevel", "error", "-nostdin", "-f", "fbdev",
                "-i", pnl["device"], "-frames:v", "1",
                "-vf", f"crop={pnl['width']}:{pnl['height']}:{pnl['x']}:{pnl['y']}", "-f", "mjpeg", "-q:v", "4", "-"]
        try:
            r = subprocess.run(argv, capture_output=True, timeout=10)
        except (OSError, subprocess.SubprocessError) as e:
            raise ApiError(500, f"screenshot failed: {e}")
        if r.returncode != 0 or not r.stdout:
            raise ApiError(500, "screenshot failed: " + r.stderr.decode(errors="replace")[-200:])
        return r.stdout

    def _metrics(self):
        snap = self.d.snapshot()
        rs = snap["renderer"]
        lines = [
            "# HELP mara_key_up Mara Key is running.", "# TYPE mara_key_up gauge", "mara_key_up 1",
            "# TYPE mara_key_info gauge", f'mara_key_info{{version="{__version__}"}} 1',
            "# HELP mara_key_layer 1 for the layer on screen.", "# TYPE mara_key_layer gauge",
        ]
        lines += [f'mara_key_layer{{layer="{l}"}} {int(snap["layer"] == l)}' for l in ("alert", "cue", "game", "idle")]
        lines += ["# TYPE mara_key_switches_total counter", f"mara_key_switches_total {rs['switches']}",
                  "# TYPE mara_key_lookup_total counter"]
        lines += [f'mara_key_lookup_total{{result="{k}"}} {v}' for k, v in self.d.lookups.items()]
        lines += ["# TYPE mara_key_renderer_restarts_total counter", f"mara_key_renderer_restarts_total {rs['restarts']}",
                  "# TYPE mara_key_renderer_fallback gauge", f"mara_key_renderer_fallback {int(rs['fallback'])}",
                  "# TYPE mara_key_standbys gauge", f"mara_key_standbys {len(rs['standbys'])}",
                  "# TYPE mara_key_cue_late_seconds gauge", f"mara_key_cue_late_seconds {self.d.cue_late:.3f}",
                  "# TYPE mara_key_uptime_seconds gauge", f"mara_key_uptime_seconds {snap['uptime_s']}",
                  "# HELP mara_key_overlay_on 1 if the overlay is switched on (preset or by hand).",
                  "# TYPE mara_key_overlay_on gauge"]
        st = self.d.ov.status()
        lines += [f'mara_key_overlay_on{{id="{o["id"]}"}} {int(o["switched_on"])}' for o in st["overlays"]]
        lines += ["# HELP mara_key_overlay_age_seconds Seconds since a fed overlay's text was set.",
                  "# TYPE mara_key_overlay_age_seconds gauge"]
        lines += [f'mara_key_overlay_age_seconds{{id="{o["id"]}"}} {o["age_s"]}' for o in st["overlays"]
                  if o["age_s"] is not None]
        ws = self.d.weather.status()
        if ws["provider"]:
            lines += ["# HELP mara_key_weather_fetches_total Built-in weather requests (errors included).",
                      "# TYPE mara_key_weather_fetches_total counter", f"mara_key_weather_fetches_total {ws['fetches']}",
                      "# TYPE mara_key_weather_errors_total counter", f"mara_key_weather_errors_total {ws['errors']}",
                      "# HELP mara_key_weather_ok_age_seconds Seconds since the last good weather reading.",
                      "# TYPE mara_key_weather_ok_age_seconds gauge",
                      f"mara_key_weather_ok_age_seconds {-1 if ws['ok_at'] is None else int(time.time() - ws['ok_at'])}"]
        synced = self.d.ov.synced
        lines += ["# HELP mara_key_clock_synced 1 if the box's clock is synced (NTP), 0 if not, -1 if unknown.",
                  "# TYPE mara_key_clock_synced gauge", f"mara_key_clock_synced {-1 if synced is None else int(synced)}"]
        cds = [c for c in self.d.ov.countdowns() if c["left_s"] is not None]
        if cds:
            lines += ["# HELP mara_key_countdown_seconds Seconds left on a countdown overlay.",
                      "# TYPE mara_key_countdown_seconds gauge"]
            lines += [f'mara_key_countdown_seconds{{id="{c["id"]}"}} {c["left_s"]}' for c in cds]
        if st["preset"]:
            lines += ["# TYPE mara_key_preset gauge"] + [f'mara_key_preset{{name="{n}"}} {int(n == st["preset"])}'
                                                           for n in st["presets"]]
        return "\n".join(lines) + "\n"

    # -- Pixelcade-compatible routes ---------------------------------------------------------------------------------

    def _compat(self, method, path, p):
        if method != "GET":
            return self._not_supported(path)
        parts = [unquote(x) for x in path.split("/")[1:]]
        if len(parts) == 4 and parts[:2] == ["arcade", "stream"]:
            system, rom = parts[2], parts[3]
            try:
                check_name(system), check_name(rom)
            except BadName as e:
                raise ApiError(400, str(e))
            if system == "default":
                if self.d.lib.scene(rom):
                    self.d.send("scene", name=rom, clear_game=True)
                elif self.d.lib.alert(rom):
                    self.d.send("alert", name=rom, hold=None)
                else:
                    raise ApiError(404, f"no scene or alert {rom!r}")
            else:
                self.d.send("start", system=system, rom=rom, prefer_still="novideo" in p)
            return self._json({"succeeded": True, "message": "ok"})
        if parts == ["slideshow", "start"]:
            self.d.send("alert_clear"), self.d.send("cue_clear"), self.d.send("idle")
            return self._json({"succeeded": True})
        if parts == ["slideshow", "stop"]:
            return self._json({"succeeded": True})
        if parts == ["slideshow", "status"]:
            snap = self.d.snapshot()
            return self._json({"running": snap.get("layer") == "idle" and not snap.get("pending_select")})
        if parts == ["v2", "info"]:
            return self._json({"name": "Mara Key", "version": __version__, "compatible": "pixelcade-subset"})
        return self._not_supported(path)

    def _not_supported(self, path):
        root = "/" + "/".join(path.split("/")[1:3])
        if root not in self._501_logged:
            self._501_logged.add(root)
            log.info("compat route not supported: %s", root)
        raise ApiError(501, "not supported by Mara Key")


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"MaraKey/{__version__}"
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            log.debug("%s %s", self.client_address[0], fmt % args)

        def _params(self):
            u = urlsplit(self.path)
            params = {k: v[-1] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                raise ApiError(400, "bad Content-Length")
            if u.path == UPLOAD_PATH:
                # the file is the body: handed to the upload code as a stream (never read into memory here). The
                # connection closes after the answer, so a refused upload's unread bytes can't spill into a next request.
                self.close_connection = True
                params.update(_stream=_Body(self.rfile, n), _length=n)
                return u.path, params
            if n > MAX_BODY:
                raise ApiError(413, "body too large")
            if n:
                raw = self.rfile.read(n)
                ctype = self.headers.get("Content-Type", "")
                if raw.lstrip()[:1] != b"{" and "application/x-www-form-urlencoded" in ctype:
                    # curl -d sends JSON labelled as a form; a body starting with { is JSON whatever the label
                    params.update({k: v[-1] for k, v in parse_qs(raw.decode(errors="replace")).items()})
                elif raw.strip():
                    try:
                        body = json.loads(raw)
                    except json.JSONDecodeError:
                        raise ApiError(400, "body is not JSON")
                    if not isinstance(body, dict):
                        raise ApiError(400, "body must be a JSON object")
                    params.update(body)
            return u.path, params

        def _do(self, method):
            params = {}
            try:
                path, params = self._params()
                out = app.handle(method, path, params, self.headers, self.client_address[0])
            except ApiError as e:
                out = e.status, "application/json", json.dumps({"ok": False, "error": e.msg}).encode()
            except Exception:
                log.exception("API error")
                out = 500, "application/json", b'{"ok": false, "error": "internal error"}'
            if isinstance(params.get("_stream"), _Body):
                params["_stream"].drain()
            status, ctype, body = out[:3]
            self.send_response(status)
            for k, v in (out[3] if len(out) > 3 else []):
                self.send_header(k, v)
            if ctype.startswith("text/html"):
                self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' blob:; "
                                 "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
                self.send_header("X-Frame-Options", "DENY")
            if self.close_connection:
                self.send_header("Connection", "close")
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass    # the browser went away mid-answer (closed tab, aborted picture): nothing to do

        def do_GET(self):
            self._do("GET")

        def do_POST(self):
            self._do("POST")

        def do_PUT(self):
            self._do("PUT")

        def do_DELETE(self):
            self._do("DELETE")

    return Handler


class Server:
    def __init__(self, app, bind, port):
        self.httpd = ThreadingHTTPServer((bind, port), make_handler(app))
        self.httpd.daemon_threads = True
        self.thread = threading.Thread(target=self.httpd.serve_forever, name=f"api-{port}", daemon=True)

    def start(self):
        self.thread.start()
        log.info("API on %s:%d", *self.httpd.server_address[:2])

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
