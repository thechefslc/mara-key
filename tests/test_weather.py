"""Weather fed from outside, icon names -> symbols drawn in the same text line."""

import json
import os
import tempfile
import time
import unittest

from marakey import config
from marakey.api import App, ApiError
from marakey.director import Director
from tests.test_api import FakeRenderer, touch
from tests.test_overlays import read

CONF = '''
[[overlay]]
id = "weather"
file = true
max_age = 60
pos = "bottom-right"
on = ["idle"]
[overlay.icons]
snowy = "❄"
sunny = "☀"
[presets]
clock-weather = ["weather"]
'''


class IconTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = self.tmp.name
        touch(r, "scenes/lagoon.mp4")
        self.cfg = config.load(text=f'[art]\nroot = "{r}"\n[idle]\nscene = "lagoon"\n' + CONF)
        self.d = Director(self.cfg, r, renderer=FakeRenderer(), state_file=os.path.join(r, "state.json"))
        self.d.start()
        self.app = App(self.d)

    def tearDown(self):
        self.d.stop()
        self.tmp.cleanup()

    def put(self, **p):
        return self.app.handle("PUT", "/v1/overlay/weather", p, {})

    def test_icon_goes_before_the_text(self):
        self.put(icon="snowy", text="-3°")
        self.assertEqual(read(self.root, "weather"), "❄ -3°")
        self.put(icon="sunny", text="")
        self.assertEqual(read(self.root, "weather"), "☀")

    def test_unknown_or_no_icon_shows_text_only(self):
        self.put(icon="hail", text="-3°")
        self.assertEqual(read(self.root, "weather"), "-3°")
        self.put(text="2°")
        self.assertEqual(read(self.root, "weather"), "2°")

    def test_bad_icon_name_refused(self):
        for bad in ("../x", "Snowy", "a b", "x" * 40):
            with self.assertRaises(ApiError) as e:
                self.put(icon=bad, text="1°")
            self.assertEqual(e.exception.status, 400, bad)

    def test_status_shows_icon_and_stale_hides_it(self):
        self.put(icon="snowy", text="-3°")
        st = json.loads(self.app.handle("GET", "/v1/overlays", {}, {})[2])
        w = next(o for o in st["overlays"] if o["id"] == "weather")
        self.assertEqual((w["icon"], w["text"]), ("snowy", "-3°"))
        self.d.ov.fed["weather"]["t"] = time.time() - 120     # feeder quiet for 2 min > max_age 60
        self.d.ov.expire()
        self.assertEqual(read(self.root, "weather"), "")

    def test_icon_kept_over_a_restart(self):
        self.put(icon="snowy", text="-3°")
        self.d.stop()
        self.d = Director(self.cfg, self.root, renderer=FakeRenderer(), state_file=os.path.join(self.root, "state.json"))
        self.d.start()
        self.assertEqual(read(self.root, "weather"), "❄ -3°")

    def test_utf8_padding_for_ffmpeg_6(self):
        self.d.ov.pad_utf8 = True
        self.put(icon="snowy", text="-3° snow")       # ❄ = 2 extra bytes, ° = 1
        self.assertEqual(read(self.root, "weather"), "❄ -3° snow   ")
        self.put(text="plain")
        self.assertEqual(read(self.root, "weather"), "plain")

    def test_bad_icons_table_refused(self):
        for bad in ('snowy = ""', 'snowy = "123456789"', '"Big Snow" = "x"'):
            with self.assertRaises(config.ConfigError):
                config.load(text=f'[[overlay]]\nid="w"\nfile=true\n[overlay.icons]\n{bad}\n')

    def test_example_config_has_all_ha_states(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        c = config.load(os.path.join(here, "config", "config.example.toml"))
        w = next(o for o in c["overlay"] if o["id"] == "weather")
        ha = ("clear-night cloudy exceptional fog hail lightning lightning-rainy partlycloudy pouring rainy snowy "
              "snowy-rainy sunny windy windy-variant").split()
        self.assertEqual(sorted(w["icons"]), sorted(ha))


if __name__ == "__main__":
    unittest.main()
