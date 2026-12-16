"""Default marquees: a game with no art -> the page's pick for its system -> its _default picture -> game.default
(idle | system | scene:<n> | widget:<n>); the generic system marquee (background per kind + the system's name)."""

import os
import tempfile
import time
import unittest

from marakey import config, systems
from marakey.api import App
from marakey.director import Director
from tests.test_api import FakeRenderer, touch


class Defaults(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = self.tmp.name
        self.idle = touch(r, "scenes/lagoon.mp4")
        self.sea = touch(r, "scenes/sea.mp4")
        self.tempest = touch(r, "fbneo/tempest.png")
        self.snes_default = touch(r, "snes/_default.png")
        self.console_bg = touch(r, "_systems/console.png")
        self.other_bg = touch(r, "_systems/other.jpg")
        self.settings = os.path.join(r, "settings.toml")
        self.conf = os.path.join(r, "config.toml")

    def tearDown(self):
        if hasattr(self, "d"):
            self.d.stop()
        self.tmp.cleanup()

    def start(self, game=""):
        with open(self.conf, "w") as f:
            f.write(f'[art]\nroot = "{self.root}"\n[idle]\nscene = "lagoon"\n[web]\nsettings = "{self.settings}"\n'
                    f'[widgets.card]\ncolor = "#112233"\n[[overlay]]\nid = "hi"\ntext = "HI"\non = ["system"]\n'
                    f'[game]\n{game}\n')
        self.fr = FakeRenderer()
        self.d = Director(config.load(self.conf), self.root, config_path=self.conf, renderer=self.fr,
                          state_file=os.path.join(self.root, "state.json"))
        self.d.start()
        self.app = App(self.d)

    def play(self, system, rom, **extra):
        self.app.handle("POST", "/v1/game/start", {"system": system, "rom": rom, **extra}, {})
        time.sleep(0.15)
        return self.fr.shown[-1], self.d.snapshot()

    def test_order(self):
        self.start('defaults.nes = "scene:sea"\ndefaults.snes = "widget:card"')
        shot, snap = self.play("fbneo", "tempest")
        self.assertEqual((shot.path, snap["where"]), (self.tempest, "game"))     # own art first
        shot, snap = self.play("nes", "nothing")
        self.assertEqual((shot.path, snap["layers"]["game"]["match"]), (self.sea, "system_pick"))
        self.assertEqual(snap["where"], "system")
        shot, _ = self.play("snes", "nothing")                    # the page's pick wins over snes/_default.png
        self.assertEqual(shot.label, "widget card")
        shot, snap = self.play("psx", "nothing")                  # no pick, no _default: game.default = system
        self.assertEqual((shot.path, shot.label), (self.console_bg, "system marquee psx"))
        self.assertEqual(snap["layers"]["game"]["shows"], "system")
        ids = sorted(o["id"] for o in shot.overlays)
        self.assertEqual(ids, ["hi", "~sys~psx~name", "~sys~psx~sub"])
        with open(os.path.join(self.root, "overlay-~sys~psx~name.txt")) as f:
            self.assertEqual(f.read().strip(), "PlayStation")
        shot, _ = self.play("weirdbox", "x")                      # unknown system: kind other, name from the id
        self.assertEqual(shot.path, self.other_bg)

    def test_system_default_file_then_idle(self):
        self.start('default = "idle"')
        shot, snap = self.play("snes", "nothing")
        self.assertEqual((shot.path, snap["layers"]["game"]["match"]), (self.snes_default, "system_default"))
        shot, snap = self.play("nes", "nothing")
        self.assertEqual((shot.path, snap["layer"]), (self.idle, "idle"))

    def test_missing_scene_falls_to_idle_and_no_background_is_drawn(self):
        os.unlink(self.console_bg), os.unlink(self.other_bg)
        self.start('default = "scene:gone"\ndefaults.psx = "system"')
        shot, _ = self.play("nes", "nothing")
        self.assertEqual(shot.path, self.idle)
        shot, _ = self.play("psx", "nothing")
        self.assertTrue(os.path.basename(shot.path).startswith("widget-bg-"))   # a colour fade, always there

    def test_test_presses_not_listed_missing(self):
        self.start()
        self.play("nes", "real-miss")
        self.play("nes", "test-miss", test=True)
        roms = [it["rom"] for it in self.d.missing.items.values()]
        self.assertEqual(roms, ["real-miss"])

    def test_page_saves_defaults(self):
        self.start()
        with open(self.settings, "w") as f:
            f.write('[game]\ndefault = "idle"\n[game.defaults]\nsnes = "scene:sea"\n')
        cfg = config.load(self.conf)
        self.assertEqual((cfg["game"]["default"], cfg["game"]["defaults"]), ("idle", {"snes": "scene:sea"}))
        with open(self.settings, "w") as f:
            f.write('[game.defaults]\nsnes = "widget:nope"\n')
        with self.assertRaises(config.ConfigError):
            config.load(self.conf)

    def test_systems_table(self):
        self.assertEqual(systems.info("snes"), {"name": "Super Nintendo", "kind": "console", "sub": "Nintendo · 1991"})
        self.assertEqual(systems.info("gb")["kind"], "handheld")
        self.assertEqual(systems.info("zz9")["name"], "ZZ9")
        self.assertEqual(systems.info("my_box")["name"], "My Box")
        for sid, (name, kind, _m, _y) in systems.SYSTEMS.items():
            self.assertIn(kind, systems.KINDS, sid)


if __name__ == "__main__":
    unittest.main()
