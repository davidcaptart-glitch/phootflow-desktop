"""D-537: el usuario, arriba a la izquierda, con su foto, su logo o las iniciales de nombre y apellido."""
from __future__ import annotations

import os
import pathlib
import tempfile
import time
import unittest
from unittest import mock

from PIL import Image, ImageDraw

import usuario as U
from tests.shell_frame_case import FrameCase, pump


def photo(path: str, size=(900, 1200), alpha=False) -> str:
    im = Image.new("RGBA" if alpha else "RGB", size, (0, 0, 0, 0) if alpha else (120, 150, 190))
    d = ImageDraw.Draw(im)
    w, h = size
    d.ellipse((w * .28, h * .2, w * .72, h * .58), fill=(222, 170, 135))
    d.ellipse((w * .1, h * .62, w * .9, h * 1.3), fill=(150, 60, 90))
    im.save(path)
    return path


class Initials(unittest.TestCase):
    def test_name_and_surname(self):
        for name, want in (("Ana Ribera", "AR"), ("Ana de la Ribera", "AR"), ("Ana María Ribera López", "AR"), ("Ana Ribera López", "AR"),
                           ("ana", "A"), ("", ""), ("  ", ""), ("Óscar Ñu", "ÓÑ"), ("De la", "DL")):
            self.assertEqual(U.initials(name), want, name)


class Picture(unittest.TestCase):
    def test_small_copy_without_data_and_the_original_untouched(self):
        d = tempfile.mkdtemp()
        src = photo(os.path.join(d, "yo.jpg"), (3000, 2000))
        before = pathlib.Path(src).read_bytes()
        self.assertEqual(U.image_path(d), "")
        old = U.signature(d)
        p = U.set_image(d, src)
        self.assertEqual((U.image_path(d), Image.open(p).size, dict(Image.open(p).getexif())), (p, (512, 512), {}))
        self.assertEqual(pathlib.Path(src).read_bytes(), before)
        self.assertNotEqual(U.signature(d), old)
        U.set_image(d, photo(os.path.join(d, "logo.png"), (800, 200), True))          # un logo entra entero, sobre blanco
        self.assertEqual(Image.open(p).getpixel((2, 2)), (255, 255, 255))
        U.drop_image(d)
        self.assertEqual(U.image_path(d), "")

    def test_only_to_his_own_cloud(self):
        from storage import mirror as MR
        a = next(x for x in MR.areas(tempfile.mkdtemp(), {}) if x.key == "usuario")
        self.assertTrue(a.remote.endswith("usuario/imagen.png"))


class TopLeft(FrameCase):
    def setUp(self):
        super().setUp()
        self.u = self.sh.user
        self.u.watch.stop()
        self.u.cfg = self.u.button.cfg = tempfile.mkdtemp()
        self.f = self.on()
        self.u.show_snapshot(U.Snapshot("Ana Ribera", "ana@ejemplo.com", U.WARN, [
            U.Row("licence", U.OK, "Licencia activa", "PhootFlow Completo"), U.Row("cloud", U.OK, "Google Drive", "Conectado"),
            U.Row("copies", U.WARN, "Faltan 3 archivos", "Se copian solos", "Ver ›")]))
        pump()

    def tearDown(self):
        self.u.menu.close()

    def test_between_the_p_and_the_name(self):
        f, b = self.f, self.u.button
        self.assertTrue(b.isVisible())
        x = [w.geometry().center().x() for w in (f.b_p, f.sep, b, f.sep_user, f.b_name)]
        self.assertEqual(x, sorted(x))
        f.toggle("p")                                         # ya no está también en el menú de la P
        pump()
        self.assertFalse(f.pop.isAncestorOf(b))
        f.close_pop()
        f.tuck(True)
        pump()
        self.assertFalse(b.isVisible())
        f.tuck(False)
        f.set_on(False)
        pump()
        self.assertTrue(self.sh.menus.isAncestorOf(b))
        self.assertEqual(b.width(), 26)
        self.assertTrue(b.isVisible())

    def test_every_width_and_the_finger(self):
        for w, h in ((1366, 700), (1440, 900), (1920, 1000)):
            for mode, z in (("mouse", 32), ("pen", 38), ("touch", 44)):
                self.sh.menus.input.set_mode(mode, emit=True)
                self.sh.resize(w, h)
                self.f.refresh()
                pump(10)
                self.assertEqual(self.u.button.height(), z)
                self.assertLess(self.f.left.geometry().right(), self.f.right.geometry().left(), (w, mode))
        self.sh.menus.input.set_mode("mouse", emit=True)

    def test_menu_and_picture(self):
        u = self.u
        u.button.click()
        pump()
        self.assertTrue(u.menu.isVisible())
        self.assertEqual([k for k in u.menu.items][:4], ["picture", "licence", "cloud", "copies"])
        self.assertGreaterEqual(u.menu.x(), u.button.mapToGlobal(u.button.rect().topLeft()).x() - 1)
        with mock.patch("usuario_ui.QFileDialog.getOpenFileName", return_value=(photo(os.path.join(u.cfg, "yo.png")), "")):
            u.menu.items["picture"].click()
        pump()
        self.assertTrue(U.image_path(u.cfg))
        self.assertTrue(u.menu.isVisible())                   # se vuelve a abrir, con ella en grande
        c = u.button.grab().toImage().pixelColor(21, 12)
        self.assertGreater(c.red(), c.blue())                 # la cara, no el degradado
        u.menu.close()
        time.sleep(.3)
        bad = os.path.join(u.cfg, "rota.png")
        pathlib.Path(bad).write_bytes(b"nada")
        with mock.patch("usuario_ui.QMessageBox.warning") as warn:
            self.assertFalse(u.use_picture(bad))
        warn.assert_called_once()
        self.assertTrue(U.image_path(u.cfg))                  # la de antes se queda
        u._drop_picture()
        self.assertEqual(U.image_path(u.cfg), "")
