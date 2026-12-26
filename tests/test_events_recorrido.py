"""EVENTS de punta a punta con la ventana real y una sesión dibujada: abrir, analizar, revisar, cerrar a mitad, exportar, cambiar algo y volver
a exportar, personas y la carpeta movida de sitio. Con más fotos: `docs/events_cierre.md`."""
import hashlib
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401
from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox  # noqa: E402

import engine as E  # noqa: E402
import entitlements as EN  # noqa: E402
import export_state as ES  # noqa: E402

N = 14


def shas(folder):
    out = {}
    for f in os.listdir(folder) if os.path.isdir(folder) else ():
        if f.lower().endswith(".jpg"):
            with open(os.path.join(folder, f), "rb") as fh:
                out[f] = hashlib.sha1(fh.read()).hexdigest()
    return out


def stats(out):
    got = {}
    for sub in E.OUTPUT_DIRS:
        for r, _d, fs in os.walk(os.path.join(out, sub)):
            for f in fs:
                s = os.stat(os.path.join(r, f))
                got[os.path.relpath(os.path.join(r, f), out)] = (s.st_size, s.st_mtime_ns)
    return got


class Walk(unittest.TestCase):
    def setUp(self):
        import app as A
        from tests import pick_session as PS
        self.root = tempfile.mkdtemp()
        self.src = os.path.join(self.root, "Torneo de prueba")
        PS.build(self.src, N)
        for p in (mock.patch.object(A, "CFG_DIR", os.path.join(self.root, "cfg")), mock.patch.object(A.Main, "load_models", lambda s: None),
                  mock.patch.object(A.Main, "check_update", lambda s, m: None), mock.patch.object(A.Shell, "remember_start", False)):
            p.start()
            self.addCleanup(p.stop)
        self.A, self.first, self.said, self.answer, self.sh = A, shas(self.src), [], None, None
        self.review = lambda d: d.reject()
        A.make_app()
        self.t = QTimer()                                   # contesta los diálogos como lo haría la persona
        self.t.setInterval(30)
        self.t.timeout.connect(self.robot)
        self.t.start()
        self.start()

    def tearDown(self):
        self.t.stop()
        self.stop()
        shutil.rmtree(self.root, True)

    def robot(self):
        w = QApplication.activeModalWidget()
        if w is None or w.property("robot"):
            return
        w.setProperty("robot", True)
        if isinstance(w, QMessageBox):
            self.said.append(w.text())
            b = next((b for b in w.buttons() if b.text() == self.answer), None) or w.defaultButton() or w.buttons()[0]
            b.click()
        elif type(w).__name__ == "ReviewDialog":
            self.review(w)
        elif isinstance(w, QDialog):
            w.accept()

    def start(self):
        self.sh = self.A.Shell()
        self.sh._ent = EN.Entitlements(None)
        self.sh.apply_rights()
        self.sh.show()
        self.m = self.sh.events
        self.m.c_review.setChecked(False)

    def stop(self):
        if self.sh is not None:
            if self.m.prog_panel is not None:
                self.m.prog_panel.close()
            self.sh.close()
            self.pump(lambda: False, .1)
            self.sh.deleteLater()
            self.sh = None

    def pump(self, cond, secs=90):
        t = time.time()
        while not cond() and time.time() - t < secs:
            QApplication.processEvents()
            time.sleep(.005)
        return cond()

    def ready(self):
        self.assertTrue(self.pump(lambda: any(p.thumb for p in self.m.photos) and self.m.worker is None and not self.m._threads))

    def export(self):
        """Exportar; devuelve los JPG de salida que han cambiado o aparecido."""
        was = stats(self.out)
        self.m.start_export()
        self.ready()
        now = stats(self.out)
        return {k for k, v in now.items() if was.get(k) != v}

    def mine(self):
        return {os.path.basename(p.path): (p.keep, p.best, p.fav) for p in self.m.photos if p.reviewed}

    def test_whole_walk(self):
        self.out = os.path.join(self.src, "Editadas")
        self.sh.open_folder_in(self.src, "events", session_type="deporte")
        self.ready()
        self.assertEqual(shas(self.src), self.first)         # analizar no toca nada

        # revisar a medias, cerrar y volver
        def some(d):
            for i in range(6):
                if i == 2:
                    d.set_fav(True)
                d.decide(i != 1)
            d.reject()
        self.review = some
        self.m.open_review(0)
        was = self.mine()
        self.assertEqual(len(was), 6)
        self.stop()
        at = []
        self.review = lambda d: (at.append(d.photos.index(d.cur())), d.reject())
        self.start()
        self.sh.open_folder(self.src)
        self.ready()
        self.assertTrue(self.pump(lambda: at, 10))           # la revisión se abre sola donde se dejó
        self.assertEqual((self.mine(), at), (was, [6]))

        # exportar: justo las aprobadas; los originales, idénticos
        for p in self.m.photos:
            p.keep = p.keep or not p.reviewed
        self.m.save_review(force=True)
        self.export()
        keep = [p for p in self.m.photos if p.keep]
        color = os.path.join(self.out, "Entrega", "Color")
        self.assertEqual(set(os.listdir(color)), {p.name + ".jpg" for p in keep})
        self.assertEqual({**shas(self.src), **shas(os.path.join(self.src, "Descartadas"))}, self.first)

        # otra vez sin cambios: nada
        self.assertEqual(self.export(), set())
        self.assertIn("ya estaba al día", self.m.status.text())

        # un recorte, un estilo, una descartada y un JPG borrado: solo esas
        a, b, c, d = keep[:4]
        a.best = next(k for k in a.crops if k != a.best)
        a.hand["best"] = True
        b.look = "Vintage"
        c.keep, c.reviewed = False, True
        os.remove(os.path.join(color, d.name + ".jpg"))
        self.m.save_review(force=True)
        new = self.export()
        self.assertTrue(all(any(p.name in k for p in (a, b, d)) for k in new), new)
        self.assertTrue({os.path.join("Entrega", "Color", p.name + ".jpg") for p in (a, b, d)} <= new)
        self.assertFalse(os.path.exists(os.path.join(color, c.name + ".jpg")))
        self.assertIn("«Retiradas»", self.m.status.text())
        self.assertEqual(self.said, [])

        # un ajuste de la sesión pregunta antes de rehacerlas todas
        self.m.apply_snapshot({"quality": 70})
        self.answer = "Cancelar"
        self.assertEqual(self.export(), set())
        self.answer = "Solo lo nuevo"
        self.assertEqual(self.export(), set())
        self.answer = "Volver a hacerlas"
        self.assertEqual(len([k for k in self.export() if k.startswith("Entrega")]), len(keep) - 1)
        self.assertEqual(len(self.said), 3)

        # personas: una carpeta por persona, y lo cambiado después también llega
        self.people(keep, c)

        # la descartada se recupera: su original vuelve de «Descartadas» y entra en la entrega
        self.assertFalse(os.path.exists(c.path))
        c.keep = True
        self.m.save_review(force=True)
        self.answer = None
        self.assertIn(os.path.join("Entrega", "Color", c.name + ".jpg"), self.export())
        self.assertTrue(os.path.exists(c.path))
        self.assertNotIn("fallaron", self.m.status.text())

        # la carpeta se muda con la sesión abierta: no se crea otra vacía y lo decidido viaja al abrirla en su sitio nuevo
        here, there = self.src, os.path.join(self.root, "Mudada", "Torneo de prueba")
        os.makedirs(os.path.dirname(there))
        shutil.move(here, there)
        b.fav = b.reviewed = True
        self.m.save_review(force=True)
        self.assertIn("Sin guardar", self.m.status.text())
        self.said.clear()
        self.m.start_export()
        self.assertIn("Ya no está la carpeta", self.said[0])
        self.assertFalse(os.path.exists(here))
        self.sh.open_folder(there)
        self.ready()
        self.assertTrue(next(p.fav for p in self.m.photos if p.name == b.name))
        self.assertFalse(os.path.exists(here))
        self.src, self.out = there, os.path.join(there, "Editadas")

        # cerrar, mover la carpeta y abrirla: ni se analiza ni se exporta de nuevo
        was = self.mine()
        self.stop()
        new = os.path.join(self.root, "Otro disco", "Torneo movido")
        os.makedirs(os.path.dirname(new))
        shutil.move(self.src, new)
        self.out = os.path.join(new, "Editadas")
        self.said.clear()
        self.start()
        with mock.patch.object(E, "analyze", side_effect=AssertionError("se ha vuelto a analizar")):
            self.sh.open_folder(new)
            self.ready()
        apart = [p for p in self.m.photos if E.is_apart(p)]  # las descartadas se ven, y se pueden recuperar
        self.assertTrue(apart)
        self.assertFalse(any(p.keep for p in apart))
        self.assertEqual(len(self.m.photos), N)
        now = self.mine()
        self.assertEqual({k: v for k, v in was.items() if k in now}, now)
        self.assertEqual((self.export(), self.said), (set(), []))
        x = apart[0]
        x.keep = x.reviewed = True
        self.assertIn(os.path.join("Entrega", "Color", x.name + ".jpg"), self.export())
        self.assertEqual(os.path.dirname(x.path), new)
        self.assertTrue(os.path.exists(x.path))

    def people(self, keep, gone):
        import people as P
        rng = np.random.default_rng(3)
        ids = P._unit(rng.normal(size=(2, 128)).astype(np.float32))
        for i, p in enumerate(self.m.photos):
            e = P._unit(ids[i % 2] + .3 * P._unit(rng.normal(size=128).astype(np.float32)))
            p.people = {"v": P.VERSION, "b": [[.1, .1, .3, .4, 90, .95, 200]], "e": P.encode(np.array([e]))}
        with mock.patch.dict(E.FACES, enabled=True):
            self.m.people_bar.rebuild()
            bar = self.m.people_bar
            pid = bar.people.assign[P.face_key(os.path.basename(keep[0].path), 0)]
            bar.people.names[pid] = "Marta"
            bar._index = bar.people.index()
            self.m.export_people([pid], True, True, False)
            self.ready()
            folder = os.path.join(self.out, "Personas", "Marta")
            have = {f for f in os.listdir(folder) if f.endswith(".jpg")}
            want = {p.name + ".jpg" for p in self.m.photos if p.keep and pid in bar._index.get(os.path.basename(p.path), ())}
            self.assertEqual(have, want)
            self.assertNotIn(gone.name + ".jpg", have)
            before = os.stat(os.path.join(folder, keep[0].name + ".jpg")).st_mtime_ns
            keep[0].look = "Vintage"
            self.m.save_review(force=True)
            self.m.export_people([pid], True, True, False)
            self.ready()
            self.assertNotEqual(os.stat(os.path.join(folder, keep[0].name + ".jpg")).st_mtime_ns, before)
            self.assertEqual(ES.plan(self.m.photos, self.m.settings(), self.out).all, [])


if __name__ == "__main__":
    unittest.main()
