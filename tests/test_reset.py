"""Reset to defaults, snapshots and the default-art folder (docs/WEB.md "Start over", docs/CONFIG.md "Defaults")."""
import json
import os
import tempfile
import time
import tomllib
import unittest

from marakey import config, snapshots
from marakey.api import App, ApiError
from marakey.director import Director
from marakey.library import Library
from test_api import FakeRenderer, touch

H = {"Authorization": "Bearer t"}


class ResetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.r = self.tmp.name
        self.art, self.defs = os.path.join(r, "art"), os.path.join(r, "default-art")
        touch(self.art, "scenes/lagoon.mp4")
        touch(self.art, "scenes/outside-1.mp4")
        touch(self.art, "alerts/shutdown.jpg")          # a hand-placed shutdown picture
        touch(self.defs, "scenes/island-cay.mp4")
        touch(self.defs, "alerts/shutdown.png")         # ours
        self.settings = os.path.join(r, "state", "settings.toml")
        os.makedirs(os.path.dirname(self.settings))
        self.conf = os.path.join(r, "config.toml")
        with open(self.conf, "w") as f:
            f.write(f'''[api]
token = "t"
[panel]
width = 1280
[art]
root = "{self.art}"
uploads = ""
defaults = "{self.defs}"
[web]
settings = "{self.settings}"
[idle]
scene = "lagoon"
[game.aliases]
fbneo = ["mame"]
[shutdown]
scene = "shutdown"
[[overlay]]
id = "hiscore"
file = true
''')
        with open(self.settings, "w") as f:
            f.write('[idle]\nscene = "outside-1"\n')
        run = os.path.join(r, "run")
        os.makedirs(run)
        self.d = Director(config.load(self.conf), run, config_path=self.conf, renderer=FakeRenderer(),
                          state_file=os.path.join(r, "state", "s.json"))
        self.d.start()
        self.app = App(self.d)

    def tearDown(self):
        self.d.stop()
        self.tmp.cleanup()

    def call(self, method, path, body=None):
        code, _, out = self.app.handle(method, path, body or {}, H)[:3]
        return code, json.loads(out)

    def test_defaults_mode_uses_stock_look_keeps_the_machine(self):
        cfg = config.load(self.conf)
        self.assertFalse(cfg["_defaults_mode"])
        self.assertEqual(cfg["idle"]["scene"], "outside-1")
        code, body = self.call("POST", "/v1/settings/reset-defaults")
        self.assertEqual(code, 202)
        with open(self.settings) as f:
            self.assertEqual(tomllib.loads(f.read()), {"base": {"defaults": True}})
        cfg = config.load(self.conf)
        self.assertTrue(cfg["_defaults_mode"])
        self.assertEqual(cfg["idle"]["scene"], "island-cay")                      # the example config's look
        self.assertNotIn("hiscore", [o["id"] for o in cfg["overlay"]])
        self.assertIn("clock", [o["id"] for o in cfg["overlay"]])
        self.assertEqual(cfg["panel"]["width"], 1280)                             # the machine stays
        self.assertEqual(cfg["art"]["root"], self.art)
        self.assertEqual(cfg["api"]["token"], "t")
        self.assertEqual(cfg["game"]["aliases"], {"fbneo": ["mame"]})
        lib = Library(cfg)
        self.assertEqual(lib.roots[0], self.defs)                                 # our art first
        self.assertTrue(lib.alert("shutdown").endswith("shutdown.png"))
        self.assertTrue(Library(config.load(self.conf, settings=False)).alert("shutdown").endswith("shutdown.jpg"))
        snaps = snapshots.listing(cfg)
        self.assertEqual(len(snaps), 1)
        self.assertEqual(snaps[0]["name"], body["snapshot"])
        self.assertEqual(snaps[0]["sections"], ["idle"])
        self.assertFalse(snaps[0]["defaults"])

    def test_restore_brings_the_setup_back_and_snapshots_the_defaults(self):
        first = self.call("POST", "/v1/settings/reset-defaults")[1]["snapshot"]
        time.sleep(0.01)
        code, body = self.call("POST", "/v1/settings/restore", {"name": first})
        self.assertEqual(code, 202)
        cfg = config.load(self.conf)
        self.assertFalse(cfg["_defaults_mode"])
        self.assertEqual(cfg["idle"]["scene"], "outside-1")
        with open(self.settings) as f:
            self.assertNotIn("snapshot", f.read())                               # the header line isn't copied back
        snaps = snapshots.listing(cfg)
        self.assertEqual(len(snaps), 2)
        self.assertTrue(any(s["defaults"] for s in snaps))
        for _ in range(50):   # the box reloads in the background
            listed = self.call("GET", "/v1/settings/snapshots")[1]
            if not listed["defaults_mode"]:
                break
            time.sleep(0.02)
        self.assertFalse(listed["defaults_mode"])
        self.assertEqual(len(listed["snapshots"]), 2)
        self.assertIn("game.aliases", listed["keep"])

    def test_defaults_with_own_art_hidden(self):
        code, body = self.call("POST", "/v1/settings/reset-defaults", {"own_art": False})
        self.assertEqual(code, 202)
        cfg = config.load(self.conf)
        self.assertFalse(cfg["_own_art"])
        lib = Library(cfg)
        self.assertEqual(lib.roots, [self.defs])
        self.assertIsNone(lib.scene("lagoon"))                                    # own scenes hidden, not deleted
        self.assertTrue(lib.alert("shutdown").endswith("shutdown.png"))
        self.assertTrue(os.path.exists(os.path.join(self.art, "scenes", "lagoon.mp4")))
        self.d.cfg = cfg
        self.d.lib = lib
        self.d.send("start", system="mame", rom="pacman")
        time.sleep(0.15)
        self.assertEqual(self.d.missing.listing(lib), [])                       # not recorded while hidden
        self.assertTrue(config.load(self.conf, settings=False)["_own_art"])        # only in defaults mode
        snaps = self.call("GET", "/v1/settings/snapshots")[1]
        self.assertFalse(snaps["own_art"] if snaps["defaults_mode"] else False)
        self.call("POST", "/v1/settings/reset-defaults")
        listed = snapshots.listing(config.load(self.conf))
        self.assertFalse(listed[0]["own_art"])                                    # the snapshot of the hidden mode
        self.assertTrue(config.load(self.conf)["_own_art"])

    def test_overlay_picks_go_with_the_snapshot(self):
        with open(self.conf, "a") as f:
            f.write('[presets]\nmine = ["hiscore"]\nplain = []\n')
        self.d.send("reload")
        self.wait(lambda: "plain" in self.d.ov.presets)
        self.d.ov.set_preset("plain")
        self.d.ov.show("hiscore", True)
        snap = self.call("POST", "/v1/settings/reset-defaults")[1]["snapshot"]
        self.wait(lambda: self.d.ov.preset == "clock")              # the example config's first preset
        self.assertEqual(self.d.ov.picks(), {"preset": "clock", "hand": {}})
        self.call("POST", "/v1/settings/restore", {"name": snap})
        self.wait(lambda: self.d.ov.preset == "plain")
        self.assertEqual(self.d.ov.picks(), {"preset": "plain", "hand": {"hiscore": True}})

    def wait(self, ok):
        for _ in range(100):
            if ok():
                return
            time.sleep(0.02)
        self.fail("timed out")

    def test_drop_page_changes_takes_a_snapshot(self):
        code, body = self.call("DELETE", "/v1/settings")
        self.assertEqual(code, 202)
        self.assertFalse(os.path.exists(self.settings))
        cfg = config.load(self.conf)
        self.assertEqual(cfg["idle"]["scene"], "lagoon")
        self.assertEqual(snapshots.listing(cfg)[0]["sections"], ["idle"])
        self.call("POST", "/v1/settings/restore", {"name": body["snapshot"]})
        self.assertEqual(config.load(self.conf)["idle"]["scene"], "outside-1")

    def test_restore_refuses_bad_names(self):
        for name in ("../config.toml", "settings-x.toml", "settings-20301224-120000.toml"):
            with self.assertRaises(ApiError) as e:
                self.app.handle("POST", "/v1/settings/restore", {"name": name}, H)
            self.assertEqual(e.exception.status, 400, name)

    def test_page_edits_on_top_of_defaults_keep_the_mode(self):
        self.call("POST", "/v1/settings/reset-defaults")
        self.app.handle("PUT", "/v1/settings/time", {"unsynced_text": "--:--"}, H)
        cfg = config.load(self.conf)
        self.assertTrue(cfg["_defaults_mode"])
        self.assertEqual(cfg["time"]["unsynced_text"], "--:--")

    def test_art_listing_says_where_and_what_hides_what(self):
        items = self.call("GET", "/v1/art")[1]["items"]
        ours = next(i for i in items if i["folder"] == "alerts" and i["file"] == "shutdown.png")
        self.assertEqual(ours["where"], "default")
        self.assertEqual(ours["hidden_by"], "art folder alerts/shutdown.jpg")
        self.call("POST", "/v1/settings/reset-defaults")
        self.d.cfg = config.load(self.conf)
        self.d.lib = Library(self.d.cfg)
        items = self.call("GET", "/v1/art")[1]["items"]
        own = next(i for i in items if i["folder"] == "alerts" and i["file"] == "shutdown.jpg")
        self.assertEqual(own["hidden_by"], "default alerts/shutdown.png")


class SnapshotTests(unittest.TestCase):
    def test_old_snapshots_are_pruned_newest_kept(self):
        with tempfile.TemporaryDirectory() as r:
            cfg = {"web": {"settings": os.path.join(r, "settings.toml")}}
            names = [snapshots.take(cfg, f"n{i}") for i in range(snapshots.KEEP + 3)]
            listed = snapshots.listing(cfg)
            self.assertEqual(len(listed), snapshots.KEEP)
            self.assertEqual(listed[0]["name"], names[-1])
            self.assertEqual(listed[0]["why"], f"n{snapshots.KEEP + 2}")
            self.assertNotIn(names[0], [s["name"] for s in listed])

    def test_bad_base_table_is_refused(self):
        with self.assertRaises(config.SettingsError):
            config.check_page_settings({"base": {"defaults": "yes"}})
        with self.assertRaises(config.SettingsError):
            config.check_page_settings({"base": {"defaults": True, "other": 1}})


if __name__ == "__main__":
    unittest.main()
