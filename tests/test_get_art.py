import hashlib
import importlib.util
import tempfile
import unittest
import zipfile
from pathlib import Path

_spec = importlib.util.spec_from_file_location("get_art", Path(__file__).resolve().parent.parent / "scripts" / "get-art.py")
get_art = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(get_art)


class GetArtTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.rel = self.root / "release"
        self.rel.mkdir()
        self.files = {"island-cay.mp4": b"cay video", "island-night.mp4": b"night video"}
        for name, data in self.files.items():
            (self.rel / name).write_bytes(data)
        self.write_sums()

    def tearDown(self):
        self.tmp.cleanup()

    def write_sums(self, override=None):
        lines = [f"{(override or {}).get(n, hashlib.sha256(d).hexdigest())}  {n}" for n, d in self.files.items()]
        (self.rel / "SHA256SUMS").write_text("\n".join(lines) + "\n")

    def run_get(self, art="art"):
        return get_art.get_art(self.root / art, f"file://{self.rel}")

    def test_downloads_every_listed_file(self):
        self.assertTrue(self.run_get())
        for name, data in self.files.items():
            self.assertEqual((self.root / "art" / "scenes" / name).read_bytes(), data)

    def test_system_backgrounds_go_to_systems_folder(self):
        self.files["system-console.png"] = b"console bg"
        (self.rel / "system-console.png").write_bytes(b"console bg")
        self.write_sums()
        self.assertTrue(self.run_get())
        self.assertEqual((self.root / "art" / "_systems" / "console.png").read_bytes(), b"console bg")
        self.assertFalse((self.root / "art" / "scenes" / "system-console.png").exists())

    def test_cards_go_to_their_folders(self):
        for n in ("alert-shutdown.png", "demo-island-hopper.png", "bg-night.png"):
            self.files[n] = n.encode()
            (self.rel / n).write_bytes(n.encode())
        self.write_sums()
        self.assertTrue(self.run_get())
        art = self.root / "art"
        self.assertEqual((art / "alerts" / "shutdown.png").read_bytes(), b"alert-shutdown.png")
        self.assertEqual((art / "demo" / "island-hopper.png").read_bytes(), b"demo-island-hopper.png")
        self.assertEqual((art / "scenes" / "bg-night.png").read_bytes(), b"bg-night.png")

    def test_replaces_old_test_card_with_other_extension(self):
        self.files["alert-shutdown.png"] = b"ours"
        (self.rel / "alert-shutdown.png").write_bytes(b"ours")
        self.write_sums()
        alerts = self.root / "art" / "alerts"
        alerts.mkdir(parents=True)
        (alerts / "shutdown.jpg").write_bytes(b"test card")
        self.assertTrue(self.run_get())
        self.assertEqual((alerts / "shutdown.png").read_bytes(), b"ours")
        self.assertFalse((alerts / "shutdown.jpg").exists())

    def make_zip(self):   # the release's form: one zip, no loose files
        with zipfile.ZipFile(self.rel / get_art.ZIP, "w") as z:
            for name, data in self.files.items():
                z.writestr(name, data)
                (self.rel / name).unlink()

    def test_zip_is_unpacked(self):
        self.files["alert-ahoy@easter.png"] = b"egg"
        (self.rel / "alert-ahoy@easter.png").write_bytes(b"egg")
        self.write_sums()
        self.make_zip()
        self.assertTrue(self.run_get())
        self.assertEqual((self.root / "art" / "scenes" / "island-cay.mp4").read_bytes(), b"cay video")
        self.assertEqual((self.root / "art" / "alerts" / "ahoy@easter.png").read_bytes(), b"egg")

    def test_zip_file_with_a_bad_checksum_is_not_kept(self):
        self.write_sums({"island-cay.mp4": "0" * 64})
        self.make_zip()
        self.assertFalse(self.run_get())
        self.assertFalse((self.root / "art" / "scenes" / "island-cay.mp4").exists())
        self.assertTrue((self.root / "art" / "scenes" / "island-night.mp4").exists())

    def test_file_missing_from_the_zip_fails(self):
        self.make_zip()
        with zipfile.ZipFile(self.rel / get_art.ZIP, "w") as z:
            z.writestr("island-cay.mp4", b"cay video")
        self.assertFalse(self.run_get())
        self.assertTrue((self.root / "art" / "scenes" / "island-cay.mp4").exists())

    def test_nothing_changed_needs_no_zip(self):
        self.make_zip()
        self.assertTrue(self.run_get())
        (self.rel / get_art.ZIP).unlink()
        self.assertTrue(self.run_get())

    def test_updates_a_changed_default(self):
        scenes = self.root / "art" / "scenes"
        scenes.mkdir(parents=True)
        (scenes / "island-cay.mp4").write_bytes(b"older version")
        self.assertTrue(self.run_get())
        self.assertEqual((scenes / "island-cay.mp4").read_bytes(), b"cay video")

    def test_tidy_removes_only_identical_copies(self):
        self.files["system-console.png"] = b"console bg"
        (self.rel / "system-console.png").write_bytes(b"console bg")
        self.write_sums()
        self.assertTrue(self.run_get())
        own = self.root / "own"
        (own / "scenes").mkdir(parents=True)
        (own / "_systems").mkdir()
        (own / "scenes" / "island-cay.mp4").write_bytes(b"cay video")       # a copy: goes
        (own / "scenes" / "island-night.mp4").write_bytes(b"my own night")  # different: stays
        (own / "_systems" / "console.png").write_bytes(b"console bg")       # a copy: goes, then the empty folder
        sums = get_art.parse_sums((self.rel / "SHA256SUMS").read_text())
        self.assertEqual(get_art.tidy(own, self.root / "art", sums), 2)
        self.assertFalse((own / "scenes" / "island-cay.mp4").exists())
        self.assertEqual((own / "scenes" / "island-night.mp4").read_bytes(), b"my own night")
        self.assertFalse((own / "_systems").exists())

    def test_bad_checksum_is_not_kept(self):
        self.write_sums({"island-cay.mp4": "0" * 64})
        self.assertFalse(self.run_get())
        scenes = self.root / "art" / "scenes"
        self.assertFalse((scenes / "island-cay.mp4").exists())
        self.assertTrue((scenes / "island-night.mp4").exists())
        self.assertEqual([p.name for p in scenes.iterdir() if p.name.startswith(".")], [])

    def test_missing_release_fails_cleanly(self):
        (self.rel / "SHA256SUMS").unlink()
        self.assertFalse(self.run_get())

    def test_refuses_path_names_in_sums(self):
        for bad in ["../etc/passwd.mp4", "/abs.mp4", "scenes/x.mp4", "x.sh"]:
            with self.assertRaises(ValueError):
                get_art.parse_sums(f"{'a' * 64}  {bad}\n")

    def test_holiday_variants_go_with_their_kind(self):   # island-cay@christmas.mp4, bg-night@halloween.png
        for bad in ["x@../y.mp4", "x@a@b.mp4", "x@.mp4", "@x.mp4"]:
            with self.assertRaises(ValueError):
                get_art.parse_sums(f"{'a' * 64}  {bad}\n")
        for name, data in (("island-cay@christmas.mp4", b"xmas"), ("alert-shutdown@halloween.png", b"boo")):
            self.files[name] = data
            (self.rel / name).write_bytes(data)
        self.write_sums()
        self.assertTrue(self.run_get())
        self.assertEqual((self.root / "art" / "scenes" / "island-cay@christmas.mp4").read_bytes(), b"xmas")
        self.assertEqual((self.root / "art" / "alerts" / "shutdown@halloween.png").read_bytes(), b"boo")

    def test_release_url_follows_version(self):
        self.assertIn("/releases/", get_art.base_url())


if __name__ == "__main__":
    unittest.main()
