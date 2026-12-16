"""Widgets: config, colour backgrounds, the jukebox, rotation, widget cues, the API + page settings routes."""

import json
import os
import tempfile
import time
import tomllib
import unittest

from marakey import config, widgets
from marakey.api import App, ApiError
from marakey.director import Director
from marakey.overlays import overlay_file
from tests.test_api import FakeRenderer, touch

OVERLAYS = '''
[[overlay]]
id = "clock"
clock = "%H:%M"
pos = "top-right"
[[overlay]]
id = "weather"
file = true
on = ["idle"]
[[overlay]]
id = "hi"
file = true
scope = "game"
on = ["game"]
[presets]
plain = []
'''


class DoneRenderer(FakeRenderer):
    """A renderer whose play-once videos can be marked as finished."""

    def __init__(self):
        super().__init__()
        self.done = False

    def show(self, shot, force=False):
        before = len(self.shown)
        super().show(shot, force)
        if len(self.shown) != before:
            self.done = False

    def status(self):
        st = super().status()
        st["done"] = self.done
        return st


class WidgetConfigTests(unittest.TestCase):
    def load(self, extra):
        return config.load(text=OVERLAYS + extra)

    def test_big_clock_placed_and_styled(self):
        cfg = self.load('[widgets.big-clock]\ncolor = "#2B1B3D"\ngradient = "#5B3A8C"\noverlays = ["clock"]\n'
                        'place.clock = {pos = "center", size = 160, color = "#F3EAD3"}\n')
        ov = cfg["widgets"]["big-clock"]["draw"][0]
        self.assertEqual((ov["x"], ov["y"], ov["size"], ov["color"]), ("(w-tw)/2", "(h-th)/2", 160, "#F3EAD3"))
        self.assertEqual(cfg["overlay"][0]["size"], 40)   # the overlay itself is untouched

    def test_one_background(self):
        for bad in ('color = "#000000"\nscene = "x"\n', 'overlays = []\n', 'gradient = "#000000"\nscene = "x"\n'):
            with self.assertRaises(config.ConfigError):
                self.load("[widgets.w]\n" + bad)

    def test_refusals(self):
        for bad in ('[widgets.w]\ncolor = "#000000"\noverlays = ["nope"]\n',
                    '[widgets.w]\ncolor = "#000000"\noverlays = ["hi"]\n',          # game scope
                    '[widgets.W]\ncolor = "#000000"\n',                              # name
                    '[widgets.w]\nscenes = ["../x"]\n',
                    '[widgets.w]\ncolor = "red"\n',
                    '[idle]\nwidget = "missing"\n',
                    '[idle]\nrotation = [{scene = "a", s = 2}]\n',                   # < 5 s
                    '[idle]\nrotation = [{scene = "a", widget = "b", s = 9}]\n'):
            with self.assertRaises(config.ConfigError, msg=bad):
                self.load(bad)

    def test_page_widget_replaces_config_one_whole(self):
        with tempfile.TemporaryDirectory() as d:
            conf = os.path.join(d, "c.toml")
            with open(conf, "w") as f:
                f.write(OVERLAYS + '[widgets.w]\ncolor = "#000000"\n')
            cfg = config.load(conf, settings={"widgets": {"w": {"scene": "lagoon"}}})
            self.assertEqual((cfg["widgets"]["w"]["color"], cfg["widgets"]["w"]["scene"]), ("", "lagoon"))

    def test_page_font_must_be_a_system_font(self):
        with self.assertRaises(config.SettingsError):
            config.check_page_settings({"widgets": {"w": {"place": {"clock": {"font": "/etc/passwd"}}}}})

    def test_dump_rotation_round_trip(self):
        t = {"idle": {"rotation": [{"scene": "a b", "s": 120}, {"widget": "big-clock", "s": 30}]},
             "widgets": {"big-clock": {"color": "#000000", "overlays": ["clock"], "place": {"clock": {"size": 99}}}}}
        self.assertEqual(tomllib.loads(config.dump_settings(t)), t)


class BackgroundTests(unittest.TestCase):
    def test_png_and_cache(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = config.load(text='[panel]\nwidth = 64\nheight = 8\n[widgets.w]\ncolor = "#000000"\ngradient = "#FF0000"\n')
            w = cfg["widgets"]["w"]
            p = widgets.background_file(cfg, w, d)
            with open(p, "rb") as f:
                data = f.read()
            self.assertTrue(data.startswith(b"\x89PNG"))
            self.assertEqual(widgets.background_file(cfg, w, d), p)
            w2 = dict(w, gradient="#00FF00")
            self.assertNotEqual(widgets.background_file(cfg, w2, d), p)


class JukeboxTests(unittest.TestCase):
    def test_order_skip_missing_shuffle(self):
        with tempfile.TemporaryDirectory() as r:
            for n in "abc":
                touch(r, f"scenes/{n}.mp4")
            cfg = config.load(text=f'[art]\nroot = "{r}"\n[widgets.j]\nscenes = ["a", "gone", "b", "c"]\nshuffle = true\n')
            from marakey.library import Library
            j = widgets.Jukebox(cfg["widgets"]["j"], Library(cfg))
            self.assertEqual(len(j.order), 3)
            seen = []
            for _ in range(30):
                cur = j.current()
                j.advance()
                self.assertNotEqual(cur, j.current())   # never the same file twice in a row, also across rounds
                seen.append(cur)
            self.assertEqual(j.rounds, 10)
            self.assertEqual(len(set(seen)), 3)


class DirectorWidgetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = self.tmp.name
        self.lagoon = touch(r, "scenes/lagoon.mp4")
        self.v1, self.v2 = touch(r, "scenes/v1.mp4"), touch(r, "scenes/v2.mp4")
        self.pic = touch(r, "scenes/pic.png")
        self.settings = os.path.join(r, "settings.toml")
        self.conf = os.path.join(r, "config.toml")
        self.runtime = os.path.join(r, "run")
        os.makedirs(self.runtime)

    def tearDown(self):
        if hasattr(self, "d"):
            self.d.stop()
        self.tmp.cleanup()

    def start(self, extra, rot_left=None):
        with open(self.conf, "w") as f:
            f.write(f'[api]\ntoken = "t"\n[art]\nroot = "{self.root}"\n[web]\nsettings = "{self.settings}"\n[idle]\nscene = "lagoon"\n'
                    + extra + OVERLAYS)
        self.cfg = config.load(self.conf)
        self.fr = DoneRenderer()
        self.d = Director(self.cfg, self.runtime, config_path=self.conf, renderer=self.fr,
                          state_file=os.path.join(self.root, "state.json"))
        if rot_left is not None:
            self.d.rot["left"] = rot_left
        self.d.start()
        self.app = App(self.d)
        time.sleep(0.1)

    def now(self):
        return self.fr.shown[-1]

    def call(self, method, path, **p):
        return self.app.handle(method, path, p, {"Authorization": "Bearer t"})

    def test_colour_widget_as_idle_draws_raw_overlays(self):
        # preset "plain" switches every overlay off: a widget still shows its clock
        self.start('widget = "big"\n[widgets.big]\ncolor = "#2B1B3D"\noverlays = ["clock", "weather"]\n'
                   'place.clock = {pos = "center", size = 160}\n')
        shot = self.now()
        self.assertEqual(shot.layer, "idle")
        self.assertTrue(shot.path.endswith(".png") and shot.path.startswith(self.runtime))
        self.assertEqual([o["id"] for o in shot.overlays], ["clock"])   # weather has no text yet: left out
        self.assertEqual(shot.overlays[0]["file_id"], "clock.w")
        with open(overlay_file(self.runtime, "clock")) as f:
            self.assertEqual(f.read(), "")                               # the preset's copy: off
        with open(overlay_file(self.runtime, "clock.w")) as f:
            self.assertIn("localtime", f.read())
        self.call("PUT", "/v1/overlay/weather", text="21°")
        time.sleep(0.15)
        self.assertEqual([o["id"] for o in self.now().overlays], ["clock", "weather"])
        self.assertEqual(self.d.snapshot()["layers"]["idle"]["widget"], "big")

    def test_jukebox_videos_and_stills(self):
        self.start('widget = "juke"\n[widgets.juke]\nscenes = ["v1", "pic", "v2"]\nstill_s = 1\n')
        self.assertEqual((self.now().path, self.now().loop), (self.v1, False))
        self.fr.done = True
        time.sleep(0.4)
        self.assertEqual(self.now().path, self.pic)
        time.sleep(0.6)
        self.assertEqual(self.now().path, self.pic)
        time.sleep(0.6)
        self.assertEqual(self.now().path, self.v2)
        self.assertEqual(self.d.snapshot()["layers"]["idle"]["jukebox"]["i"], 2)
        self.fr.done = True
        time.sleep(0.4)
        self.assertEqual(self.now().path, self.v1)   # round 2

    def test_single_scene_widget_loops(self):
        self.start('widget = "one"\n[widgets.one]\nscene = "v1"\noverlays = ["clock"]\n')
        self.assertEqual((self.now().path, self.now().loop, self.now().mode), (self.v1, True, "video-loop"))

    def test_rotation_pauses_under_a_game(self):
        self.start('rotation = [{scene = "lagoon", s = 5}, {widget = "big", s = 5}]\n'
                   '[widgets.big]\ncolor = "#000000"\n', rot_left=0.5)
        self.assertEqual(self.now().path, self.lagoon)
        touch(self.root, "mame/pacman.png")
        self.call("POST", "/v1/game/start", system="mame", rom="pacman")
        time.sleep(0.8)                                   # longer than the item's time: paused, still item 1
        self.assertEqual(self.d.snapshot()["layers"]["idle"]["rotation"]["i"], 0)
        self.assertTrue(self.d.snapshot()["layers"]["idle"]["rotation"]["paused"])
        self.call("POST", "/v1/idle")
        time.sleep(0.2)
        self.assertEqual(self.now().path, self.lagoon)
        self.d.rot["left"] = 0.2 if self.d.rot["since"] is None else self.d.rot["left"]
        self.d.rot["since"] = time.monotonic() - 10   # its time is up
        self.d.send("overlays")
        time.sleep(0.2)
        self.assertTrue(self.now().path.endswith(".png"))
        st = self.d.snapshot()["layers"]["idle"]["rotation"]
        self.assertEqual((st["i"], st["item"]), (1, {"widget": "big", "s": 5}))
        time.sleep(1.1)
        self.assertLessEqual(self.d.snapshot()["layers"]["idle"]["rotation"]["left_s"], 4)   # counts down live

    def test_rotation_skips_turns_that_cannot_show(self):
        # gone (missing scene), wx (forecast, weather off) and bgless (missing background) are skipped
        self.start('rotation = [{scene = "gone", s = 5}, {widget = "wx", s = 5}, {scene = "v2", s = 5}, '
                   '{widget = "bgless", s = 5}, {widget = "big", s = 5}]\n'
                   '[widgets.big]\ncolor = "#000000"\n[widgets.bgless]\nscene = "nope"\n'
                   '[widgets.wx]\ncolor = "#000000"\nitems = [{forecast = "now", entry = "{temp}"}]\n')
        self.assertEqual(self.d.snapshot()["layers"]["idle"]["rotation"]["i"], 2)   # starts at the first good one
        self.assertEqual(self.now().path, self.v2)
        self.d.rot["since"] = time.monotonic() - 10
        self.d.send("overlays")
        time.sleep(0.2)
        self.assertEqual(self.d.snapshot()["layers"]["idle"]["rotation"]["i"], 4)
        self.d.rot["since"] = time.monotonic() - 10
        self.d.send("overlays")
        time.sleep(0.2)
        self.assertEqual(self.d.snapshot()["layers"]["idle"]["rotation"]["i"], 2)   # wraps past 0 and 1

    def test_stock_config_rotation_loads(self):
        cfg = config.load(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config",
                                       "config.example.toml"), settings=False)
        names = [i.get("scene") or i.get("widget") for i in cfg["idle"]["rotation"]]
        self.assertEqual(names[:2], ["island-cay", "island-clock"])
        widgets = [i["widget"] for i in cfg["idle"]["rotation"] if i.get("widget")]
        self.assertEqual(len(widgets), 3)
        self.assertTrue(all(cfg["widgets"][w]["scene"].startswith("bg-") for w in widgets))

    def test_scene_call_stops_rotation_and_rotation_call_restarts(self):
        self.start('rotation = [{widget = "big", s = 60}]\n[widgets.big]\ncolor = "#000000"\n')
        self.call("POST", "/v1/scene", name="v2")
        time.sleep(0.1)
        self.assertEqual(self.now().path, self.v2)
        self.call("POST", "/v1/rotation")
        time.sleep(0.1)
        self.assertTrue(self.now().path.endswith(".png"))

    def test_widget_cue_then_idle_after_one_pass(self):
        self.start('[widgets.juke]\nscenes = ["v1", "v2"]\n')
        self.call("POST", "/v1/cue", widget="juke")
        time.sleep(0.1)
        self.assertEqual((self.now().layer, self.now().path), ("cue", self.v1))
        self.fr.done = True
        time.sleep(0.4)
        self.assertEqual(self.now().path, self.v2)
        self.fr.done = True
        time.sleep(0.4)
        self.assertEqual((self.now().layer, self.now().path), ("idle", self.lagoon))
        with self.assertRaises(ApiError) as e:
            self.call("POST", "/v1/cue", widget="nope")
        self.assertEqual(e.exception.status, 409)

    def test_preview_and_clear(self):
        self.start("")
        self.call("POST", "/v1/widgets/preview", widget={"color": "#112233", "overlays": ["clock"]})
        time.sleep(0.1)
        self.assertEqual(self.now().layer, "cue")
        self.assertTrue(self.d.snapshot()["layers"]["cue"]["preview"])
        with self.assertRaises(ApiError):
            self.call("POST", "/v1/widgets/preview", widget={"color": "#112233", "scene": "x"})
        self.call("DELETE", "/v1/cue")
        time.sleep(0.1)
        self.assertEqual(self.now().path, self.lagoon)
        self.assertIsNone(self.d.preview_until)

    def test_page_saves_widget_and_idle(self):
        self.start("")
        self.call("PUT", "/v1/settings/widgets/big-clock", widget={"color": "#2B1B3D", "overlays": ["clock"],
                                                                   "place": {"clock": {"pos": "center", "size": 150}}})
        self.call("PUT", "/v1/settings/idle", rotation=[{"scene": "lagoon", "s": 60}, {"widget": "big-clock", "s": 20}])
        time.sleep(0.3)
        with open(self.settings, "rb") as f:
            saved = tomllib.load(f)
        self.assertEqual(saved["idle"]["rotation"][1], {"widget": "big-clock", "s": 20})
        self.assertEqual(saved["widgets"]["big-clock"]["place"]["clock"]["size"], 150)
        listing = self.call("GET", "/v1/widgets")
        import json
        body = json.loads(listing[2])
        self.assertEqual(body["widgets"][0]["source"], "page")
        self.assertNotIn("hi", [o["id"] for o in body["overlays"]])
        # a widget the rotation uses can't be deleted (the whole config is checked first)
        with self.assertRaises(ApiError) as e:
            self.call("DELETE", "/v1/settings/widgets/big-clock")
        self.assertEqual(e.exception.status, 400)
        self.call("PUT", "/v1/settings/idle", scene="v2")
        time.sleep(0.3)
        self.call("DELETE", "/v1/settings/widgets/big-clock")
        time.sleep(0.3)
        self.assertNotIn("big-clock", self.d.cfg["widgets"])
        self.assertEqual(self.now().path, self.v2)
        with self.assertRaises(ApiError):
            self.call("PUT", "/v1/settings/idle", scene="v2", widget="x")
        with self.assertRaises(ApiError):
            self.call("PUT", "/v1/settings/widgets/big-clock", widget={"color": "#000000", "overlays": ["hi"]})


if __name__ == "__main__":
    unittest.main()


class ForecastTests(unittest.TestCase):
    """Forecast text from the weather source's data. Times are in the box's zone; tests pin TZ to UTC."""

    def setUp(self):
        self._tz = os.environ.get("TZ")
        os.environ["TZ"] = "UTC"
        time.tzset()
        self.now = 1_924_041_600 + 11 * 3600 + 400   # Sat 2030-12-21 11:06 UTC
        base = self.now // 3600 * 3600
        self.fc = {"now": {"temp_c": -2.4, "icon": "snowy", "day": True},
                   "hourly": [{"t": base + k * 3600, "temp_c": -2.0 + k, "icon": "cloudy"} for k in range(30)],
                   "daily": [{"date": "2030-12-20", "hi_c": 1, "lo_c": -9, "icon": "sunny"},
                             {"date": "2030-12-21", "hi_c": 0.4, "lo_c": -6.6, "icon": "snowy"},
                             {"date": "2030-12-22", "hi_c": 3, "lo_c": -4, "icon": "sunny"},
                             {"date": "2030-12-23", "hi_c": 5, "lo_c": -1, "icon": "rainy"}]}

    def tearDown(self):
        if self._tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = self._tz
        time.tzset()

    def ov(self, **o):
        cfg = config.load(text="[[overlay]]\nid = \"f\"\n" + "\n".join(
            f"{k} = {json.dumps(v)}" for k, v in o.items()))
        return cfg["overlay"][0]

    def test_now_with_today(self):
        from marakey.overlays import forecast_text
        ov = self.ov(forecast="now", entry="{icon} {temp}° {cond} H {hi} L {lo}")
        self.assertEqual(forecast_text(ov, self.fc, self.now), "❄ -2° Snow H 0 L -7")
        self.assertEqual(forecast_text(ov, self.fc, self.now, "f"), "❄ 28° Snow H 33 L 20")
        self.assertEqual(forecast_text(ov, None, self.now), "")

    def test_daily_from_today_and_columns(self):
        from marakey.overlays import forecast_text
        ov = self.ov(forecast="daily", count=3)
        self.assertEqual(forecast_text(ov, self.fc, self.now), "Today ❄ 0°/-7°   Sun ☀ 3°/-4°   Mon ☂ 5°/-1°")
        ov = self.ov(forecast="daily", start=1, entry="{dayname} {date} {month}")
        self.assertEqual(forecast_text(ov, self.fc, self.now), "Sunday 22 Dec")
        ov = self.ov(forecast="daily", start=9)
        self.assertEqual(forecast_text(ov, self.fc, self.now), "")   # past the data: nothing

    def test_hourly_steps_from_next_hour(self):
        from marakey.overlays import forecast_text
        ov = self.ov(forecast="hourly", count=3, step=2, sep="|", hour_format="%H")
        self.assertEqual(forecast_text(ov, self.fc, self.now), "12 ☁ -1°|14 ☁ 1°|16 ☁ 3°")

    def test_entry_fields_checked(self):
        for bad in ({"forecast": "daily", "entry": "{temp}"}, {"forecast": "weekly"},
                    {"forecast": "hourly", "count": 0}, {"forecast": "now", "text_align": "middle"}):
            with self.assertRaises(config.ConfigError, msg=bad):
                self.ov(**bad)

    def test_met_daily_aggregation(self):
        from marakey import weather
        steps = []
        for h in range(0, 48, 1):   # 2030-12-21 00:00 UTC + h
            t = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(1_924_041_600 - 86400 + h * 3600))
            sym = "clearsky_day" if h % 24 == 12 else "cloudy"
            steps.append({"time": t, "data": {"instant": {"details": {"air_temperature": float(h % 24 - 5)}},
                                              "next_6_hours": {"summary": {"symbol_code": sym}}}})
        steps.append({"time": "2030-12-22T00:00:00Z", "data": {"instant": {"details": {"air_temperature": 1.0}}}})
        fc = weather.forecast_met(json.dumps({"properties": {"timeseries": steps}}))
        self.assertEqual(len(fc["hourly"]), 49)
        d = fc["daily"]
        self.assertEqual([x["date"] for x in d], ["2030-12-20", "2030-12-21"])   # 1-step last day dropped
        self.assertEqual((d[0]["hi_c"], d[0]["lo_c"], d[0]["icon"]), (18.0, -5.0, "sunny"))


class DesignTests(unittest.TestCase):
    def test_every_design_builds(self):
        from marakey import designs
        cfg = config.load(text="")
        for d in designs.listing():
            w = config.widget(d["name"], d["widget"], {})
            self.assertTrue(w["draw"], d["name"])
        names = [d["name"] for d in designs.listing()]
        self.assertEqual(len(names), len(set(names)))

    def test_design_saved_as_widget_and_previewed(self):
        with tempfile.TemporaryDirectory() as r:
            touch(r, "scenes/lagoon.mp4")
            st = os.path.join(r, "settings.toml")
            conf = os.path.join(r, "config.toml")
            with open(conf, "w") as f:
                f.write(f'[api]\ntoken = "t"\n[art]\nroot = "{r}"\n[web]\nsettings = "{st}"\n[idle]\nscene = "lagoon"\n')
            run = os.path.join(r, "run")
            os.makedirs(run)
            fr = DoneRenderer()
            d = Director(config.load(conf), run, config_path=conf, renderer=fr, state_file=os.path.join(r, "s.json"))
            d.start()
            try:
                app = App(d)
                h = {"Authorization": "Bearer t"}
                body = json.loads(app.handle("GET", "/v1/widgets/designs", {}, {})[2])
                three = next(x for x in body["designs"] if x["name"] == "forecast-3day")
                chart = next(x for x in body["designs"] if x["name"] == "island-chart-forecast")
                self.assertEqual((chart["needs_scene"], chart["scene_missing"]), ("bg-chart", True))
                self.assertNotIn("needs_scene", three)
                app.handle("POST", "/v1/widgets/preview", {"widget": three["widget"]}, h)
                time.sleep(0.15)
                self.assertEqual(fr.shown[-1].layer, "cue")
                self.assertTrue(all(o["file_id"].startswith("~preview~") for o in fr.shown[-1].overlays) or
                                not fr.shown[-1].overlays)   # no forecast yet: a still leaves empty ones out
                d.ov.set_forecast({"now": {"temp_c": 1, "icon": "sunny"}, "hourly": [],
                                   "daily": [{"date": time.strftime("%Y-%m-%d"), "hi_c": 4, "lo_c": -3, "icon": "sunny"}]})
                d.send("overlays")
                time.sleep(0.15)
                self.assertEqual([o["file_id"] for o in fr.shown[-1].overlays],
                                 ["~preview~1.w", "~preview~2.w", "~preview~3.w"])   # today's column only
                texts = []
                for i in (1, 2, 3):
                    with open(overlay_file(run, f"~preview~{i}.w")) as f:
                        texts.append(f.read())
                self.assertEqual(texts, ["Today", "☀", "4° / -3°"])
                app.handle("PUT", "/v1/settings/widgets/three", {"widget": three["widget"]}, h)
                app.handle("PUT", "/v1/settings/idle", {"widget": "three"}, h)
                app.handle("DELETE", "/v1/cue", {}, h)   # the page drops its preview on Save
                time.sleep(0.3)
                self.assertEqual(fr.shown[-1].overlays[0]["file_id"], "three~1.w")
                self.assertEqual(d.cfg["widgets"]["three"]["design"], "forecast-3day")
                with open(st, "rb") as f:
                    self.assertEqual(tomllib.load(f)["widgets"]["three"]["items"][3]["start"], 1)
                # the drag editor's box texts: one per item, never empty, nothing put on the marquee
                shown = len(fr.shown)
                body = json.loads(app.handle("POST", "/v1/widgets/texts", {"widget": {
                    "color": "#112233", "items": [{"clock": "%Y", "size": 90}, {"forecast": "daily", "entry": "{day} {hi}°"},
                                                  {"countdown": "timer", "template": "in {left}"}, {"text": "Ahoy"},
                                                  {"forecast": "hourly", "entry": "{time}"}]}}, h)[2])
                self.assertEqual(body["panel"], {"width": 1920, "height": 360})
                self.assertEqual([t["text"] for t in body["texts"]],
                                 [time.strftime("%Y"), "Today 4°", "in 4:05", "Ahoy", "{time}"])
                self.assertEqual(body["texts"][0]["size"], 90)
                self.assertEqual(len(fr.shown), shown)
                with self.assertRaises(ApiError):
                    app.handle("POST", "/v1/widgets/texts", {"widget": {"color": "#112233", "scene": "x"}}, h)
                # a scene's still for the editor's background: a real picture, cached, 404 for an unknown scene
                import shutil
                import subprocess
                if shutil.which("ffmpeg"):
                    pic = os.path.join(r, "scenes", "sky.png")
                    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=purple:s=192x36",
                                    "-frames:v", "1", "-y", pic], check=True)
                    d.lib.refresh() if hasattr(d.lib, "refresh") else None
                    app.cfg["output"]["ffmpeg"] = "ffmpeg"
                    code, ctype, jpg = app.handle("GET", "/v1/scene-still.jpg", {"name": "sky"}, {})
                    self.assertEqual((code, ctype, jpg[:2]), (200, "image/jpeg", b"\xff\xd8"))
                    self.assertIs(app.handle("GET", "/v1/scene-still.jpg", {"name": "sky"}, {})[2], jpg)
                with self.assertRaises(ApiError):
                    app.handle("GET", "/v1/scene-still.jpg", {"name": "nope"}, {})
            finally:
                d.stop()


class CountdownItemTests(unittest.TestCase):
    def test_widget_countdowns_are_listed_and_startable(self):
        with tempfile.TemporaryDirectory() as r:
            touch(r, "scenes/lagoon.mp4")
            run = os.path.join(r, "run")
            os.makedirs(run)
            cfg = config.load(text=f'[art]\nroot = "{r}"\n[idle]\nscene = "lagoon"\nwidget = "t"\n'
                              '[widgets.t]\ncolor = "#000000"\nitems = [{countdown = "timer", template = "Back in {left}"},'
                              ' {countdown = "12-25 00:00"}]\n'
                              '[widgets.u]\ncolor = "#000000"\nitems = [{countdown = "timer"}]\n')
            fr = DoneRenderer()
            d = Director(cfg, run, renderer=fr, state_file=os.path.join(r, "s.json"))
            d.start()
            try:
                app = App(d)
                cds = {c["id"]: c for c in json.loads(app.handle("GET", "/v1/countdowns", {}, {})[2])["countdowns"]}
                self.assertEqual(cds["t~1"]["label"], "t (widget, item 1)")
                self.assertEqual(cds["u~1"]["label"], "u (widget)")
                self.assertEqual(fr.shown[-1].overlays[0]["id"], "t~2")   # the timer isn't running: left out
                app.handle("POST", "/v1/countdown/t~1", {"minutes": 5}, {})
                time.sleep(1.3)                                             # the next tick flips the still's graph
                self.assertEqual([o["id"] for o in fr.shown[-1].overlays], ["t~1", "t~2"])
                with open(overlay_file(run, "t~1.w")) as f:
                    txt = f.read()
                    self.assertRegex(txt, r"^Back in [45]:\d\d$")
                self.assertIn("t~1", json.load(open(os.path.join(r, "s.json")))["countdowns"])   # kept over a restart
            finally:
                d.stop()
