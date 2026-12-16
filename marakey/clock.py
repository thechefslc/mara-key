"""Time: the zone Mara Key shows, whether the box's clock is synced, countdown targets and text.
Design: docs/DESIGN.md "Time".

NTP is the box's job (chrony, systemd-timesyncd, ntpd): Mara Key runs sandboxed without the right to set the clock and
only asks the kernel whether it is synced (adjtimex, read-only, the same answer `timedatectl` gives).
"""

import ctypes
import ctypes.util
import datetime
import math
import os
import re
import time
import zoneinfo

TIME_ERROR = 5            # adjtimex(): clock not synchronised (STA_UNSYNC)
_ORIG_TZ = os.environ.get("TZ")
FORMAT_BAD = re.compile(r"['\\{}\n\r]|(?<!%)(%%)*%$")   # quotes, backslashes, braces, newlines, a lone % at the end
STYLES = ("auto", "hms", "dhm", "days")
TARGET_FULL = re.compile(r"(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?")
TARGET_YEARLY = re.compile(r"(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?")


# -- zone -------------------------------------------------------------------------------------------------------------

def check_zone(zone):
    """'' (the box's own) or an IANA name like America/New_York. Raises ValueError."""
    if zone == "":
        return
    if not isinstance(zone, str) or ".." in zone or zone.startswith("/"):
        raise ValueError("time zone must be a name like America/New_York")
    try:
        zoneinfo.ZoneInfo(zone)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError) as e:
        raise ValueError(f"unknown time zone {zone!r}") from e


def apply_zone(zone):
    """TZ for this process and every ffmpeg it starts (drawtext's localtime reads it). '' = the box's own."""
    if zone:
        os.environ["TZ"] = zone
    elif _ORIG_TZ is None:
        os.environ.pop("TZ", None)
    else:
        os.environ["TZ"] = _ORIG_TZ
    time.tzset()


def zone_now():
    """The zone the clock shows now (name if known) + its abbreviation, e.g. ("America/New_York", "EST")."""
    name = os.environ.get("TZ", "").lstrip(":")
    if not name:
        try:
            link = os.readlink("/etc/localtime")
            name = link.split("zoneinfo/", 1)[1] if "zoneinfo/" in link else ""
        except OSError:
            name = ""
    return name or None, time.strftime("%Z")


def zones():
    try:
        return sorted(zoneinfo.available_timezones())
    except OSError:
        return []


# -- formats ----------------------------------------------------------------------------------------------------------

def check_format(fmt):
    """A clock format (strftime) that is safe inside drawtext's %{localtime:...}. Raises ValueError."""
    if not isinstance(fmt, str) or not fmt.strip() or len(fmt) > 64:
        raise ValueError("clock format must be 1..64 characters")
    if FORMAT_BAD.search(fmt):
        raise ValueError("clock format may not contain quotes, backslashes, braces or a lone % at the end")


def sample(fmt, when=None):
    """What the clock shows for this format (C locale, like ffmpeg: English day and month names)."""
    check_format(fmt)
    return time.strftime(fmt, time.localtime(when))


# -- sync -------------------------------------------------------------------------------------------------------------

class SyncCheck:
    """Is the box's clock synced? True / False / None (can't tell: then Mara Key shows the clock anyway)."""

    def __init__(self):
        self._adjtimex = None
        try:
            libc = ctypes.CDLL(ctypes.util.find_library("c") or None, use_errno=True)
            self._adjtimex = libc.adjtimex
            self._buf = ctypes.create_string_buffer(512)   # struct timex is ~208 bytes; modes = 0 = only read
        except (OSError, AttributeError):
            pass

    def synced(self):
        if self._adjtimex is None:
            return None
        ctypes.memset(self._buf, 0, len(self._buf))
        r = self._adjtimex(self._buf)
        if r < 0:
            return None
        return r != TIME_ERROR

    @staticmethod
    def service():
        """Which time service the box most likely runs (a guess from its config files; shown on the page)."""
        for path, name in (("/etc/chrony", "chrony"), ("/etc/chrony.conf", "chrony"), ("/etc/ntpsec", "ntpsec"),
                           ("/etc/ntp.conf", "ntpd"), ("/etc/systemd/timesyncd.conf", "systemd-timesyncd")):
            if os.path.exists(path):
                return name
        return None


# -- countdowns -------------------------------------------------------------------------------------------------------

def check_target(target):
    """'timer' (started from the page/API), 'YYYY-MM-DD HH:MM[:SS]' or yearly 'MM-DD HH:MM[:SS]'. Raises ValueError."""
    if target == "timer":
        return
    m = TARGET_FULL.fullmatch(target or "") or TARGET_YEARLY.fullmatch(target or "")
    if not m:
        raise ValueError("countdown must be \"timer\", \"YYYY-MM-DD HH:MM\" or yearly \"MM-DD HH:MM\"")
    try:
        _to_unix(target, 2028)   # a leap year, so 02-29 passes
    except ValueError as e:
        raise ValueError(f"countdown {target!r}: {e}") from e


def _to_unix(target, year):
    m = TARGET_FULL.fullmatch(target)
    if m:
        y, mo, d, h, mi, s = (int(x or 0) for x in m.groups())
    else:
        mo, d, h, mi, s = (int(x or 0) for x in TARGET_YEARLY.fullmatch(target).groups())
        y = year
    # naive local time in the zone Mara Key shows (apply_zone set TZ), like the clock overlay
    return datetime.datetime(y, mo, d, h, mi, s).timestamp()


def target_time(target, now, hold=0):
    """Unix time of a config target (None for 'timer'). Yearly targets give the next one whose end hold isn't over."""
    if target == "timer":
        return None
    if TARGET_FULL.fullmatch(target):
        return _to_unix(target, 0)
    year = time.localtime(now).tm_year
    for y in range(year - 1, year + 9):   # 02-29 waits for the next leap year
        try:
            t = _to_unix(target, y)
        except ValueError:     # 02-29 in a common year
            continue
        if now - t < hold:
            return t
    return None


def parse_until(value):
    """API 'until': Unix seconds or a local 'YYYY-MM-DD HH:MM[:SS]'. Raises ValueError."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    s = str(value).strip()
    if re.fullmatch(r"\d+(\.\d+)?", s):
        return float(s)
    if TARGET_FULL.fullmatch(s):
        return _to_unix(s, 0)
    raise ValueError("until must be Unix seconds or \"YYYY-MM-DD HH:MM\"")


def left_text(seconds, style="auto"):
    """Time left as text. Whole seconds rounded UP (shows 0:01 in the last second, ends at 0)."""
    t = max(0, int(math.ceil(seconds - 1e-6)))
    d, rem = divmod(t, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)
    if style == "hms":
        return f"{d * 24 + h}:{m:02d}:{s:02d}"
    if style == "days":
        n = max(1, math.ceil(t / 86400))
        return f"{n} day" + ("" if n == 1 else "s")
    if style == "dhm":
        parts = ([f"{d} d"] if d else []) + ([f"{h} h"] if d or h else []) + [f"{m} min"]
        return " ".join(parts) if t >= 60 else f"{s} s"
    if d:
        return f"{d} d {h} h"
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"
