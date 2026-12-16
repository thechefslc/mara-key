"""Marquee pack: title matching, hand picks, the player using pack art, the API + settings."""
import json
import os
import tempfile
import time
import unittest

from marakey import config, pack
from marakey.api import App, ApiError
from marakey.director import Director
from test_api import FakeRenderer, touch


class Norm(unittest.TestCase):
    def test_cleaning(self):
        self.assertEqual(pack.norm("The Simpsons"), "simpsons")
        self.assertEqual(pack.norm("Smash T.V."), "smash tv")
        self.assertEqual(pack.norm("Double Dragon II - The Revenge"), "double dragon 2 revenge")
        self.assertEqual(pack.norm("Galaga 1"), "galaga")
        self.assertEqual(pack.norm("Asteroids (Arcade)"), "asteroids")
        self.assertEqual(pack.norm("Bells & Whistles"), "bells and whistles")
        self.assertEqual(pack.norm("Bucky O'Hare"), "bucky ohare")
        self.assertEqual(pack.norm("The King of Fighters '98"), "king of fighters 1998")
        self.assertEqual(pack.norm("Street Fighter III - 3rd Strike"), "street fighter 3 third strike")
        self.assertEqual(pack.norm("X-Men v Street Fighter"), "x men vs street fighter")
        self.assertEqual(pack.norm("Gauntlet Arcade"), "gauntlet")


class Matching(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = self.tmp.name
        for rel in ["top/Galaga 1.jpg", "top/Pac 3 - Ms. Pac-Man.jpg", "top/Arkanoid.jpg",
                    "top/Arkanoid 3 - Revenge Of Doh.jpg", "top/Puzzle Bobble 2 aka Bust A Move Again.jpg",
                    "top/Gauntlet II.jpg", "top/Simpsons_2p.jpg", "top/Tapper 3 - Simpsons.jpg",
                    "top/Cadilacs and Dinosaurs.jpg", "Alternate Art/Galaga 1.jpg", "top/Gauntlet_4p.jpg",
                    "makers/one/Tron.png", "top/notes.txt", ".hidden/Tron.jpg"]:
            touch(r, rel)
        self.idx = pack.Index(r, ["jpg", "png"])
        self.idx.fresh(force=True)

    def tearDown(self):
        self.tmp.cleanup()

    def m(self, title):
        return self.idx.match(title, .86)[0]

    def test_index(self):
        self.assertEqual(len(self.idx.files), 12)               # txt + hidden folder left out
        self.assertNotIn("Alternate Art/Galaga 1.jpg", self.idx.auto)

    def test_titles(self):
        self.assertEqual(self.m("Galaga"), "top/Galaga 1.jpg")
        self.assertEqual(self.m("Ms. Pac-Man"), "top/Pac 3 - Ms. Pac-Man.jpg")
        self.assertEqual(self.m("Arkanoid - Revenge Of Doh"), "top/Arkanoid 3 - Revenge Of Doh.jpg")
        self.assertEqual(self.m("Arkanoid"), "top/Arkanoid.jpg")
        self.assertEqual(self.m("Bust-A-Move Again"), "top/Puzzle Bobble 2 aka Bust A Move Again.jpg")
        self.assertEqual(self.m("Cadillacs and Dinosaurs"), "top/Cadilacs and Dinosaurs.jpg")
        self.assertEqual(self.m("Tron"), "makers/one/Tron.png")
        self.assertIsNone(self.m("Akai Katana"))
        # a variant-only game wins over a one-word series tail; a game whose name ends in "Gun" isn't a variant
        self.assertEqual(self.m("The Simpsons"), "top/Simpsons_2p.jpg")
        self.assertEqual(self.m("Gauntlet"), "top/Gauntlet_4p.jpg")

    def test_more_rules(self):
        idx = pack.Index("/x", ["jpg"])
        idx.index_files(["Space Gun.jpg", "Space Gun_Lightgun.jpg", "Mortal Kombat 3 Ultimate.jpg",
                         "Marvel vs 1 - Xmen v Street Fighter.jpg", "The King of Fighters 1998.jpg",
                         "Darkstalkers 3 -Vampire Savior.jpg", "Double Dragon 2.jpg"])
        m = lambda t: idx.match(t, .86)
        self.assertEqual(m("Space Gun")[0], "Space Gun.jpg")
        self.assertEqual(m("Ultimate Mortal Kombat 3")[0], "Mortal Kombat 3 Ultimate.jpg")
        self.assertEqual(m("X-Men vs. Street Fighter")[0], "Marvel vs 1 - Xmen v Street Fighter.jpg")
        self.assertEqual(m("The King of Fighters '98")[0], "The King of Fighters 1998.jpg")
        rel, score, best = m("Double Dragon II - The Revenge")        # only the head matches: a suggestion
        self.assertIsNone(rel)
        self.assertEqual(best, "Double Dragon 2.jpg")
        self.assertEqual(m("Vampire Savior - World of Darkness")[2], "Darkstalkers 3 -Vampire Savior.jpg")

    def test_search(self):
        self.assertIn("top/Simpsons_2p.jpg", self.idx.search("simpsons"))
        self.assertIn("Alternate Art/Galaga 1.jpg", self.idx.search("galaga"))

    def test_rescan_sees_new_files(self):
        touch(self.root, "top/Akai Katana.jpg")
        self.idx.fresh(force=True)
        self.assertEqual(self.m("Akai Katana"), "top/Akai Katana.jpg")


class Check(unittest.TestCase):
    def test_refuses(self):
        for bad in [{"on": "yes"}, {"systems": "fbneo"}, {"systems": ["a/b"]}, {"min_score": 2},
                    {"matches": {"fbneo/x": "../../etc/passwd"}}, {"matches": {"fbneo/x": "/etc/passwd"}},
                    {"matches": {"nosystem": "a.jpg"}}]:
            with self.assertRaises(ValueError, msg=bad):
                pack.check(bad)
        pack.check({"on": True, "systems": ["fbneo"], "matches": {"fbneo/simpsons": "top/Simpsons_2p.jpg",
                                                                   "fbneo/x": ""}})

    def test_folder_is_config_only(self):
        with self.assertRaises(config.SettingsError):
            config.check_page_settings({"pack": {"folder": "/etc"}})


class SetFolder(unittest.TestCase):
    """install.sh's ART_DIR / UPLOADS_DIR / PACK_DIR: one line in config.toml, comments kept."""

    def test_write_keep_refuse(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "config.toml")
            with open(p, "w") as f:
                f.write('# mine\n[art]\nroot = "/var/lib/mara-key/art"  # keep me?\n# uploads = "/x"\n'
                        '[[overlay]]\nid = "note"\ntext = "hi"\n')
            config.set_folder(p, "art", "/srv/m/art")
            config.set_folder(p, "uploads", "/srv/m/uploads")
            config.set_folder(p, "pack", "/srv/m/pack")
            config.set_folder(p, "pack", "/media/usb/pack")
            cfg = config.load(p)
            self.assertEqual(config.media_paths(cfg), {"art": "/srv/m/art", "uploads": "/srv/m/uploads",
                                                       "defaults": "/var/lib/mara-key/default-art",
                                                       "pack": "/media/usb/pack"})
            text = open(p).read()
            self.assertIn("# mine", text)
            self.assertIn('# uploads = "/x"', text)
            self.assertEqual(text.count("[pack]"), 1)
            for which, bad in (("pack", "rel/x"), ("art", '/a"b'), ("art", "/a/../etc"), ("nope", "/x"),
                               ("uploads", "/srv/m/art/up")):          # uploads inside art: refused by load()
                with self.assertRaises(config.ConfigError, msg=bad):
                    config.set_folder(p, which, bad)
            self.assertEqual(open(p).read(), text)                    # a refused change leaves the file alone
            config.set_folder(p, "uploads", "")
            self.assertEqual(config.load(p)["art"]["uploads"], "")


class RomNames(unittest.TestCase):
    """Rom-named packs: MAME "<rom> (MAME).jpg", console "<No-Intro name> (<SYS>).png"."""
    def setUp(self):
        self.idx = pack.Index("/nonexistent", ["jpg", "png", "mp4"])
        self.idx.index_files([
            "MAME/005 (MAME).jpg", "MAME/005 (MAME).mp4", "Genesis/Aladdin (USA) (GEN).png",
            "GB/Tetris (World) (GB).png", "NES/Static/Tetris (World) (NES).jpg",
            "NES/Animated/Tetris (World) (NES).mp4", "NES/Static/Legend of Zelda, The (USA) (NES).jpg",
            "PSX/Area 51 (USA) (PSX).jpg", "PSX/Area 51 (USA) (Rev 1) (PSX).jpg", "Juke/Song (JUKE).png",
            "loose/dkong.png", "Alt Art/galaga (MAME).jpg"])

    def test_tagged_for_the_system(self):
        b = self.idx.by_rom
        self.assertEqual(b("fbneo", "005", False), "MAME/005 (MAME).jpg")      # any arcade system
        self.assertEqual(b("mame", "005", False, video=True), "MAME/005 (MAME).mp4")
        self.assertEqual(b("megadrive", "Aladdin (USA)", False), "Genesis/Aladdin (USA) (GEN).png")
        self.assertEqual(b("nes", "Tetris (World)", False), "NES/Static/Tetris (World) (NES).jpg")
        self.assertEqual(b("nes", "Tetris (World)", False, video=True), "NES/Animated/Tetris (World) (NES).mp4")
        self.assertEqual(b("gb", "Tetris (World)", False), "GB/Tetris (World) (GB).png")
        self.assertIsNone(b("snes", "Tetris (World)", False))                  # no file tagged for snes
        self.assertIsNone(b("nes", "005", False))                              # a MAME file is not for nes
        self.assertIsNone(b("fbneo", "Song", True))                            # unknown tag: no rom match
        self.assertIsNone(b("fbneo", "galaga", True))                          # alternates: pick only

    def test_untagged_only_when_allowed(self):
        self.assertIsNone(self.idx.by_rom("fbneo", "dkong", False))
        self.assertEqual(self.idx.by_rom("fbneo", "dkong", True), "loose/dkong.png")

    def test_loose_names(self):
        b = self.idx.by_rom
        self.assertEqual(b("nes", "Legend of Zelda, The (USA) (Rev A)", False),
                         "NES/Static/Legend of Zelda, The (USA) (NES).jpg")
        self.assertEqual(b("psx", "Area 51 (USA) (v1.1)", False), "PSX/Area 51 (USA) (PSX).jpg")
        self.assertEqual(b("psx", "Area 51 (USA) (Rev 1)", False), "PSX/Area 51 (USA) (Rev 1) (PSX).jpg")  # exact first
        self.assertEqual(b("megadrive", "Aladdin (USA) (En,Fr)", False), "Genesis/Aladdin (USA) (GEN).png")
        self.assertIsNone(b("megadrive", "Aladdin (Japan)", False))           # the region is part of the name

    def test_tags_name_real_systems(self):
        from marakey import systems
        for tag, ids in pack.TAGS.items():      # the main one at least; the rest may be Batocera-only ids
            if ids != "@arcade":
                self.assertTrue(set(ids) & set(systems.SYSTEMS), tag)


class Player(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = self.tmp.name
        touch(r, "art/scenes/lagoon.mp4")
        self.own = touch(r, "art/fbneo/galaga.png")
        self.p_galaga = touch(r, "pack/top/Galaga 1.jpg")
        self.p_simp = touch(r, "pack/top/Tapper 3 - Simpsons.jpg")
        self.p_simp2 = touch(r, "pack/top/Simpsons_2p.jpg")
        self.p_dk = touch(r, "pack/top/Donkey Kong.jpg")
        self.settings = os.path.join(r, "settings.toml")
        self.conf = os.path.join(r, "config.toml")
        with open(self.conf, "w") as f:
            f.write(f'''
[art]
root = "{r}/art"
uploads = ""
defaults = ""
[idle]
scene = "lagoon"
[game]
select_delay_ms = 50
[web]
settings = "{self.settings}"
password_file = "{r}/pw"
[pack]
on = true
folder = "{r}/pack"
''')
        self.cfg = config.load(self.conf)
        self.fr = FakeRenderer()
        self.d = Director(self.cfg, r, config_path=self.conf, renderer=self.fr,
                          state_file=os.path.join(r, "state", "state.json"))
        os.makedirs(os.path.join(r, "state"), exist_ok=True)
        self.d.start()
        self.app = App(self.d)

    def tearDown(self):
        self.d.stop()
        self.tmp.cleanup()

    def call(self, method, path, headers=None, **params):
        return self.app.handle(method, path, params, headers or {})

    def shown(self):
        time.sleep(.25)
        return self.fr.shown[-1].path

    def test_own_art_wins_then_pack_by_title(self):
        self.call("POST", "/v1/game/select", system="fbneo", rom="galaga", title="Galaga")
        self.assertEqual(self.shown(), self.own)
        self.call("POST", "/v1/game/select", system="fbneo", rom="dkong", title="Donkey Kong")
        self.assertEqual(self.shown(), self.p_dk)
        self.assertEqual(self.d.game["match"], "pack")

    def test_title_remembered_for_start_and_restart(self):
        self.call("POST", "/v1/game/select", system="mame", rom="dkong", title="Donkey Kong")
        time.sleep(.2)
        self.call("POST", "/v1/game/stop", system="mame", rom="dkong")
        self.call("POST", "/v1/idle")
        time.sleep(.2)
        self.call("POST", "/v1/game/start", system="mame", rom="dkong")   # no title: the remembered one
        self.assertEqual(self.shown(), self.p_dk)
        with open(os.path.join(self.root, "state", "pack-titles.json")) as f:
            self.assertEqual(json.load(f), {"mame/dkong": "Donkey Kong"})

    def test_non_arcade_system_not_covered(self):
        self.call("POST", "/v1/game/start", system="snes", rom="dk", title="Donkey Kong")
        self.assertNotEqual(self.shown(), self.p_dk)

    def test_hand_pick_and_none_via_settings(self):
        self.call("POST", "/v1/game/select", system="fbneo", rom="simpsons", title="The Simpsons")
        time.sleep(.2)
        g = {x["rom"]: x for x in json.loads(self.call("GET", "/v1/pack")[2])["games"]}
        self.assertEqual(g["simpsons"]["rel"], "top/Simpsons_2p.jpg")
        token_hdr = {"Authorization": "Bearer t"}
        self.d.cfg["api"]["token"] = "t"
        self.call("PUT", "/v1/settings/pack", token_hdr, on=True,
                  matches={"fbneo/simpsons": "top/Tapper 3 - Simpsons.jpg", "mame/dkong": ""})
        self.d.cfg["api"]["token"] = ""
        time.sleep(.3)
        self.call("POST", "/v1/game/start", system="fbneo", rom="simpsons")
        self.assertEqual(self.shown(), self.p_simp)
        self.call("POST", "/v1/game/start", system="mame", rom="dkong", title="Donkey Kong")
        self.assertNotEqual(self.shown(), self.p_dk)                              # "" = no pack picture
        with open(self.settings) as f:
            self.assertIn('"fbneo/simpsons" = "top/Tapper 3 - Simpsons.jpg"', f.read())
        self.d.cfg["api"]["token"] = "t"
        with self.assertRaises(ApiError):
            self.call("PUT", "/v1/settings/pack", token_hdr, matches={"fbneo/x": "../config.toml"})

    def test_pick_outside_the_index_is_ignored(self):
        self.d.pack.picks = {"fbneo/x": "../config.toml"}
        self.assertIsNone(self.d.pack.find("fbneo", "x"))
        with self.assertRaises(ApiError):
            self.call("GET", "/v1/pack/thumb.jpg", file="../config.toml")

    def test_title_cleaned(self):
        self.call("POST", "/v1/game/select", system="fbneo", rom="t1", title="Tron\x00\n  Deluxe" + "x" * 500)
        time.sleep(.2)
        self.assertEqual(len(self.d.pack.title("fbneo", "t1")), 200)
        self.assertTrue(self.d.pack.title("fbneo", "t1").startswith("Tron Deluxe"))

    def test_pack_off(self):
        self.d.pack.on = False
        self.call("POST", "/v1/game/start", system="fbneo", rom="dkong", title="Donkey Kong")
        self.assertNotEqual(self.shown(), self.p_dk)


if __name__ == "__main__":
    unittest.main()

    def test_rom_named_file_on_any_system(self):
        rom_pic = touch(self.root, "pack/Genesis/Static/Aladdin (USA) (GEN).png")
        rom_vid = touch(self.root, "pack/Genesis/Animated/Aladdin (USA) (GEN).mp4")
        self.d.pack.rescan()
        self.call("POST", "/v1/game/select", system="megadrive", rom="Aladdin (USA)")
        self.assertEqual(self.shown(), rom_vid)                                # game.media = video
        self.assertEqual(self.d.pack.resolve("megadrive", "Aladdin (USA)")["how"], "rom")
        self.d.pack.picks["megadrive/Aladdin (USA)"] = ""                     # a hand pick still wins
        self.assertIsNone(self.d.pack.find("megadrive", "Aladdin (USA)"))
        del self.d.pack.picks["megadrive/Aladdin (USA)"]
        self.assertEqual(self.d.pack.find("megadrive", "Aladdin (USA)", prefer_still=True), rom_pic)

