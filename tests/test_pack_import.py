"""import marquees from a download link (marakey/pack_import.py) against a local web server."""
import io
import os
import tempfile
import threading
import time
import unittest
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from marakey import config, pack_import
from marakey.api import App, ApiError
from marakey.director import Director
from test_api import FakeRenderer, touch


def make_zip(members, symlink=None):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for name, data in members.items():
            z.writestr(name, data)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = (0o120777 << 16)
            z.writestr(info, "/etc/passwd")
    return b.getvalue()


class Server:
    """Serves FILES[path] with Range support; DROP[path] = cut the first answer off after that many bytes."""

    def __init__(self):
        self.files, self.drop, self.hits = {}, {}, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.hits.append((self.path, self.headers.get("Range")))
                data = outer.files.get(self.path)
                if data is None:
                    self.send_error(404)
                    return
                start = 0
                rng = self.headers.get("Range")
                if rng:
                    start = int(rng.split("=")[1].split("-")[0])
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
                else:
                    self.send_response(200)
                self.send_header("Content-Length", str(len(data) - start))
                self.end_headers()
                cut = outer.drop.pop(self.path, None)
                body = data[start:]
                if cut is not None:
                    self.wfile.write(body[:cut])
                    self.wfile.flush()
                    self.connection.shutdown(2)
                    return
                self.wfile.write(body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


CFG = {"pack": {"folder": "", "import_max_gb": 1}, "art": {"extensions": ["png", "jpg", "mp4"]}}


class Importing(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.srv = Server()
        cfg = {"pack": dict(CFG["pack"], folder=self.tmp.name), "art": CFG["art"]}
        self.done = []
        self.imp = pack_import.Importer(cfg, on_done=lambda: self.done.append(1), allow_http=True)

    def tearDown(self):
        self.imp.cancel()
        self.imp.wait(5)
        self.srv.close()
        self.tmp.cleanup()

    def run_import(self, path, name=None):
        self.imp.start(self.srv.url + path, name)
        self.imp.wait(20)
        return self.imp.state()

    def tree(self):
        out = []
        for root, _, fs in os.walk(os.path.join(self.tmp.name, "imported")):
            for f in fs:
                out.append(os.path.relpath(os.path.join(root, f), self.tmp.name))
        return sorted(out)

    def test_zip_only_safe_media_kept(self):
        inner = make_zip({"Static/Tetris (World) (NES).jpg": b"j", "readme.txt": b"t"})
        self.srv.files["/My%20Pack%20v2.zip"] = make_zip({
            "MAME/005 (MAME).jpg": b"jpg", "MAME/005 (MAME).mp4": b"mp4", "notes.txt": b"x",
            "../../escape.jpg": b"bad", "/abs.jpg": b"bad", "C:/win.jpg": b"bad", ".hidden/a.jpg": b"bad",
            "NES.zip": inner}, symlink="link.jpg")
        st = self.run_import("/My%20Pack%20v2.zip")
        self.assertEqual(st["state"], "done", st)
        self.assertEqual(st["name"], "My Pack v2")
        self.assertEqual(self.tree(), ["imported/My Pack v2/MAME/005 (MAME).jpg", "imported/My Pack v2/MAME/005 (MAME).mp4",
                                       "imported/My Pack v2/NES/Static/Tetris (World) (NES).jpg"])
        self.assertEqual(st["files"], 3)
        self.assertEqual(st["skipped"], 7)            # txt x2, escape, abs, C:, .hidden, the link
        self.assertEqual(self.done, [1])
        self.assertEqual(st["imported"], [{"name": "My Pack v2", "files": 3, "mb": 0.0}])
        self.assertFalse([f for f in os.listdir(os.path.join(self.tmp.name, "imported")) if f.startswith(".")])

    def test_one_top_folder_dropped(self):
        self.srv.files["/Pack%203.0.zip"] = make_zip({"Pack 3.0/BitLCD/a.jpg": b"1", "Pack 3.0/b.png": b"2",
                                                      "Pack 3.0/README.txt": b"t"})
        self.run_import("/Pack%203.0.zip")
        self.assertEqual(self.tree(), ["imported/Pack 3.0/BitLCD/a.jpg", "imported/Pack 3.0/b.png"])
        self.srv.files["/two.zip"] = make_zip({"A/a.jpg": b"1", "B/b.jpg": b"2"})   # two tops: kept
        self.run_import("/two.zip")
        self.assertIn("imported/two/A/a.jpg", self.tree())

    def test_same_name_twice_and_delete(self):
        self.srv.files["/p.zip"] = make_zip({"a.png": b"1"})
        self.run_import("/p.zip")
        st = self.run_import("/p.zip")
        self.assertEqual(st["name"], "p (2)")
        self.imp.delete("p")
        self.assertEqual([x["name"] for x in self.imp.state()["imported"]], ["p (2)"])
        with self.assertRaises(pack_import.ImportError_):
            self.imp.delete("../p (2)")

    def test_resume_after_a_dropped_connection(self):
        data = make_zip({f"g{i}.jpg": os.urandom(30000) for i in range(40)})
        self.srv.files["/big.zip"] = data
        self.srv.drop["/big.zip"] = 200000
        st = self.run_import("/big.zip")
        self.assertEqual(st["state"], "done", st)
        self.assertEqual(st["files"], 40)
        self.assertEqual([r for _, r in self.srv.hits], [None, "bytes=200000-"])   # resumed, not restarted

    def test_single_picture(self):
        self.srv.files["/Galaga%20(MAME).png"] = b"\x89PNG"
        st = self.run_import("/Galaga%20(MAME).png")
        self.assertEqual(st["state"], "done", st)
        self.assertEqual(self.tree(), ["imported/Galaga (MAME)/Galaga (MAME).png"])

    def test_refusals(self):
        for url in ("ftp://x/y.zip", "https://u:p@x/y.zip", "file:///etc/passwd", "", "https:///nohost"):
            with self.assertRaises(pack_import.ImportError_, msg=url):
                self.imp.start(url)
        self.srv.files["/p.7z"] = b"7z\xbc\xaf\x27\x1c"
        self.assertIn("7-Zip", self.run_import("/p.7z")["error"])
        self.srv.files["/odd"] = b"7z\xbc\xaf\x27\x1c"
        self.assertIn("7-Zip", self.run_import("/odd")["error"])
        self.srv.files["/doc.pdf"] = b"%PDF"
        self.assertIn("neither a zip", self.run_import("/doc.pdf")["error"])
        self.srv.files["/text.zip"] = make_zip({"a.txt": b"1"})
        st = self.run_import("/text.zip")
        self.assertEqual(st["state"], "failed")
        self.assertIn("no pictures", st["error"])
        self.assertIn("404", self.run_import("/missing.zip")["error"])
        self.assertEqual(self.tree(), [])
        self.imp.max_bytes = 10
        self.srv.files["/p.zip"] = make_zip({"a.png": b"1" * 100})
        self.assertIn("limit", self.run_import("/p.zip")["error"])
        self.imp.max_bytes = 0
        with self.assertRaises(pack_import.ImportError_):
            self.imp.start(self.srv.url + "/p.zip")

    def test_zip_bomb_stopped(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("bomb.jpg", b"\0" * (50 << 20))
        self.imp.max_bytes = 4 << 20                   # the zip is small, what's inside is not
        self.srv.files["/bomb.zip"] = b.getvalue()
        st = self.run_import("/bomb.zip")
        self.assertEqual(st["state"], "failed", st)
        self.assertIn("over the limit", st["error"])
        info = zipfile.ZipInfo("liar.jpg")                # a header that lies about the size: the bytes decide
        b2 = io.BytesIO()
        with zipfile.ZipFile(b2, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("liar.jpg", b"\0" * (20 << 20))
        raw = bytearray(b2.getvalue())
        cd = raw.rfind(b"PK\x01\x02")                     # central directory: uncompressed size at +24
        raw[cd + 24:cd + 28] = (1000).to_bytes(4, "little")
        lh = raw.find(b"PK\x03\x04")                      # local header: uncompressed size at +22
        raw[lh + 22:lh + 26] = (1000).to_bytes(4, "little")
        self.srv.files["/liar.zip"] = bytes(raw)
        st = self.run_import("/liar.zip")
        self.assertEqual(st["state"], "failed", st)
        self.assertEqual(self.tree(), [])

    def test_cancel(self):
        self.srv.files["/slow.zip"] = make_zip({f"g{i}.jpg": os.urandom(200000) for i in range(30)})
        self.srv.drop["/slow.zip"] = 100              # first answer stalls, the resume waits 2 s: time to cancel
        self.imp.start(self.srv.url + "/slow.zip")
        time.sleep(.3)
        self.assertTrue(self.imp.cancel())
        self.imp.wait(10)
        self.assertIn(self.imp.state()["state"], ("cancelled", "failed"))
        self.assertEqual(self.tree(), [])
        self.assertEqual(os.listdir(os.path.join(self.tmp.name, "imported")), [])

    def test_names(self):
        self.assertEqual(pack_import.clean_name("../My:Pack*?.v2"), "My Pack .v2")
        self.assertEqual(pack_import.clean_name("..."), "import")
        self.assertIsNone(pack_import.safe_member("a/../../b.jpg"))
        self.assertEqual(pack_import.safe_member("a\\b.jpg"), ["a", "b.jpg"])


class Api(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = self.root = self.tmp.name
        touch(r, "art/scenes/lagoon.mp4")
        os.makedirs(os.path.join(r, "pack"))
        self.conf = os.path.join(r, "config.toml")
        with open(self.conf, "w") as f:
            f.write(f'[art]\nroot = "{r}/art"\nuploads = ""\ndefaults = ""\n[idle]\nscene = "lagoon"\n'
                    f'[web]\nsettings = "{r}/settings.toml"\npassword_file = "{r}/pw"\n'
                    f'[api]\ntoken = "t0ken"\n[pack]\non = true\nfolder = "{r}/pack"\n')
        cfg = config.load(self.conf)
        os.makedirs(os.path.join(r, "state"))
        self.d = Director(cfg, r, config_path=self.conf, renderer=FakeRenderer(),
                          state_file=os.path.join(r, "state", "state.json"))
        self.d.start()
        self.d.pack_import.allow_http = True
        self.app = App(self.d)
        self.srv = Server()

    def tearDown(self):
        self.srv.close()
        self.d.stop()
        self.tmp.cleanup()

    def call(self, method, path, **params):
        return self.app.handle(method, path, params, {"Authorization": "Bearer t0ken"})

    def test_import_then_matched_by_rom(self):
        self.srv.files["/pack.zip"] = make_zip({"Genesis/Aladdin (USA) (GEN).png": b"p"})
        st, _, _ = self.call("POST", "/v1/pack/import", url=self.srv.url + "/pack.zip")
        self.assertEqual(st, 202)
        self.d.pack_import.wait(10)
        self.assertEqual(self.d.pack.status()["files"], 1)          # rescanned when done
        self.assertTrue(self.d.pack.find("megadrive", "Aladdin (USA)").endswith(
            "imported/pack/Aladdin (USA) (GEN).png"))          # its one top folder dropped
        self.call("DELETE", "/v1/pack/imported", name="pack")
        self.assertIsNone(self.d.pack.find("megadrive", "Aladdin (USA)"))
        with self.assertRaises(ApiError) as e:
            self.call("POST", "/v1/pack/import", url="http://no-https.example/x.zip".replace("http://", "ftp://"))
        self.assertEqual(e.exception.status, 400)

    def test_import_max_gb_checked(self):
        with open(self.conf, "a") as f:
            f.write("import_max_gb = -1\n")
        with self.assertRaises(config.ConfigError):
            config.load(self.conf)
