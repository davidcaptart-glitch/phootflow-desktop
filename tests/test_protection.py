"""CONTENT PROTECTION P1: perfiles, marca de agua y vistas para compartir (sin Qt, imágenes sintéticas)."""
import hashlib
import os
import shutil
import tempfile
import unittest

import numpy as np
from PIL import Image

from protection import profiles as PP
from protection import renditions as PR
from protection import watermark as WM


def _photo(path, w=3000, h=2000, mode="RGB", exif_rot=False):
    y, x = np.mgrid[0:h, 0:w]
    a = np.stack([(x * 255 // w), (y * 255 // h), np.full_like(x, 120)], axis=2).astype(np.uint8)
    im = Image.fromarray(a)
    if mode == "RGBA":
        im = im.convert("RGBA")
        im.putalpha(Image.fromarray(np.where(x < w // 2, 0, 255).astype(np.uint8)))
    kw = {}
    if exif_rot:
        ex = Image.Exif()
        ex[0x0112] = 6                      # girar 90° al mostrar
        kw["exif"] = ex
    im.save(path, **kw)
    return path


def _sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class FillTest(unittest.TestCase):
    def test_templates(self):
        self.assertEqual(WM.fill("© {studio}", {"studio": "Estudio Sol"}), "© Estudio Sol")
        self.assertEqual(WM.fill("© {studio} · {guest} · {code}", {"studio": "S", "code": "A1"}), "© S · A1")
        self.assertEqual(WM.fill("© {studio}", {}), "")
        self.assertEqual(WM.fill("{nada} hola", {}), "hola")


class ProfilesTest(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.cfg, ignore_errors=True)

    def test_builtin(self):
        ps = PP.profiles()
        for pid in ("basic", "medium", "high", "maximum", "delivery"):
            self.assertIn(pid, ps)
        self.assertEqual(ps["delivery"]["marks"], [])
        # ES-16 / R-16: la marca por invitado solo en «maximum» (una vista por invitado cuesta al cliente).
        for pid, p in ps.items():
            per_guest = any("{guest}" in m.get("text", "") for m in p["marks"])
            self.assertEqual(per_guest, pid == "maximum", pid)
        self.assertTrue(ps["delivery"]["download"]["final"])
        self.assertFalse(ps["maximum"]["download"]["final"])
        self.assertIn(PP.DEFAULT, ps)
        # «Quitar la marca» (D-126): sin marca pero reducida y sin descarga final
        self.assertEqual((ps["clean"]["marks"], ps["clean"]["max_px"]), ([], 2048))
        self.assertFalse(ps["clean"]["download"]["final"])

    def test_user_profile_overrides_by_id(self):
        p = dict(PP.get("medium"), max_px=800, label="Mío")
        PP.save(self.cfg, p)
        self.assertEqual(PP.get("medium", self.cfg)["max_px"], 800)
        self.assertEqual(PP.get("medium")["max_px"], 2048)
        with open(os.path.join(self.cfg, PP.USER_SUB, "roto.json"), "w") as f:
            f.write("{no")
        self.assertIn("basic", PP.profiles(self.cfg))
        with self.assertRaises(PP.ProfileError):
            PP.get("nada", self.cfg)

    def test_original_implies_final(self):
        p = PP.clean_profile({"id": "x", "download": {"original": True}})
        self.assertTrue(p["download"]["final"])


class WatermarkTest(unittest.TestCase):
    def setUp(self):
        self.rgb = np.full((600, 900, 3), 128, np.uint8)

    def test_corner_changes_only_a_corner(self):
        out = WM.apply(self.rgb, [{"mode": "corner", "text": "© {studio}", "opacity": 0.8, "corner": "br"}],
                       {"studio": "Estudio"})
        diff = np.abs(out.astype(int) - self.rgb).sum(axis=2) > 0
        self.assertTrue(diff[300:, 450:].any())
        self.assertFalse(diff[:200, :300].any())
        self.assertFalse(np.shares_memory(out, self.rgb))
        self.assertTrue((self.rgb == 128).all())

    def test_tiled_covers_the_image(self):
        out = WM.apply(self.rgb, [{"mode": "tiled", "text": "MUESTRA", "opacity": 0.5}], {})
        diff = np.abs(out.astype(int) - self.rgb).sum(axis=2) > 0
        for ys in (slice(0, 300), slice(300, 600)):
            for xs in (slice(0, 450), slice(450, 900)):
                self.assertTrue(diff[ys, xs].any())

    def test_nothing_to_write_changes_nothing(self):
        out = WM.apply(self.rgb, [{"mode": "center", "text": "© {studio}", "opacity": 0.5}], {})
        self.assertTrue((out == self.rgb).all())
        out = WM.apply(self.rgb, [{"mode": "none", "text": "X"}], {})
        self.assertTrue((out == self.rgb).all())


class RenditionsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cache = os.path.join(self.dir, "cache")

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_render_reduces_marks_and_never_touches_original(self):
        src = _photo(os.path.join(self.dir, "foto.png"))
        before = _sha(src)
        r = PR.render(src, PP.get("medium"), self.cache, fields={"studio": "Estudio"})
        self.assertEqual(_sha(src), before)
        self.assertTrue(r["marked"])
        self.assertFalse(r["cached"])
        self.assertEqual(max(r["width"], r["height"]), 2048)
        with Image.open(r["path"]) as im:
            self.assertEqual(im.format, "JPEG")
            self.assertEqual(len(im.getexif()), 0)
            self.assertEqual(max(im.size), 2048)
        again = PR.render(src, PP.get("medium"), self.cache, fields={"studio": "Estudio"})
        self.assertTrue(again["cached"])
        self.assertEqual(again["path"], r["path"])
        other = PR.render(src, PP.get("medium"), self.cache, fields={"studio": "Otro"})
        self.assertNotEqual(other["path"], r["path"])
        newver = PR.render(src, PP.get("medium"), self.cache, version_id="v2", fields={"studio": "Estudio"})
        self.assertNotEqual(newver["path"], r["path"])

    def test_never_upscales_and_delivery_has_no_mark(self):
        src = _photo(os.path.join(self.dir, "peq.jpg"), 640, 480)
        r = PR.render(src, PP.get("delivery"), self.cache)
        self.assertFalse(r["marked"])
        self.assertEqual((r["width"], r["height"]), (640, 480))
        plain = np.asarray(Image.open(src).convert("RGB"), dtype=int)
        out = np.asarray(Image.open(r["path"]).convert("RGB"), dtype=int)
        self.assertLess(np.abs(plain - out).mean(), 3)

    def test_mark_is_visible_in_preview(self):
        src = _photo(os.path.join(self.dir, "foto.jpg"), 1200, 800)
        plain = PR.render(src, PP.get("delivery"), self.cache)
        marked = PR.render(src, PP.get("maximum"), self.cache, fields={"studio": "S", "guest": "Ana"})
        a = np.asarray(Image.open(plain["path"]).convert("RGB").resize((marked["width"], marked["height"])),
                       dtype=int)
        b = np.asarray(Image.open(marked["path"]).convert("RGB"), dtype=int)
        self.assertGreater((np.abs(a - b).sum(axis=2) > 30).mean(), 0.01)

    def test_exif_orientation_alpha_and_16_bit(self):
        r = PR.render(_photo(os.path.join(self.dir, "rot.jpg"), 400, 200, exif_rot=True), PP.get("delivery"),
                      self.cache)
        self.assertEqual((r["width"], r["height"]), (200, 400))
        r = PR.render(_photo(os.path.join(self.dir, "alfa.png"), 400, 200, mode="RGBA"), PP.get("delivery"),
                      self.cache)
        px = np.asarray(Image.open(r["path"]).convert("RGB"))
        self.assertTrue((px[100, 20] > 240).all())          # lo transparente, sobre blanco
        import cv2
        a16 = (np.random.default_rng(1).random((120, 160, 3)) * 65535).astype(np.uint16)
        p16 = os.path.join(self.dir, "t16.tif")
        cv2.imwrite(p16, a16)
        r = PR.render(p16, PP.get("delivery"), self.cache)
        self.assertEqual((r["width"], r["height"]), (160, 120))

    def test_unreadable_and_missing(self):
        with self.assertRaises(PR.RenditionError):
            PR.render(os.path.join(self.dir, "no.jpg"), PP.get("medium"), self.cache)
        raw = os.path.join(self.dir, "x.arw")
        with open(raw, "wb") as f:
            f.write(b"0" * 10)
        with self.assertRaises(PR.RenditionError):
            PR.render(raw, PP.get("medium"), self.cache)

    def test_prune_removes_least_used(self):
        for i in range(3):
            PR.render(_photo(os.path.join(self.dir, f"{i}.jpg"), 900, 600), PP.get("basic"), self.cache,
                      fields={"studio": str(i)})
        files = sorted((os.path.join(d, n) for d, _, ns in os.walk(self.cache) for n in ns))
        for k, p in enumerate(files):
            os.utime(p, (1000 + k, 1000 + k))
        keep = os.path.getsize(files[-1])
        self.assertEqual(PR.prune(self.cache, keep, keep_newer_than=0), 2)
        self.assertTrue(os.path.isfile(files[-1]))


if __name__ == "__main__":
    unittest.main()
