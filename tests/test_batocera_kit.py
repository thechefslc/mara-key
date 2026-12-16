"""The Batocera hook kit (integrations/batocera): install into a made-up /userdata, fire the events, check what reaches
a stand-in marquee, uninstall. Needs bash, curl and flock (skipped without them)."""

import http.server
import os
import shutil
import subprocess
import tempfile
import threading
import time
import unittest
import urllib.parse

KIT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "integrations", "batocera")
EVENTS = ["game-selected", "system-selected", "screensaver-start", "screensaver-stop"]


class Marquee(http.server.BaseHTTPRequestHandler):
    calls = []
    auth = []                                   # the Authorization header of each call (None = none sent)
    holidays = b'{"on": true, "now": null}'   # what GET /v1/holidays answers

    def _note(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = urllib.parse.parse_qs(self.rfile.read(n).decode()) if n else {}
        Marquee.calls.append((self.command, self.path, {k: v[0] for k, v in body.items()}))
        Marquee.auth.append(self.headers.get("Authorization"))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(Marquee.holidays if self.path == "/v1/holidays" else b'{"ok":true}')

    do_GET = do_POST = do_DELETE = _note

    def log_message(self, *a):
        pass


@unittest.skipUnless(all(shutil.which(t) for t in ("bash", "curl", "flock")), "needs bash, curl, flock")
class BatoceraKit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Marquee)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.ud = os.path.join(self.tmp, "userdata")
        os.makedirs(os.path.join(self.ud, "system"))
        self.env = dict(os.environ, USERDATA=self.ud, TMPDIR=self.tmp)
        Marquee.calls.clear()
        Marquee.auth.clear()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_sh(self, *args):
        return subprocess.run(["sh", os.path.join(KIT, "install.sh"), *args], env=self.env,
                              capture_output=True, text=True, timeout=20)

    def fire(self, event, *args, want=1):
        """Run an ES event script (or the hook for gameStart/gameStop), wait for `want` new calls."""
        start = len(Marquee.calls)
        if event in EVENTS:
            cmd = [os.path.join(self.ud, "system/configs/emulationstation/scripts", event, "mara-key.sh"), *args]
        else:
            cmd = [os.path.join(self.ud, "system/scripts/mara-key.sh"), event, *args]
        subprocess.run(cmd, env=self.env, check=True, timeout=10)
        end = time.time() + 5
        while len(Marquee.calls) < start + want and time.time() < end:
            time.sleep(0.02)
        time.sleep(0.15 if want else 0.5)     # nothing more should follow
        return Marquee.calls[start:]

    def conf(self):
        with open(os.path.join(self.ud, "system/mara-key/marquee.conf")) as f:
            return f.read()

    def test_install_events_uninstall(self):
        r = self.run_sh(self.url)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("reachable", r.stdout)
        self.assertIn(f'MARQUEE="{self.url}"', self.conf())
        for e in EVENTS:
            self.assertTrue(os.access(os.path.join(self.ud, "system/configs/emulationstation/scripts", e,
                                                   "mara-key.sh"), os.X_OK))
        rom = os.path.join(self.ud, "roms/fbneo/sub/tempest.zip")
        self.assertEqual(self.fire("game-selected", "lightgun", rom),
                         [("POST", "/v1/game/select", {"system": "fbneo", "rom": "tempest"})])
        self.assertEqual(self.fire("gameStart", "fbneo", "libretro", "fbneo", rom),
                         [("POST", "/v1/game/start", {"system": "fbneo", "rom": "tempest"})])
        self.assertEqual(self.fire("gameStop", "fbneo", "libretro", "fbneo", rom),
                         [("POST", "/v1/game/stop", {"system": "fbneo", "rom": "tempest"})])
        self.assertEqual(self.fire("system-selected", "snes"), [("POST", "/v1/system/select", {"system": "snes"})])
        own = os.path.join(self.ud, "system/configs/emulationstation/collections")   # a collection the user made
        os.makedirs(own)
        open(os.path.join(own, "custom-Beat em ups.cfg"), "w").close()
        self.assertEqual(self.fire("system-selected", "Beat em ups"),
                         [("POST", "/v1/system/select", {"system": "Beat em ups", "collection": "true"})])
        self.assertEqual(self.fire("screensaver-start"), [("POST", "/v1/idle", {})])
        self.assertEqual(self.fire("screensaver-stop"), [("DELETE", "/v1/cue", {})])
        with open(os.path.join(self.ud, "system/logs/mara-key.log")) as f:
            self.assertIn("start fbneo/tempest", f.read())

        r = self.run_sh("uninstall")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.ud, "system/scripts/mara-key.sh")))
        self.assertFalse(os.path.exists(os.path.join(self.ud, "system/configs/emulationstation/scripts/game-selected")))
        self.assertIn("MARQUEE", self.conf())          # settings kept
        self.run_sh("uninstall", "--all")
        self.assertFalse(os.path.exists(os.path.join(self.ud, "system/mara-key")))

    def test_islands_scene_cue_cleared_by_game(self):
        self.assertEqual(self.run_sh("--islands", self.url).returncode, 0)
        self.assertIn('ON_SCREENSAVER="scene:island-sundown"', self.conf())
        calls = self.fire("screensaver-start")
        self.assertEqual(calls, [("POST", "/v1/cue", {"scene": "island-sundown", "loop": "true"})])
        rom = os.path.join(self.ud, "roms/snes/Mario.sfc")
        # our own cue is dropped before the game shows, so it can't hide the game
        self.assertEqual(self.fire("game-selected", "snes", rom, want=2),
                         [("DELETE", "/v1/cue", {}), ("POST", "/v1/game/select", {"system": "snes", "rom": "Mario"})])
        # no cue of ours now: nothing extra is cleared
        self.assertEqual(self.fire("game-selected", "snes", rom),
                         [("POST", "/v1/game/select", {"system": "snes", "rom": "Mario"})])

    def test_islands_on_an_installed_kit(self):
        self.assertEqual(self.run_sh(self.url).returncode, 0)
        self.assertIn('ON_SCREENSAVER="idle"', self.conf())
        self.run_sh("--islands", self.url)
        self.assertIn('ON_SCREENSAVER="scene:island-sundown"', self.conf())
        path = os.path.join(self.ud, "system/mara-key/marquee.conf")
        with open(path, "w") as f:
            f.write(f'MARQUEE="{self.url}"\nON_SCREENSAVER="widget:mine"\n')
        self.assertIn("is kept", self.run_sh("--islands", self.url).stdout)   # a setting of their own stays
        self.assertIn('ON_SCREENSAVER="widget:mine"', self.conf())

    def test_first_install_restarts_es(self):   # ES only finds new hooks when it starts (seen on Batocera 44)
        bin_, mark = os.path.join(self.tmp, "bin"), os.path.join(self.tmp, "restarted")
        os.makedirs(bin_)
        game = os.path.join(self.tmp, "game")
        for name, text in (("pgrep", "exit 0"), ("batocera-es-swissknife", f'echo "$@" >>{mark}'),
                           ("curl", f'case "$*" in *localhost:1234*) cat {game};; *) exec {shutil.which("curl")} "$@";; esac')):
            with open(os.path.join(bin_, name), "w") as f:
                f.write("#!/bin/sh\n" + text + "\n")
            os.chmod(os.path.join(bin_, name), 0o755)
        self.env["PATH"] = bin_ + ":" + self.env["PATH"]
        with open(game, "w") as f:
            f.write('{"path": "/userdata/roms/snes/Mario.sfc"}')
        out = self.run_sh(self.url).stdout            # somebody is playing: say it, don't do it
        self.assertIn("restart EmulationStation", out)
        self.run_sh("uninstall")
        with open(game, "w") as f:
            f.write('{"msg":"NO GAME RUNNING"}')
        self.assertFalse(os.path.exists(mark))
        self.assertIn("restarts now", self.run_sh(self.url).stdout)
        end = time.time() + 5
        while not os.path.exists(mark) and time.time() < end:
            time.sleep(0.02)
        self.assertNotIn("restart", self.run_sh(self.url).stdout)   # an update: the hooks are known already
        time.sleep(0.3)
        with open(mark) as f:
            self.assertEqual(f.read(), "--restart\n")

    def test_system_list_setting(self):   # ON_SYSTEM_LIST = system (default) | idle | scene:X | none
        self.run_sh(self.url)
        conf = os.path.join(self.ud, "system/mara-key/marquee.conf")
        self.assertIn('ON_SYSTEM_LIST="system"', self.conf())
        with open(conf, "a") as f:
            f.write('ON_SYSTEM_LIST="idle"\n')
        self.assertEqual(self.fire("system-selected", "snes"), [("POST", "/v1/idle", {})])

    def test_token(self):   # a marquee with api.token: TOKEN in marquee.conf goes along as a Bearer header
        self.run_sh(self.url)
        self.assertIn('TOKEN=""', self.conf())
        self.fire("system-selected", "snes")
        self.assertTrue(Marquee.auth and all(a is None for a in Marquee.auth))
        with open(os.path.join(self.ud, "system/mara-key/marquee.conf"), "a") as f:
            f.write('TOKEN="t0k en"\n')
        self.fire("system-selected", "snes")
        self.assertEqual(Marquee.auth[-1], "Bearer t0k en")
        self.assertNotIn(None, Marquee.auth[Marquee.auth.index("Bearer t0k en"):])

    def test_update_keeps_settings_and_backs_up(self):
        self.run_sh(self.url)
        hook = os.path.join(self.ud, "system/scripts/mara-key.sh")
        with open(hook, "a") as f:
            f.write("# changed by hand\n")
        with open(os.path.join(self.ud, "system/mara-key/marquee.conf"), "a") as f:
            f.write('ON_GAME_LIST="none"\n')
        r = self.run_sh(self.url)        # same address again: the settings file isn't touched (no backup of it)
        self.assertIn("settings kept", r.stdout)
        self.assertNotIn("address set", r.stdout)
        self.assertIn('ON_GAME_LIST="none"', self.conf())
        backups = [d for d in os.listdir(os.path.join(self.ud, "system/mara-key")) if d.startswith("backup-")]
        self.assertEqual(len(backups), 1)
        self.assertEqual(self.fire("game-selected", "snes", "/userdata/roms/snes/x.sfc", want=0), [])

    def test_other_hook_noted(self):
        os.makedirs(os.path.join(self.ud, "system/scripts"))
        with open(os.path.join(self.ud, "system/scripts/old.sh"), "w") as f:
            f.write("curl http://pixelcade:8080/arcade\n")
        self.assertIn("also looks like a marquee hook", self.run_sh(self.url).stdout)

    @unittest.skipUnless(shutil.which("zip") and shutil.which("unzip"), "needs zip + unzip")
    def test_theme_looks(self):
        """--theme=charted downloads the charted zip; a folder is told apart by its theme.xml; uninstall drops both."""
        src = os.path.join(self.tmp, "src")
        for name, words in (("mara-key-islands", "Mara Key islands"), ("mara-key-charted", "Mara Key charted")):
            os.makedirs(os.path.join(src, name))
            with open(os.path.join(src, name, "theme.xml"), "w") as f:
                f.write(f"<!-- {words} --><theme/>\n")
        subprocess.run(["zip", "-qr", os.path.join(self.tmp, "charted.zip"), "mara-key-charted"], cwd=src, check=True)
        self.env["THEME_URL"] = "file://" + os.path.join(self.tmp, "charted.zip")
        themes = os.path.join(self.ud, "themes")
        r = self.run_sh("--theme=charted", "--no-loops", self.url)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(os.listdir(themes), ["mara-key-charted"])
        del self.env["THEME_URL"]
        r = self.run_sh("--theme=" + os.path.join(src, "mara-key-islands"), "--no-loops", self.url)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(os.listdir(themes)), ["mara-key-charted", "mara-key-islands"])
        shutil.rmtree(os.path.join(themes, "mara-key-charted"))
        r = self.run_sh("--theme=" + os.path.join(src, "mara-key-charted"), "--no-loops", self.url)
        self.assertIn("themes/mara-key-charted", r.stdout)
        r = self.run_sh("uninstall")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(os.listdir(themes), [])


    def test_screensaver_holiday_swap(self):
        """the service links the holiday's version of each video under the plain name, and back."""
        store = os.path.join(self.ud, "system/mara-key/loops")
        play = os.path.join(self.ud, "screensaver-mara-key")
        os.makedirs(store)
        os.makedirs(play)
        for n in ("island-cay.mp4", "island-cay@christmas.mp4", "island-night.mp4"):
            with open(os.path.join(store, n), "w") as f:
                f.write(n)
        es = os.path.join(self.ud, "system/configs/emulationstation")
        os.makedirs(es)
        with open(os.path.join(es, "es_settings.cfg"), "w") as f:
            f.write(f'<string name="SlideshowScreenSaverVideoDir" value="{play}" />\n')
        with open(os.path.join(self.ud, "system/mara-key/marquee.conf"), "w") as f:
            f.write(f'MARQUEE="{self.url}"\n')

        def run(body):
            Marquee.holidays = body
            p = subprocess.Popen(["bash", os.path.join(KIT, "mara_key_screensaver"), "season"], env=self.env)
            time.sleep(1.5)
            p.kill()
            p.wait()
            return {n: open(os.path.join(play, n)).read() for n in sorted(os.listdir(play))}
        try:
            got = run(b'{"on": true, "now": {"name": "christmas", "title": "Christmas", "until": "2030-12-26"}}')
            self.assertEqual(got, {"island-cay.mp4": "island-cay@christmas.mp4", "island-night.mp4": "island-night.mp4"})
            self.assertTrue(os.path.samefile(os.path.join(play, "island-cay.mp4"), os.path.join(store, "island-cay@christmas.mp4")))
            got = run(b'{"on": true, "now": null}')
            self.assertEqual(got["island-cay.mp4"], "island-cay.mp4")
        finally:
            Marquee.holidays = b'{"on": true, "now": null}'


if __name__ == "__main__":
    unittest.main()
