"""The setup page's server side: kit tar, the paste-on-the-cabinet script, the ssh install's checks, the routes."""

import io
import json
import os
import subprocess
import tarfile
import tempfile
import time
import unittest
from unittest import mock

from marakey import config
from marakey import setup as setup_mod
from marakey.api import App, ApiError
from marakey.director import Director
from tests.test_api import FakeRenderer, touch

HOST = {"Host": "marquee.lan:8090"}


class Kit(unittest.TestCase):
    def test_tar_has_the_kit_and_hiscore(self):
        with tarfile.open(fileobj=io.BytesIO(setup_mod.kit_tar())) as t:
            names = t.getnames()
            mode = t.getmember("batocera/install.sh").mode
        for n in ("batocera/install.sh", "batocera/mara-key.sh", "batocera/marquee.conf.example",
                  "batocera/es-scripts/game-selected.sh", "batocera/hiscore.py"):
            self.assertIn(n, names)
        self.assertTrue(mode & 0o100)

    def test_script_runs_the_kit(self):
        s = setup_mod.shell_script("http://marquee.lan:8090/")
        self.assertIn("curl -sf --connect-timeout 5 http://marquee.lan:8090/setup/batocera.tar", s)
        self.assertIn('install.sh" "$@" http://marquee.lan:8090', s)
        subprocess.run(["sh", "-n"], input=s.encode(), check=True)
        for bad in ("ftp://x", "http://a b", "http://x;rm -rf /", ""):
            with self.assertRaises(setup_mod.SetupError, msg=bad):
                setup_mod.shell_script(bad)

    def test_remote_refuses_bad_input_before_ssh(self):
        good = dict(host="batocera", user="root", password="linux", url="http://m:8090")
        for k, v in (("host", "-oProxyCommand=x"), ("host", "a b"), ("user", "root;id"), ("password", ""),
                     ("url", "http://m:8090 --x"), ("action", "rm")):
            with mock.patch("subprocess.run") as run, self.assertRaises(setup_mod.SetupError, msg=f"{k}={v}"):
                setup_mod.remote(**{**good, k: v})
            run.assert_not_called()

    def test_remote_command_and_secret(self):
        seen = {}

        def fake(cmd, input, env, **kw):
            seen.update(cmd=cmd, env=env, tar=input)
            return subprocess.CompletedProcess(cmd, 0, b"mara-key: installed. Test:\nreachable: linux\n", b"")
        with mock.patch("shutil.which", return_value="/usr/bin/ssh"), mock.patch("subprocess.run", fake):
            ok, out = setup_mod.remote("batocera", "root", "linux", "http://m:8090", hiscore=True)
        self.assertTrue(ok)
        self.assertNotIn("linux", out)                              # the password never comes back
        self.assertNotIn("linux", " ".join(seen["cmd"]))            # nor on the command line
        self.assertEqual(seen["env"]["MARAKEY_ASKPASS"], "linux")
        self.assertIn("install.sh --hiscore http://m:8090", seen["cmd"][-1])
        self.assertEqual(seen["cmd"][-3:-1], ["--", "batocera"])
        self.assertFalse(os.path.exists(seen["env"]["SSH_ASKPASS"]))   # helper removed afterwards

    def test_remote_wrong_password(self):
        with mock.patch("shutil.which", return_value="/usr/bin/ssh"), mock.patch(
                "subprocess.run", return_value=subprocess.CompletedProcess([], 255, b"", b"root@b: Permission denied")):
            self.assertEqual(setup_mod.remote("b", "root", "x", "http://m:8090"),
                             (False, "wrong user or password for the cabinet"))


class Routes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.tmp.name
        touch(r, "scenes/lagoon.mp4")
        self.cfg = config.load(text=f'[art]\nroot = "{r}"\n[idle]\nscene = "lagoon"\n'
                                    f'[web]\nsettings = "{r}/settings.toml"\npassword_file = "{r}/pw"\n')
        self.d = Director(self.cfg, r, renderer=FakeRenderer(), state_file=os.path.join(r, "state.json"))
        self.d.start()
        self.app = App(self.d)

    def tearDown(self):
        self.d.stop()
        self.tmp.cleanup()

    def get(self, path, headers=HOST):
        return self.app.handle("GET", path, {}, headers, "10.0.0.9")

    def test_pages_and_files(self):
        st, ctype, body = self.get("/setup")[:3]
        self.assertEqual((st, ctype.split(";")[0]), (200, "text/html"))
        self.assertIn(b"setup.js", body)
        self.assertEqual(self.get("/ui/setup.js")[0], 200)
        st, ctype, body = self.get("/setup/batocera.sh")[:3]
        self.assertIn(b"http://marquee.lan:8090/setup/batocera.tar", body)
        self.assertEqual(self.get("/setup/batocera.tar")[1], "application/gzip")
        with self.assertRaises(ApiError):
            self.get("/setup/../../etc/passwd")

    def test_status_and_cabinet_heard(self):
        s = json.loads(self.get("/v1/setup")[2])
        self.assertEqual((s["password_set"], s["url"], s["cabinet"]), (False, "http://marquee.lan:8090", None))
        self.app.handle("POST", "/v1/game/start", {"system": "fbneo", "rom": "x"}, {"X-Mara-Key": "page"}, "10.0.0.2")
        self.assertIsNone(json.loads(self.get("/v1/setup")[2])["cabinet"])     # the page's own test button
        self.app.handle("POST", "/v1/game/select", {"system": "fbneo", "rom": "tempest"}, {}, "10.0.0.89")
        c = json.loads(self.get("/v1/setup")[2])["cabinet"]
        self.assertEqual((c["from"], c["what"]), ("10.0.0.89", "POST /v1/game/select fbneo/tempest"))

    def test_remote_install_needs_login(self):
        with self.assertRaises(ApiError) as e:
            self.app.handle("POST", "/v1/settings/cabinet", {"host": "b", "password": "linux"},
                            {"X-Mara-Key": "page"}, "10.0.0.9")
        self.assertEqual(e.exception.status, 401)


if __name__ == "__main__":
    unittest.main()
