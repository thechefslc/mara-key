"""Import marquees from a download link: the page pastes a link, we download it in the background and unpack
the pictures + videos into <pack folder>/imported/<name>/, where the pack matcher finds them (rom- or title-named).

The service writes ONLY in that imported/ folder; the rest of the pack folder stays read-only to it. One import at
a time. Links: https only; a .zip (one level of zips inside is unpacked too) or one picture/video; an archive.org
item page ("/details/<id>") lists the item's zips to pick from. We ship no packs and no links.

Safety: no paths outside the import's folder (absolute, "..", drive letters, links are skipped), only picture/video
files kept, caps on file count, unpacked size and the download (pack.import_max_gb), a free-space check before the
download and before unpacking, the zip deleted afterwards. A dropped connection resumes (HTTP Range).
"""
import json
import logging
import os
import re
import shutil
import stat
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from . import __version__
from .pack import MAX_FILES

log = logging.getLogger(__name__)

FOLDER = "imported"            # inside pack.folder
CHUNK = 1 << 20
TIMEOUT_S = 30
RETRIES = 5                    # resumes after a dropped connection
MARGIN = 512 << 20             # free space left over after an import
MAX_URL = 2000
NAME_OK = re.compile(r"[^A-Za-z0-9 ._()&+,'-]+")
ARCHIVE_ITEM = re.compile(r"^/details/([A-Za-z0-9._-]+)")
NOT_ZIP = {".7z": "7-Zip", ".rar": "RAR", ".tar": "tar", ".gz": "gzip", ".tgz": "tar.gz", ".xz": "xz", ".bz2": "bzip2"}
MAGIC = {b"7z\xbc\xaf": "7-Zip", b"Rar!": "RAR"}
UA = f"MaraKey/{__version__} (marquee pack import)"


class ImportError_(Exception):
    """A reason the import stopped, worded for the page."""


def clean_name(s):
    """A folder name from a file name: safe characters only, no dots in front, at most 80."""
    s = NAME_OK.sub(" ", s).strip(" .")
    s = re.sub(r"\s+", " ", s)[:80].strip(" .")
    return s or "import"


def safe_member(name):
    """A zip member's path as parts we may write, or None (absolute, "..", drive letter, empty)."""
    n = name.replace("\\", "/")
    if n.startswith("/") or re.match(r"^[A-Za-z]:", n):
        return None
    parts = [p for p in n.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts) or any(p.startswith(".") for p in parts):
        return None
    return parts


def check_url(url, allow_http=False):
    url = str(url or "").strip()
    if not url or len(url) > MAX_URL or any(c.isspace() for c in url):
        raise ImportError_("paste a download link (https://...)")
    u = urllib.parse.urlsplit(url)
    if u.scheme != "https" and not (allow_http and u.scheme == "http"):
        raise ImportError_("only https:// links")
    if not u.hostname:
        raise ImportError_("that link has no host")
    if u.username or u.password:
        raise ImportError_("links with a user name or password are not taken")
    return url


class Importer:
    """One import at a time, in a thread. state() is what the page shows."""

    def __init__(self, cfg, on_done=None, allow_http=False):
        self.on_done = on_done                 # called after files were added or removed (the pack rescans)
        self.allow_http = allow_http           # tests only
        self._lock = threading.Lock()
        self._cancel = threading.Event()
        self._thread = None
        self._st = {"state": "idle"}
        self.configure(cfg)

    def configure(self, cfg):
        p = cfg["pack"]
        self.folder = os.path.join(p["folder"], FOLDER)
        self.max_bytes = int(float(p.get("import_max_gb", 20)) * (1 << 30))
        self.exts = {e.lower() for e in cfg["art"]["extensions"]}

    # -- what the page sees -------------------------------------------------------------------------------------

    def state(self):
        with self._lock:
            st = dict(self._st)
        st["on"] = self.max_bytes > 0
        st["folder"] = self.folder
        st["imported"] = self.listing()
        return st

    def _set(self, **kw):
        with self._lock:
            self._st.update(kw)

    def busy(self):
        return self._thread is not None and self._thread.is_alive()

    def listing(self):
        """Imported folders: [{name, files, mb}]."""
        out = []
        try:
            names = sorted(n for n in os.listdir(self.folder) if not n.startswith(".")
                           and os.path.isdir(os.path.join(self.folder, n)))
        except OSError:
            return out
        for n in names:
            files = size = 0
            for root, _, fs in os.walk(os.path.join(self.folder, n)):
                for f in fs:
                    files += 1
                    try:
                        size += os.path.getsize(os.path.join(root, f))
                    except OSError:
                        pass
            out.append({"name": n, "files": files, "mb": round(size / (1 << 20), 1)})
        return out

    # -- start / cancel / delete --------------------------------------------------------------------------------

    def start(self, url, name=None):
        if self.max_bytes <= 0:
            raise ImportError_("imports are off on this box (pack.import_max_gb = 0 in config.toml)")
        url = check_url(url, self.allow_http)
        if self.busy():
            raise ImportError_("an import is already running: wait or cancel it")
        self._cancel.clear()
        with self._lock:
            self._st = {"state": "starting", "url": url, "started": time.time()}
        self._thread = threading.Thread(target=self._run, args=(url, name), name="pack-import", daemon=True)
        self._thread.start()

    def cancel(self):
        if not self.busy():
            return False
        self._cancel.set()
        return True

    def delete(self, name):
        if self.busy():
            raise ImportError_("wait for the running import first")
        if name not in [x["name"] for x in self.listing()]:
            raise ImportError_(f"no imported folder {name!r}")
        shutil.rmtree(os.path.join(self.folder, name))
        log.info("pack import: deleted %s", name)
        if self.on_done:
            self.on_done()

    def wait(self, timeout=None):
        if self._thread:
            self._thread.join(timeout)

    # -- the work -----------------------------------------------------------------------------------------------

    def _run(self, url, name):
        tmp = None
        try:
            os.makedirs(self.folder, exist_ok=True)
            u = urllib.parse.urlsplit(url)
            m = ARCHIVE_ITEM.match(u.path) if u.hostname in ("archive.org", "www.archive.org") else None
            if m:
                self._set(state="looking", what=f"archive.org item {m.group(1)}")
                choices = self._archive_item(m.group(1))
                if len(choices) != 1:
                    self._set(state="choose", choices=choices, finished=time.time(),
                              what=f"{len(choices)} zip files in archive.org item {m.group(1)}: pick one")
                    return
                url = choices[0]["url"]
                self._set(url=url)
            base = urllib.parse.unquote(os.path.basename(urllib.parse.urlsplit(url).path)) or "download"
            ext = os.path.splitext(base)[1].lower()
            if ext in NOT_ZIP:
                raise ImportError_(f"{NOT_ZIP[ext]} files can't be unpacked here: use a .zip (or unpack it on a "
                                   "computer and copy the folder into the pack folder)")
            name = clean_name(name or os.path.splitext(base)[0])
            tmp = os.path.join(self.folder, f".{name}.part")
            self._download(url, tmp)
            if self._cancel.is_set():
                raise ImportError_("cancelled")
            dest = self._free_name(name)
            if zipfile.is_zipfile(tmp):
                files, skipped = self._unpack(tmp, dest)
            else:
                with open(tmp, "rb") as f:
                    head = f.read(8)
                kind = next((v for k, v in MAGIC.items() if head.startswith(k)), None)
                if kind:
                    raise ImportError_(f"that is a {kind} file, not a zip: it can't be unpacked here")
                if ext.lstrip(".") not in self.exts:
                    raise ImportError_("that link is neither a zip nor a picture/video "
                                       f"({', '.join(sorted(self.exts))})")
                os.makedirs(dest)
                os.replace(tmp, os.path.join(dest, clean_name(os.path.splitext(base)[0]) + ext))
                files, skipped = 1, 0
            if not files:
                shutil.rmtree(dest, ignore_errors=True)
                raise ImportError_(f"no pictures or videos in it ({skipped} other files skipped)")
            log.info("pack import: %s -> %s (%d files, %d skipped)", url, dest, files, skipped)
            self._set(state="done", name=os.path.basename(dest), files=files, skipped=skipped, finished=time.time())
            if self.on_done:
                self.on_done()
        except ImportError_ as e:
            self._set(state="cancelled" if str(e) == "cancelled" else "failed", error=str(e), finished=time.time())
            log.warning("pack import: %s: %s", url, e)
        except (zipfile.BadZipFile, zipfile.LargeZipFile, EOFError) as e:
            self._set(state="failed", error=f"the zip is damaged ({e}): download it again", finished=time.time())
            log.warning("pack import: %s: damaged zip: %s", url, e)
        except Exception as e:   # never take the player down
            self._set(state="failed", error=f"{type(e).__name__}: {e}", finished=time.time())
            log.exception("pack import failed: %s", url)
        finally:
            if tmp and os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    def _free_name(self, name):
        dest, n = os.path.join(self.folder, name), 2
        while os.path.exists(dest):
            dest, n = os.path.join(self.folder, f"{name} ({n})"), n + 1
        return dest

    def _free(self):
        return shutil.disk_usage(self.folder).free

    def _open(self, url, start=0):
        req = urllib.request.Request(url, headers={"User-Agent": UA, **({"Range": f"bytes={start}-"} if start else {})})
        try:
            return urllib.request.urlopen(req, timeout=TIMEOUT_S)
        except urllib.error.HTTPError as e:
            raise ImportError_(f"the server said {e.code} {e.reason}") from e
        except (urllib.error.URLError, OSError) as e:
            reason = getattr(e, "reason", e)
            raise ImportError_(f"can't reach {urllib.parse.urlsplit(url).hostname}: {reason} "
                               "(no internet on this box, or a firewall?)") from e

    def _archive_item(self, ident):
        with self._open(f"https://archive.org/metadata/{ident}") as r:
            meta = json.loads(r.read(8 << 20).decode("utf-8", "replace"))
        files = [f for f in meta.get("files") or [] if str(f.get("name", "")).lower().endswith(".zip")]
        if not files:
            raise ImportError_(f"archive.org item {ident}: no zip files in it (or no such item)")
        return [{"name": f["name"], "mb": round(int(f.get("size") or 0) / (1 << 20), 1),
                 "url": f"https://archive.org/download/{ident}/{urllib.parse.quote(f['name'])}"} for f in files[:200]]

    def _download(self, url, path):
        got, total, tries, t0 = 0, None, 0, time.time()
        if os.path.exists(path):
            os.remove(path)
        while True:
            try:
                r = self._open(url, got)
            except ImportError_:
                tries += 1
                if not got or tries > RETRIES:
                    raise
                if self._cancel.wait(min(2 ** tries, 30)):
                    return
                continue
            with r:
                if got and r.status != 206:
                    got = 0                                    # the server can't resume: start over
                if total is None:
                    n = r.headers.get("Content-Length")
                    total = int(n) + got if n and n.isdigit() else None
                    if total and total > self.max_bytes:
                        raise ImportError_(f"the file is {total / (1 << 30):.1f} GB, over the "
                                           f"{self.max_bytes / (1 << 30):g} GB limit (pack.import_max_gb)")
                    if total and total * 2 + MARGIN > self._free():   # the zip + what comes out of it
                        raise ImportError_(f"not enough free space: needs about {(total * 2 + MARGIN) / (1 << 30):.1f}"
                                           f" GB, {self._free() / (1 << 30):.1f} GB free")
                self._set(state="downloading", total=total, done=got)
                try:
                    with open(path, "ab" if got else "wb") as f:
                        while True:
                            if self._cancel.is_set():
                                return
                            b = r.read(CHUNK)
                            if not b:
                                break
                            f.write(b)
                            got += len(b)
                            if got > self.max_bytes:
                                raise ImportError_(f"over the {self.max_bytes / (1 << 30):g} GB limit "
                                                   "(pack.import_max_gb)")
                            el = max(time.time() - t0, .001)
                            self._set(done=got, mbps=round(got / el / (1 << 20), 2))
                except (OSError, urllib.error.URLError) as e:
                    if isinstance(e, OSError) and e.errno == 28:
                        raise ImportError_("the disk is full") from e
                    tries += 1
                    if tries > RETRIES:
                        raise ImportError_(f"the download kept breaking off ({e})") from e
                    log.info("pack import: connection dropped at %d bytes, resuming (%s)", got, e)
                    if self._cancel.wait(min(2 ** tries, 30)):
                        return
                    continue
            if total is None or got >= total:
                return
            tries += 1                                         # ended early without an error
            if tries > RETRIES:
                raise ImportError_(f"the download ended early ({got} of {total} bytes)")
            log.info("pack import: download ended early at %d of %d bytes, resuming", got, total)
            if self._cancel.wait(min(2 ** tries, 30)):
                return

    def _unpack(self, zpath, dest):
        """Pictures + videos out of the zip (and zips one level inside) into dest. -> (files, skipped)."""
        work = os.path.join(os.path.dirname(dest), "." + os.path.basename(dest) + ".unpacking")   # hidden till done
        shutil.rmtree(work, ignore_errors=True)
        os.makedirs(work)
        count = {"files": 0, "skipped": 0, "bytes": 0}
        try:
            with zipfile.ZipFile(zpath) as z:
                size = sum(i.file_size for i in z.infolist())
                if size > self.max_bytes * 4:
                    raise ImportError_(f"it unpacks to {size / (1 << 30):.1f} GB, over the limit "
                                       f"({self.max_bytes * 4 / (1 << 30):g} GB = 4 x pack.import_max_gb)")
                if size + MARGIN > self._free():
                    raise ImportError_(f"not enough free space to unpack: {size / (1 << 30):.1f} GB inside")
                self._set(state="unpacking", total=len(z.infolist()), done=0)
                tops = {tuple(p[:1]) if len(p) > 1 else None
                        for p in (safe_member(i.filename) for i in z.infolist() if not i.is_dir()) if p}
                strip = 1 if len(tops) == 1 and None not in tops else 0   # "Pack 3.0/..." everywhere: drop it
                self._unzip(z, work, [], count, nested=True, strip=strip)
            os.replace(work, dest)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        return count["files"], count["skipped"]

    def _unzip(self, z, work, prefix, count, nested, strip=0):
        for n, info in enumerate(z.infolist()):
            if self._cancel.is_set():
                raise ImportError_("cancelled")
            if nested and n % 50 == 0:
                self._set(done=n)
            if info.is_dir():
                continue
            parts = safe_member(info.filename)
            if parts and strip:
                parts = parts[strip:] or None
            mode = info.external_attr >> 16
            if parts is None or stat.S_ISLNK(mode):
                count["skipped"] += 1
                continue
            ext = parts[-1].rsplit(".", 1)[-1].lower() if "." in parts[-1] else ""
            if ext == "zip" and nested:
                with tempfile.TemporaryFile(dir=work) as t, z.open(info) as src:
                    self._copy(src, t, info.file_size, count)
                    t.seek(0)
                    try:
                        with zipfile.ZipFile(t) as inner:
                            self._unzip(inner, work, prefix + parts[:-1] + [parts[-1][:-4]], count, nested=False)
                    except zipfile.BadZipFile:
                        count["skipped"] += 1
                continue
            if ext not in self.exts:
                count["skipped"] += 1
                continue
            if count["files"] >= MAX_FILES:
                raise ImportError_(f"more than {MAX_FILES} files: stopped")
            out = os.path.join(work, *(prefix + parts))
            if not os.path.realpath(out).startswith(os.path.realpath(work) + os.sep):
                count["skipped"] += 1
                continue
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with z.open(info) as src, open(out, "wb") as f:
                self._copy(src, f, info.file_size, count)
            count["files"] += 1

    def _copy(self, src, dst, declared, count):
        """Stream one member, trusting the real bytes, not the header (zip bombs)."""
        n = 0
        while True:
            b = src.read(CHUNK)
            if not b:
                return
            n += len(b)
            count["bytes"] += len(b)
            if n > declared + CHUNK or count["bytes"] > self.max_bytes * 4:
                raise ImportError_("the zip unpacks to far more than it says: stopped")
            dst.write(b)
