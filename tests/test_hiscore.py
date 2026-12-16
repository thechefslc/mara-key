"""High scores. The feeder (feeders/hiscore) on made-up test data, and Mara Key's game-scoped overlay."""

import os
import sys
import tempfile
import time
import unittest

from marakey import config
from marakey.api import App
from marakey.director import Director
from tests.test_api import FakeRenderer, touch
from tests.test_overlays import read

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "feeders", "hiscore"))
import hiscore  # noqa: E402

# Our own tiny description in the hi2txt XML format (made up for the test, not from hi2txt-xml):
# 3 entries of [3-byte BCD score][3-letter name, A=0], stored lowest rank first; scores shown x10.
DESC = '''<?xml version="1.0"?>
<!DOCTYPE hi2txt SYSTEM "hi2txt.dtd">
<hi2txt>
  <structure file=".hi">
    <check><size>18</size></check>
    <loop count="3">
      <elt size="3" type="int"  id="SCORE" base="16" table-index="loop_reverse_index"/>
      <elt size="3" type="text" id="NAME"  ascii-offset="65" charset="cs" table-index="loop_reverse_index"/>
    </loop>
  </structure>
  <output>
    <table line-ignore="SCORE:0">
      <column id="RANK" src="index" format="+1"/>
      <column id="SCORE" format="*10"/>
      <column id="NAME"/>
      <column id="DEBUG" format="hexadecimal_string" display="debug"/>
    </table>
  </output>
  <charset id="cs"><char src="0x1A" dst="&heart;"/></charset>
</hi2txt>
'''
DTD = '<!ENTITY heart "&#9829;">\n'
# rank 3: 1,000 "AAA"; rank 2: 5,000 "BOB"; rank 1: 123,450 "C♥T" (BCD 012345 x10)
HI = bytes([0x00, 0x01, 0x00, 0, 0, 0,  0x00, 0x05, 0x00, 1, 14, 1,  0x01, 0x23, 0x45, 2, 0x1A, 19])


class FeederTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "db")
        os.makedirs(self.db)
        with open(os.path.join(self.db, "mygame.xml"), "w") as f:
            f.write(DESC)
        with open(os.path.join(self.db, "myclone.xml"), "w") as f:
            f.write('<hi2txt><sameas id="mygame"/></hi2txt>')
        with open(os.path.join(self.db, "hi2txt.dtd"), "w") as f:
            f.write(DTD)
        self.hi = os.path.join(self.tmp.name, "mygame.hi")
        with open(self.hi, "wb") as f:
            f.write(HI)

    def tearDown(self):
        self.tmp.cleanup()

    def test_top_entry(self):
        self.assertEqual(hiscore.decode(self.db, self.hi), (123450, "C♥T"))
        self.assertEqual(hiscore.line(123450, "C♥T"), "HI-SCORE  123,450  C♥T")

    def test_sameas_and_no_description(self):
        self.assertEqual(hiscore.decode(self.db, self.hi, "myclone"), (123450, "C♥T"))
        self.assertIsNone(hiscore.decode(self.db, self.hi, "nogame"))

    def test_wrong_size_is_skipped(self):
        with open(self.hi, "ab") as f:
            f.write(b"\0")
        with self.assertRaises(hiscore.Unsupported):
            hiscore.decode(self.db, self.hi)

    def test_not_bcd_is_skipped(self):
        bad = bytearray(HI)
        bad[12] = 0x1F
        with open(self.hi, "wb") as f:
            f.write(bad)
        with self.assertRaises(hiscore.Unsupported):
            hiscore.decode(self.db, self.hi)

    def test_unknown_feature_is_skipped(self):
        with open(os.path.join(self.db, "mygame.xml"), "w") as f:
            f.write(DESC.replace('base="16"', 'base="16" bit-swap="yes"'))
        with self.assertRaises(hiscore.Unsupported):
            hiscore.decode(self.db, self.hi)

    def test_cli_prints_nothing_when_unsupported(self):
        import contextlib
        import io
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(hiscore.main(["--db", self.db, "--hi", self.hi + ".missing"]), 0)
        self.assertEqual(out.getvalue(), "")


CONF = '''
[game]
select_delay_ms = 300
[[overlay]]
id = "hiscore"
file = true
scope = "game"
pos = "bottom"
on = ["game"]
[presets]
on = ["hiscore"]
'''


class MarqueeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = self.tmp.name
        touch(r, "scenes/lagoon.mp4")
        touch(r, "fbneo-tempest.jpg")
        touch(r, "fbneo-galaga.jpg")
        self.cfg = config.load(text=f'[art]\nroot = "{r}"\n[idle]\nscene = "lagoon"\n' + CONF)
        self.fr = FakeRenderer()
        self.d = Director(self.cfg, r, renderer=self.fr, state_file=os.path.join(r, "state.json"))
        self.d.start()
        self.app = App(self.d)

    def tearDown(self):
        self.d.stop()
        self.tmp.cleanup()

    def call(self, method, path, **p):
        return self.app.handle(method, path, p, {})

    def put(self, rom, text):
        return self.call("PUT", "/v1/overlay/hiscore", system="fbneo", rom=rom, text=text)

    def test_score_sent_during_the_scroll_delay_survives_the_switch(self):
        self.call("POST", "/v1/game/select", system="fbneo", rom="tempest")
        self.put("tempest", "HI-SCORE  10,101  EJD")          # pending, not on screen yet: kept
        time.sleep(0.5)
        self.assertEqual(self.d.snapshot()["layers"]["game"]["rom"], "tempest")
        self.assertEqual(read(self.root, "hiscore"), "HI-SCORE  10,101  EJD")
        self.assertEqual([o["id"] for o in self.fr.shown[-1].overlays], ["hiscore"])

    def test_next_games_score_is_not_drawn_on_the_game_on_screen(self):
        # bug seen: no-score game -> game with a score flickered (old picture redrawn with the NEW score)
        self.call("POST", "/v1/game/start", system="fbneo", rom="galaga")      # on screen, no score
        time.sleep(0.1)
        n = len(self.fr.shown)
        self.call("POST", "/v1/game/select", system="fbneo", rom="tempest")
        self.put("tempest", "HI-SCORE  10,101  EJD")
        time.sleep(0.1)                                                         # still inside the 300 ms delay
        self.assertEqual(len(self.fr.shown), n)                                 # galaga not redrawn
        self.assertEqual(read(self.root, "hiscore"), "")                        # and no score on it
        time.sleep(0.4)
        self.assertEqual(len(self.fr.shown), n + 1)                             # ONE switch: tempest with its score
        self.assertEqual(self.fr.shown[-1].overlays[0]["id"], "hiscore")
        self.assertEqual(read(self.root, "hiscore"), "HI-SCORE  10,101  EJD")

    def test_score_to_score_and_score_to_none_switch_once(self):
        self.call("POST", "/v1/game/start", system="fbneo", rom="galaga")
        time.sleep(0.1)
        self.put("galaga", "HI-SCORE  20,000  N.N")
        time.sleep(0.1)
        n = len(self.fr.shown)
        self.call("POST", "/v1/game/select", system="fbneo", rom="tempest")
        self.put("tempest", "HI-SCORE  10,101  EJD")                       # waits; galaga keeps its own line
        time.sleep(0.1)
        self.assertEqual(len(self.fr.shown), n)
        self.assertEqual(read(self.root, "hiscore"), "HI-SCORE  20,000  N.N")
        time.sleep(0.4)
        self.assertEqual(len(self.fr.shown), n + 1)
        self.assertEqual(read(self.root, "hiscore"), "HI-SCORE  10,101  EJD")
        self.call("POST", "/v1/game/select", system="fbneo", rom="galaga")    # feeder sends nothing (pretend no score)
        time.sleep(0.1)
        self.assertEqual(len(self.fr.shown), n + 1)                          # tempest not redrawn early
        time.sleep(0.4)
        self.assertEqual(len(self.fr.shown), n + 2)
        self.assertEqual(self.fr.shown[-1].overlays, [])
        self.assertEqual(read(self.root, "hiscore"), "")

    def test_late_score_for_the_previous_game_is_dropped(self):
        self.call("POST", "/v1/game/start", system="fbneo", rom="tempest")
        time.sleep(0.1)
        self.call("POST", "/v1/game/start", system="fbneo", rom="galaga")
        time.sleep(0.1)
        _, _, body = self.put("tempest", "HI-SCORE  10,101  EJD")
        self.assertIn(b'"dropped": true', body)
        self.assertEqual(read(self.root, "hiscore"), "")

    def test_scrolling_on_clears_the_old_score(self):
        self.call("POST", "/v1/game/start", system="fbneo", rom="tempest")
        time.sleep(0.1)
        self.put("tempest", "HI-SCORE  10,101  EJD")
        self.call("POST", "/v1/game/start", system="fbneo", rom="galaga")   # no score file for galaga
        time.sleep(0.1)
        self.assertEqual(read(self.root, "hiscore"), "")
        self.assertEqual(self.fr.shown[-1].overlays, [])                     # plain still again: 0 % CPU

    def test_still_gains_and_loses_the_line(self):
        self.call("POST", "/v1/game/start", system="fbneo", rom="tempest")
        time.sleep(0.1)
        self.assertEqual(self.fr.shown[-1].overlays, [])
        self.put("tempest", "HI-SCORE  10,101  EJD")
        time.sleep(0.1)
        self.assertEqual([o["id"] for o in self.fr.shown[-1].overlays], ["hiscore"])
        self.call("DELETE", "/v1/overlay/hiscore")
        time.sleep(0.1)
        self.assertEqual(self.fr.shown[-1].overlays, [])


if __name__ == "__main__":
    unittest.main()
