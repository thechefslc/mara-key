"""The web config page: settings.toml overrides, password + sessions, page routes, library listing, sysinfo."""

import os
import tempfile
import time
import tomllib
import unittest

from marakey import config, web
from marakey.api import App, ApiError
from marakey.director import Director
from tests.test_api import FakeRenderer, touch


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.settings = os.path.join(self.dir, "settings.toml")
        self.conf = os.path.join(self.dir, "config.toml")
        with open(self.conf, "w") as f:
            f.write(f'[idle]\nscene = "lagoon"\n[web]\nsettings = "{self.settings}"\n')

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, text):
        with open(self.settings, "w") as f:
            f.write(text)

    def test_no_settings_file(self):
        cfg = config.load(self.conf)
        self.assertEqual(cfg["idle"]["scene"], "lagoon")
        self.assertEqual(cfg["_settings"], {})

    def test_settings_on_top(self):
        self.write('[idle]\nscene = "outside"\n')
        cfg = config.load(self.conf)
        self.assertEqual(cfg["idle"]["scene"], "outside")
        self.assertEqual(cfg["_settings"], {"idle": {"scene": "outside"}})

    def test_unknown_key_refused_old_kept(self):
        self.write('[idle]\nsceen = "outside"\n')
        with self.assertRaises(config.SettingsError):
            config.load(self.conf)
        cfg, err = config.load_safe(self.conf)
        self.assertIn("idle.sceen", err)
        self.assertEqual(cfg["idle"]["scene"], "lagoon")

    def test_broken_toml_refused(self):
        self.write("[idle\n")
        cfg, err = config.load_safe(self.conf)
        self.assertTrue(err)
        self.assertEqual(cfg["idle"]["scene"], "lagoon")

    def test_security_sections_refused(self):
        for sec in ("api", "web", "state"):
            self.write(f'[{sec}]\nport = 1\n' if sec == "api" else f'[{sec}]\nfile = "/tmp/x"\n')
            with self.assertRaises(config.SettingsError):
                config.load(self.conf)

    def test_text_load_ignores_settings(self):
        self.write('[idle]\nscene = "outside"\n')
        cfg = config.load(text=f'[web]\nsettings = "{self.settings}"\n')
        self.assertEqual(cfg["idle"]["scene"], "default")

    def test_dump_round_trip(self):
        t = {"idle": {"scene": 'odd "name" \\ here'}, "game": {"select_delay_ms": 300, "aliases": {"fbneo": ["mame"]}},
             "output": {"fit": "fit", "max_fps": 20.5}}
        self.assertEqual(tomllib.loads(config.dump_settings(t)), t)


class PasswordTests(unittest.TestCase):
    def test_hash_and_check(self):
        h = web.hash_password("correct horse")
        self.assertTrue(h.startswith("scrypt$"))
        self.assertTrue(web.check_password("correct horse", h))
        self.assertFalse(web.check_password("wrong horse", h))
        self.assertFalse(web.check_password("x", "garbage"))
        self.assertNotEqual(h, web.hash_password("correct horse"))   # salted

    def test_write_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "password")
            with self.assertRaises(ValueError):
                web.write_password(p, "short")
            web.write_password(p, "long enough")
            self.assertEqual(os.stat(p).st_mode & 0o777, 0o600)
            self.assertTrue(web.check_password("long enough", web.read_password(p)))
            self.assertIsNone(web.read_password(os.path.join(d, "none")))

    def test_sessions_and_brake(self):
        s = web.Sessions()
        t = s.new(1)
        self.assertTrue(s.valid(t))
        self.assertFalse(s.valid("nope"))
        s.drop(t)
        self.assertFalse(s.valid(t))
        for _ in range(5):
            self.assertFalse(s.blocked("1.2.3.4"))
            s.failed("1.2.3.4")
        self.assertTrue(s.blocked("1.2.3.4"))
        self.assertFalse(s.blocked("5.6.7.8"))


class SysInfoTests(unittest.TestCase):
    def test_sample(self):
        with tempfile.TemporaryDirectory() as d:
            for i, v in enumerate(("41000", "58250")):
                os.makedirs(os.path.join(d, f"thermal_zone{i}"))
                with open(os.path.join(d, f"thermal_zone{i}", "temp"), "w") as f:
                    f.write(v)
            si = web.SysInfo(os.path.join(d, "thermal_zone*", "temp"))
            first = si.sample(os.getpid())
            self.assertEqual(first["temp_c"], 58.2)
            self.assertIsNone(first["cpu_pct"])
            sum(i * i for i in range(300000))
            time.sleep(0.3)
            second = si.sample(os.getpid(), min_gap=0)
            self.assertEqual(si.sample(os.getpid()), second)   # reused within min_gap
            self.assertIsNotNone(second["cpu_pct"])
            self.assertIsNotNone(second["ffmpeg_pct"])   # our own pid stands in for ffmpeg

    def test_ring(self):
        import logging
        ring = web.RingLog(size=3)
        lg = logging.getLogger("marakey.test-ring")
        lg.addHandler(ring)
        lg.setLevel(logging.INFO)
        for i in range(5):
            lg.info("line %d", i)
        lg.removeHandler(ring)
        self.assertEqual(len(ring.tail(10)), 3)
        self.assertTrue(ring.tail(1)[0].endswith("line 4"))


class PageApiTests(unittest.TestCase):
    TOKEN = ""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = os.path.join(self.tmp.name, "art")
        self.state = os.path.join(self.tmp.name, "state")
        os.makedirs(self.state)
        self.lagoon = touch(r, "scenes/lagoon.mp4")
        self.outside = touch(r, "scenes/outside-1.mp4")
        touch(r, "alerts/shutdown.jpg")
        touch(r, "fbneo-tempest.jpg")
        touch(r, "fbneo-1944.jpg")
        touch(r, "fbneo-_default.png")
        touch(r, "mame/pacman.png")
        touch(r, "readme.txt")
        self.settings = os.path.join(self.state, "settings.toml")
        self.pwfile = os.path.join(self.state, "password")
        self.conf = os.path.join(self.tmp.name, "config.toml")
        with open(self.conf, "w") as f:
            f.write(f'[art]\nroot = "{r}"\n[idle]\nscene = "lagoon"\n[api]\ntoken = "{self.TOKEN}"\n'
                    f'[web]\nsettings = "{self.settings}"\npassword_file = "{self.pwfile}"\n')
        self.cfg = config.load(self.conf)
        self.fr = FakeRenderer()
        self.d = Director(self.cfg, self.tmp.name, self.conf, renderer=self.fr,
                          state_file=os.path.join(self.state, "state.json"))
        self.d.start()
        self.app = App(self.d)

    def tearDown(self):
        self.d.stop()
        self.tmp.cleanup()

    def call(self, method, path, headers=None, **params):
        out = self.app.handle(method, path, params, headers or {}, "10.0.0.9")
        return out

    def json(self, method, path, headers=None, **params):
        import json
        return json.loads(self.call(method, path, headers, **params)[2])

    def login(self, pw="island-time"):
        web.write_password(self.pwfile, pw)
        out = self.call("POST", "/v1/login", password=pw)
        cookie = dict(out[3])["Set-Cookie"].split(";")[0]
        return {"Cookie": cookie, "X-Mara-Key": "page"}

    def status_of(self, method, path, headers=None, **params):
        try:
            return self.call(method, path, headers, **params)[0]
        except ApiError as e:
            return e.status

    def test_page_served(self):
        st, ctype, body = self.call("GET", "/")[:3]
        self.assertEqual(st, 200)
        self.assertIn("text/html", ctype)
        self.assertIn(b"/ui/app.js", body)
        for name in ("app.js", "style.css", "icon.svg"):
            self.assertEqual(self.call("GET", "/ui/" + name)[0], 200)
        self.assertEqual(self.status_of("GET", "/ui/../api.py"), 404)
        self.assertEqual(self.status_of("GET", "/ui/config.py"), 404)

    def test_page_has_no_outside_links(self):
        for name in web.PAGE_FILES:
            body = web.page_file(name)[1].decode()
            self.assertNotIn("http://", body.replace('xmlns="http://www.w3.org/2000/svg"', ""))
            self.assertNotIn("https://", body)

    def test_library(self):
        lib = self.json("GET", "/v1/library")
        self.assertEqual(lib["scenes"], ["lagoon", "outside-1"])
        self.assertEqual(lib["alerts"], ["shutdown"])
        self.assertEqual(lib["systems"], {"fbneo": 2, "mame": 1})
        self.assertEqual(self.json("GET", "/v1/library/games", system="fbneo")["roms"], ["1944", "tempest"])
        self.assertEqual(self.status_of("GET", "/v1/library/games", system="../etc"), 400)

    def test_system_and_log(self):
        info = self.json("GET", "/v1/system")
        for k in ("cpu_pct", "temp_c", "uptime_s", "version"):
            self.assertIn(k, info)
        self.assertIn("lines", self.json("GET", "/v1/log", n="5"))

    def test_session_no_password(self):
        s = self.json("GET", "/v1/session")
        self.assertFalse(s["password_set"])
        self.assertFalse(s["logged_in"])
        self.assertEqual(self.status_of("POST", "/v1/login", password="anything"), 409)
        # no password + no token = settings can't change at all (read-only page)
        self.assertEqual(self.status_of("PUT", "/v1/settings/idle", scene="outside-1"), 401)

    def test_wrong_password_and_brake(self):
        web.write_password(self.pwfile, "island-time")
        for _ in range(5):
            self.assertEqual(self.status_of("POST", "/v1/login", password="nope"), 401)
        self.assertEqual(self.status_of("POST", "/v1/login", password="island-time"), 429)

    def test_login_save_reset(self):
        h = self.login()
        self.assertTrue(self.json("GET", "/v1/session", h)["logged_in"])
        self.assertEqual(self.call("PUT", "/v1/settings/idle", h, scene="outside-1")[0], 202)
        with open(self.settings) as f:
            self.assertEqual(tomllib.loads(f.read()), {"idle": {"scene": "outside-1"}})
        time.sleep(0.2)
        self.assertEqual(self.d.idle_scene, "outside-1")
        self.assertEqual(self.fr.shown[-1].path, self.outside)
        # a restart reads it back
        self.assertEqual(config.load(self.conf)["idle"]["scene"], "outside-1")
        self.assertEqual(self.json("GET", "/v1/settings")["settings"], {"idle": {"scene": "outside-1"}})
        # reset
        self.assertEqual(self.call("DELETE", "/v1/settings", h)[0], 202)
        time.sleep(0.2)
        self.assertFalse(os.path.exists(self.settings))
        self.assertEqual(self.d.idle_scene, "lagoon")

    def test_review_fixes(self):
        """Code review: imports need a login even with no token; logins wait their turn; DEL survives a save."""
        self.assertEqual(self.status_of("POST", "/v1/pack/import", url="https://example.com/p.zip"), 401)
        self.assertEqual(self.status_of("DELETE", "/v1/pack/imported", name="x"), 401)
        self.assertEqual(self.status_of("GET", "/v1/pack/import"), 401)
        h = self.login()
        self.assertEqual(self.status_of("GET", "/v1/pack/import", h), 200)
        web.CHECKS.acquire(); web.CHECKS.acquire()   # two logins being checked right now
        try:
            self.assertEqual(self.status_of("POST", "/v1/login", password="island-time"), 429)
        finally:
            web.CHECKS.release(); web.CHECKS.release()
        self.assertEqual(self.call("PUT", "/v1/settings/time", h, unsynced_text="a\x7fb \"q\"")[0], 202)
        with open(self.settings) as f:
            self.assertEqual(tomllib.loads(f.read())["time"]["unsynced_text"], "a\x7fb \"q\"")

    def test_unknown_scene_refused(self):
        h = self.login()
        self.assertEqual(self.status_of("PUT", "/v1/settings/idle", h, scene="nowhere"), 409)
        self.assertFalse(os.path.exists(self.settings))

    def test_needs_page_header(self):
        h = self.login()
        del h["X-Mara-Key"]
        self.assertEqual(self.status_of("PUT", "/v1/settings/idle", h, scene="outside-1"), 401)

    def test_logout(self):
        h = self.login()
        self.call("POST", "/v1/logout", h)
        self.assertFalse(self.json("GET", "/v1/session", h)["logged_in"])

    def test_bad_settings_file_kept_out_on_reload(self):
        with open(self.settings, "w") as f:
            f.write('[idle]\nscene = 5\nbogus = 1\n')
        self.d.send("reload")
        time.sleep(0.2)
        self.assertEqual(self.d.idle_scene, "lagoon")
        self.assertIn("idle.bogus", self.json("GET", "/v1/settings")["error"])
        # a broken file is never overwritten by a save: refused until Reset
        h = self.login()
        self.assertEqual(self.status_of("PUT", "/v1/settings/idle", h, scene="outside-1"), 400)
        self.call("DELETE", "/v1/settings", h)
        self.call("PUT", "/v1/settings/idle", h, scene="outside-1")
        time.sleep(0.2)
        self.assertEqual(self.d.idle_scene, "outside-1")
        self.assertIsNone(self.d.settings_error)

    def test_screenshot_public_and_cached(self):
        calls = []
        self.app._grab = lambda: calls.append(1) or b"jpeg"
        self.assertEqual(self.call("GET", "/v1/screenshot.jpg")[2], b"jpeg")
        self.call("GET", "/v1/screenshot.jpg")
        self.assertEqual(len(calls), 1)


class PageApiTokenTests(PageApiTests):
    """With api.token set: the page's login works on /v1 actions too; without either they are refused."""
    TOKEN = "s3cret-token"

    def test_actions_need_token_or_login(self):
        self.assertEqual(self.status_of("POST", "/v1/idle"), 401)
        self.assertEqual(self.call("POST", "/v1/idle", {"Authorization": f"Bearer {self.TOKEN}"})[0], 202)
        h = self.login()
        self.assertEqual(self.call("POST", "/v1/idle", h)[0], 202)
        self.assertEqual(self.call("PUT", "/v1/settings/idle", {"Authorization": f"Bearer {self.TOKEN}"},
                                   scene="outside-1")[0], 202)

    def test_looking_stays_open(self):
        for p in ("/v1/status", "/v1/library", "/v1/system", "/v1/session", "/v1/settings", "/v1/overlays"):
            self.assertEqual(self.call("GET", p)[0], 200, p)


if __name__ == "__main__":
    unittest.main()


FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


class EditorConfigTests(unittest.TestCase):
    BASE = '''[[overlay]]
id = "clock"
clock = "%H:%M"
x = "w-tw-28"
y = "22"
[[overlay]]
id = "score"
file = true
pos = "bottom-right"
margin = 14
'''

    def load(self, edits):
        return {o["id"]: o for o in config.load(text=self.BASE, settings={"overlays": edits})["overlay"]}

    def test_pos_replaces_xy(self):
        c = self.load({"clock": {"pos": "top-left", "margin": 10, "size": 50, "color": "#FF00FF"}})["clock"]
        self.assertEqual((c["pos"], c["x"], c["y"], c["size"], c["color"]), ("top-left", "10", "10", 50, "#FF00FF"))

    def test_xy_replaces_pos(self):
        s = self.load({"score": {"x": 100, "y": 40}})["score"]
        self.assertEqual((s["pos"], s["x"], s["y"]), ("", "100", "40"))

    def test_margin_alone_moves_pos(self):
        self.assertEqual(self.load({"score": {"margin": 30}})["score"]["x"], "w-tw-30")

    def test_align_grows_from_the_middle(self):
        s = self.load({"score": {"x": 960, "y": 40, "align": "center"}})["score"]
        self.assertEqual((s["align"], config.draw_x(s)), ("center", "960-tw/2"))
        self.assertEqual(config.draw_x({**s, "align": "right"}), "960-tw")
        self.assertEqual(config.draw_x({**s, "align": "left"}), "960")
        p = self.load({"score": {"align": "center"}})["score"]           # pos formula: align changes nothing
        self.assertEqual(config.draw_x(p), "w-tw-14")
        with self.assertRaises(config.SettingsError):
            self.load({"score": {"align": "middle"}})
        with self.assertRaises(config.ConfigError):
            config.load(text='[[overlay]]\nid="a"\ntext="t"\nalign="up"\n')

    def test_shadow_box_off_and_on(self):
        c = self.load({"clock": {"shadow": "#000000@0.60", "box": ""}})["clock"]
        self.assertEqual((c["shadow"], c["box"]), ("#000000@0.60", ""))

    def test_refused(self):
        for bad in ({"nope": {"size": 20}}, {"clock": {"text": "hi"}}, {"clock": {"color": "red"}},
                    {"clock": {"color": ""}}, {"clock": {"shadow": "#000000@2"}}, {"clock": {"x": "w-10"}},
                    {"clock": {"pos": "top", "x": 3}}, {"clock": {"font": "/etc/passwd"}},
                    {"clock": {"font": "/usr/share/fonts/../../etc/passwd"}}, {"clock": {"size": 1000}},
                    {"clock": {"pos": "middle"}}, {"clock": "big"}):
            with self.assertRaises(config.SettingsError, msg=bad):
                self.load(bad)

    @unittest.skipUnless(os.path.isfile(FONT), "needs DejaVu fonts")
    def test_font(self):
        self.assertEqual(self.load({"clock": {"font": FONT}})["clock"]["font"], FONT)
        self.assertIn(FONT, config.find_fonts())

    def test_dump_round_trip(self):
        t = {"idle": {"scene": "x"}, "overlays": {"clock": {"pos": "top", "margin": 5, "shadow": "#000000@0.60"},
                                                  "score": {"x": 10, "y": 20}}}
        self.assertEqual(tomllib.loads(config.dump_settings(t)), t)


class EditorApiTests(PageApiTests):
    def setUp(self):
        super().setUp()
        with open(self.conf, "a") as f:
            f.write('[[overlay]]\nid = "clock"\nclock = "%H:%M"\nx = "w-tw-28"\ny = "22"\n'
                    '[[overlay]]\nid = "score"\nfile = true\npos = "bottom-right"\non = ["game"]\n'
                    '[presets]\nall = ["clock", "score"]\nclean = []\n')
        self.d.stop()
        self.cfg = config.load(self.conf)
        self.fr = FakeRenderer()
        self.d = Director(self.cfg, self.tmp.name, self.conf, renderer=self.fr,
                          state_file=os.path.join(self.state, "state.json"))
        self.d.start()
        self.app = App(self.d)

    def editor(self):
        return {o["id"]: o for o in self.json("GET", "/v1/overlays/editor")["overlays"]}

    def test_editor_data(self):
        e = self.json("GET", "/v1/overlays/editor")
        self.assertEqual(e["panel"], {"width": 1920, "height": 360})
        self.assertEqual(e["presets"], ["all", "clean"])
        ovs = {o["id"]: o for o in e["overlays"]}
        self.assertEqual(ovs["clock"]["look"]["x"], "w-tw-28")
        self.assertRegex(ovs["clock"]["sample"], r"^\d\d:\d\d$")
        self.assertEqual(ovs["score"]["base"]["pos"], "bottom-right")
        self.assertEqual(ovs["score"]["saved"], {})
        self.assertIn("fonts", self.json("GET", "/v1/fonts"))

    def test_preview_then_undo(self):
        h = self.login()
        self.assertEqual(self.call("POST", "/v1/overlays/preview", h, overlays={"clock": {"pos": "top-left"}})[0], 202)
        time.sleep(0.2)
        self.assertTrue(self.d.snapshot()["preview"])
        self.assertEqual(self.editor()["clock"]["look"]["pos"], "top-left")
        self.assertEqual(self.editor()["clock"]["saved"], {})          # nothing written
        self.assertFalse(os.path.exists(self.settings))
        self.call("DELETE", "/v1/overlays/preview", h)
        time.sleep(0.2)
        self.assertFalse(self.d.snapshot()["preview"])
        self.assertEqual(self.editor()["clock"]["look"]["x"], "w-tw-28")

    def test_preview_runs_out(self):
        import marakey.director as dm
        old, dm.PREVIEW_S = dm.PREVIEW_S, 0.3
        try:
            self.call("POST", "/v1/overlays/preview", self.login(), overlays={"clock": {"size": 60}})
            time.sleep(0.15)
            self.assertTrue(self.d.snapshot()["preview"])
            time.sleep(0.5)
            self.assertFalse(self.d.snapshot()["preview"])
            self.assertEqual(self.editor()["clock"]["look"]["size"], 40)
        finally:
            dm.PREVIEW_S = old

    def test_bad_preview_refused(self):
        self.assertEqual(self.status_of("POST", "/v1/overlays/preview", self.login(),
                                        overlays={"clock": {"color": "nope"}}), 400)
        self.assertFalse(self.d.snapshot()["preview"])

    def test_save_keeps_other_settings_and_reset_one(self):
        h = self.login()
        self.call("PUT", "/v1/settings/idle", h, scene="outside-1")
        self.call("PUT", "/v1/settings/overlays", h, overlays={"clock": {"pos": "top", "size": 50},
                                                                "score": {"x": 5, "y": 6}})
        time.sleep(0.2)
        with open(self.settings) as f:
            saved = tomllib.loads(f.read())
        self.assertEqual(saved["idle"], {"scene": "outside-1"})
        self.assertEqual(saved["overlays"]["clock"], {"pos": "top", "size": 50})
        self.assertEqual(self.editor()["clock"]["look"]["pos"], "top")
        self.assertFalse(self.d.snapshot()["preview"])
        # the editor sends all its overlays: one left out / empty = back to config.toml
        self.call("PUT", "/v1/settings/overlays", h, overlays={"clock": {"pos": "top", "size": 50}, "score": {}})
        with open(self.settings) as f:
            self.assertNotIn("score", tomllib.loads(f.read())["overlays"])
        self.call("PUT", "/v1/settings/overlays", h, overlays={})
        with open(self.settings) as f:
            self.assertEqual(tomllib.loads(f.read()), {"idle": {"scene": "outside-1"}})

    def test_save_needs_login(self):
        self.assertEqual(self.status_of("PUT", "/v1/settings/overlays", overlays={"clock": {"size": 50}}), 401)
