import os
import tempfile
import unittest

from marakey import config
from marakey.library import Library, BadName, check_name
from marakey.overlays import clock_template
from marakey.renderer import Shot, build_command, build_graph, concat_script, ff_color


def touch(root, rel):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w").close()
    return p


class ConfigTests(unittest.TestCase):
    def test_defaults(self):
        cfg = config.load(text="")
        self.assertEqual(cfg["api"]["port"], 8090)
        self.assertEqual(cfg["panel"]["height"], 360)

    def test_unknown_key_named(self):
        with self.assertRaisesRegex(config.ConfigError, "panel.hieght"):
            config.load(text="[panel]\nhieght = 3\n")

    def test_overlay_needs_one_source(self):
        with self.assertRaises(config.ConfigError):
            config.load(text='[[overlay]]\nid="a"\ntext="x"\nclock="%H"\n')
        cfg = config.load(text='[[overlay]]\nid="a"\nclock="%H:%M"\n')
        self.assertEqual(cfg["overlay"][0]["on"], ["idle", "cue"])

    def test_preset_must_name_overlays(self):
        with self.assertRaises(config.ConfigError):
            config.load(text='[[overlay]]\nid="a"\ntext="x"\n[presets]\np=["b"]\n')


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.cfg = config.load(text=f'[art]\nroot="{self.root}"\n[game.aliases]\nfbneo=["mame"]\n')
        self.lib = Library(self.cfg)

    def tearDown(self):
        self.tmp.cleanup()

    def test_folder_then_flat_then_alias_then_default(self):
        self.assertEqual(self.lib.game("fbneo", "tempest"), (None, "idle"))
        d = touch(self.root, "fbneo/_default.jpg")
        self.assertEqual(self.lib.game("fbneo", "tempest"), (d, "system_default"))
        a = touch(self.root, "mame/tempest.png")
        self.assertEqual(self.lib.game("fbneo", "tempest"), (a, "alias"))
        f = touch(self.root, "fbneo-tempest.jpg")
        self.assertEqual(self.lib.game("fbneo", "tempest"), (f, "exact"))
        g = touch(self.root, "fbneo/tempest.jpg")
        self.assertEqual(self.lib.game("fbneo", "tempest"), (g, "exact"))

    def test_case_insensitive_and_video_first(self):
        s = touch(self.root, "nes/Duck Hunt (World).jpg")
        self.assertEqual(self.lib.game("nes", "duck hunt (world)")[0], s)
        v = touch(self.root, "nes/duck hunt (world).mp4")
        self.assertEqual(self.lib.game("nes", "Duck Hunt (World)")[0], v)
        self.assertEqual(self.lib.game("nes", "Duck Hunt (World)", prefer_still=True)[0], s)

    def test_scenes(self):
        p = touch(self.root, "scenes/Lagoon.mp4")
        self.assertEqual(self.lib.scene("lagoon"), p)
        self.assertEqual(self.lib.scenes(), ["Lagoon"])

    def test_bad_names(self):
        for bad in ["../etc", "a/b", ".hidden", "", "a\\b", "x\x01"]:
            with self.assertRaises(BadName):
                check_name(bad)
        with self.assertRaises(BadName):
            self.lib.game("fbneo", "../../etc/passwd")


class FramebufferFormatTests(unittest.TestCase):
    """x86/other boards: the pixel format comes from the framebuffer itself (FBIOGET_VSCREENINFO), bgra if unknown."""

    def fmt(self, bpp, r, g, b):
        import struct
        from unittest import mock
        from marakey import renderer
        info = struct.pack("20I", 1920, 1080, 1920, 1080, 0, 0, bpp, 0, r, 8, 0, g, 8, 0, b, 8, 0, 24, 8, 0) + bytes(80)
        with tempfile.NamedTemporaryFile() as f, mock.patch.object(renderer.fcntl, "ioctl", return_value=info):
            renderer._PIX_FMT.pop(f.name, None)
            return renderer.fb_pix_fmt(f.name)

    def test_layouts(self):
        self.assertEqual(self.fmt(32, 16, 8, 0), "bgra")      # Mara (sun4i), Intel/AMD DRM fbdev
        self.assertEqual(self.fmt(32, 0, 8, 16), "rgba")      # the kernel's vfb, some ARM boards
        self.assertEqual(self.fmt(16, 11, 5, 0), "rgb565")    # 16-bit Pi setups
        self.assertEqual(self.fmt(8, 0, 0, 0), "bgra")        # unknown: the old default

    def problem(self, screen, **panel):
        import struct
        from unittest import mock
        from marakey import renderer
        with tempfile.NamedTemporaryFile() as f, \
                mock.patch.object(renderer.fcntl, "ioctl", return_value=struct.pack("2I", *screen) + bytes(152)):
            return renderer.panel_problem({"device": f.name, "width": 1920, "height": 360, "x": 0, "y": 0, **panel})

    def test_panel_bigger_than_the_screen(self):
        self.assertIsNone(self.problem((1920, 1080)))
        self.assertIsNone(self.problem((1920, 360)))
        self.assertIsNone(self.problem((1280, 800), width=1280))
        self.assertIn("(1920x360) doesn't fit the screen (1280x800)", self.problem((1280, 800)))
        self.assertIn("at 0,800", self.problem((1920, 1080), y=800))
        from marakey.renderer import panel_problem
        self.assertIsNone(panel_problem({"device": "/nonexistent/fb9", "width": 1, "height": 1, "x": 0, "y": 0}))

    def test_no_device(self):
        from marakey.renderer import fb_pix_fmt
        self.assertEqual(fb_pix_fmt("/nonexistent/fb9"), "bgra")


class RendererTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = config.load(text='[[overlay]]\nid="clock"\nclock="%H:%M"\n[[overlay]]\nid="note"\ntext="hi"\n')

    def tearDown(self):
        self.tmp.cleanup()

    def test_clock_escape(self):
        # read from a file: one escaping level only (tested on ffmpeg 6.1 + 8.0)
        self.assertEqual(clock_template("%H:%M"), "%{localtime:%H\\:%M}")
        with self.assertRaises(ValueError):
            clock_template("%H'%M")

    def test_every_overlay_reads_its_file(self):
        g = build_graph(self.cfg, Shot(path="/a/b.jpg", overlays=self.cfg["overlay"]), self.tmp.name)
        self.assertIn("overlay-clock.txt", g)
        self.assertIn("expansion=normal", g)      # the clock's file holds %{localtime...}
        self.assertIn("overlay-note.txt", g)
        self.assertEqual(g.count("reload=1"), 2)
        self.assertEqual(g.count("expansion=none"), 1)

    def test_colour(self):
        self.assertEqual(ff_color("#F2C14E@0.6"), "0xF2C14E@0.6")
        with self.assertRaises(ValueError):
            ff_color("#F2C14E:x=1")

    def test_modes(self):
        clock = self.cfg["overlay"][:1]
        self.assertEqual(Shot(path="/a.jpg").mode, "still-once")
        self.assertEqual(Shot(path="/a.jpg", overlays=clock).mode, "still-tick")
        self.assertEqual(Shot(path="/a.mp4", kind="video").mode, "video-loop")
        self.assertEqual(Shot(path="/a.mp4", kind="video", loop=False).mode, "video-once")
        self.assertEqual(Shot(path=None).mode, "card")
        self.assertTrue(Shot(path="/a.jpg").draws_once)
        self.assertEqual(Shot(path="/x.jpg").profile, Shot(path="/y.png").profile)

    def test_still_without_overlay_draws_once(self):
        argv = build_command(self.cfg, Shot(path="/a/b.jpg"), "/g", fifo="/f")
        self.assertIn("-frames:v", argv)
        self.assertEqual(argv[argv.index("-i") + 1], "/f")
        self.assertIn("concat", argv)

    def test_still_with_clock_ticks(self):
        shot = Shot(path="/a/b.jpg", overlays=self.cfg["overlay"][:1])
        g = build_graph(self.cfg, shot, self.tmp.name)
        self.assertIn("setpts=N/4/TB", g)
        self.assertIn("realtime", g)
        self.assertLess(g.index("crop"), g.index("loop="))

    def test_video_loops_and_caps_fps(self):
        argv = build_command(self.cfg, Shot(path="/a/s.mp4", kind="video"), "/g", fifo="/f")
        self.assertIn("-stream_loop", argv)
        self.assertEqual(argv[argv.index("-fpsmax") + 1], "30")
        argv = build_command(self.cfg, Shot(path="/a/s.mp4", kind="video", loop=False), "/g")
        self.assertNotIn("-stream_loop", argv)
        self.assertEqual(argv[argv.index("-i") + 1], "/a/s.mp4")

    def test_replaced_file_is_a_new_shot(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "lagoon.mp4")
            open(p, "wb").write(b"old season")
            before = Shot(path=p, kind="video")
            self.assertEqual(before.key(), Shot(path=p, kind="video").key())  # same file = same shot
            open(p, "wb").write(b"the new season video")
            self.assertNotEqual(before.key(), Shot(path=p, kind="video").key())

    def test_concat_quoting(self):
        self.assertEqual(concat_script("/a/it's.jpg"), "ffconcat version 1.0\nfile '/a/it'\\''s.jpg'\n")
        with self.assertRaises(ValueError):
            concat_script("/a/b\nfile /etc/passwd")

    def test_ffmpeg7_filter_option(self):
        argv = build_command(self.cfg, Shot(path="/a/s.mp4", kind="video"), "/g", major=8)
        self.assertIn("-/filter:v", argv)

    def test_overlay_state_writes_the_files(self):
        from marakey.overlays import OverlayState
        OverlayState(self.cfg, self.tmp.name, state_file="")
        with open(os.path.join(self.tmp.name, "overlay-note.txt")) as f:
            self.assertEqual(f.read(), "hi")
        with open(os.path.join(self.tmp.name, "overlay-clock.txt")) as f:
            self.assertEqual(f.read(), "%{localtime:%H\\:%M}")


if __name__ == "__main__":
    unittest.main()
