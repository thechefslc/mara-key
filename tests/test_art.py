"""Settings forms, art uploads and the missing-marquee list."""

import http.client
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from marakey import art, config, web
from marakey.api import App, ApiError, Server
from marakey.director import Director
from marakey.library import Library
from tests.test_api import FakeRenderer, touch

HAVE_FFMPEG = shutil.which("ffmpeg") is not None


def png_bytes():
    r = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=64x16", "-frames:v", "1",
                        "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True, check=True)
    return r.stdout


class Base(unittest.TestCase):
    TOKEN = "t0k"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.root, self.up, self.state = (os.path.join(t, x) for x in ("art", "uploads", "state"))
        for d in (self.state, self.up):
            os.makedirs(d)
        touch(self.root, "scenes/lagoon.mp4")
        touch(self.root, "alerts/shutdown.jpg")
        touch(self.root, "fbneo-1944.jpg")
        touch(self.root, "mame/pacman.png")
        self.settings = os.path.join(self.state, "settings.toml")
        self.pwfile = os.path.join(self.state, "password")
        self.conf = os.path.join(t, "config.toml")
        with open(self.conf, "w") as f:
            f.write(f'[art]\nroot = "{self.root}"\nuploads = "{self.up}"\nmax_upload_mb = 1\n[idle]\nscene = "lagoon"\n'
                    f'[api]\ntoken = "{self.TOKEN}"\n[web]\nsettings = "{self.settings}"\npassword_file = "{self.pwfile}"\n'
                    f'[state]\nfile = "{self.state}/state.json"\n')
        self.cfg = config.load(self.conf)

    def tearDown(self):
        self.tmp.cleanup()


class LibraryTests(Base):
    def test_uploads_first_and_merged(self):
        touch(self.up, "scenes/lagoon.png")
        touch(self.up, "scenes/reef.mp4")
        touch(self.up, "mame/pacman.jpg")
        touch(self.up, "snes/zelda.png")
        lib = Library(self.cfg)
        self.assertTrue(lib.scene("lagoon").startswith(self.up))           # the upload wins
        self.assertEqual(lib.scenes(), ["lagoon", "reef"])
        self.assertTrue(lib.game("mame", "pacman")[0].startswith(self.up))
        self.assertEqual(lib.game("fbneo", "1944")[1], "exact")            # hand-placed flat file still found
        self.assertEqual(lib.games()["snes"], ["zelda"])
        files = lib.files()
        self.assertEqual({i["rel"] for i in files[self.up]}, {"scenes/lagoon.png", "scenes/reef.mp4", "mame/pacman.jpg",
                                                             "snes/zelda.png"})

    def test_uploads_off(self):
        cfg = config.load(text=f'[art]\nroot = "{self.root}"\nuploads = ""\ndefaults = ""\n')
        self.assertEqual(Library(cfg).roots, [self.root])

    def test_config_checks(self):
        for bad in ('uploads = "relative/path"', f'uploads = "{self.root}"', "max_upload_mb = 0"):
            with self.assertRaises(config.ConfigError, msg=bad):
                config.load(text=f'[art]\nroot = "{self.root}"\n{bad}\n')


@unittest.skipUnless(HAVE_FFMPEG, "needs ffmpeg")
class UploadTests(Base):
    def save(self, folder, name, data, ext="png", replace=False):
        return art.Uploads().save(self.cfg, folder, name, ext, io.BytesIO(data), len(data), replace)

    def code(self, fn, *a):
        try:
            fn(*a)
        except art.ArtError as e:
            return e.status
        return 0

    def test_upload_replace_rename_delete(self):
        png = png_bytes()
        r = self.save("mame", "galaga", png)
        self.assertEqual(r["rel"], "mame/galaga.png")
        self.assertTrue(os.path.isfile(os.path.join(self.up, "mame/galaga.png")))
        self.assertEqual(self.code(self.save, "mame", "galaga", png), 409)          # already there
        self.assertTrue(self.save("mame", "GALAGA", png, "jpg" if False else "png", True)["replaced"])
        self.assertEqual(os.listdir(os.path.join(self.up, "mame")), ["GALAGA.png"])  # one file per name
        u = art.Uploads()
        self.assertEqual(u.rename(self.cfg, "mame/GALAGA.png", "fbneo", "galaga")["rel"], "fbneo/galaga.png")
        u.delete(self.cfg, "fbneo/galaga.png")
        self.assertFalse(os.path.exists(os.path.join(self.up, "fbneo/galaga.png")))
        self.assertEqual(self.code(u.delete, self.cfg, "scenes/lagoon.mp4"), 404)     # hand-placed: never

    def test_refused(self):
        png = png_bytes()
        self.assertEqual(self.code(self.save, "mame", "x", b"not a picture at all"), 415)
        self.assertEqual(self.code(self.save, "mame", "x", png, "exe"), 400)
        self.assertEqual(self.code(self.save, "mame", "x", b"0" * (2 << 20)), 413)
        for folder, name in (("..", "x"), ("../etc", "x"), ("mame", "../x"), ("mame", ".hidden"), ("a/b", "x"),
                             ("", "x"), ("mame", "")):
            self.assertEqual(self.code(self.save, folder, name, png), 400, (folder, name))
        u = art.Uploads()
        for rel in ("../config.toml", "mame/../../x", "/etc/passwd", "x"):
            self.assertIn(self.code(u.delete, self.cfg, rel), (400, 404), rel)
        self.assertEqual([f for _, _, fs in os.walk(self.up) for f in fs], [])   # no temp files left

    def test_not_writable_or_off(self):
        cfg = config.load(text=f'[art]\nroot = "{self.root}"\nuploads = "{self.tmp.name}/nope"\n')
        self.assertEqual(self.code(art.Uploads().save, cfg, "mame", "x", "png", io.BytesIO(b"1"), 1), 409)
        self.assertIn("installer", art.status(cfg)["fix"])
        cfg = config.load(text=f'[art]\nroot = "{self.root}"\nuploads = ""\n')
        self.assertEqual(self.code(art.Uploads().save, cfg, "mame", "x", "png", io.BytesIO(b"1"), 1), 404)


class MissingTests(Base):
    def test_record_list_drop(self):
        path = os.path.join(self.state, "missing-art.json")
        m = art.Missing(path)
        m.record("mame", "galaga", "idle")
        m.record("mame", "galaga", "idle")
        m.record("mame", "pacman", "idle")      # has art: not listed
        lib = Library(self.cfg)
        self.assertEqual([(g["rom"], g["count"]) for g in m.listing(lib)], [("galaga", 2)])
        self.assertEqual(len(art.Missing(path).items), 2)          # kept over a restart
        touch(self.up, "mame/galaga.png")
        lib.clear()
        self.assertEqual(m.listing(lib), [])                          # art arrived
        m.drop()
        self.assertEqual(art.Missing(path).items, {})


class ApiTests(Base):
    def setUp(self):
        super().setUp()
        self.d = Director(self.cfg, self.tmp.name, self.conf, renderer=FakeRenderer())
        self.d.start()
        self.app = App(self.d)
        self.auth = {"Authorization": f"Bearer {self.TOKEN}"}

    def tearDown(self):
        self.d.stop()
        super().tearDown()

    def call(self, method, path, headers=None, **p):
        try:
            out = self.app.handle(method, path, p, headers or {}, "10.0.0.9")
            return out[0], json.loads(out[2])
        except ApiError as e:
            return e.status, {"error": e.msg}

    def test_missing_recorded_by_director(self):
        self.d.send("start", system="snes", rom="zelda")
        self.d.send("start", system="mame", rom="pacman")
        import time
        for _ in range(50):
            if self.d.missing.items:
                break
            time.sleep(0.05)
        st, body = self.call("GET", "/v1/art/missing")
        self.assertEqual([g["rom"] for g in body["games"]], ["zelda"])
        self.assertEqual(self.call("DELETE", "/v1/art/missing", system="snes", rom="zelda")[0], 401)
        self.assertEqual(self.call("DELETE", "/v1/art/missing", self.auth, system="snes", rom="zelda")[0], 200)
        self.assertEqual(self.call("GET", "/v1/art/missing")[1]["games"], [])

    def test_listing(self):
        touch(self.up, "scenes/lagoon.png")
        st, body = self.call("GET", "/v1/art")
        self.assertTrue(body["uploads"]["writable"])
        by = {(i["rel"], i["uploaded"]): i for i in body["items"]}
        self.assertEqual(by[("scenes/lagoon.mp4", False)]["hidden_by"], "upload scenes/lagoon.png")
        self.assertNotIn("hidden_by", by[("scenes/lagoon.png", True)])
        self.assertIn(("fbneo-1944.jpg", False), by)

    def test_forms(self):
        st, body = self.call("GET", "/v1/settings/forms")
        secs = {f["section"]: f for f in body["forms"]}
        self.assertEqual(set(secs), set(config.PAGE_FORMS))
        fit = next(x for x in secs["output"]["fields"] if x["key"] == "fit")
        self.assertEqual((fit["value"], fit["base"], fit["page"], fit["choices"]), ("fill", "fill", None, ["fill", "fit", "stretch"]))
        self.assertEqual(self.call("PUT", "/v1/settings/form/output", fit="fit")[0], 401)
        self.assertEqual(self.call("PUT", "/v1/settings/form/output", self.auth, fit="fit", max_fps=25)[0], 202)
        self.assertEqual(config.load(self.conf)["output"]["fit"], "fit")
        self.assertEqual(self.call("PUT", "/v1/settings/form/output", self.auth, fit=None)[0], 202)
        self.assertEqual(config.read_settings(self.settings), {"output": {"max_fps": 25}})
        st, body = self.call("PUT", "/v1/settings/form/compat", self.auth, port=8080)
        self.assertEqual(body["restart"], ["port"])
        self.assertEqual(self.call("PUT", "/v1/settings/form/game", self.auth, aliases={"arcade": ["fbneo", "mame"]})[0], 202)
        self.assertEqual(config.load(self.conf)["game"]["aliases"]["arcade"], ["fbneo", "mame"])
        for sec, bad in (("output", {"ffmpeg": "/bin/sh"}), ("panel", {"device": "/dev/sda"}), ("output", {"fit": "zoom"}),
                         ("output", {"max_fps": 0}), ("output", {"max_fps": True}), ("fallback", {"color": "red"}),
                         ("game", {"aliases": {"../x": ["a"]}}), ("art", {"uploads": "/etc"}), ("presets", {"x": []})):
            self.assertIn(self.call("PUT", f"/v1/settings/form/{sec}", self.auth, **bad)[0], (400, 404), (sec, bad))

    def test_hand_edited_settings_checked(self):
        for text in ('[output]\nffmpeg = "/bin/sh"\n', '[art]\nuploads = "/etc"\n', '[presets]\nx = []\n',
                     '[panel]\nwidth = 0\n'):
            with open(self.settings, "w") as f:
                f.write(text)
            with self.assertRaises(config.SettingsError, msg=text):
                config.load(self.conf)

    @unittest.skipUnless(HAVE_FFMPEG, "needs ffmpeg")
    def test_upload_over_http(self):
        srv = Server(self.app, "127.0.0.1", 0)
        srv.start()
        port = srv.httpd.server_address[1]
        png = png_bytes()

        def post(headers, body=png, q="folder=snes&name=zelda&ext=png"):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            c.request("POST", f"/v1/art/upload?{q}", body=body, headers={"Content-Type": "application/octet-stream", **headers})
            r = c.getresponse()
            out = r.status, json.loads(r.read()), r.getheader("Connection")
            c.close()
            return out
        try:
            st, body, conn = post({})
            self.assertEqual((st, conn), (401, "close"))
            st, body, conn = post(self.auth)
            self.assertEqual((st, body["rel"]), (201, "snes/zelda.png"))
            self.assertEqual(self.d.lib.game("snes", "zelda")[1], "exact")
            self.assertEqual(post(self.auth, b"x" * (2 << 20), "folder=snes&name=big&ext=png")[0], 413)
            # page login + header works too; without the page header it doesn't (CSRF)
            web.write_password(self.pwfile, "island-time")
            out = self.app.handle("POST", "/v1/login", {"password": "island-time"}, {}, "10.0.0.9")
            cookie = dict(out[3])["Set-Cookie"].split(";")[0]
            self.assertEqual(post({"Cookie": cookie}, q="folder=snes&name=mario&ext=png")[0], 401)
            self.assertEqual(post({"Cookie": cookie, "X-Mara-Key": "page"}, q="folder=snes&name=mario&ext=png")[0], 201)
        finally:
            srv.stop()


if __name__ == "__main__":
    unittest.main()
