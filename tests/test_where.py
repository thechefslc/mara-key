"""Where an overlay shows (its `on`): idle, game, system, cue, alert; changeable from the page's settings file."""

import os
import tempfile
import time
import unittest

from marakey import config
from marakey.api import App
from marakey.director import Director
from tests.test_api import FakeRenderer, touch


class Where(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = self.tmp.name
        touch(r, "scenes/lagoon.mp4")
        touch(r, "fbneo/tempest.png")
        touch(r, "fbneo/_default.png")
        self.conf = os.path.join(r, "config.toml")
        self.settings = os.path.join(r, "settings.toml")
        with open(self.conf, "w") as f:
            f.write(f'''
[art]
root = "{r}"
[idle]
scene = "lagoon"
[game]
system_default = true
[web]
settings = "{self.settings}"
[[overlay]]
id = "clock"
clock = "%H:%M"
on = ["idle", "game"]
[[overlay]]
id = "tag"
text = "SYSTEM ART"
on = ["system"]
''')

    def tearDown(self):
        if hasattr(self, "d"):
            self.d.stop()
        self.tmp.cleanup()

    def start(self):
        self.cfg = config.load(self.conf)
        self.fr = FakeRenderer()
        self.d = Director(self.cfg, self.root, config_path=self.conf, renderer=self.fr,
                          state_file=os.path.join(self.root, "state.json"))
        self.d.start()
        self.app = App(self.d)

    def ids(self):
        return sorted(o["id"] for o in self.fr.shown[-1].overlays)

    def game(self, rom):
        self.app.handle("POST", "/v1/game/start", {"system": "fbneo", "rom": rom}, {})
        time.sleep(0.15)

    def test_game_vs_system_art(self):
        self.start()
        time.sleep(0.1)
        self.assertEqual(self.ids(), ["clock"])                   # idle
        self.game("tempest")
        self.assertEqual(self.ids(), ["clock"])                   # its own marquee: "game"
        self.assertEqual(self.d.snapshot()["where"], "game")
        self.game("nosuchgame")                                   # fbneo/_default.png stands in: "system"
        self.assertEqual(self.ids(), ["tag"])
        self.assertEqual(self.d.snapshot()["where"], "system")

    def test_page_changes_where(self):
        with open(self.settings, "w") as f:
            f.write('[overlays.clock]\non = ["system", "cue"]\n')
        self.start()
        self.assertEqual(self.cfg["overlay"][0]["on"], ["system", "cue"])
        time.sleep(0.1)
        self.assertEqual(self.ids(), [])                          # idle: no longer
        self.game("nosuchgame")
        self.assertEqual(self.ids(), ["clock", "tag"])

    def test_bad_where_refused(self):
        for bad in ('on = ["bar"]', 'on = "idle"', 'on = ["idle", "idle"]'):
            with open(self.settings, "w") as f:
                f.write(f'[overlays.clock]\n{bad}\n')
            with self.assertRaises(config.SettingsError, msg=bad):
                config.load(self.conf)

    def test_preset_narrows_page_where(self):
        with open(self.conf, "a") as f:
            f.write('[presets.idle-only]\non = ["clock"]\nlayers.clock = ["idle"]\n')
        with open(self.settings, "w") as f:
            f.write('[overlays.clock]\non = ["game", "cue"]\n')   # the page took idle away: the preset can't add it
        self.start()
        self.d.ov.set_preset("idle-only")
        self.assertEqual(self.d.ov.layers_of("clock"), [])

    def test_editor_data_lists_where(self):
        self.start()
        _, _, body = self.app.handle("GET", "/v1/overlays/editor", {}, {})
        import json
        data = json.loads(body)
        self.assertEqual(data["where"], list(config.WHERE))
        clock = next(o for o in data["overlays"] if o["id"] == "clock")
        self.assertEqual(clock["look"]["on"], ["idle", "game"])


if __name__ == "__main__":
    unittest.main()
