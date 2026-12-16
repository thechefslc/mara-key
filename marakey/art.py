"""The page's art uploads and the list of games that had no marquee of their own.

Uploads go ONLY to art.uploads (same layout as art.root: scenes/, alerts/, <system>/<rom>.*), never to the
hand-placed art folder. The service may write there and nowhere else (install.sh adds the folder to the systemd
sandbox). A file is streamed to a hidden temp name, must decode as a picture or video (one frame through ffmpeg),
then is renamed into place. Names are plain names (library.check_name), never paths.
Spec: docs/WEB.md "Art", docs/API.md "Art".
"""

import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import threading
import time

from .library import check_name, BadName, kind_of

log = logging.getLogger(__name__)

FOLDER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")   # scenes, alerts or a system name
CHUNK = 1 << 20
FREE_KEEP = 200 << 20      # leave this much disk free
PROBE_TIMEOUT = 60
MISSING_MAX = 1000


class ArtError(Exception):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status, self.msg = status, msg


def uploads_dir(cfg):
    return cfg["art"]["uploads"] or ""


def writable(cfg):
    d = uploads_dir(cfg)
    return bool(d) and os.path.isdir(d) and os.access(d, os.W_OK | os.X_OK)


def status(cfg):
    d = uploads_dir(cfg)
    free = None
    if d and os.path.isdir(d):
        try:
            free = shutil.disk_usage(d).free
        except OSError:
            pass
    return {"folder": d, "enabled": bool(d), "writable": writable(cfg), "max_mb": cfg["art"]["max_upload_mb"],
            "free_mb": None if free is None else free >> 20, "extensions": cfg["art"]["extensions"],
            "fix": None if not d or writable(cfg) else
            "the service can't write there: run the installer again (sudo sh scripts/install.sh), it creates the "
            "folder and allows it"}


def _folder(folder):
    if not isinstance(folder, str) or not FOLDER.fullmatch(folder):
        raise ArtError(400, "folder: scenes, alerts or a system name (letters, digits, - _ .)")
    return folder


def _name(name):
    try:
        name = check_name(str(name).strip())
    except BadName as e:
        raise ArtError(400, f"name: {e}")
    if len(name) > 120:
        raise ArtError(400, "name: up to 120 characters")
    return name


def _inside(root, path):
    root, path = os.path.realpath(root), os.path.realpath(path)
    if os.path.commonpath([root, path]) != root or path == root:
        raise ArtError(400, "not inside the upload folder")
    return path


def _same_stem(d, name):
    """Files in d whose name without extension is name (any case): one picture/video per name."""
    try:
        return [f for f in os.listdir(d) if not f.startswith(".") and "." in f and f.rsplit(".", 1)[0].lower() == name.lower()]
    except OSError:
        return []


def _probe(cfg, path):
    """True when ffmpeg decodes one video frame (pictures count as video). The panel would play it the same way."""
    cmd = [cfg["output"]["ffmpeg"], "-nostdin", "-v", "error", "-i", path, "-frames:v", "1", "-f", "null", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=PROBE_TIMEOUT, preexec_fn=lambda: os.nice(10))
    except (OSError, subprocess.TimeoutExpired) as e:
        log.info("upload probe failed: %s", e)
        return False, str(e)
    err = r.stderr.decode(errors="replace").strip().splitlines()
    return r.returncode == 0, (err[-1] if err else "")


class Uploads:
    """One upload at a time (a Pi has one SD card); rename/delete only inside the upload folder."""

    def __init__(self):
        self._busy = threading.Lock()

    def save(self, cfg, folder, name, ext, stream, length, replace=False):
        d0 = uploads_dir(cfg)
        if not d0:
            raise ArtError(404, "uploads are off (art.uploads = \"\" in config.toml)")
        if not writable(cfg):
            raise ArtError(409, status(cfg)["fix"])
        folder, name = _folder(folder), _name(name)
        ext = str(ext or "").lower().lstrip(".")
        if ext not in [e.lower() for e in cfg["art"]["extensions"]]:
            raise ArtError(400, f"file type .{ext or '?'}: one of {', '.join(cfg['art']['extensions'])}")
        limit = cfg["art"]["max_upload_mb"] << 20
        if not length:
            raise ArtError(411, "send the file as the body, with its Content-Length")
        if length > limit:
            raise ArtError(413, f"too big: {length >> 20} MB, the limit is {cfg['art']['max_upload_mb']} MB (art.max_upload_mb)")
        if shutil.disk_usage(d0).free < length + FREE_KEEP:
            raise ArtError(507, "not enough free disk space for that")
        d = _inside(d0, os.path.join(d0, folder))
        old = _same_stem(d, name)
        if old and not replace:
            raise ArtError(409, f"{folder}/{old[0]} is already uploaded: replace it, or pick another name")
        if not self._busy.acquire(blocking=False):
            raise ArtError(409, "another upload is running: try again when it's done")
        tmp = None
        try:
            os.makedirs(d, exist_ok=True)
            tmp = os.path.join(d, f".upload-{secrets.token_hex(6)}.{ext}")
            got = 0
            with open(tmp, "wb") as f:
                while got < length:
                    chunk = stream.read(min(CHUNK, length - got))
                    if not chunk:
                        break
                    f.write(chunk)
                    got += len(chunk)
            if got != length:
                raise ArtError(400, f"upload cut short ({got} of {length} bytes)")
            ok, why = _probe(cfg, tmp)
            if not ok:
                log.info("upload %s/%s.%s refused: ffmpeg can't show it: %s", folder, name, ext, why)
                raise ArtError(415, f"that .{ext} isn't a picture or video Mara Key can show (damaged, or not what its name says)")
            for f in _same_stem(d, name):
                os.unlink(os.path.join(d, f))
            final = os.path.join(d, f"{name}.{ext}")
            os.chmod(tmp, 0o664)
            os.replace(tmp, final)
            tmp = None
            log.info("art uploaded: %s/%s.%s (%d KB)%s", folder, name, ext, length >> 10, " (replaced)" if old else "")
            return {"folder": folder, "name": name, "file": f"{name}.{ext}", "rel": f"{folder}/{name}.{ext}",
                    "size": length, "kind": kind_of(final), "replaced": bool(old)}
        finally:
            if tmp:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
            self._busy.release()

    def _existing(self, cfg, rel):
        d0 = uploads_dir(cfg)
        if not d0:
            raise ArtError(404, "uploads are off")
        parts = str(rel or "").split("/")
        if len(parts) != 2:
            raise ArtError(400, "file: folder/name.ext inside the upload folder")
        folder, f = _folder(parts[0]), _name(parts[1])
        path = _inside(d0, os.path.join(d0, folder, f))
        if not os.path.isfile(path):
            raise ArtError(404, f"no uploaded file {folder}/{f} (only uploads can be changed here)")
        return d0, folder, f, path

    def delete(self, cfg, rel):
        _, folder, f, path = self._existing(cfg, rel)
        try:
            os.unlink(path)
        except OSError as e:
            raise ArtError(500, f"can't delete: {e}")
        log.info("art upload deleted: %s/%s", folder, f)

    def rename(self, cfg, rel, to_folder, to_name):
        d0, folder, f, path = self._existing(cfg, rel)
        to_folder, to_name = _folder(to_folder or folder), _name(to_name)
        ext = f.rsplit(".", 1)[1] if "." in f else ""
        d = _inside(d0, os.path.join(d0, to_folder))
        clash = [x for x in _same_stem(d, to_name) if not (to_folder == folder and x == f)]
        if clash:
            raise ArtError(409, f"{to_folder}/{clash[0]} already exists")
        os.makedirs(d, exist_ok=True)
        new = os.path.join(d, f"{to_name}.{ext}" if ext else to_name)
        os.replace(path, new)
        log.info("art upload renamed: %s/%s -> %s/%s", folder, f, to_folder, os.path.basename(new))
        return {"rel": f"{to_folder}/{os.path.basename(new)}"}


class Missing:
    """Games the cabinet asked for that had no marquee of their own (showed the system default or idle).
    Kept in the state folder, so the list survives a restart; a game drops off once it has art."""

    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self.items = {}
        try:
            with open(path) as f:
                for it in json.load(f).get("games", []):
                    self.items[(it["system"], it["rom"])] = it
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass

    def record(self, system, rom, match):
        with self._lock:
            key = (system, rom)
            now = int(time.time())
            new = key not in self.items
            it = self.items.setdefault(key, {"system": system, "rom": rom, "count": 0, "first": now})
            it.update(count=it["count"] + 1, last=now, match=match)
            if new:
                if len(self.items) > MISSING_MAX:
                    for k in sorted(self.items, key=lambda k: self.items[k]["last"])[:len(self.items) - MISSING_MAX]:
                        del self.items[k]
                self._save()

    def drop(self, system=None, rom=None):
        with self._lock:
            if system is None:
                self.items.clear()
            else:
                self.items.pop((system, rom), None)
            self._save()

    def listing(self, lib):
        """Still missing (art may have arrived since), most asked first."""
        with self._lock:
            items = [dict(v) for v in self.items.values()]
        out = []
        for it in items:
            try:
                path, match = lib.game(it["system"], it["rom"])
            except BadName:
                continue
            if match in ("exact", "alias"):
                continue
            it["now"] = match
            out.append(it)
        return sorted(out, key=lambda x: (-x["count"], -x["last"]))

    def _save(self):
        if not self.path:
            return
        tmp = f"{self.path}.new"
        try:
            with open(tmp, "w") as f:
                json.dump({"games": list(self.items.values())}, f)
            os.replace(tmp, self.path)
        except OSError as e:
            log.info("can't save the missing-art list: %s", e)
