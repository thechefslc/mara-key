#!/usr/bin/env python3
"""Download Mara Key's default art (island scenes, system marquees, alert cards, widget backgrounds) from the release.

    python3 scripts/get-art.py [--tidy ART_ROOT] [DEFAULT_ART_DIR]      default /var/lib/mara-key/default-art

The files are release files, not part of the git repo (built by art/islands.py, systems.py, cards.py). This fetches
SHA256SUMS from the release matching this copy's version (a dev copy uses the latest release). If a listed file isn't
there yet or has changed, it fetches mara-key-art.zip (all of them in one file, ~35 MB), checks each file it needs
against its sum and puts it in its folder inside DEFAULT_ART_DIR
(see FOLDERS: system-<kind>.png -> _systems/<kind>.png, alert-<name>.png -> alerts/<name>.png, demo-<rom>.png ->
demo/<rom>.png, everything else -> scenes/). That folder is Mara Key's own (art.defaults): an update replaces what
changed there, and a file with the same name but another extension (an old test card) is removed. Your own art lives
in art.root / the uploads folder and is never touched, except:
--tidy ART_ROOT deletes files in ART_ROOT that are byte-for-byte copies of a default (older versions installed the
defaults into art.root), so the Art card doesn't list them twice.
ART_URL=<base url> fetches from somewhere else (a folder holding SHA256SUMS + the zip or the loose files; file:// works).
Exit 0 = every listed file is there now, 1 = something failed (nothing half-written is left behind).
Python standard library only.
"""
import hashlib
import os
import re
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

REPO = "https://github.com/thechefslc/mara-key"
ZIP = "mara-key-art.zip"
SAFE = re.compile(r"^[a-z0-9][a-z0-9._-]*(@[a-z0-9]+)?\.(mp4|jpg|png)$")   # @<holiday> variants


def version():
    init = Path(__file__).resolve().parent.parent / "marakey" / "__init__.py"
    m = re.search(r'__version__ = "([^"]+)"', init.read_text())
    return m.group(1) if m else "dev"


def base_url():
    if os.environ.get("ART_URL"):
        return os.environ["ART_URL"].rstrip("/")
    v = version()
    return f"{REPO}/releases/latest/download" if "dev" in v else f"{REPO}/releases/download/v{v}"


def fetch(url, timeout=60):
    req = urllib.request.Request(url, headers={"User-Agent": "mara-key-get-art"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def parse_sums(text):
    """'<sha256>  <name>' lines -> {name: sha}; refuses names that aren't plain art file names."""
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^([0-9a-f]{64})\s+\*?(\S+)$", line)
        if not m or not SAFE.match(m.group(2)):
            raise ValueError(f"bad SHA256SUMS line: {line[:80]}")
        out[m.group(2)] = m.group(1)
    if not out:
        raise ValueError("SHA256SUMS lists no files")
    return out


FOLDERS = (("system-", "_systems"), ("alert-", "alerts"), ("demo-", "demo"))


def destination(art_dir, name):
    """Where a release file goes: (folder, file name)."""
    for prefix, folder in FOLDERS:
        if name.startswith(prefix):
            return Path(art_dir) / folder, name[len(prefix):]
    return Path(art_dir) / "scenes", name


def same_stem(folder, fname):
    """Other files in folder with fname's name but another extension."""
    stem = fname.rsplit(".", 1)[0]
    if not folder.is_dir():
        return []
    return [p for p in folder.iterdir() if not p.name.startswith(".") and p.name != fname
            and p.name.rsplit(".", 1)[0] == stem]


def sha_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def tidy(art_root, defaults_dir, sums):
    """Delete copies of the defaults from art_root (same place, same bytes). Returns how many."""
    n = 0
    for name, sha in sums.items():
        folder, fname = destination(art_root, name)
        p = folder / fname
        if p.is_file() and not p.is_symlink() and sha_of(p) == sha and (destination(defaults_dir, name)[0] / fname).is_file():
            p.unlink()
            print(f"tidied {p} (same as the default art)")
            n += 1
    for sub in ("demo", "_systems"):   # only the defaults ever made these: drop them when that left them empty
        try:
            (Path(art_root) / sub).rmdir()
        except OSError:
            pass
    return n


def open_zip(base):
    """The release's art zip, opened (downloaded to a temporary file, not into memory)."""
    tmp = tempfile.TemporaryFile()
    try:
        req = urllib.request.Request(f"{base}/{ZIP}", headers={"User-Agent": "mara-key-get-art"})
        with urllib.request.urlopen(req, timeout=60) as r:
            shutil.copyfileobj(r, tmp)
        return zipfile.ZipFile(tmp)
    except Exception:
        tmp.close()
        raise


def get_art(art_dir, base):
    (Path(art_dir) / "scenes").mkdir(parents=True, exist_ok=True)
    try:
        sums = parse_sums(fetch(f"{base}/SHA256SUMS").decode())
    except Exception as e:  # noqa: BLE001 - offline, no release yet, bad file: all mean "no art download"
        print(f"default art: can't read {base}/SHA256SUMS ({e})", file=sys.stderr)
        return False
    todo = []
    for name, sha in sums.items():
        folder, fname = destination(art_dir, name)
        if not ((folder / fname).is_file() and sha_of(folder / fname) == sha):
            todo.append((name, sha))
    if not todo:
        return True
    try:
        pack = open_zip(base)
    except Exception as e:  # noqa: BLE001 - offline, no zip there, broken zip
        if base.startswith(REPO):
            print(f"default art: can't read {base}/{ZIP} ({e})", file=sys.stderr)
            return False
        pack = None   # a folder of loose files (ART_URL)
    ok = True
    for name, sha in todo:
        folder, fname = destination(art_dir, name)
        dest = folder / fname
        folder.mkdir(parents=True, exist_ok=True)
        try:
            data = pack.read(name) if pack else fetch(f"{base}/{name}")
        except Exception as e:  # noqa: BLE001
            print(f"default art: {name} failed ({e})", file=sys.stderr)
            ok = False
            continue
        if hashlib.sha256(data).hexdigest() != sha:
            print(f"default art: {name} doesn't match its checksum, not kept", file=sys.stderr)
            ok = False
            continue
        tmp = dest.with_name(f".{name}.part")
        tmp.write_bytes(data)
        tmp.chmod(0o644)
        tmp.replace(dest)
        for old in same_stem(folder, fname):
            old.unlink()
        print(f"got {dest}")
    return ok


def main():
    args = sys.argv[1:]
    root = None
    if args[:1] == ["--tidy"]:
        if len(args) < 2:
            sys.exit("--tidy needs the art root")
        root, args = args[1], args[2:]
    art = args[0] if args else "/var/lib/mara-key/default-art"
    ok = get_art(art, base_url())
    if ok and root:
        tidy(root, art, parse_sums(fetch(f"{base_url()}/SHA256SUMS").decode()))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
