"""LIBRARY reconoce una sesión de Events movida por su contenido (`library.moves`): mover, copiar, disco externo
desconectado, mover dos veces y lo que queda huérfano. Carpetas y archivos sintéticos."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

from library import adapters as A
from library import catalog as C
from library import modules as M
from library import moves as MV


def make_session(folder: str, n: int = 6) -> str:
    work = os.path.join(folder, "Editadas", ".phootflow")
    os.makedirs(work)
    rows = {}
    for i in range(n):
        name = f"DSC{i:04d}.ARW"
        rows[name] = {"sig": 1, "data": {"when": "2026-06-01T12:00:00"}}
        with open(os.path.join(folder, name), "wb") as f:
            f.write(b"raw %d" % i)
    with open(os.path.join(work, "analisis.json"), "w") as f:
        json.dump(rows, f)
    with open(os.path.join(work, "revision.json"), "w") as f:
        json.dump({k: {"keep": True} for k in rows}, f)
    return folder


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cfg = os.path.join(self.tmp, "cfg")
        os.makedirs(self.cfg)
        self.a = make_session(os.path.join(self.tmp, "Fotos", "Boda Ana"))
        M.add_session(self.cfg, self.a)
        self.cat = C.Catalog.for_cfg(self.cfg)
        self.cat.refresh()
        self.ana = self.cat.create_entity("client", "Ana")["ref"]
        self.cat.relate(self.ana, "owns", A.session_ref(self.a))
        self.photo = os.path.join(self.a, "DSC0001.ARW")
        self.cat.update_asset(C.asset_id(self.photo), tags=["portada"])
        self.person = self.cat.create_entity("person", "Luis")["ref"]
        self.cat.relate(C.asset_ref(C.asset_id(self.photo)), "depicts", self.person)

    def tearDown(self):
        self.cat.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def photos_of_ana(self):
        return {os.path.dirname(x["path"]) for x in self.cat.find(related=[self.ana], limit=None)}

    def move(self, src, dst, add=True):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.move(src, dst)
        if add:
            M.add_session(self.cfg, dst)
        self.cat.refresh()



class Moves(Base):
    def test_mover(self):
        b = os.path.join(self.tmp, "Archivo", "2026", "Boda Ana")
        self.move(self.a, b)
        self.assertEqual(self.photos_of_ana(), {b})                           # el cliente sigue con sus fotos
        new = self.cat.asset(C.asset_id(os.path.join(b, "DSC0001.ARW")))
        self.assertIn("portada", new["tags"])
        ref = C.asset_ref(new["id"])
        self.assertTrue(any(r["object"] == self.person for r in self.cat.relations(ref)))
        self.assertEqual([C.norm_path(f) for f in M.known_sessions(self.cfg)], [C.norm_path(b)])
        self.assertTrue(self.cat.asset(C.asset_id(self.photo)))               # la ficha vieja no se borra
        self.assertEqual(MV.load(self.cfg)["moved"][-1]["how"], "auto")

    def test_copiar_no_roba(self):
        b = os.path.join(self.tmp, "Copia", "Boda Ana")
        shutil.copytree(self.a, b)
        M.add_session(self.cfg, b)
        self.cat.refresh()
        self.assertEqual(self.photos_of_ana(), {self.a})                      # la original sigue con lo suyo
        self.assertFalse(MV.proposals(self.cfg))
        self.assertEqual(len(M.known_sessions(self.cfg)), 2)                 # dos sesiones

    def test_disco_desconectado_se_propone(self):
        b = os.path.join(self.tmp, "Interno", "Boda Ana")
        shutil.copytree(self.a, b)
        hidden = self.a + ".fuera"
        os.rename(self.a, hidden)                                             # el disco «no está»
        M.add_session(self.cfg, b)
        with mock.patch.object(MV, "_drive_there", lambda f: C.norm_path(f) != C.norm_path(self.a)):
            self.cat.refresh()
        props = MV.proposals(self.cfg)
        self.assertEqual(len(props), 1)
        self.assertIn("disco", props[0]["why"])
        self.assertEqual(self.photos_of_ana(), set())                         # nada pasa solo
        os.rename(hidden, self.a)                                             # el disco vuelve: era una copia
        self.cat.refresh()
        self.assertFalse(MV.proposals(self.cfg))
        self.assertEqual(self.photos_of_ana(), {self.a})

    def test_aceptar_y_rechazar(self):
        b = os.path.join(self.tmp, "Interno", "Boda Ana")
        shutil.copytree(self.a, b)
        shutil.rmtree(self.a)
        M.add_session(self.cfg, b)
        with mock.patch.object(MV, "_drive_there", lambda f: False):
            self.cat.refresh()
        pid = MV.proposals(self.cfg)[0]["id"]
        MV.reject(self.cfg, pid)
        with mock.patch.object(MV, "_drive_there", lambda f: False):
            self.cat.refresh()
        self.assertFalse(MV.proposals(self.cfg))                              # lo rechazado no vuelve
        d = MV.load(self.cfg)
        d["rejected"] = []
        MV.save(self.cfg, d)
        with mock.patch.object(MV, "_drive_there", lambda f: False):
            self.cat.refresh()
        MV.accept(self.cat, self.cfg, MV.proposals(self.cfg)[0]["id"])
        self.cat.refresh()
        self.assertEqual(self.photos_of_ana(), {b})

    def test_mover_dos_veces(self):
        b = os.path.join(self.tmp, "B", "Boda Ana")
        c = os.path.join(self.tmp, "C", "Boda Ana")
        self.move(self.a, b)
        self.move(b, c)
        self.assertEqual(self.photos_of_ana(), {c})
        self.assertEqual(len(MV.load(self.cfg)["moved"]), 2)

    def test_mover_sin_volver_a_anadirla_no_borra_nada(self):
        b = os.path.join(self.tmp, "Perdida", "Boda Ana")
        self.move(self.a, b, add=False)                                       # LIBRARY no sabe dónde está
        rels = self.cat.relations(self.ana)
        self.assertTrue(any(r["object"] == A.session_ref(self.a) for r in rels))   # lo hecho a mano se guarda
        M.add_session(self.cfg, b)                                            # y vuelve al encontrarla
        self.cat.refresh()
        self.assertEqual(self.photos_of_ana(), {b})

    def test_otra_sesion_con_las_mismas_fotos_se_propone(self):
        b = os.path.join(self.tmp, "Copia", "Boda Ana")
        shutil.copytree(self.a, b)
        M.add_session(self.cfg, b)
        self.cat.refresh()                                                    # dos sesiones
        shutil.rmtree(self.a)                                                 # se borra la original
        self.cat.refresh()
        props = MV.proposals(self.cfg)
        self.assertEqual(len(props), 1)
        self.assertIn("ya era otra sesión", props[0]["why"])


if __name__ == "__main__":
    unittest.main()


class MovesScreen(Base):
    def test_por_decidir(self):
        import tests._qt_env  # noqa: F401
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        import library_ui as LU
        b = os.path.join(self.tmp, "Interno", "Boda Ana")
        shutil.copytree(self.a, b)
        shutil.rmtree(self.a)
        M.add_session(self.cfg, b)
        with mock.patch.object(MV, "_drive_there", lambda f: False):
            self.cat.refresh()
        win = LU.LibraryScreen(self.cfg, None, catalog=self.cat)
        win.sync_refresh = True
        win.go("pending")
        it = win.plist.item(0)
        self.assertIn("¿La sesión «Boda Ana» está ahora en", it.text())
        it.setSelected(True)
        win._decide(True)
        self.assertEqual(self.photos_of_ana(), {b})
        self.assertFalse(MV.proposals(self.cfg))
        win.shutdown()
        win.deleteLater()
        app.processEvents()
        self.assertTrue(Qt)
