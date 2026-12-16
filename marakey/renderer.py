"""Renderer: shows a Shot on the framebuffer with ffmpeg, keeps pre-started ffmpegs ready, watches them.

Design: docs/DESIGN.md "Renderer". Measured on the target box (H618, ffmpeg 6.1): starting ffmpeg costs ~320 ms before it
does anything (Ubuntu's build loads 214 libraries). So the renderer keeps a **standby** per kind of shot: an ffmpeg that is
already loaded and waits on a FIFO for a one-line concat playlist naming the file. Feeding a standby: a still appears in
~110 ms, a video in ~290 ms (vs ~410 / ~530 ms cold).

Profiles (one standby each, created when first needed, replaced after use):
  still-once   still, no overlays: drawn once, ffmpeg exits, the picture stays in the framebuffer (0 % CPU)
  still-tick   still + overlays: the frame is looped at output.still_fps (a clock needs ticks; ffmpeg holds one frame
               back, so 4 fps = first frame in ~0.3 s at ~7 % of one core)
  video-loop   video, looped forever
  video-once   video played once, last frame held
Switching: a target that keeps redrawing (tick/loop) is started first and the old one is stopped `overlap_ms` later, so
the screen never freezes or goes black. A target that draws once (still-once, video-once) can't be overdrawn by the old
one, so the old one is stopped first (a ~0.1 s freeze of the old picture).
"""

import fcntl
import logging
import os
import re
import signal
import struct
import subprocess
import threading
import time
from dataclasses import dataclass, field

from . import config
from .overlays import overlay_file, write_text_atomic

log = logging.getLogger("marakey.renderer")

BACKOFF = (1, 2, 5)
MAX_FAILS = 3
MAX_STANDBYS = 4
FALLBACK_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


@dataclass
class Shot:
    path: str | None            # None = built-in fallback card
    kind: str = "still"         # still | video
    loop: bool = True           # videos: loop forever; False = play once, hold the last frame
    layer: str = "idle"
    label: str = ""             # for logs/status, e.g. "scene default"
    overlays: list = field(default_factory=list)  # overlay config dicts to draw
    stamp: tuple = field(default=None, compare=False)  # (size, mtime_ns) when made: a file replaced under the same name
                                                       # (season swap) is a new shot after a reload

    def __post_init__(self):
        if self.stamp is None and self.path:
            try:
                st = os.stat(self.path)
                self.stamp = (st.st_size, st.st_mtime_ns)
            except OSError:
                self.stamp = ()

    @property
    def mode(self):
        if self.path is None:
            return "card"
        if self.kind == "video":
            return "video-loop" if self.loop else "video-once"
        return "still-tick" if self.overlays else "still-once"

    @property
    def profile(self):
        """Shots with the same profile can share a standby (same ffmpeg graph). Overlay ids AND their look/place count:
        a preset that moves the clock needs a new graph."""
        look = tuple((o["id"], o.get("file_id"), str(o.get("x")), str(o.get("y")), o.get("size"), o.get("font"), o.get("color"),
                      o.get("shadow"), o.get("box"), o.get("text_align")) for o in self.overlays)
        return (self.mode, look)

    def key(self):
        return (self.path, self.stamp) + self.profile

    @property
    def draws_once(self):
        return self.mode in ("still-once", "video-once")


def ff_color(c):
    """'#F2C14E' or '#F2C14E@0.6' -> '0xF2C14E@0.6' (ffmpeg colour syntax, no '#' surprises in scripts)."""
    c = str(c).strip()
    if c.startswith("#"):
        c = "0x" + c[1:]
    if not re.fullmatch(r"(0x[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?|[A-Za-z]+)(@[0-9.]+)?", c):
        raise ValueError(f"bad colour {c!r}")
    return c


def _q(value):
    """Single-quote a filter option value. Inside quotes only ' is special, and we refuse it."""
    value = str(value)
    if "'" in value or "\n" in value:
        raise ValueError(f"quote or newline not allowed here: {value!r}")
    return f"'{value}'"


def concat_script(path):
    """One-file ffconcat playlist. In ffconcat quoting, ' is written as '\\''."""
    if "\n" in path or "\r" in path:
        raise ValueError("newline in file name")
    return "ffconcat version 1.0\nfile '" + path.replace("'", "'\\''") + "'\n"


def drawtext(ov, runtime):
    opts = [f"fontfile={_q(ov['font'])}", f"fontsize={int(ov['size'])}", f"fontcolor={ff_color(ov['color'])}",
            f"x={_q(config.draw_x(ov))}", f"y={_q(ov['y'])}"]
    if ov.get("shadow"):
        opts += [f"shadowcolor={ff_color(ov['shadow'])}", "shadowx=2", "shadowy=2"]
    if ov.get("box"):
        opts += ["box=1", f"boxcolor={ff_color(ov['box'])}", "boxborderw=10"]
    if ov.get("text_align"):   # several lines: each line inside the block (ffmpeg 6.1+)
        opts.append("text_align=" + {"left": "L", "center": "C", "right": "R"}[ov["text_align"]])
    # Every overlay reads its own file, re-read each frame (overlays.py writes them): switching an overlay off = blank
    # file, no ffmpeg restart. Only a clock's file is expanded (it holds %{localtime:...}, written by us, never by the
    # API); fixed and fed text use expansion=none, so API text can't smuggle in %{...}.
    opts += [f"textfile={_q(overlay_file(runtime, ov.get('file_id') or ov['id']))}", "reload=1",
             "expansion=" + ("normal" if ov.get("clock") else "none")]
    return "drawtext=" + ":".join(opts)


def fit_filters(fit, w, h):
    if fit == "fill":
        return [f"scale={w}:{h}:force_original_aspect_ratio=increase", f"crop={w}:{h}"]
    if fit == "fit":
        return [f"scale={w}:{h}:force_original_aspect_ratio=decrease", f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black"]
    return [f"scale={w}:{h}"]


def prepare_overlay_files(shot, runtime):
    """overlays.py owns the real overlay files; here: the built-in fallback card text, and an empty file for anything
    missing (drawtext refuses to start without its textfile)."""
    for ov in shot.overlays:
        path = overlay_file(runtime, ov.get("file_id") or ov["id"])
        if ov["id"].startswith("_"):
            write_text_atomic(path, ov.get("text", ""))
        elif not os.path.exists(path):
            write_text_atomic(path, "")


# fbdev pixel layouts ffmpeg's framebuffer output takes: (bits per pixel, red, green, blue offset) -> pix_fmt, the same
# table and match as ffmpeg's libavdevice/fbdev_common.c. Mara (sun4i DRM) and Intel/AMD DRM fbdev are bgra; the
# kernel's virtual fb (vfb) and some ARM boards are rgba; 16-bit Pi setups rgb565.
FB_FORMATS = {(32, 0, 8, 16): "rgba", (32, 16, 8, 0): "bgra", (32, 8, 16, 24): "argb", (32, 3, 2, 8): "abgr",
              (24, 0, 8, 16): "rgb24", (24, 16, 8, 0): "bgr24", (16, 11, 5, 0): "rgb565"}
FBIOGET_VSCREENINFO = 0x4600
_PIX_FMT = {}


def fb_pix_fmt(device):
    """The framebuffer's pixel format as ffmpeg names it, asked once per device (bgra if it can't be read: no
    device, not a framebuffer, a layout ffmpeg doesn't know)."""
    if device not in _PIX_FMT:
        fmt = "bgra"
        try:
            with open(device, "rb") as f:
                v = struct.unpack("20I", fcntl.ioctl(f.fileno(), FBIOGET_VSCREENINFO, bytes(160))[:80])
            bpp, red, green, blue = v[6], v[8], v[11], v[14]
            fmt = FB_FORMATS.get((bpp, red, green, blue), "bgra")
            log.info("framebuffer %s: %d bits, pixel format %s", device, bpp, fmt)
        except (OSError, ValueError, struct.error) as e:
            log.debug("framebuffer %s: format not read (%s), using bgra", device, e)
        _PIX_FMT[device] = fmt
    return _PIX_FMT[device]


def fb_size(device):
    """(width, height) of the screen behind the framebuffer, None if it can't be read. Asked every time: cheap, and
    the screen can change mode."""
    try:
        with open(device, "rb") as f:
            w, h = struct.unpack("2I", fcntl.ioctl(f.fileno(), FBIOGET_VSCREENINFO, bytes(160))[:8])
        return (w, h) if w and h else None
    except (OSError, ValueError, struct.error):
        return None


def panel_problem(panel):
    """One plain sentence when the [panel] area sticks out of the real screen, else None."""
    size = fb_size(panel["device"])
    if size is None or (panel["x"] + panel["width"] <= size[0] and panel["y"] + panel["height"] <= size[1]):
        return None
    at = f" at {panel['x']},{panel['y']}" if panel["x"] or panel["y"] else ""
    return (f"the panel setting ({panel['width']}x{panel['height']}{at}) doesn't fit the screen ({size[0]}x{size[1]}): "
            "part of the picture is cut off. Change the panel size (Settings tab, or [panel] in config.toml)")


def build_graph(cfg, shot, runtime):
    p = cfg["panel"]
    parts = fit_filters(cfg["output"]["fit"], p["width"], p["height"]) + ["setsar=1"]
    if shot.mode == "still-tick":
        # scale once, then repeat that frame at still_fps in real time
        parts += ["loop=loop=-1:size=1:start=0", f"setpts=N/{int(cfg['output']['still_fps'])}/TB", "realtime"]
    overlays = list(shot.overlays)
    if shot.mode == "card" and cfg["fallback"]["text"]:
        overlays.insert(0, {"id": "_fallback", "font": FALLBACK_FONT, "size": 64, "color": "#E9E3F5",
                            "x": "(w-tw)/2", "y": "(h-th)/2", "text": cfg["fallback"]["text"]})
    prepare_overlay_files(Shot(path=None, overlays=overlays), runtime)
    parts += [drawtext(ov, runtime) for ov in overlays]
    parts.append("format=" + fb_pix_fmt(p["device"]))
    return ",".join(parts) + "\n"


def ffmpeg_major(binary):
    try:
        out = subprocess.run([binary, "-version"], capture_output=True, text=True, timeout=10).stdout
        m = re.search(r"ffmpeg version n?(\d+)", out)
        return int(m.group(1)) if m else 6
    except (OSError, subprocess.SubprocessError):
        return 6


def build_command(cfg, shot, graph_path, major=6, fifo=None):
    """argv for one ffmpeg. With fifo, the input is a concat playlist read from it (standby); else the file itself."""
    o, p = cfg["output"], cfg["panel"]
    argv = [o["ffmpeg"], "-hide_banner", "-loglevel", "error", "-nostdin"]
    mode = shot.mode
    if mode == "card":
        argv += ["-re", "-f", "lavfi", "-i",
                 f"color=c={ff_color(cfg['fallback']['color'])}:s={p['width']}x{p['height']}:r=1"]
    else:
        if mode == "video-loop":
            argv += ["-re", "-stream_loop", "-1"]
        elif mode == "video-once":
            argv += ["-re"]
        src = ["-f", "concat", "-safe", "0", "-i", fifo] if fifo else ["-i", shot.path]
        argv += src
    argv += (["-filter_script:v", graph_path] if major < 7 else ["-/filter:v", graph_path])
    argv += ["-an"]
    if mode == "still-once":
        argv += ["-frames:v", "1"]
    elif mode.startswith("video"):
        argv += ["-fpsmax", str(o["max_fps"])]
    argv += ["-pix_fmt", fb_pix_fmt(p["device"]), "-f", "fbdev", "-xoffset", str(p["x"]), "-yoffset", str(p["y"]), p["device"]]
    return argv


class Standby:
    """A pre-started ffmpeg blocked on its FIFO, waiting for a playlist."""

    def __init__(self, renderer, profile_shot, n):
        self.profile = profile_shot.profile
        self.fifo = os.path.join(renderer.runtime, f"standby-{n}.ffconcat")
        self.graph = os.path.join(renderer.runtime, f"standby-{n}.graph")
        if os.path.exists(self.fifo):
            os.unlink(self.fifo)
        os.mkfifo(self.fifo, 0o600)
        with open(self.graph, "w", encoding="utf-8") as f:
            f.write(build_graph(renderer.cfg, profile_shot, renderer.runtime))
        argv = build_command(renderer.cfg, profile_shot, self.graph, renderer.major, fifo=self.fifo)
        log.debug("standby %s: %s", self.profile, " ".join(argv))
        self.proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, start_new_session=True)
        self.born = time.monotonic()

    def alive(self):
        return self.proc.poll() is None

    def feed(self, path):
        """Hand the file to the waiting ffmpeg. False if it isn't listening (dead or still loading: caller waits/retries)."""
        try:
            fd = os.open(self.fifo, os.O_WRONLY | os.O_NONBLOCK)
        except OSError:
            return False
        try:
            os.set_blocking(fd, True)
            os.write(fd, concat_script(path).encode())
        finally:
            os.close(fd)
        return True

    def cleanup(self):
        for f in (self.fifo, self.graph):
            try:
                os.unlink(f)
            except OSError:
                pass


class Renderer:
    """One shot on screen at a time; standbys ready for the next. Thread-safe show()/stop().
    Calls on_give_up(shot) after MAX_FAILS crashes of the same shot."""

    def __init__(self, cfg, runtime, on_give_up=None):
        self.cfg = cfg
        self.runtime = runtime
        self.on_give_up = on_give_up
        self.major = ffmpeg_major(cfg["output"]["ffmpeg"])
        self._lock = threading.RLock()
        self._proc = None
        self._job = None          # Standby whose files belong to the running shot
        self._shot = None
        self._fails = 0
        self._retry_at = None
        self._standbys = {}       # profile -> Standby
        self._want = {}           # profile -> (shot, due): replacement standbys, started a moment after a switch
        self._dying = []          # (proc, due): old shots, stopped once the new one is up (overlap)
        self._n = 0
        self.restarts = 0
        self.switches = 0
        self.since = None
        self.done = False
        self._stop = threading.Event()
        self._watch = threading.Thread(target=self._watcher, name="renderer-watch", daemon=True)
        self._watch.start()

    # -- public -----------------------------------------------------------------------------------------------------

    def warm(self, shots):
        """Pre-start standbys for shots likely to come (e.g. the idle scene, a game still)."""
        with self._lock:
            for s in shots:
                if s.path is not None:
                    self._ensure_standby(s)

    def show(self, shot, force=False):
        with self._lock:
            if not force and self._shot is not None and shot.key() == self._shot.key():
                return  # already on screen (running, drawn once, or waiting for a crash retry)
            self._fails = 0
            self._retry_at = None
            self._switch(shot)

    def stop(self):
        with self._lock:
            for proc, _ in self._dying:
                self._kill(proc)
            self._dying.clear()
            self._kill(self._proc)
            self._release_job()
            self._proc = None
            self._shot = None

    def reset_standbys(self):
        """Config changed (graph, overlays): throw away all standbys; new ones start on demand."""
        with self._lock:
            for sb in self._standbys.values():
                self._kill(sb.proc, hard=True)
                sb.cleanup()
            self._standbys.clear()
            self._want.clear()

    def close(self):
        self._stop.set()
        self.stop()
        self.reset_standbys()

    def draw_once(self, path, timeout=10):
        """Draw one still and wait for it (shutdown screen). Stops whatever runs first."""
        self.stop()
        shot = Shot(path=path, kind="still", label="shutdown")
        graph = os.path.join(self.runtime, "graph-once.txt")
        with open(graph, "w", encoding="utf-8") as f:
            f.write(build_graph(self.cfg, shot, self.runtime))
        try:
            subprocess.run(build_command(self.cfg, shot, graph, self.major), timeout=timeout, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as e:
            log.error("draw_once failed: %s", e)

    def status(self):
        with self._lock:
            running = self._proc is not None and self._proc.poll() is None
            return {
                "pid": self._proc.pid if running else None,
                "showing": None if self._shot is None else {
                    "label": self._shot.label, "mode": self._shot.mode, "file": self._shot.path,
                    "layer": self._shot.layer, "overlays": [o["id"] for o in self._shot.overlays], "since": self.since},
                "done": self.done, "restarts": self.restarts, "switches": self.switches,
                "fallback": self._shot is not None and self._shot.path is None,
                "standbys": sorted(m for m, _ in self._standbys),
            }

    # -- internals --------------------------------------------------------------------------------------------------

    def _ensure_standby(self, shot):
        sb = self._standbys.get(shot.profile)
        if sb is not None and sb.alive():
            return sb
        if sb is not None:
            sb.cleanup()
        while len(self._standbys) >= MAX_STANDBYS:
            oldest = min(self._standbys.values(), key=lambda s: s.born)
            self._kill(oldest.proc, hard=True)
            oldest.cleanup()
            del self._standbys[oldest.profile]
        self._n += 1
        try:
            sb = Standby(self, shot, self._n)
        except (OSError, ValueError) as e:
            log.error("cannot start ffmpeg: %s", e)
            return None
        self._standbys[shot.profile] = sb
        return sb

    def _take_standby(self, shot):
        """Remove and return a standby for this shot's profile (starting one cold if needed)."""
        sb = self._ensure_standby(shot)
        if sb is not None:
            del self._standbys[shot.profile]
        return sb

    def _start_card(self, shot):
        graph = os.path.join(self.runtime, "graph-card.txt")
        with open(graph, "w", encoding="utf-8") as f:
            f.write(build_graph(self.cfg, shot, self.runtime))
        return subprocess.Popen(build_command(self.cfg, shot, graph, self.major),
                                stdin=subprocess.DEVNULL, start_new_session=True)

    def _kill(self, proc, hard=False):
        """Stop an ffmpeg. hard=True for an unfed standby: it sits in open() on its FIFO, where SIGTERM only lands
        after the 1 s timeout (measured: a reload with 2 standbys took 2.1 s), and it has drawn nothing to clean up."""
        if proc is None or proc.poll() is not None:
            return
        if hard:
            try:
                proc.kill()
                proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                pass
            return
        try:
            proc.send_signal(signal.SIGTERM)
            proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=2)
        except OSError:
            pass

    def _release_job(self):
        if self._job is not None:
            self._job.cleanup()
            self._job = None

    def _switch(self, shot):
        old_proc = self._proc
        old_job = self._job
        log.info("show %s (%s)%s", shot.label or shot.path, shot.mode,
                 f" + {','.join(o['id'] for o in shot.overlays)}" if shot.overlays else "")
        # Overlap (new first, old stopped later) only between two VIDEOS: there it hides the new one's ~0.3 s start.
        # If either side is a still, stop the old one first: its last frame stays on the screen until the new one
        # draws, and two live writers (a ticking still = 4 fps redraws) take turns on the screen = flapping
        # (seen with two ticking stills that both had a high-score line).
        old_still = self._shot is not None and self._shot.kind == "still"
        kill_first = shot.kind == "still" or old_still or self.cfg["output"]["switch"] == "kill-first"
        if kill_first:
            t = time.monotonic()
            self._kill(old_proc, hard=True)   # SIGTERM took 316-416 ms on Mara; its last frame stays either way
            if time.monotonic() - t > 0.15:
                log.info("old ffmpeg took %.0f ms to stop", (time.monotonic() - t) * 1000)
            old_proc = None
            for proc, _ in self._dying:
                self._kill(proc)
            self._dying.clear()
        proc, job = None, None
        try:
            if shot.mode == "card":
                proc = self._start_card(shot)
            else:
                job = self._take_standby(shot)
                if job is not None:
                    deadline = time.monotonic() + 3      # a just-started standby needs ~0.3 s to open its FIFO
                    while not job.feed(shot.path):
                        if not job.alive() or time.monotonic() > deadline:
                            log.warning("standby did not take the file (%s)", "dead" if not job.alive() else "timeout")
                            self._kill(job.proc, hard=True)
                            break
                        time.sleep(0.02)
                    proc = job.proc
        except (OSError, ValueError) as e:
            log.error("cannot start ffmpeg: %s", e)
        if old_proc is not None and old_proc.poll() is None:
            # don't block: the watcher stops it once the new one has had time to draw
            self._dying.append((old_proc, time.monotonic() + self.cfg["output"]["overlap_ms"] / 1000))
        if old_job is not None:
            old_job.cleanup()
        self._proc, self._job, self._shot, self.done = proc, job, shot, False
        self.since = time.time()
        self.switches += 1
        if shot.mode != "card":
            # the next one of this kind: started 1 s later, so its ~0.3 s of loading doesn't slow this first frame
            self._want[shot.profile] = (shot, time.monotonic() + 1.0)

    def _watcher(self):
        while not self._stop.wait(0.25):
            give_up = None
            with self._lock:
                now = time.monotonic()
                for item in list(self._dying):
                    if now >= item[1]:
                        self._dying.remove(item)
                        self._kill(item[0])
                for prof, (wshot, due) in list(self._want.items()):
                    if now >= due:
                        del self._want[prof]
                        self._ensure_standby(wshot)
                for prof, sb in list(self._standbys.items()):
                    if not sb.alive():
                        log.warning("standby %s died (code %s)", prof[0], sb.proc.returncode)
                        sb.cleanup()
                        del self._standbys[prof]
                proc, shot = self._proc, self._shot
                if shot is None:
                    continue
                if self._retry_at is not None:
                    if time.monotonic() >= self._retry_at:
                        self._retry_at = None
                        self.restarts += 1
                        self._switch(shot)
                    continue
                if self.done:
                    continue
                rc = -1 if proc is None else proc.poll()
                if rc is None:
                    continue
                if rc == 0 and shot.draws_once:
                    self.done = True
                    self._release_job()
                    log.info("done: %s (left on screen)", shot.label or shot.path)
                    continue
                self._fails += 1
                log.warning("ffmpeg ended (code %s) on %s, fail %d/%d", rc, shot.label or shot.path,
                            self._fails, MAX_FAILS)
                self._proc = None
                self._release_job()
                if self._fails >= MAX_FAILS:
                    give_up = shot
                    self._shot = None
                else:
                    self._retry_at = time.monotonic() + BACKOFF[min(self._fails - 1, len(BACKOFF) - 1)]
            if give_up is not None:
                if give_up.path is not None and self.on_give_up:
                    self.on_give_up(give_up)
                elif give_up.path is not None:
                    self.show(Shot(path=None, label="fallback card", overlays=give_up.overlays))
                else:
                    log.error("even the fallback card fails; check ffmpeg and %s", self.cfg["panel"]["device"])
