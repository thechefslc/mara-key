"""Selectable overlays, presets, positions, state kept over a restart."""

import json
import os
import tempfile
import time
import unittest

from marakey import config
from marakey.api import App, ApiError
from marakey.director import Director
from marakey.overlays import OverlayState
from tests.test_api import FakeRenderer, touch

CONF = '''
[[overlay]]
id = "clock"
clock = "%H:%M"
pos = "top-right"
on = ["idle", "game"]
[[overlay]]
id = "weather"
file = true
max_age = 60
pos = "top-right"
on = ["idle"]
[[overlay]]
id = "hi"
file = true
scope = "game"
pos = "bottom"
on = ["game"]
[presets.clock-weather]
on = ["clock", "weather", "hi"]
place.clock = { pos = "top-left" }
[presets]
clock = ["clock", "hi"]
clean = []
'''


def read(root, oid):
    with open(os.path.join(root, f"overlay-{oid}.txt")) as f:
        return f.read()


class PositionTests(unittest.TestCase):
    def test_every_pos(self):
        for pos in config.POSITIONS:
            c = config.load(text=f'[[overlay]]\nid="a"\ntext="t"\npos="{pos}"\nmargin=10\n')
            x, y = c["overlay"][0]["x"], c["overlay"][0]["y"]
            self.assertNotIn("{m}", x + y)
            if "right" in pos:
                self.assertEqual(x, "w-tw-10")
            if "left" in pos:
                self.assertEqual(x, "10")
            if pos.startswith("bottom"):
                self.assertEqual(y, "h-th-10")
            if pos.startswith("top"):
                self.assertEqual(y, "10")

    def test_xy_still_work_and_win_alone(self):
        c = config.load(text='[[overlay]]\nid="a"\ntext="t"\nx="1600"\ny="40"\n')
        self.assertEqual((c["overlay"][0]["x"], c["overlay"][0]["y"]), ("1600", "40"))

    def test_refused(self):
        for bad in ['pos="top-right"\nx="5"', 'pos="middle"', 'margin=-1\npos="top"']:
            with self.assertRaises(config.ConfigError):
                config.load(text='[[overlay]]\nid="a"\ntext="t"\n' + bad)
        with self.assertRaises(config.ConfigError):   # preset moves an overlay it doesn't know
            config.load(text=CONF.replace('place.clock = { pos = "top-left" }', 'place.nope = { pos = "top" }'))
        with self.assertRaises(config.ConfigError):   # preset may only move/resize
            config.load(text=CONF.replace('place.clock = { pos = "top-left" }', 'place.clock = { color = "#fff" }'))
        with self.assertRaises(config.ConfigError):   # pos and x in one place
            config.load(text=CONF.replace('{ pos = "top-left" }', '{ pos = "top-left", x = "5" }'))

    def test_preset_forms(self):
        c = config.load(text=CONF)
        self.assertEqual(list(c["presets"]), ["clock-weather", "clock", "clean"])   # file order: first = default
        self.assertEqual(c["presets"]["clock"], {"on": ["clock", "hi"], "place": {}, "layers": {}})
        self.assertEqual(c["presets"]["clock-weather"]["place"], {"clock": {"pos": "top-left"}})

    def test_preset_layers_must_fit_the_overlay(self):
        ok = CONF + '[presets.no-game-clock]\non = ["clock"]\nlayers.clock = ["idle"]\n'
        self.assertEqual(config.load(text=ok)["presets"]["no-game-clock"]["layers"], {"clock": ["idle"]})
        # a preset may name places the overlay doesn't have (the page can change an overlay's own `on`): only
        # what's in both shows, checked when it's picked, not refused at load
        self.assertEqual(config.load(text=CONF + '[presets.x]\non = ["clock"]\nlayers.clock = ["cue"]\n')
                         ["presets"]["x"]["layers"], {"clock": ["cue"]})
        for bad in ('layers.clock = ["bar"]', 'layers.clock = "idle"', 'layers.nope = ["idle"]', 'layers = 1',
                    'layers.clock = ["idle", "idle"]'):
            with self.assertRaises(config.ConfigError, msg=bad):
                config.load(text=CONF + f'[presets.x]\non = ["clock"]\n{bad}\n')


class StateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.sf = os.path.join(self.root, "state", "state.json")
        self.cfg = config.load(text=CONF)

    def tearDown(self):
        self.tmp.cleanup()

    def state(self):
        return OverlayState(self.cfg, self.root, self.sf)

    def test_default_preset_and_placement(self):
        s = self.state()
        self.assertEqual(s.preset, "clock-weather")
        self.assertEqual(s.placed("clock")["x"], "24")            # moved top-left by the preset
        s.set_preset("clock")
        self.assertEqual(s.placed("clock")["x"], "w-tw-24")       # back to its own top-right

    def test_hide_show_blanks_the_file(self):
        s = self.state()
        self.assertIn("localtime", read(self.root, "clock"))
        s.show("clock", False)
        self.assertEqual(read(self.root, "clock"), "")
        s.show("clock", True)
        self.assertIn("localtime", read(self.root, "clock"))

    def test_preset_clears_hand_picks(self):
        s = self.state()
        s.show("clock", False)
        s.set_preset("clock")
        self.assertTrue(s.switched_on("clock"))
        self.assertFalse(s.switched_on("weather"))
        s.set_preset("clean")
        self.assertEqual(read(self.root, "clock"), "")

    def test_fed_text_hidden_keeps_text(self):
        s = self.state()
        s.set_text("weather", "-3° snow")
        self.assertEqual(read(self.root, "weather"), "-3° snow")
        s.show("weather", False)
        self.assertEqual(read(self.root, "weather"), "")
        s.show("weather", True)
        self.assertEqual(read(self.root, "weather"), "-3° snow")

    def test_stale_text_hides_itself(self):
        s = self.state()
        s.set_text("weather", "-3° snow")
        s.fed["weather"]["t"] = time.time() - 61    # max_age = 60
        s.expire()
        self.assertEqual(read(self.root, "weather"), "")
        self.assertTrue(next(o for o in s.status()["overlays"] if o["id"] == "weather")["stale"])

    def test_kept_over_a_restart(self):
        s = self.state()
        s.set_preset("clock")
        s.show("weather", True)
        s.set_text("weather", "sunny 21°")
        again = self.state()
        self.assertEqual(again.preset, "clock")
        self.assertEqual(again.hand, {"weather": True})
        self.assertEqual(again.fed["weather"]["text"], "sunny 21°")
        self.assertEqual(read(self.root, "weather"), "sunny 21°")

    def test_bad_or_old_state_is_ignored(self):
        os.makedirs(os.path.dirname(self.sf))
        with open(self.sf, "w") as f:
            json.dump({"version": 1, "preset": "gone", "hand": {"nope": True}, "fed": {"clock": {"text": "x"}}}, f)
        s = self.state()
        self.assertEqual((s.preset, s.hand, s.fed), ("clock-weather", {}, {}))
        with open(self.sf, "w") as f:
            f.write("{not json")
        self.assertEqual(self.state().preset, "clock-weather")

    def test_video_keeps_hidden_overlays_still_drops_them(self):
        s = self.state()
        s.show("clock", False)
        self.assertEqual([o["id"] for o in s.for_shot("idle", "video")], ["clock", "weather"])
        self.assertEqual(s.for_shot("idle", "still"), [])           # weather is on but has no text yet
        s.set_text("weather", "-3")
        self.assertEqual([o["id"] for o in s.for_shot("idle", "still")], ["weather"])
        s.set_preset("clean")
        self.assertEqual(s.for_shot("idle", "still"), [])          # = draw-once picture, 0 % CPU

    def test_preset_layers_all_or_none_on_games(self):
        # clock + weather on game marquees = a preset pick, all games or none
        self.cfg = config.load(text=CONF + '[presets.games-off]\non = ["clock", "hi"]\nlayers.clock = ["idle"]\n')
        s = self.state()
        self.assertIn("clock", [o["id"] for o in s.for_shot("game", "still")])
        s.set_preset("games-off")
        self.assertEqual([o["id"] for o in s.for_shot("game", "video")], ["hi"])   # not even a blank clock in the graph
        self.assertEqual([o["id"] for o in s.for_shot("idle", "still")], ["clock"])  # idle keeps it
        self.assertEqual(s.status()["overlays"][0]["on_layers"], ["idle"])


class DirectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = self.tmp.name
        self.idle = touch(r, "scenes/lagoon.mp4")
        self.tempest = touch(r, "fbneo-tempest.jpg")
        touch(r, "fbneo-galaga.jpg")
        self.cfg = config.load(text=f'[art]\nroot = "{r}"\n[idle]\nscene = "lagoon"\n' + CONF)
        self.fr = FakeRenderer()
        self.d = Director(self.cfg, r, renderer=self.fr, state_file=os.path.join(r, "state.json"))
        self.d.start()
        self.app = App(self.d)

    def tearDown(self):
        self.d.stop()
        self.tmp.cleanup()

    def call(self, method, path, **params):
        return self.app.handle(method, path, params, {})

    def test_hide_on_a_video_is_no_switch(self):
        time.sleep(0.1)
        before = len(self.fr.shown)
        self.call("POST", "/v1/overlay/weather/hide")
        time.sleep(0.15)
        self.assertEqual(len(self.fr.shown), before)               # same graph: the video keeps playing
        self.assertEqual(read(self.root, "weather"), "")

    def test_preset_that_moves_is_a_new_graph(self):
        time.sleep(0.1)
        before = len(self.fr.shown)
        self.call("POST", "/v1/overlays/preset", name="clock")    # clock moves top-left -> top-right
        time.sleep(0.15)
        self.assertEqual(len(self.fr.shown), before + 1)
        clock = next(o for o in self.fr.shown[-1].overlays if o["id"] == "clock")
        self.assertEqual(clock["x"], "w-tw-24")

    def test_still_changes_graph_on_hide(self):
        self.call("POST", "/v1/game/start", system="fbneo", rom="tempest")
        time.sleep(0.15)
        self.assertEqual([o["id"] for o in self.fr.shown[-1].overlays], ["clock"])   # no high score sent yet
        self.call("PUT", "/v1/overlay/hi", system="fbneo", rom="tempest", text="HI-SCORE  10,101  EJD")
        time.sleep(0.15)
        self.assertEqual([o["id"] for o in self.fr.shown[-1].overlays], ["clock", "hi"])
        self.call("POST", "/v1/overlay/clock/hide")
        time.sleep(0.15)
        self.assertEqual([o["id"] for o in self.fr.shown[-1].overlays], ["hi"])

    def test_game_change_clears_high_score(self):
        self.call("POST", "/v1/game/start", system="fbneo", rom="tempest")
        time.sleep(0.15)
        self.call("PUT", "/v1/overlay/hi", system="fbneo", rom="tempest", text="TOP AAA 1,000")
        self.assertEqual(read(self.root, "hi"), "TOP AAA 1,000")
        self.call("POST", "/v1/game/start", system="fbneo", rom="galaga")
        time.sleep(0.15)
        self.assertEqual(read(self.root, "hi"), "")

    def test_routes(self):
        _, _, body = self.call("GET", "/v1/overlays")
        st = json.loads(body)
        self.assertEqual(st["preset"], "clock-weather")
        self.assertEqual(st["presets"], ["clock-weather", "clock", "clean"])
        for method, path, params, code in [("POST", "/v1/overlays/preset", {"name": "nope"}, 409),
                                           ("POST", "/v1/overlays/preset", {}, 400),
                                           ("POST", "/v1/overlay/nope/hide", {}, 404),
                                           ("POST", "/v1/overlay/clock/wiggle", {}, 404),
                                           ("PUT", "/v1/overlay/clock", {"text": "x"}, 409)]:
            with self.assertRaises(ApiError) as e:
                self.call(method, path, **params)
            self.assertEqual(e.exception.status, code, path)
        _, _, body = self.call("GET", "/metrics")
        self.assertIn(b'mara_key_overlay_on{id="clock"} 1', body)
        self.assertIn(b'mara_key_preset{name="clock-weather"} 1', body)


if __name__ == "__main__":
    unittest.main()
