import datetime
import os
import tempfile
import time
import unittest

from marakey import config, holidays
from marakey.director import Director
from test_api import FakeRenderer, touch

D = datetime.date


class Calendar(unittest.TestCase):
    def name(self, day, cfg=None):
        h = holidays.current(cfg or {}, day)
        return h and h["name"]

    def test_fixed_and_edges(self):
        self.assertEqual(self.name(D(2026, 12, 14)), "christmas")
        self.assertEqual(self.name(D(2026, 12, 1)), "christmas")
        self.assertEqual(self.name(D(2026, 12, 27)), None)
        self.assertEqual(self.name(D(2026, 12, 31)), "newyear")
        self.assertEqual(self.name(D(2027, 1, 1)), "newyear")       # wraps past New Year
        self.assertEqual(self.name(D(2027, 1, 2)), None)
        self.assertEqual(self.name(D(2026, 10, 31)), "halloween")
        self.assertEqual(holidays.current({}, D(2030, 12, 31))["until"], "2031-01-01")

    def test_computed(self):
        self.assertEqual(holidays.easter_sunday(2026), D(2026, 4, 5))
        self.assertEqual(holidays.easter_sunday(2027), D(2027, 3, 28))
        self.assertEqual(self.name(D(2026, 4, 3)), "easter")        # Good Friday
        self.assertEqual(self.name(D(2026, 4, 6)), "easter")        # Easter Monday
        self.assertEqual(self.name(D(2026, 4, 7)), None)
        self.assertEqual(holidays.thanksgiving(2026), D(2026, 11, 26))
        self.assertEqual(self.name(D(2026, 11, 29)), "thanksgiving")
        self.assertEqual(self.name(D(2026, 11, 30)), None)

    def test_switches(self):
        self.assertIsNone(self.name(D(2026, 12, 14), {"on": False}))
        self.assertIsNone(self.name(D(2026, 12, 14), {"skip": ["christmas"]}))
        moved = {"dates": {"christmas": "12-20..12-26"}}
        self.assertIsNone(self.name(D(2026, 12, 14), moved))
        self.assertEqual(self.name(D(2026, 12, 20), moved), "christmas")

    def test_check(self):
        holidays.check({"on": True, "skip": ["easter"], "dates": {"christmas": "12-10..12-26"}})
        for bad in ({"on": "yes"}, {"skip": ["birthday"]}, {"dates": {"christmas": "Dec 1"}},
                    {"dates": {"birthday": "01-01..01-02"}}, {"dates": {"halloween": "10-32..10-31"}}):
            with self.assertRaises(ValueError):
                holidays.check(bad)
        with self.assertRaises(config.ConfigError):
            config.load(text='[holidays]\nskip = ["birthday"]\n')
        cfg = config.load(text='[holidays]\non = false\n[holidays.dates]\nchristmas = "12-20..12-26"\n')
        self.assertFalse(cfg["holidays"]["on"])


class Player(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = self.tmp.name
        self.plain = touch(r, "scenes/island-cay.mp4")
        self.xmas = touch(r, "scenes/island-cay@christmas.mp4")
        touch(r, "scenes/island-night.mp4")
        self.fr = FakeRenderer()

    def tearDown(self):
        self.d.stop()
        self.tmp.cleanup()

    def start(self, extra=""):
        cfg = config.load(text=f'[art]\nroot = "{self.root}"\n[idle]\nscene = "island-cay"\n{extra}')
        self.d = Director(cfg, self.root, renderer=self.fr, state_file=os.path.join(self.root, "s.json"))
        self.d.start()
        time.sleep(0.3)

    def test_variant_while_on(self):
        self.start('[holidays]\nskip = ["newyear"]\n[holidays.dates]\nchristmas = "01-01..12-31"\n')   # every day
        self.assertEqual(self.fr.shown[-1].path, self.xmas)
        self.assertEqual(self.d.snapshot()["holiday"]["name"], "christmas")
        self.assertNotIn("island-cay@christmas", self.d.lib.scenes())         # variants hidden from lists
        self.assertEqual(self.d.lib.scene("island-night"), os.path.join(self.root, "scenes/island-night.mp4"))

    def test_preview_swaps_a_running_cue(self):
        """The cabinet's screensaver cue was on when the preview started: it must switch file now, not at the next cue."""
        self.start('[holidays]\non = false\n')
        self.d.send("cue", scene="island-cay", loop=True)
        time.sleep(0.3)
        self.assertEqual(self.fr.shown[-1].path, self.plain)
        self.d.send("holiday_preview", name="christmas")
        time.sleep(0.3)
        self.assertEqual(self.fr.shown[-1].path, self.xmas)
        self.d.send("holiday_preview", name="")
        time.sleep(0.3)
        self.assertEqual(self.fr.shown[-1].path, self.plain)

    def test_alert_variant(self):
        touch(self.root, "alerts/ahoy.png")
        hol = touch(self.root, "alerts/ahoy@christmas.png")
        self.start('[holidays]\non = false\n')
        self.d.send("holiday_preview", name="christmas")
        time.sleep(0.3)
        self.assertEqual(self.d.lib.alert("ahoy"), hol)
        self.assertEqual(self.d.lib.alerts(), ["ahoy"])

    def test_plain_when_off(self):
        self.start('[holidays]\non = false\n')
        self.assertEqual(self.fr.shown[-1].path, self.plain)
        self.assertIsNone(self.d.snapshot()["holiday"])


class Api(unittest.TestCase):
    """the Holidays card's API."""

    def setUp(self):
        from marakey.api import App
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = self.tmp.name
        touch(r, "scenes/island-cay.mp4")
        self.xmas = touch(r, "scenes/island-cay@christmas.mp4")
        self.boo = touch(r, "scenes/island-cay@halloween.mp4")
        conf = os.path.join(r, "config.toml")
        with open(conf, "w") as f:
            f.write(f'[art]\nroot = "{r}"\n[idle]\nscene = "island-cay"\n[web]\nsettings = "{r}/settings.toml"\n'
                    '[holidays]\nskip = ["newyear"]\n[holidays.dates]\nchristmas = "01-01..12-31"\n')
        self.fr = FakeRenderer()
        self.d = Director(config.load(conf), r, renderer=self.fr, state_file=os.path.join(r, "s.json"), config_path=conf)
        self.d.start()
        self.app = App(self.d)
        self.app._strict_ok = lambda *a: True        # logged in
        time.sleep(0.3)

    def tearDown(self):
        self.d.stop()
        self.tmp.cleanup()

    def call(self, method, path, **p):
        import json as j
        st, _, body, *_ = self.app.handle(method, path, p, {})
        return st, j.loads(body)

    def test_listing(self):
        st, b = self.call("GET", "/v1/holidays")
        self.assertEqual(st, 200)
        self.assertEqual(b["now"]["name"], "christmas")
        self.assertEqual([h["name"] for h in b["holidays"]][:2], ["newyear", "valentines"])
        self.assertFalse(b["holidays"][0]["on"])                       # newyear skipped
        self.assertEqual(b["variants"]["halloween"], ["island-cay"])
        self.assertEqual(b["variants"]["easter"], [])

    def test_preview_then_stop(self):
        self.call("POST", "/v1/holidays/preview", name="halloween")
        time.sleep(0.3)
        self.assertEqual(self.fr.shown[-1].path, self.boo)
        st, b = self.call("GET", "/v1/holidays")
        self.assertEqual(b["preview"]["name"], "halloween")
        self.call("POST", "/v1/holidays/preview", name="")
        time.sleep(0.3)
        self.assertEqual(self.fr.shown[-1].path, self.xmas)

    def test_save_and_refuse(self):
        from marakey.api import ApiError
        st, _ = self.call("PUT", "/v1/settings/holidays", on=False, skip=[], dates={})
        self.assertEqual(st, 202)
        time.sleep(0.4)
        self.assertIsNone(self.d.snapshot()["holiday"])
        with open(os.path.join(self.root, "settings.toml")) as f:
            self.assertIn("on = false", f.read())
        for bad in ({"skip": ["birthday"]}, {"dates": {"christmas": "Dec 1"}}, {"skip": "easter"}):
            with self.assertRaises(ApiError):
                self.call("PUT", "/v1/settings/holidays", **bad)
        with self.assertRaises(ApiError):
            self.call("POST", "/v1/holidays/preview", name="birthday")

    def test_custom_holiday(self):
        """your own holiday: wins over a built-in one on the same day, plays <scene>@<id>, can be previewed."""
        mine = touch(self.root, "scenes/island-cay@game-day.mp4")
        st, _ = self.call("PUT", "/v1/settings/holidays", on=True, skip=["newyear"], dates={"christmas": "01-01..12-31"},
                          custom={"game-day": {"title": "Game day", "dates": "01-01..12-31"}})
        self.assertEqual(st, 202)
        time.sleep(0.4)
        st, b = self.call("GET", "/v1/holidays")
        self.assertEqual(b["now"]["name"], "game-day")
        self.assertEqual(b["holidays"][0], {**b["holidays"][0], "name": "game-day", "title": "Game day", "custom": True})
        self.assertEqual(b["variants"]["game-day"], ["island-cay"])
        self.assertEqual(self.fr.shown[-1].path, mine)
        self.call("POST", "/v1/holidays/preview", name="halloween")
        time.sleep(0.3)
        self.assertEqual(self.fr.shown[-1].path, self.boo)
        self.call("POST", "/v1/holidays/preview", name="game-day")
        time.sleep(0.3)
        self.assertEqual(self.call("GET", "/v1/holidays")[1]["now"]["title"], "Game day")
        with open(os.path.join(self.root, "settings.toml")) as f:
            self.assertIn("[holidays.custom.game-day]", f.read())

    def test_custom_refused(self):
        from marakey.api import ApiError
        for bad in ({"christmas": {"title": "X", "dates": "12-01..12-02"}},      # built-in id
                    {"Bad Id": {"title": "X", "dates": "12-01..12-02"}},
                    {"x": {"title": "X", "dates": "December"}},
                    {"x": {"title": "", "dates": "12-01..12-02"}},
                    {"x": {"title": "X" * 41, "dates": "12-01..12-02"}},
                    {"x": {"title": "X", "dates": "12-01..12-02", "file": "/etc/passwd"}}):
            with self.assertRaises(ApiError, msg=bad):
                self.call("PUT", "/v1/settings/holidays", custom=bad)
