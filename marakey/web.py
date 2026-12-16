"""The config page's helpers: password + sessions, the log ring buffer, CPU/temperature, the page's files.

Spec: docs/WEB.md. Standard library only. Anyone on the LAN can look; changes need the password (or api.token).
"""

import collections
import glob
import hashlib
import hmac
import logging
import os
import secrets
import threading
import time

PAGE_DIR = os.path.join(os.path.dirname(__file__), "page")
PAGE_FILES = {"index.html": "text/html; charset=utf-8", "app.js": "text/javascript; charset=utf-8",
              "editor.js": "text/javascript; charset=utf-8", "time.js": "text/javascript; charset=utf-8",
              "settings.js": "text/javascript; charset=utf-8", "art.js": "text/javascript; charset=utf-8",
              "widgets.js": "text/javascript; charset=utf-8", "setup.html": "text/html; charset=utf-8",
              "setup.js": "text/javascript; charset=utf-8", "holidays.js": "text/javascript; charset=utf-8",
              "pack.js": "text/javascript; charset=utf-8",
              "style.css": "text/css; charset=utf-8", "icon.svg": "image/svg+xml"}
COOKIE = "marakey_session"
SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1}     # ~50 ms on a desktop, ~0.3 s on an H618: fine for a login
MIN_PASSWORD = 8
# scrypt takes ~16 MB + ~0.3 s on an H618: at most this many checks at once (a burst of logins can't eat the RAM;
# the 5-wrong-tries brake only counts answers already given)
CHECKS = threading.BoundedSemaphore(2)


# -- password ---------------------------------------------------------------------------------------------------------

def hash_password(password):
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, dklen=32, maxmem=64 * 1024 * 1024, **SCRYPT)
    return f"scrypt${SCRYPT['n']}${SCRYPT['r']}${SCRYPT['p']}${salt.hex()}${h.hex()}"


def check_password(password, stored):
    try:
        kind, n, r, p, salt, want = stored.strip().split("$")
        if kind != "scrypt":
            return False
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(want) // 2, maxmem=64 * 1024 * 1024)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got.hex(), want)


def read_password(path):
    """The stored hash, or None when no password is set."""
    try:
        with open(path) as f:
            s = f.read().strip()
    except OSError:
        return None
    return s or None


def write_password(path, password):
    """Hash + write (0600, atomic). If run as root, the file goes to whoever owns its folder (the service user)."""
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"password needs at least {MIN_PASSWORD} characters")
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    tmp = f"{path}.new"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(hash_password(password) + "\n")
    if os.geteuid() == 0:
        st = os.stat(d)
        os.chown(tmp, st.st_uid, st.st_gid)
    os.replace(tmp, path)


class Sessions:
    """Login sessions in memory (a restart logs everyone out), plus a brake on password guessing."""

    def __init__(self):
        self._s = {}           # token -> expires (monotonic)
        self._fails = collections.defaultdict(list)   # client ip -> monotonic times of wrong passwords
        self._lock = threading.Lock()

    def new(self, hours):
        tok = secrets.token_urlsafe(32)
        with self._lock:
            now = time.monotonic()
            self._s = {t: e for t, e in self._s.items() if e > now}
            self._s[tok] = now + hours * 3600
        return tok

    def valid(self, tok):
        if not tok:
            return False
        with self._lock:
            e = self._s.get(tok)
            return e is not None and e > time.monotonic()

    def drop(self, tok):
        with self._lock:
            self._s.pop(tok, None)

    def drop_all(self):
        with self._lock:
            self._s.clear()

    def blocked(self, ip, window=300, limit=5):
        """True after `limit` wrong passwords from one address in `window` seconds."""
        with self._lock:
            now = time.monotonic()
            self._fails[ip] = [t for t in self._fails[ip] if now - t < window]
            return len(self._fails[ip]) >= limit

    def failed(self, ip):
        with self._lock:
            self._fails[ip].append(time.monotonic())

    def cleared(self, ip):
        with self._lock:
            self._fails.pop(ip, None)


def cookie_token(headers):
    for part in (headers.get("Cookie") or "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == COOKIE:
            return v
    return None


# -- log ring buffer --------------------------------------------------------------------------------------------------

class RingLog(logging.Handler):
    """The last lines of the service's own log (the service user can't read the journal)."""

    def __init__(self, size=200):
        super().__init__(level=logging.INFO)
        self.lines = collections.deque(maxlen=size)
        self.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S"))

    def emit(self, record):
        try:
            self.lines.append(self.format(record).splitlines()[0][:400])
        except Exception:   # pragma: no cover - never let logging break the service
            pass

    def tail(self, n=50):
        return list(self.lines)[-n:]


RING = RingLog()


# -- CPU + temperature (from /proc and /sys, no extra deps) -----------------------------------------------------------

def _cpu_times():
    with open("/proc/stat") as f:
        vals = [int(x) for x in f.readline().split()[1:]]
    idle = vals[3] + (vals[4] if len(vals) > 4 else 0)
    return sum(vals), idle


def _proc_ticks(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            rest = f.read().rsplit(")", 1)[1].split()
        return int(rest[11]) + int(rest[12])   # utime + stime
    except (OSError, IndexError, ValueError):
        return None


class SysInfo:
    """CPU % since the last call (whole box, Mara Key itself, the ffmpeg on screen) + hottest thermal zone."""

    def __init__(self, thermal_glob="/sys/class/thermal/thermal_zone*/temp"):
        self.thermal_glob = thermal_glob
        self._last = None
        self._out = None
        self._lock = threading.Lock()
        self.hz = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
        self.ncpu = os.cpu_count() or 1

    def temp_c(self):
        best = None
        for p in glob.glob(self.thermal_glob):
            try:
                with open(p) as f:
                    v = int(f.read().strip()) / 1000
            except (OSError, ValueError):
                continue
            best = v if best is None else max(best, v)
        return None if best is None else round(best, 1)

    def sample(self, ffmpeg_pid=None, min_gap=2.0):
        """Reused for min_gap seconds, so several open pages see the same steady numbers (not 0.1 s slices)."""
        with self._lock:
            if self._out and time.monotonic() - self._out[0] < min_gap:
                return dict(self._out[1])
        out = self._sample(ffmpeg_pid)
        if out["cpu_pct"] is not None:
            with self._lock:
                self._out = (time.monotonic(), out)
        return out

    def _sample(self, ffmpeg_pid=None):
        try:
            total, idle = _cpu_times()
        except OSError:
            return {"cpu_pct": None, "self_pct": None, "ffmpeg_pct": None, "temp_c": self.temp_c(), "cores": self.ncpu}
        now = time.monotonic()
        me, ff = _proc_ticks(os.getpid()), _proc_ticks(ffmpeg_pid) if ffmpeg_pid else None
        out = {"cpu_pct": None, "self_pct": None, "ffmpeg_pct": None, "temp_c": self.temp_c(), "cores": self.ncpu}
        with self._lock:
            last, self._last = self._last, (now, total, idle, me, ffmpeg_pid, ff)
        if last and total > last[1]:
            dt_all = total - last[1]
            out["cpu_pct"] = round(100 * (1 - (idle - last[2]) / dt_all), 1)
            secs = now - last[0]
            if secs > 0.2:
                # per-process: % of ONE core (like top), so 110 = a core and a bit
                if me is not None and last[3] is not None:
                    out["self_pct"] = round(100 * (me - last[3]) / self.hz / secs, 1)
                if ff is not None and last[4] == ffmpeg_pid and last[5] is not None:
                    out["ffmpeg_pct"] = round(100 * (ff - last[5]) / self.hz / secs, 1)
        try:
            out["load"] = [round(x, 2) for x in os.getloadavg()]
        except OSError:
            out["load"] = None
        return out


# -- the page's files -------------------------------------------------------------------------------------------------

_cache = {}


def page_file(name):
    """(content type, bytes) of a shipped page file, or None. Names come from a fixed list: never a path."""
    ctype = PAGE_FILES.get(name)
    if ctype is None:
        return None
    if name not in _cache:
        with open(os.path.join(PAGE_DIR, name), "rb") as f:
            _cache[name] = f.read()
    return ctype, _cache[name]
