"""JOYERÍA, repaso de cierre: el recorrido de los cuatro tipos con el motor de verdad y lo que se rompe (disco lleno, archivo dañado u ocupado, cerrar a medias)."""
import errno
import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from PySide6.QtCore import QSettings

import flow_store as FS
from forms import engine as FE
from jewelry import project as PJ
from jewelry import shop as SH
from jewelry.view import JewelryView
from tests import test_jewelry_view as TV


class full_disk:
    """El disco se llena: nada se puede escribir."""
    def __enter__(self):
        def no(*_a, **_k):
            raise OSError(errno.ENOSPC, "No space left on device")
        self.p = mock.patch.object(FS, "_write_json", no)
        self.p.start()

    def __exit__(self, *_a):
        self.p.stop()


class Roturas(unittest.TestCase):
    wait, start, tearDown = TV.Base.wait, TV.Base.start, TV.Base.tearDown

    def setUp(self):
        TV.Base.setUp(self)
        self.said, self.asked, self.answer = [], [], False
        self.v._warn = self.said.append
        self.v._text = lambda *_a, **_k: "Taller"
        self.v._yes = lambda t: self.asked.append(t) or self.answer

    def path(self):
        return PJ.STORE.path_of(self.cfg, self.v.doc["id"])

    def test_a_full_disk_never_loses_the_piece(self):
        v = self.start()
        v.save_now()
        pid = v.doc["id"]
        with full_disk():
            v.set_metal("silver925")
            self.assertFalse(v.save_now())
            self.assertFalse(v.save_now())
            self.assertEqual(len(self.said), 1)                                  # se dice una vez
            self.assertIn("disco", self.said[0])
            self.assertNotIn("space", self.said[0])
            self.assertTrue(v.save_timer.isActive())
            for leave in (v.new_project, v.duplicate, lambda: v.open_project(pid), lambda: v.trips.copy(v.ring, "Otra")):
                n = len(self.asked)
                leave()
                self.assertEqual(len(self.asked), n + 1)
                self.assertEqual((v.doc["id"], v.ring["metal"]), (pid, "silver925"))
            self.assertIsNone(v.current_path())                                  # a otro módulo no va lo de antes
            v.save_version()
            v.new_shop()
        self.assertTrue(v.save_now())
        self.assertEqual(PJ.STORE.load(self.cfg, pid)["ring"]["metal"], "silver925")

    def test_closing_with_a_full_disk_asks_and_tries_again(self):
        v = self.start()
        v.save_now()
        v.ask = True
        with full_disk():
            v.set_metal("silver925")
            v.save_now()
        real, tries = v.save_now, []
        v.save_now = lambda: tries.append(1) or (len(tries) > 1 and real())
        self.answer = True
        v._last_save()
        self.assertEqual((len(tries), len(self.asked)), (2, 1))
        self.assertEqual(PJ.STORE.load(self.cfg, v.doc["id"])["ring"]["metal"], "silver925")
        v.ask = False

    def test_a_damaged_one_stays_in_the_list_and_comes_back(self):
        v = self.start()
        v.save_now()
        PJ.STORE.snapshot(self.cfg, v.doc, "buena")
        pid, p, name = v.doc["id"], self.path(), v.doc["name"]
        v.open_doc(PJ.new("Otra"))
        size = os.path.getsize(p)
        with open(p, "wb") as f:
            f.write(b"\0" * size)
        row = v.projects()[0]
        self.assertEqual((row["id"], row["name"]), (pid, name))
        v.gallery.open("mine")
        self.assertIn("dañada", v.gallery.picks.by[pid].sub)
        self.assertFalse(v.open_project(pid))                                    # no quiere: nada cambia
        self.assertNotEqual(v.doc["id"], pid)
        self.answer = True
        self.assertTrue(v.open_project(pid))
        self.assertEqual((v.doc["id"], v.doc["name"]), (pid, name))
        self.assertTrue([n for n in os.listdir(os.path.dirname(p)) if n.endswith(".dañado")])
        self.assertEqual(self.said, [])

    def test_damaged_without_versions_or_locked_is_said(self):
        v = self.start()
        v.save_now()
        pid, p = v.doc["id"], self.path()
        v.open_doc(PJ.new("Otra"))
        shutil.rmtree(PJ.STORE.versions_dir(self.cfg, pid), ignore_errors=True)
        with open(p, encoding="utf-8") as f:
            good = f.read()
        with open(p, "w", encoding="utf-8") as f:
            f.write(good[: len(good) // 2])
        self.answer = True
        self.assertFalse(v.open_project(pid))
        self.assertIn("no hay ninguna versión", self.said[-1])
        with open(p, "w", encoding="utf-8") as f:
            f.write(good)
        with mock.patch.object(PJ.STORE, "read", side_effect=PermissionError(errno.EACCES, "Permission denied", p)):
            self.assertFalse(v.open_project(pid))
        self.assertNotIn("denied", self.said[-1])
        with open(p, encoding="utf-8") as f:
            self.assertEqual(f.read(), good)                                     # ocupada no es dañada: no se toca
        self.assertTrue(v.open_project(pid))

    def test_a_file_that_is_not_one(self):
        v = self.start()
        pid = v.doc["id"]
        p = os.path.join(self.cfg, "x.pfjewel")
        for data in (b"", b"\0" * 300, b"{\"a\": 1", b"[]", b"{}"):
            with open(p, "wb") as f:
                f.write(data)
            self.assertFalse(v.open_path(p))
            self.assertNotIn("Expecting", self.said[-1])
        self.assertEqual(v.doc["id"], pid)

    def test_the_way_back_and_forth(self):
        v = self.start()
        v.save_now()
        first = json.dumps(v.doc["ring"], sort_keys=True)
        v.set_metal("silver925")
        v.set_size(60.0)
        last = json.dumps(v.doc["ring"], sort_keys=True)
        v.undo()
        v.undo()
        self.assertEqual(json.dumps(v.doc["ring"], sort_keys=True), first)
        v.redo()
        v.redo()
        v.save_now()
        pid = v.doc["id"]
        v.open_doc(PJ.new("Otra"))
        v.open_project(pid)
        self.assertEqual(json.dumps(v.doc["ring"], sort_keys=True), last)

    def test_a_locked_file_is_not_half_written(self):
        """El PDF abierto en otro programa: se dice, el de antes queda entero y no se apunta como entregado."""
        v = self.start()
        out = os.path.join(self.cfg, "ficha.pdf")
        with open(out, "wb") as f:
            f.write(b"%PDF la buena")
        with mock.patch("os.replace", side_effect=PermissionError(errno.EACCES, "Permission denied", out)):
            v.deliver._write_files([("shop", out)])
            self.wait(lambda: self.said, 30)
        self.assertIn("No se ha guardado", self.said[-1])
        with open(out, "rb") as f:
            self.assertEqual(f.read(), b"%PDF la buena")
        self.assertEqual(v.doc["log"], [])
        self.assertEqual([n for n in os.listdir(self.cfg) if "ficha" in n], ["ficha.pdf"])

    def test_half_of_them_saved_is_told_apart(self):
        """Se llena a mitad de los tres: el que ya está se apunta, y se dice cuál falta."""
        from jewelry import sheet as SE
        v = self.start()
        rows = [(k, os.path.join(self.cfg, k + ".pdf")) for k in ("shop", "client")]
        with mock.patch.object(SE, "client", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            v.deliver._write_files(rows)
            self.wait(lambda: self.said, 30)
        self.assertIn("Falta «ficha del cliente»", self.said[-1])
        self.assertEqual([x["kind"] for x in v.doc["log"]], ["shop"])

    def test_a_short_pdf_or_photo_never_counts(self):
        from PySide6.QtGui import QImage

        from jewelry import photos as P
        from jewelry import sheet as SE
        out = os.path.join(self.cfg, "corta.pdf")

        class G:
            p = mock.Mock(isActive=lambda: False)

            def end(self):
                pass

        def fill(tmp):
            with open(tmp, "wb") as f:
                f.write(b"%PDF-1.4 a medias")
            return G()
        with self.assertRaises(OSError):
            SE._save(out, fill)
        self.assertFalse([n for n in os.listdir(self.cfg) if "corta" in n])
        v = self.start()
        im = QImage(40, 40, QImage.Format.Format_RGB32)
        im.fill(0)
        src = os.path.join(self.cfg, "f.png")
        im.save(src)
        self.assertTrue(P.keep(self.cfg, v.doc["id"], v.ring, "whole", src))
        with mock.patch.object(P.os, "replace", side_effect=OSError(errno.ENOSPC, "")):
            self.assertEqual(P.keep(self.cfg, v.doc["id"], v.ring, "close", src), "")
        self.assertEqual(list(P.album(self.cfg, v.doc)), ["whole"])

    def test_a_shop_that_is_gone_is_said(self):
        v = self.start()
        v.save_now()
        pid = v.doc["id"]
        os.remove(os.path.join(PJ._shops(self.cfg), v.doc["shop"] + ".json"))
        told = []
        v.toast = told.append
        v.open_project(pid)
        self.assertIn("El taller de esta joya no está", told[-1])

    def test_render_without_room(self):
        from render3d import scene_glb
        v = self.start()
        v.photos.cur = v.ring
        with mock.patch.object(scene_glb, "export", side_effect=OSError(errno.ENOSPC, "No space left on device")):
            v.photos.to_render()
        self.assertIn("RENDER", self.said[-1])


@unittest.skipUnless(FE.find(), "sin el motor de FORMS")
class Recorrido(unittest.TestCase):
    """De la primera pantalla a los tres archivos, con el motor de verdad; cerrar y volver a abrir."""

    def wait(self, fn, seconds=150):
        end = time.time() + seconds
        while time.time() < end and not fn():
            TV.app.processEvents()
            time.sleep(0.01)
        self.assertTrue(fn(), self.v.trouble or self.said)

    def view(self):
        v = JewelryView(self.cfg, ask=False, settings=self.qs)
        v._warn = self.said.append
        return v

    def walk(self, begin):
        self.cfg, self.said = tempfile.mkdtemp(), []
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.qs = QSettings(os.path.join(self.cfg, "q.ini"), QSettings.IniFormat)
        v = self.v = self.view()
        begin(v)
        shop = TV.full_shop()
        SH.put(shop, "shrink", 1.5, v.ring["metal"])
        SH.put(shop, "thin", 0.5)
        PJ.save_shop(self.cfg, shop)
        v.use_shop(shop)
        self.wait(v.solid_ok)
        self.assertGreater(v.weight("finished").low, 0)
        rows = [(k, os.path.join(self.cfg, k + e)) for k, e in (("print", ".3mf"), ("shop", ".pdf"), ("client", ".pdf"))]
        if v.deliver.blocked():
            self.why = v.deliver.blocked()
            rows = rows[1:]
        for p in ("stones", "check", "cost", "photos", "deliver"):
            v.frame.go(p)
        v.deliver._write_files(rows)
        self.wait(lambda: len(v.doc["log"]) == len(rows) or self.said)
        self.assertEqual(self.said, [])
        for _k, p in rows:
            self.assertGreater(os.path.getsize(p), 500)
        w, pid = v.weight("finished").low, v.doc["id"]
        v.shutdown()
        v = self.v = self.view()
        self.assertTrue(v.open_project(pid))
        self.wait(v.solid_ok)
        self.assertAlmostEqual(v.weight("finished").low, w, places=6)
        self.assertEqual(len(v.doc["log"]), len(rows))
        v.shutdown()
        return len(rows)

    def test_ring(self):
        self.assertEqual(self.walk(lambda v: (v.gallery.choose("sol6"), v.gallery.go())), 3)

    def test_pendant(self):
        self.walk(self.piece("pendant"))

    def test_earrings(self):
        self.walk(self.piece("earrings"))

    def test_bracelet(self):
        self.walk(self.piece("bracelet"))

    @staticmethod
    def piece(kind):
        from jewelry import pieces as PC
        return lambda v: v.gallery.start.picks[kind].picked.emit(next(iter(PC.BASES[kind])))


if __name__ == "__main__":
    unittest.main()
