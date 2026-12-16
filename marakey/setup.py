"""The setup page's cabinet side: the Batocera kit (integrations/batocera) handed out by the marquee itself.

Two ways onto a cabinet, both from the page (docs/WEB.md "Setup"):
- paste one line on the cabinet: `curl -s http://<marquee>:8090/setup/batocera.sh | sh`, which fetches the kit from
  /setup/batocera.tar and runs its install.sh with this marquee's address;
- or the marquee does it over ssh with the cabinet's login, typed into the page and used once (never stored or logged).
Standard library + the system's ssh client (OpenSSH 8.4+ for SSH_ASKPASS_REQUIRE).
"""

import io
import os
import re
import shlex
import shutil
import subprocess
import tarfile
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(ROOT, "integrations", "batocera")
HISCORE = os.path.join(ROOT, "feeders", "hiscore", "hiscore.py")
HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}|\[?[0-9A-Fa-f:]{2,39}\]?")
USER = re.compile(r"[a-z_][a-z0-9_-]{0,31}")
URL = re.compile(r"https?://[A-Za-z0-9.\-\[\]:]{1,260}")
REMOTE_TIMEOUT = 180     # the high-score rules download (~6 MB) runs on the cabinet inside this


class SetupError(ValueError):
    pass


def kit_ok():
    return os.path.isfile(os.path.join(KIT, "install.sh"))


def kit_tar():
    """The kit as a .tar.gz: batocera/ (+ hiscore.py inside it, as install.sh --ssh packs it)."""
    if not kit_ok():
        raise SetupError("the Batocera kit isn't installed on this marquee (integrations/batocera)")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as t:
        for base, dirs, files in os.walk(KIT):
            dirs[:] = sorted(d for d in dirs if d != "__pycache__")
            for f in sorted(files):
                p = os.path.join(base, f)
                t.add(p, arcname=os.path.join("batocera", os.path.relpath(p, KIT)), recursive=False)
        if os.path.isfile(HISCORE):
            t.add(HISCORE, arcname="batocera/hiscore.py")
    return buf.getvalue()


def check_url(url):
    url = str(url or "").rstrip("/")
    if not URL.fullmatch(url):
        raise SetupError("the marquee's address must look like http://marquee:8090 (name or IP + port)")
    return url


def shell_script(url):
    """What `curl -s <url>/setup/batocera.sh | sh -s -- [--hiscore] [--islands]` runs on the cabinet."""
    url = check_url(url)
    return f"""#!/bin/sh
# Mara Key: install the Batocera hooks from the marquee at {url}
# Options: --hiscore (high scores), --islands (island sample setup), uninstall [--all]
set -e
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
curl -sf --connect-timeout 5 {shlex.quote(url + "/setup/batocera.tar")} | tar xzf - -C "$d"
if [ "$1" = uninstall ]; then sh "$d/batocera/install.sh" "$@"
else sh "$d/batocera/install.sh" "$@" {shlex.quote(url)}; fi
"""


def remote(host, user, password, url, hiscore=False, islands=False, action="install", known_hosts=None,
           timeout=REMOTE_TIMEOUT):
    """Install (or uninstall) the kit on a cabinet over ssh. Returns (ok, output text). The password goes to ssh
    through SSH_ASKPASS from this process's memory (a 0700 helper that prints an environment variable)."""
    host, user = str(host or "").strip(), str(user or "root").strip()
    if not HOST.fullmatch(host) or host.startswith("-"):
        raise SetupError("the cabinet's address: a name like batocera or an IP")
    if not USER.fullmatch(user):
        raise SetupError("the cabinet's user name (Batocera: root)")
    if action not in ("install", "uninstall"):
        raise SetupError("action: install or uninstall")
    if not isinstance(password, str) or not password or len(password) > 200:
        raise SetupError("the cabinet's password (Batocera's default is linux)")
    if not shutil.which("ssh"):
        raise SetupError("this marquee has no ssh client: use the paste-on-the-cabinet line instead")
    if action == "install":
        args = (["--hiscore"] if hiscore else []) + (["--islands"] if islands else []) + [check_url(url)]
    else:
        args = ["uninstall"]
    run = ("rm -rf /tmp/mara-key-kit && mkdir -p /tmp/mara-key-kit && tar xzf - -C /tmp/mara-key-kit && "
           f"sh /tmp/mara-key-kit/batocera/install.sh {' '.join(shlex.quote(a) for a in args)}; "
           "rc=$?; rm -rf /tmp/mara-key-kit; exit $rc")
    tmp = tempfile.mkdtemp(prefix="mara-key-ssh-")
    try:
        askpass = os.path.join(tmp, "askpass")
        with open(askpass, "w") as f:
            f.write('#!/bin/sh\nprintf \'%s\\n\' "$MARAKEY_ASKPASS"\n')
        os.chmod(askpass, 0o700)
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp, "SSH_ASKPASS": askpass,
               "SSH_ASKPASS_REQUIRE": "force", "DISPLAY": ":0", "MARAKEY_ASKPASS": password}
        cmd = ["ssh", "-F", "/dev/null", "-o", "BatchMode=no", "-o", "ConnectTimeout=6",
               "-o", "StrictHostKeyChecking=accept-new",
               "-o", f"UserKnownHostsFile={known_hosts or os.path.join(tmp, 'known_hosts')}",
               "-o", "PubkeyAuthentication=no", "-o", "PreferredAuthentications=password,keyboard-interactive",
               "-o", "NumberOfPasswordPrompts=1", "-l", user, "--", host, run]
        try:
            p = subprocess.run(cmd, input=kit_tar(), capture_output=True, timeout=timeout, env=env,
                               start_new_session=True)
        except subprocess.TimeoutExpired:
            return False, f"no answer from {host} within {timeout} s"
        out = (p.stdout + p.stderr).decode(errors="replace").replace(password, "***")
        lines = [ln for ln in out.splitlines() if not ln.startswith("Warning: Permanently added")]
        if p.returncode == 255 and "Permission denied" in out:
            return False, "wrong user or password for the cabinet"
        if p.returncode == 255 and not any(ln.startswith("mara-key:") for ln in lines):
            return False, "can't reach the cabinet over ssh: " + (lines[-1] if lines else "no answer")
        return p.returncode == 0, "\n".join(lines[-40:])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
