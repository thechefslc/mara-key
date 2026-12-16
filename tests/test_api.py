import os
import tempfile
import time
import unittest

from marakey import config
from marakey.api import App, ApiError
from marakey.director import Director


class FakeRenderer:
    def __init__(self):
        self.shown = []
        self.cfg = None

    def show(self, shot, force=False):
        if not self.shown or self.shown[-1].key() != shot.key() or force:
            self.shown.append(shot)

    def warm(self, shots):
        pass

    def reset_standbys(self):
        pass

    def close(self):
        pass

    def status(self):
        s = self.shown[-1] if self.shown else None
        return {"pid": 1, "showing": None if not s else {"file": s.path, "layer": s.layer, "label": s.label},
                "done": False, "restarts": 0, "switches": len(self.shown), "fallback": False, "standbys": []}


def touch(root, rel):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w").close()
    return p


class M2Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = self.tmp.name
        self.idle = touch(r, "scenes/lagoon.mp4")
        touch(r, "scenes/outside-1.mp4")
        self.shutdown = touch(r, "alerts/shutdown.jpg")
        self.tempest = touch(r, "fbneo-tempest.jpg")
        self.pacman = touch(r, "mame/pacman.png")
        self.cfg = config.load(text=f'''
[art]
root = "{r}"
[idle]
scene = "lagoon"
[game]
select_delay_ms = 100
[game.aliases]
fbneo = ["mame"]
[[overlay]]
id = "note"
file = true
on = ["game"]
[[overlay]]
id = "hi"
file = true
scope = "game"
on = ["game"]
''')
        self.fr = FakeRenderer()
        self.d = Director(self.cfg, r, renderer=self.fr, state_file=os.path.join(r, "state.json"))
        self.d.start()
        self.app = App(self.d)

    def tearDown(self):
        self.d.stop()
        self.tmp.cleanup()

    def call(self, method, path, **params):
        return self.app.handle(method, path, params, {})

    def settle(self, s=0.25):
        time.sleep(s)

    def now(self):
        return self.fr.shown[-1]

    def test_idle_at_start(self):
        self.settle(0.1)
        self.assertEqual(self.now().path, self.idle)

    def test_select_is_debounced(self):
        for rom in ["a", "b", "c", "tempest"]:
            self.call("POST", "/v1/game/select", system="fbneo", rom=rom)
        self.settle()
        games = [s for s in self.fr.shown if s.layer == "game"]
        self.assertEqual([s.path for s in games], [self.tempest])

    # a system picked in the carousel
    def test_system_select_debounced_name_card(self):
        for s in ["snes", "gb", "nes"]:
            self.call("POST", "/v1/system/select", system=s)
        self.settle()
        shown = [s for s in self.fr.shown if s.layer == "game"]
        self.assertEqual([s.label for s in shown], ["system marquee nes"])   # no own art: the name card
        self.assertEqual(self.d.snapshot()["layers"]["game"]["how"], "system")
        self.assertEqual(self.d.missing.listing(self.d.lib), [])             # never listed as missing art

    def test_system_select_own_picture_and_alias(self):
        mame = touch(self.root, "mame/_default.png")
        self.call("POST", "/v1/system/select", system="fbneo")              # fbneo -> alias mame
        self.settle()
        self.assertEqual(self.now().path, mame)
        self.assertEqual(self.now().label, "system fbneo")

    def test_game_select_after_system_select(self):
        self.call("POST", "/v1/system/select", system="fbneo")
        self.call("POST", "/v1/game/select", system="fbneo", rom="tempest")
        self.settle()
        self.assertEqual(self.now().path, self.tempest)
        self.call("POST", "/v1/system/select", system="nes")               # back out to the carousel
        self.settle()
        self.assertEqual(self.now().label, "system marquee nes")
        self.call("POST", "/v1/idle")
        self.settle(0.1)
        self.assertEqual(self.now().path, self.idle)

    def test_system_select_switched_off(self):
        self.call("POST", "/v1/game/start", system="fbneo", rom="tempest")
        self.settle(0.1)
        self.d.cfg["game"]["system_select"] = False
        self.call("POST", "/v1/system/select", system="nes")
        self.settle()
        self.assertEqual(self.now().path, self.idle)                         # off: back to the idle screen

    def test_system_background_own_before_kind(self):
        red = touch(self.root, "_systems/fbneo.png")
        blue = touch(self.root, "_systems/arcade.png")
        self.call("POST", "/v1/system/select", system="fbneo")
        self.settle()
        self.assertEqual(self.now().path, red)
        self.call("POST", "/v1/system/select", system="neogeo")              # arcade kind, no own picture
        self.settle()
        self.assertEqual(self.now().path, blue)

    def test_system_select_collections(self):
        star = touch(self.root, "_systems/favorites.png")
        bottle = touch(self.root, "_systems/collection.png")
        touch(self.root, "_systems/other.png")
        self.call("POST", "/v1/system/select", system="favorites")
        self.settle()
        self.assertEqual(self.now().path, star)
        self.call("POST", "/v1/system/select", system="Beat em ups", collection="true")   # the user's own
        self.settle()
        self.assertEqual(self.now().path, bottle)
        self.call("POST", "/v1/reload")                                      # a reload remembers it's a collection
        self.settle()
        self.assertTrue(self.d.game["collection"])

    def test_system_select_bad_name(self):
        with self.assertRaises(ApiError):
            self.call("POST", "/v1/system/select", system="../etc")

    def test_start_is_immediate_and_alias(self):
        self.call("POST", "/v1/game/start", system="fbneo", rom="pacman")
        self.settle(0.1)
        self.assertEqual(self.now().path, self.pacman)
        self.assertEqual(self.d.snapshot()["layers"]["game"]["match"], "alias")

    def test_missing_game_shows_system_marquee(self):
        self.call("POST", "/v1/game/start", system="nes", rom="nothing")
        self.settle(0.1)
        self.assertEqual(self.now().label, "system marquee nes")   # game.default = system (no picture: a colour fade)
        self.assertEqual(self.d.lookups["default"], 1)

    def test_stop_keeps_then_idle_clears(self):
        self.call("POST", "/v1/game/start", system="fbneo", rom="tempest")
        self.call("POST", "/v1/game/stop")
        self.settle(0.1)
        self.assertEqual(self.now().path, self.tempest)
        self.call("POST", "/v1/idle")
        self.settle(0.1)
        self.assertEqual(self.now().path, self.idle)

    def test_alert_over_game_and_hold(self):
        self.call("POST", "/v1/game/start", system="fbneo", rom="tempest")
        self.call("POST", "/v1/alert", name="shutdown", hold="0.2")
        self.settle(0.1)
        self.assertEqual(self.now().path, self.shutdown)
        self.settle(0.3)
        self.assertEqual(self.now().path, self.tempest)

    def test_cue_with_start_at(self):
        self.call("POST", "/v1/cue", scene="outside-1", start_at=str(time.time() + 0.3), loop="true")
        self.settle(0.1)
        self.assertEqual(self.now().path, self.idle)
        self.settle(0.4)
        self.assertEqual(self.now().path, os.path.join(self.root, "scenes/outside-1.mp4"))
        self.call("DELETE", "/v1/cue")
        self.settle(0.1)
        self.assertEqual(self.now().path, self.idle)

    def test_errors(self):
        with self.assertRaises(ApiError) as e:
            self.call("POST", "/v1/game/start", system="fbneo", rom="../../etc/passwd")
        self.assertEqual(e.exception.status, 400)
        with self.assertRaises(ApiError) as e:
            self.call("POST", "/v1/scene", name="nope")
        self.assertEqual(e.exception.status, 409)
        with self.assertRaises(ApiError) as e:
            self.call("POST", "/v1/cue", scene="outside-1", start_at=str(time.time() + 7200))
        self.assertEqual(e.exception.status, 400)
        with self.assertRaises(ApiError) as e:
            self.call("GET", "/v1/nope")
        self.assertEqual(e.exception.status, 404)

    def test_token(self):
        self.cfg["api"]["token"] = "s3cret"
        with self.assertRaises(ApiError) as e:
            self.call("POST", "/v1/idle")
        self.assertEqual(e.exception.status, 401)
        st, _, _ = self.app.handle("POST", "/v1/idle", {}, {"Authorization": "Bearer s3cret"})
        self.assertEqual(st, 202)
        st, _, _ = self.app.handle("GET", "/v1/status", {}, {})
        self.assertEqual(st, 200)

    def test_overlay_text_and_game_scope(self):
        st, _, _ = self.call("PUT", "/v1/overlay/note", text="Back in 5")
        self.assertEqual(st, 202)
        with open(os.path.join(self.root, "overlay-note.txt")) as f:
            self.assertEqual(f.read(), "Back in 5")
        self.call("POST", "/v1/game/start", system="fbneo", rom="tempest")
        self.settle(0.1)
        _, _, body = self.call("PUT", "/v1/overlay/hi", system="fbneo", rom="pacman", text="wrong game")
        self.assertIn(b"dropped", body)
        self.call("PUT", "/v1/overlay/hi", system="fbneo", rom="tempest", text="TOP 1,000")
        with open(os.path.join(self.root, "overlay-hi.txt")) as f:
            self.assertEqual(f.read(), "TOP 1,000")

    def test_compat_routes(self):
        st, _, _ = self.call("GET", "/arcade/stream/fbneo/tempest", novideo="")
        self.assertEqual(st, 200)
        self.settle(0.1)
        self.assertEqual(self.now().path, self.tempest)
        _, _, body = self.call("GET", "/slideshow/status")
        self.assertIn(b"false", body)
        self.call("GET", "/slideshow/stop")
        self.call("GET", "/slideshow/start", includeVideos="yes")
        self.settle(0.1)
        self.assertEqual(self.now().path, self.idle)
        _, _, body = self.call("GET", "/slideshow/status")
        self.assertIn(b"true", body)
        self.call("GET", "/arcade/stream/default/shutdown")
        self.settle(0.1)
        self.assertEqual(self.now().path, self.shutdown)
        with self.assertRaises(ApiError) as e:
            self.call("GET", "/settings", key="getSettings")
        self.assertEqual(e.exception.status, 501)
        with self.assertRaises(ApiError) as e:
            self.call("GET", "/arcade/stream/fbneo/..%2F..%2Fx")
        self.assertEqual(e.exception.status, 400)

    def test_metrics(self):
        _, ctype, body = self.call("GET", "/metrics")
        self.assertIn(b"mara_key_up 1", body)
        self.assertIn(b'mara_key_layer{layer="idle"} 1', body)


if __name__ == "__main__":
    unittest.main()
