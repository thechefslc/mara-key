"""mara-keyd: the service. Director (what is on screen) + Renderer (ffmpeg) + HTTP API (docs/API.md)."""

import argparse
import logging
import os
import signal
import sys
import tempfile
import threading

from . import __version__
from . import config as config_mod
from . import web
from .library import Library, kind_of, BadName
from .api import App, Server
from .director import Director
from .overlays import OverlayState
from .renderer import Renderer, Shot, build_command, build_graph, ffmpeg_major, panel_problem

log = logging.getLogger("marakey")
DEFAULT_CONFIG = "/etc/mara-key/config.toml"


def runtime_dir(arg=None):
    d = arg or os.environ.get("RUNTIME_DIRECTORY") or os.path.join(tempfile.gettempdir(), f"mara-key-{os.getuid()}")
    os.makedirs(d, mode=0o755, exist_ok=True)
    return d


class Daemon:
    def __init__(self, config_path, runtime):
        self.config_path = config_path
        self.runtime = runtime
        self.cfg, err = config_mod.load_safe(config_path)
        if err:
            log.error("page settings refused, running on config.toml alone: %s", err)
        self.director = Director(self.cfg, runtime, config_path, settings_error=err)
        self.servers = []
        self._wake = threading.Event()
        self._quit = False

    def shutdown_screen(self):
        name = self.director.cfg["shutdown"]["scene"]
        if not name:
            return
        path = None
        try:
            path = self.director.lib.alert(name)
        except BadName:
            pass
        if path is None or kind_of(path) != "still":
            log.warning("shutdown scene %r: need a still in alerts/", name)
            return
        self.director.renderer.draw_once(path)

    def run(self):
        signal.signal(signal.SIGTERM, lambda *_: self._signal())
        signal.signal(signal.SIGINT, lambda *_: self._signal())
        signal.signal(signal.SIGHUP, lambda *_: self.director.send("reload"))
        cfg = self.cfg
        log.info("Mara Key %s starting (panel %dx%d at %s)", __version__, cfg["panel"]["width"],
                 cfg["panel"]["height"], cfg["panel"]["device"])
        problem = panel_problem(cfg["panel"])
        if problem:
            log.warning("%s", problem)
        self.director.start()
        app = App(self.director)
        if cfg["web"]["enabled"]:
            have = web.read_password(cfg["web"]["password_file"]) is not None
            log.info("web page on :%d/ (%s)", cfg["api"]["port"],
                     "password set" if have else "read-only: no password set, see --set-password")
        ports = [cfg["api"]["port"]]
        if cfg["compat"]["enabled"] and cfg["compat"]["port"] and cfg["compat"]["port"] != cfg["api"]["port"]:
            ports.append(cfg["compat"]["port"])
        for port in ports:
            try:
                srv = Server(app, cfg["api"]["bind"], port)
                srv.start()
                self.servers.append(srv)
            except OSError as e:
                log.error("cannot listen on port %d: %s", port, e)
        self._wake.wait()
        log.info("stopping")
        for srv in self.servers:
            srv.stop()
        self.director.stop()
        self.shutdown_screen()

    def _signal(self):
        self._wake.set()


def once(args, cfg, runtime):
    """Show one file (or the fallback card) with the overlays of a layer, until Ctrl-C or --seconds."""
    path = args.once if args.once != "-" else None
    kind = kind_of(path) if path else "still"
    ov = OverlayState(cfg, runtime, state_file="",   # writes the overlay files; no saved state for a one-off
                      pad_utf8=ffmpeg_major(cfg["output"]["ffmpeg"]) == 6)
    shot = Shot(path=path, kind=kind, loop=not args.no_loop, layer=args.layer,
                label=path or "fallback card", overlays=ov.for_shot(args.layer, kind))
    if args.print:
        graph = os.path.join(runtime, "graph-print.txt")
        with open(graph, "w") as f:
            f.write(build_graph(cfg, shot, runtime))
        argv = build_command(cfg, shot, graph, ffmpeg_major(cfg["output"]["ffmpeg"]))
        print(" ".join(argv))
        print(open(graph).read(), end="")
        return 0
    r = Renderer(cfg, runtime)
    r.show(shot)
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    stop.wait(args.seconds or None)
    st = r.status()
    r.close()
    print(f"restarts={st['restarts']} done={st['done']}")
    return 0


def set_password(path):
    import getpass
    if sys.stdin.isatty():
        pw = getpass.getpass("New web page password: ")
        if getpass.getpass("Again: ") != pw:
            print("they don't match, nothing changed", file=sys.stderr)
            return 1
    else:
        pw = sys.stdin.readline().rstrip("\n")
    try:
        web.write_password(path, pw)
    except (ValueError, OSError) as e:
        print(f"not set: {e}", file=sys.stderr)
        return 1
    print(f"password set ({path}). Restart mara-key to log out open pages.")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mara-keyd", description="Mara Key marquee player")
    ap.add_argument("--config", default=DEFAULT_CONFIG)
    ap.add_argument("--runtime", help="runtime dir (default: $RUNTIME_DIRECTORY or a temp dir)")
    ap.add_argument("--check", action="store_true", help="check the config and exit")
    ap.add_argument("--once", metavar="FILE", help="show FILE ('-' = fallback card) with overlays, then exit")
    ap.add_argument("--layer", default="idle", help="with --once: whose overlays to draw (default idle)")
    ap.add_argument("--seconds", type=float, default=0, help="with --once: stop after N seconds")
    ap.add_argument("--no-loop", action="store_true", help="with --once: play a video once and hold the last frame")
    ap.add_argument("--print", action="store_true", help="with --once: print the ffmpeg command + graph, don't run")
    ap.add_argument("--set-password", action="store_true",
                    help="set the web page's password (asked twice; or one line on stdin) and exit")
    ap.add_argument("--uploads-dir", action="store_true", help="print the page's upload folder (art.uploads) and exit")
    ap.add_argument("--import-max-gb", action="store_true", help="print pack.import_max_gb (0 = imports off) and exit")
    ap.add_argument("--paths", action="store_true",
                    help="print the media folders, one 'name path' per line (art, uploads, defaults, pack), and exit")
    ap.add_argument("--set-folder", nargs=2, metavar=("WHICH", "PATH"),
                    help="write a media folder into the config file (WHICH = art, uploads or pack) and exit")
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--version", action="version", version=f"Mara Key {__version__}")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s" if os.environ.get("INVOCATION_ID")
                        else "%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger().addHandler(web.RING)
    if args.set_folder:
        try:
            config_mod.set_folder(args.config, *args.set_folder)
        except (config_mod.ConfigError, OSError) as e:
            print(f"--set-folder: {e}", file=sys.stderr)
            return 2
        print(f"{args.set_folder[0]} folder = {args.set_folder[1]} ({args.config})")
        return 0
    try:
        cfg, settings_err = config_mod.load_safe(args.config)
    except config_mod.ConfigError as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2
    if args.uploads_dir:
        print(cfg["art"]["uploads"])
        return 0
    if args.import_max_gb:
        print(f'{cfg["pack"]["import_max_gb"]:g}')
        return 0
    if args.paths:
        for name, path in config_mod.media_paths(cfg).items():
            print(name, path)
        return 0
    if args.check:
        print(f"config OK ({args.config}), {len(cfg['overlay'])} overlay(s)")
        if settings_err:
            print(f"page settings REFUSED (config.toml alone would be used): {settings_err}", file=sys.stderr)
            return 3
        return 0
    if args.set_password:
        return set_password(cfg["web"]["password_file"])
    runtime = runtime_dir(args.runtime)
    if args.once:
        return once(args, cfg, runtime)
    Daemon(args.config, runtime).run()
    return 0
