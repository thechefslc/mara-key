"""game.media: video (default) or still only, for own art and marquee packs."""
import os
import shutil
import subprocess
import tempfile
import time
import unittest

from marakey import config
from marakey.director import Director
from test_api import FakeRenderer, touch


class Media(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = self.tmp.name
        touch(r, "art/scenes/lagoon.mp4")
        self.vid = touch(r, "art/fbneo/tempest.mp4")
        self.pic = touch(r, "art/fbneo/tempest.png")
        self.only_vid = os.path.join(r, "art/fbneo/galaga.mp4")
        if shutil.which("ffmpeg"):
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=purple:s=64x16:d=2",
                            "-y", self.only_vid], check=True)
        else:
            touch(r, "art/fbneo/galaga.mp4")
        self.pk_pic = touch(r, "pack/Donkey Kong.jpg")
        self.pk_vid = touch(r, "pack/Donkey Kong.mp4")

    def tearDown(self):
        self.d.stop()
        self.tmp.cleanup()

    def start(self, media):
        r = self.root
        cfg = config.load(text=f'''
[art]
root = "{r}/art"
uploads = ""
defaults = ""
[idle]
scene = "lagoon"
[game]
media = "{media}"
[pack]
on = true
folder = "{r}/pack"
''')
        self.fr = FakeRenderer()
        self.d = Director(cfg, os.path.join(r, "run"), renderer=self.fr, state_file=os.path.join(r, "st", "s.json"))
        os.makedirs(os.path.join(r, "run"), exist_ok=True)
        self.d.start()

    def show(self, rom, title=None):
        self.d.send("start", system="fbneo", rom=rom, title=title)
        time.sleep(.3)
        return self.fr.shown[-1].path

    def test_video_default(self):
        self.start("video")
        self.assertEqual(self.show("tempest"), self.vid)
        self.assertEqual(self.show("galaga"), self.only_vid)
        self.assertEqual(self.show("dkong", "Donkey Kong"), self.pk_vid)

    def test_still_only(self):
        self.start("still")
        self.assertEqual(self.show("tempest"), self.pic)
        self.assertEqual(self.show("dkong", "Donkey Kong"), self.pk_pic)
        p = self.show("galaga")
        if shutil.which("ffmpeg"):
            self.assertTrue(p.endswith(".jpg") and os.path.getsize(p) > 0, p)   # one frame of the video
            self.assertEqual(self.show("galaga"), p)                            # made once
        else:
            self.assertEqual(p, self.only_vid)

    def test_refused(self):
        with self.assertRaises(config.ConfigError):
            config.load(text='[game]\nmedia = "gif"\n')
        self.start("video")


if __name__ == "__main__":
    unittest.main()
