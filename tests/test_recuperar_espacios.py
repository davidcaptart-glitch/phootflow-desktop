"""Cierre inesperado → «¿Recuperarlos?» → Sí → cerrar sin tocar nada: lo recuperado tiene que estar en el disco.

Recorre **todos** los espacios registrados: uno nuevo entra solo en la prueba."""
import importlib
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

import workspaces.registry as R
from workspaces.project_store import AUTOSAVE, ProjectStore


def spaces() -> list:
    """(id, clase de la vista, almacén, código de la vista) de los espacios que guardan proyectos."""
    R.load_builtin()
    out = []
    for ws in R.all_workspaces():
        mod, cls = ws.view.split(":")
        try:
            sm = importlib.import_module(mod.rsplit(".", 1)[0] + ".store")
        except ModuleNotFoundError:
            continue
        with open(importlib.import_module(mod).__file__, encoding="utf-8") as f:
            out.append((ws.id, mod, cls, getattr(sm, "STORE", sm), f.read()))
    return out


class RecoverEverySpaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qa = QApplication.instance() or QApplication([])

    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.qs = QSettings(os.path.join(self.d, "qs.ini"), QSettings.IniFormat)

    def crash(self, store, cfg: str) -> tuple[str, str]:
        """Un proyecto guardado («Antes») con una copia de recuperación más nueva («Después»)."""
        doc = store.normalize({"id": "p1", "name": "Antes"}) if hasattr(store, "normalize") else None
        if doc is None:
            import tattoo.model as TM
            doc = TM.new_project("Antes")
        store.save(cfg, doc, version=False)
        path = store.path_of(cfg, doc["id"])
        os.utime(path, (1, 1))
        store.autosave(cfg, dict(doc, name="Después"))
        return doc["id"], path

    def test_every_space_keeps_what_it_recovers(self):
        seen = []
        for wid, mod, cls, store, src in spaces():
            if "autosave(" not in src:          # no deja copia de recuperación
                continue
            for yes in (True, False):
                with self.subTest(espacio=wid, recuperar=yes):
                    V = importlib.import_module(mod)
                    cfg = os.path.join(self.d, wid + str(yes))
                    pid, path = self.crash(store, cfg)
                    asked = []

                    def ask(*a, **k):
                        asked.append(a)
                        return yes
                    patches = [mock.patch.object(QMessageBox, "question", lambda *a, **k: (
                        asked.append(a), QMessageBox.Yes if yes else QMessageBox.No)[1])]
                    if hasattr(V, "QSettings"):
                        patches.append(mock.patch.object(V, "QSettings", lambda *a: self.qs))
                    for p in patches:
                        p.start()
                    try:
                        v = getattr(V, cls)(cfg)
                        for name in ("_ask", "_confirm"):
                            if hasattr(v, name):
                                setattr(v, name, ask)
                        v.open_path(path)
                        name = "Después" if yes else "Antes"
                        self.assertEqual(len(asked), 1)
                        self.assertEqual(v.doc["name"], name)
                        with open(path, encoding="utf-8") as f:       # ya, sin esperar a cerrar
                            self.assertEqual(json.load(f)["name"], name)
                        self.assertFalse(os.path.exists(path + AUTOSAVE))
                        if yes:
                            self.assertTrue(store.versions(cfg, pid), "lo de antes queda como versión")
                        v.shutdown()
                        self.assertEqual(store.load(cfg, pid)["name"], name)
                        v.deleteLater()
                    finally:
                        for p in patches:
                            p.stop()
            seen.append(wid)
        self.assertGreaterEqual(len(seen), 10)

    def test_no_space_does_it_its_own_way(self):
        """Quien ofrezca recuperar pasa por `recover`, que lo guarda en el momento."""
        for wid, _m, _c, _s, src in spaces():
            if "autosave(" in src:
                self.assertIn(".recover(", src, wid)
                self.assertNotIn(".discard_recovery(", src, wid)

    def test_disk_error_asks_again(self):
        """Si no se puede guardar lo recuperado, la copia no se borra."""
        store = ProjectStore("x", ".pfx", lambda d: dict({"id": "p1", "name": ""}, **d), lambda: "p2")
        pid, path = self.crash(store, self.d)
        with mock.patch.object(ProjectStore, "save", side_effect=OSError("disco lleno")):
            doc = store.recover(self.d, pid, store.load(self.d, pid), lambda: True)
        self.assertEqual(doc["name"], "Después")
        self.assertIsNotNone(store.recovery(self.d, pid))


class RecoverFlowTest(unittest.TestCase):
    def test_flow_says_it_is_not_saved(self):
        """FLOW conserva la copia hasta guardar, pero decía «Guardado» nada más recuperar."""
        import flow as F
        import flow_model as FM
        import flow_store as FS
        qa = QApplication.instance() or QApplication([])
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        v = F.FlowView(d)
        doc = FM.new_document("Antes", FM.MULTIPAGE)
        path = FS.save(d, doc)
        os.utime(path, (1, 1))
        FS.autosave(d, dict(doc, name="Después"), path)
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            v.open_path(path)
        self.assertEqual(v.doc["name"], "Después")
        self.assertTrue(v.hist.dirty())
        v.shutdown()
        self.assertEqual(FS.recovery(path)["name"], "Después")
        v.save_now()
        self.assertEqual(FS.read(path)["name"], "Después")
        self.assertIsNone(FS.recovery(path))
        v.deleteLater()
        qa.processEvents()


if __name__ == "__main__":
    unittest.main()
