"""La ventana «Escanear»: las fotos, el progreso, el tamaño, y que un rostro o un antebrazo ni se escanean sin permiso ni salen de su sitio."""
import os
import tempfile
import time
import unittest
import unittest.mock as mock
from pathlib import Path

import tests._qt_env as QE
import numpy as np

APP = QE.app()
import scan_ui as U  # noqa: E402
from scan import build as B  # noqa: E402
from scan import session as SE  # noqa: E402
from scan import store as ST  # noqa: E402
from tests.test_scan_receive import OK, jpeg  # noqa: E402

def box():
    """Una caja de 2 × 3 × 1: alto 3."""
    P = np.array([[x, y, z] for x in (0, 2) for y in (0, 3) for z in (0, 1)], float)
    Q = np.array([[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1], [2, 3, 7, 6], [0, 2, 6, 4], [1, 5, 7, 3]])
    N = P - P.mean(0)
    return B.Model(P, Q, N / np.linalg.norm(N, axis=1, keepdims=True), np.tile([[0, 0], [1, 0], [1, 1], [0, 1]], (6, 1)).reshape(-1, 4, 2).astype(float),
                   np.full((8, 8, 3), 120, np.uint8), None, {"photos": 24, "used": 22, "notes": [], "weak": [
                       {"why": "gap", "text": "Falta un trozo a la altura del objeto.", "near": "0001.jpg", "turn": 40.0, "tilt": 0}]})


class FakeRx:
    pair, key, left = "p1", b"k" * 32, 1800

    def __init__(self, on, kinds):
        self.on, self.a, self.off = on, None, False
        FakeRx.last = self

    def start(self):
        return "http://192.168.0.2:1/x"

    def qr(self):
        return np.zeros((40, 40), np.uint8)

    def arrival(self):
        return self.a

    def stop(self):
        self.off = True


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = t.name
        for p in (mock.patch.object(ST, "bench_root", lambda: os.path.join(t.name, "mesa")), mock.patch.object(U.RX, "Receiver", FakeRx),
                  mock.patch.object(U, "QSettings", lambda *_: self), mock.patch.object(SE, "ready", lambda s, i: "" if len(s.load(i)["photos"]) >= 3 else "Faltan fotos."),
                  mock.patch.object(SE.B, "reconstruct", self.build), mock.patch("library.exports.record_export", lambda *a, **k: self.told.append((a, k)))):
            p.start()
            self.addCleanup(p.stop)
        self.vals, self.said, self.told, self.asked, self.yes = {}, [], [], [], True
        self.how = lambda *a: box()
        self.w = U.ScanWindow(self.dir)
        self.w._say = self.said.append
        self.w._ask = lambda t, y: (self.asked.append(t), self.yes)[1]
        self.addCleanup(self.close)
        self.photos = []
        for i in range(4):
            p = Path(self.dir, f"foto {i}.jpg")
            p.write_bytes(jpeg(i, True))
            self.photos.append(str(p))

    def value(self, k, d=None, _t=None):                       # hace de QSettings
        return self.vals.get(k, d)

    def setValue(self, k, v):
        self.vals[k] = v

    def build(self, photos, work, measure, **kw):
        return self.how(photos, work, kw)

    def close(self):
        self.w.shutdown()
        self.w.deleteLater()
        APP.processEvents()

    def wait(self):
        t = time.time()
        while self.w.job is not None:
            APP.processEvents()
            time.sleep(0.002)
            self.assertLess(time.time() - t, 20, "no acaba")
        APP.processEvents()

    def bring(self, kind="object"):
        self.assertTrue(self.w.new(kind))
        with mock.patch.object(U.QFileDialog, "getOpenFileNames", return_value=(self.photos, "")):
            self.w.pick_photos()
            self.wait()


class Objects(Base):
    def test_from_photos_to_a_sized_model(self):
        before = [Path(p).read_bytes() for p in self.photos]
        self.bring()
        self.assertEqual((self.w.stack.currentIndex(), self.w.b_make.isEnabled(), len(self.w.s.load(self.w.sid)["photos"])), (U.TAKE, True, 4))
        self.assertEqual([Path(p).read_bytes() for p in self.photos], before)
        self.w.make()
        self.assertEqual((self.w.stack.currentIndex(), FakeRx.last.off), (U.WORK, True))
        self.wait()
        self.assertEqual((self.w.stack.currentIndex(), self.w.size_say.text()), (U.SHOW, "Aún no tiene tamaño"))
        self.assertFalse(self.w.outs["sculpt"].isEnabled())
        self.assertFalse(self.w.b_size.isEnabled())
        self.assertEqual(self.w.weak.count(), 1)
        self.w.mm.setValue(90)
        self.w.what2.setCurrentIndex(self.w.what2.findData("width"))
        self.assertFalse(self.w.b_size.isEnabled())                                          # falta la segunda
        self.w.mm2.setValue(67.1)
        self.w.put_size()
        d = self.w.s.load(self.w.sid)
        self.assertEqual((d["size"], self.said), ([60, 90, 30], []))
        self.assertLess(abs(d["error"]), 0.001)
        self.assertIn("cuadra", self.w.told.text())
        self.assertTrue(self.told[0][0][0].endswith("modelo.glb"))
        from library import models3d as M3
        self.assertEqual([round(v) for v in M3.read(SE.model_file(self.w.s, self.w.sid))[0]["size_mm"]], [60, 90, 30])

    def test_two_points_keep_their_meaning(self):
        self.bring()
        self.w.make()
        self.wait()
        self.w.what.setCurrentIndex(self.w.what.findData("points"))
        self.w.mm.setValue(50)
        self.assertFalse(self.w.b_size.isEnabled())
        k = SE.NO_SIZE / 3
        self.w._marked({"a": [0, 0, 0], "b": [2 * k, 0, 0]})                                  # el borde de abajo: 2 de las 3 partes del alto
        self.assertTrue(self.w.b_size.isEnabled())
        for _ in range(2):                                                                   # la segunda vez el modelo ya tiene otro tamaño
            self.w.put_size()
            self.assertEqual(self.w.s.load(self.w.sid)["size"], [50, 75, 25])

    def test_cancel_and_failure_keep_the_photos_and_the_model(self):
        self.bring()
        self.w.make()
        self.wait()
        self.w.show_take()

        def slow(_p, _w, kw):
            while True:
                kw["progress"](0.4, "Emparejando las fotos")
                if kw["cancelled"]():
                    raise B.Cancelled()
                time.sleep(0.005)
        self.how = slow
        self.w.make()
        t = time.time()
        while self.w.bar.value() != 400 and time.time() - t < 20:                            # con el PC cargado, el trabajo tarda en empezar
            APP.processEvents()
            time.sleep(0.005)
        self.assertEqual((self.w.bar.value(), self.w.doing.text()), (400, "Emparejando las fotos"))
        self.w.close()                                                                       # cerrar la ventana no para el trabajo
        self.assertIsNotNone(self.w.job)
        self.w.stop()
        self.wait()
        self.assertEqual((self.said, self.w.stack.currentIndex()), ([], U.TAKE))

        def bad(*_a):
            raise U.ScanError("Se han podido situar 3 fotos.")
        self.how = bad
        self.w.make()
        self.wait()
        self.assertEqual(self.said, ["Se han podido situar 3 fotos."])
        self.assertTrue(self.w.s.has(self.w.sid, SE.RAW))
        self.assertEqual(len(self.w.s.load(self.w.sid)["photos"]), 4)

    def test_from_the_phone(self):
        self.w.new("object")
        self.w._arrived("photo")                                                             # sin nada aún: no pasa nada
        good, n = {f"fotos/{i:04d}.jpg": jpeg(i) for i in range(1, 5)}, mock.Mock()
        n.photos, n.info, n.bad, n.expected, n.text = good, {"kind": "object", "photos": []}, [], 4, lambda: "Han llegado las 4 fotos."
        FakeRx.last.a = n
        self.w._arrived("photo")
        self.assertIn("4 de 4", self.w.came.text())
        self.w._arrived("done")
        self.assertEqual((len(self.w.s.load(self.w.sid)["photos"]), self.w.b_make.isEnabled(), FakeRx.last.off), (4, True, True))

    def test_forever(self):
        self.bring()
        sid, home = self.w.sid, self.w.s.folder(self.w.sid)
        self.w.show_list()
        self.yes = False
        self.w.delete(sid)
        self.assertTrue(os.path.isdir(home))
        self.yes = True
        self.w.delete(sid)
        self.assertFalse(os.path.exists(home))
        self.assertEqual(self.w.rows.count(), 0)


class People(Base):
    def test_off_by_default_and_asks_every_time(self):
        self.assertFalse(self.w.cards["face"][1].isEnabled())
        self.assertFalse(self.w.new("face"))
        self.assertEqual(self.w.s.listing(), [])
        self.w.people.setChecked(True)
        self.assertEqual((len(self.asked), self.vals[U.PRIVATE_ON]), (1, True))
        calls = []
        self.w._permission = lambda k: (calls.append(k), None)[1]
        self.assertFalse(self.w.new("forearm"))
        self.w._permission = lambda k: (calls.append(k), OK)[1]
        self.assertTrue(self.w.new("forearm"))
        self.w.show_list()
        self.assertTrue(self.w.new("face"))
        self.assertEqual(calls, ["forearm", "forearm", "face"])

    def test_saying_no_leaves_it_off(self):
        self.yes = False
        self.w.people.setChecked(True)
        self.assertEqual((self.w.people.isChecked(), self.vals.get(U.PRIVATE_ON)), (False, False))

    def test_both_boxes(self):
        d = U.PermissionDialog("face")
        ok = d.bb.button(U.QDialogButtonBox.Ok)
        d.adult.setChecked(True)
        self.assertFalse(ok.isEnabled())
        d.agrees.setChecked(True)
        self.assertTrue(ok.isEnabled())
        self.assertEqual((d.consent()["adult"], d.consent()["agrees"]), (True, True))
        d.deleteLater()

    def test_nothing_in_the_clear_and_nowhere_to_go(self):
        self.vals[U.PRIVATE_ON] = True
        self.w.people.setChecked(True)
        self.w._permission = lambda k: OK
        self.w.shell = mock.Mock()
        self.bring("forearm")
        self.w.make()
        self.wait()
        self.w.mm.setValue(90)
        self.w.put_size()
        home = Path(self.w.s.folder(self.w.sid))
        for f in home.rglob("*"):
            if f.is_file():
                b = f.read_bytes()
                self.assertFalse(b[:2] == b"\xff\xd8" or b[:4] in (b"glTF", b"PK\3\4") or b"Prueba" in b, f.name)
        self.assertEqual((self.told, os.listdir(os.path.join(self.dir, "mesa"))), ([], []))
        self.assertEqual([k for k, b in self.w.outs.items() if not b.isHidden()], ["tattoo", "export"])
        with self.assertRaises(U.ScanError):
            SE.model_file(self.w.s, self.w.sid)
        self.yes = False
        with mock.patch("free_export_ui.deny", return_value=False), mock.patch.object(U.QFileDialog, "getSaveFileName") as ask:
            self.w.out("export")
            ask.assert_not_called()

    def test_into_tattoo_encrypted(self):
        import tattoo.model as TM
        from tattoo import placement as PL
        from tattoo import stage as TG
        from tattoo import store as TS
        s = self.w.s
        sid = s.create("forearm", "Ana", OK)
        s.put(sid, SE.RAW, box().dump())
        SE.size(s, sid, {"what": "height", "mm": 240})
        doc = TM.new_project("Brazo") if hasattr(TM, "new_project") else TM.normalize({})
        with SE.lent(s, sid) as p:
            m = TS.add_scan(self.dir, doc, p, True, None, "Ana", False)
        self.assertEqual((m["origin"], m["private"], os.path.exists(p)), ("", True, False))
        self.assertNotIn(b"glTF", Path(m["path"]).read_bytes()[:64])
        sc, _i = TG.read_model(m["path"])
        self.assertAlmostEqual(TG.size_mm(sc)[1], 240, places=2)
        self.assertEqual(os.listdir(os.path.join(self.dir, "mesa")), [])
        os.remove(os.path.join(os.path.dirname(m["path"]), TS.KEYFILE))
        with self.assertRaisesRegex(PL.SurfaceError, "solo se abre"):
            TG.read_model(m["path"])


class Sweep(Base):
    def test_only_what_nobody_uses(self):
        top = Path(self.dir, "mesa")
        for n in (f"{os.getpid()}-uno", "4294967290-dos", "suelto"):
            (top / n).mkdir(parents=True)
        self.assertEqual(ST.sweep(), 2)
        self.assertEqual(os.listdir(top), [f"{os.getpid()}-uno"])


if __name__ == "__main__":
    unittest.main()
