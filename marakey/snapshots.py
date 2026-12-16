"""Snapshots of the page's settings (settings.toml), for "Reset to defaults" and its way back (docs/WEB.md).

Every reset, page-changes drop and restore first copies settings.toml into snapshots/ next to it, so nothing the page
did is ever lost: Restore puts any snapshot back (after taking one of what is there now). config.toml is never
touched: it is hand-owned, and in defaults mode it is simply not used for the look (config.DEFAULTS_KEEP).
"""

import json
import os
import re
import time
import tomllib

KEEP = 30                                     # newest snapshots kept; older ones are deleted
NAME = re.compile(r"settings-\d{8}-\d{6}(-\d{1,3})?\.toml")
DEFAULTS_TABLE = "[base]\ndefaults = true\n"
HEAD = "# Mara Key settings snapshot: "
PICKS = "# picks: "                           # the overlay preset + hand show/hide (state file), as JSON


def folder(cfg):
    return os.path.join(os.path.dirname(cfg["web"]["settings"]), "snapshots")


def _write(path, data):
    tmp = path + ".new"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def take(cfg, why, picks=None):
    """Copy settings.toml (missing = empty) into a new snapshot, with the overlay picks; returns its file name."""
    src, d = cfg["web"]["settings"], folder(cfg)
    os.makedirs(d, exist_ok=True)
    try:
        with open(src, "rb") as f:
            data = f.read()
    except FileNotFoundError:
        data = b""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    same = [n for n in os.listdir(d) if NAME.fullmatch(n) and n[9:24] == stamp]   # more than one this second:
    top = max((int(n[25:-5]) if n[24] == "-" else 1 for n in same), default=0)      # number on (never reuse one)
    name = f"settings-{stamp}.toml" if not top else f"settings-{stamp}-{top + 1}.toml"
    head = f"{HEAD}{why.replace(chr(10), ' ')[:120]}\n".encode()
    if picks:
        head += f"{PICKS}{json.dumps(picks, sort_keys=True)}\n".encode()
    _write(os.path.join(d, name), head + data)
    for old in listing(cfg)[KEEP:]:
        try:
            os.unlink(os.path.join(d, old["name"]))
        except OSError:
            pass
    return name


def _read(path):
    with open(path, "rb") as f:
        raw = f.read()
    why = ""
    first = raw.split(b"\n", 1)[0].decode("utf-8", "replace")
    if first.startswith(HEAD):
        why = first[len(HEAD):]
    return raw, why


def picks_of(raw):
    """The overlay picks saved with a snapshot, or None."""
    for line in raw.split(b"\n")[:3]:
        if line.startswith(PICKS.encode()):
            try:
                p = json.loads(line[len(PICKS):])
            except ValueError:
                return None
            return p if isinstance(p, dict) else None
    return None


def listing(cfg):
    """Snapshots, newest first: {name, time (YYYY-MM-DD HH:MM:SS), why, defaults (was in defaults mode), sections}."""
    d = folder(cfg)
    try:
        names = [n for n in os.listdir(d) if NAME.fullmatch(n)]
    except FileNotFoundError:
        return []
    out = []
    def order(n):   # settings-YYYYMMDD-HHMMSS[-N].toml: time, then N (no N = 1)
        return n[9:24], int(n[25:-5]) if n[24] == "-" else 1

    for n in sorted(names, key=order, reverse=True):
        table, why = None, ""
        try:
            raw, why = _read(os.path.join(d, n))
            table = tomllib.loads(raw.decode())
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
            pass
        s = n[9:24]
        base = (table or {}).get("base") or {}
        out.append({"name": n, "time": f"{s[0:4]}-{s[4:6]}-{s[6:8]} {s[9:11]}:{s[11:13]}:{s[13:15]}", "why": why,
                    "defaults": bool(base.get("defaults")), "own_art": base.get("own_art") is not False,
                    "sections": sorted(k for k in (table or {}) if k != "base"), "ok": table is not None})
    return out


def reset(cfg, picks=None, own_art=True):
    """Snapshot, then settings.toml = defaults mode only (own_art=False: only the default art too). Returns the
    snapshot's name."""
    name = take(cfg, "before Reset to defaults", picks)
    _write(cfg["web"]["settings"], (DEFAULTS_TABLE + ("" if own_art else "own_art = false\n")).encode())
    return name


def drop(cfg, picks=None):
    """Snapshot, then remove settings.toml (back to config.toml alone). Returns the snapshot's name."""
    name = take(cfg, "before Reset page changes", picks)
    try:
        os.unlink(cfg["web"]["settings"])
    except FileNotFoundError:
        pass
    return name


def read(cfg, name):
    """A snapshot's settings table (ValueError: bad name / missing / unreadable)."""
    if not NAME.fullmatch(name or ""):
        raise ValueError("not a snapshot name")
    try:
        raw, _ = _read(os.path.join(folder(cfg), name))
        return raw, tomllib.loads(raw.decode())
    except FileNotFoundError:
        raise ValueError(f"no snapshot {name}")
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise ValueError(f"snapshot {name} can't be read: {e}")


def restore(cfg, name, raw, picks=None):
    """Snapshot what is there now (with its picks), then write the snapshot's settings back as settings.toml.
    Returns the new snapshot."""
    before = take(cfg, f"before restoring {name}", picks)
    body = b"\n".join(line for line in raw.split(b"\n")
                      if not line.startswith((HEAD.encode(), PICKS.encode())))
    if body.strip():
        _write(cfg["web"]["settings"], body)
    else:
        try:
            os.unlink(cfg["web"]["settings"])
        except FileNotFoundError:
            pass
    return before
