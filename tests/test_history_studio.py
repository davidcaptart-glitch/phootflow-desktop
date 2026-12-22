"""Historial por acciones en Studio con la vista real: acción del registro, un regulador movido en la ventana (H2),
miniatura y Ctrl+Z/Ctrl+Y tras reabrir (CO-32/35)."""
import os
import sys
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests._history_env import APP, AB, HL, _Base, _pump  # noqa: E402,F401


def _wait(cond, secs: float = 30.0) -> bool:
    t0 = time.time()
    while not cond() and time.time() - t0 < secs:
        APP.processEvents()
        time.sleep(0.01)
    return cond()


class Studio(_Base):
    env = "studio"

    def setUp(self):
        super().setUp()
        import cv2
        import studio
        photos = os.path.join(self.tmp.name, "fotos")
        os.makedirs(photos)
        cv2.imwrite(os.path.join(photos, "a.jpg"),
                    (np.random.default_rng(0).random((200, 300, 3)) * 255).astype(np.uint8))
        self.v = studio.StudioView(os.path.join(self.tmp.name, "cfg"))
        self.v.resize(1400, 900)
        self.v.show()
        self.v.open_folder(photos)
        self.assertTrue(_wait(lambda: self.v.cur is not None and self.v.cur.path in self.v._proxy))
        self._idle()

    def tearDown(self):
        v = self.v
        v._save_timer.stop()
        v.shutdown()
        v.close()
        v.deleteLater()
        _pump()
        super().tearDown()

    def _idle(self):
        _wait(lambda: getattr(self.v, "_shown_n", -1) >= self.v._req and not self.v._save_timer.isActive())
        _pump()

    def test_slider_thumbs_and_undo_after_reopen(self):
        v = self.v
        it = v.cur
        e0 = it.settings.get("exposure", 0)                          # la exposición automática al abrir
        self.assertTrue(AB.run("studio.develop.bw"))                 # con el nombre de la acción
        bw = AB.R.get("studio.develop.bw").name
        self.assertEqual(self.labels()[-1], bw)
        self._idle()
        r = v.rows["exposure"]
        r.set_value(0.5)                                              # el regulador de la ventana, al soltarlo
        v._set("exposure", 0.5, final=True)
        self._idle()                                                  # se apunta al guardarse
        self.assertTrue(self.labels()[-1].startswith(r.lab.text()))
        self.assertEqual(len(self.labels()), 3)                       # Abrir, B/N, Exposición
        self.assertTrue(self.cursor()["thumb"])                       # la miniatura, ya con el cambio
        v.undo()
        self.assertEqual(it.settings.get("exposure"), e0)
        self.assertEqual(self.cursor()["label"], bw)
        v.redo()
        self._idle()
        self.assertEqual(len(self.labels()), 3)                       # deshacer y rehacer no apuntan de más
        self.reopen()
        it.history, it.redo = [], []                                  # recién abierta: pila vacía
        v.undo()                                                      # sigue por el historial
        self.assertEqual(it.settings.get("exposure"), e0)
        self.assertTrue(it.settings.get("bw"))
        v.undo()
        self.assertFalse(it.settings.get("bw"))
        v.redo()
        v.redo()
        self.assertEqual(it.settings.get("exposure"), 0.5)
        self._idle()

    def test_virtual_copy_is_a_branch(self):
        """Una copia virtual trabaja en su rama («Copia 1») del historial de la foto, desde donde estaba la foto."""
        v = self.v
        photo = v.cur
        v._set("exposure", 0.5, final=True)
        self._idle()
        fid, _ = self.tr().current()
        main = self.st.active(fid)["id"]
        at_copy = self.st.active(fid)["cursor"]
        v.new_virtual_copy()
        self._idle()
        cp = v.cur
        self.assertEqual(cp.copy, 1)
        v._set("contrast", 30, final=True)
        self._idle()
        fid2, _ = self.tr().current()
        self.assertEqual(fid2, fid)                                   # el mismo historial que la foto
        b = self.st.active(fid)
        self.assertEqual(b["name"], "Copia 1")
        self.assertEqual(b["base"], at_copy)                          # nace donde estaba la foto
        self.assertTrue(self.labels()[-1].startswith(v.rows["contrast"].lab.text()))
        v.film.setCurrentRow(next(i for i, x in enumerate(v.items) if x is photo))
        _pump()
        self._idle()
        v._set("exposure", 1.0, final=True)                           # la foto sigue en su rama
        self._idle()
        self.assertEqual(self.st.active(fid)["id"], main)
        self.assertFalse(any(x.startswith(v.rows["contrast"].lab.text()) for x in self.labels()))   # no es de aquí
        self.reopen()                                                  # otro día, en la copia: su rama
        v.film.setCurrentRow(next(i for i, x in enumerate(v.items) if x is cp))
        _pump()
        self._idle()
        cp.history, cp.redo = [], []
        v.undo()                                                       # deshace lo de la copia, no lo de la foto
        self.assertEqual(cp.settings.get("contrast"), 0)
        self.assertEqual(cp.settings.get("exposure"), 0.5)
        self.assertEqual(self.st.active(fid)["name"], "Copia 1")

    def test_snapshot_is_a_milestone(self):
        """Una instantánea es un hito del historial de su foto (D-101): se mueve al actualizarla, cambia de nombre
        y se quita con ella."""
        from unittest import mock
        import studio
        v = self.v
        v._set("exposure", 0.5, final=True)
        self._idle()
        with mock.patch.object(studio.QInputDialog, "getText", return_value=("Cálida", True)):
            v.take_snapshot()
        fid, _ = self.tr().current()
        ms = self.st.milestones(fid)
        self.assertEqual([m["name"] for m in ms], ["Cálida"])
        at = ms[0]["action"]
        self.assertEqual(at, self.st.active(fid)["cursor"])            # en la acción de ahora
        v._set("contrast", 20, final=True)
        self._idle()
        v._hist_snapshot("mark", "Cálida")                             # «Actualizar con los ajustes de ahora»
        ms = self.st.milestones(fid)
        self.assertEqual([m["name"] for m in ms], ["Cálida"])
        self.assertNotEqual(ms[0]["action"], at)                       # se movió: uno solo
        with mock.patch.object(studio.QInputDialog, "getText", return_value=("Fría", True)):
            v.take_snapshot()                                          # en la misma acción: los dos
        self.assertEqual([m["name"] for m in self.st.milestones(fid)], ["Cálida", "Fría"])
        v._hist_snapshot("rename", "Cálida", "Templada")
        self.assertEqual([m["name"] for m in self.st.milestones(fid)], ["Templada", "Fría"])
        v._hist_snapshot("unmark", "Templada")
        v._hist_snapshot("unmark", "Fría")
        self.assertEqual(self.st.milestones(fid), [])

    def test_manual_milestone_and_snapshot_share_an_action(self):
        """Un hito puesto a mano y una instantánea en la misma acción conviven: quitar uno deja el otro, en los dos
        órdenes, y el puesto a mano sigue protegido de la limpieza."""
        from unittest import mock
        import studio
        v = self.v
        v._set("exposure", 0.5, final=True)
        self._idle()
        fid, _ = self.tr().current()
        at = self.st.active(fid)["cursor"]
        self.st.add_milestone(fid, "Versión para el cliente", at)                   # a mano, primero
        with mock.patch.object(studio.QInputDialog, "getText", return_value=("Cálida", True)):
            v.take_snapshot()
        ms = self.st.milestones(fid)
        self.assertEqual([(m["action"], m["name"], m["origin"]) for m in ms],
                         [(at, "Versión para el cliente", ""), (at, "Cálida", v.SNAP_TAG)])
        v._hist_snapshot("unmark", "Cálida")                                        # borrar la instantánea
        self.assertEqual([m["name"] for m in self.st.milestones(fid)], ["Versión para el cliente"])
        self.assertIn(at, self.st.protected(fid))
        with mock.patch.object(studio.QInputDialog, "getText", return_value=("Fría", True)):
            v.take_snapshot()                                                       # al revés: quitar el manual
        self.st.remove_milestone(at)
        self.assertEqual([(m["name"], m["origin"]) for m in self.st.milestones(fid)], [("Fría", v.SNAP_TAG)])
        tl = self.st.timeline(fid)
        rows = [r for s_ in tl["sessions"] for h in s_["hours"] for r in h["items"] if r["milestone"]]
        self.assertEqual(rows[0]["milestone"]["name"], "Fría")


if __name__ == "__main__":
    unittest.main()
