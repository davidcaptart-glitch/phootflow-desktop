"""SCULPT dentro del Shell: carril, puerta, abrir archivos, menús, pestaña, historial, a RENDER y LIBRARY."""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtWidgets import QApplication, QMenu  # noqa: E402

import brand_icons as BI  # noqa: E402
import entitlements as ENT  # noqa: E402
import shell_open as SO  # noqa: E402
import shell_wiring as SW  # noqa: E402
import vector_model as VM  # noqa: E402
from sculpt import doc as D  # noqa: E402
from sculpt import store as ST  # noqa: E402
from tests import sculpt_drawing as SD  # noqa: E402

app = QApplication.instance() or QApplication([])


class EnElShell(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as A
        import history_shell as HSH
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.addClassCleanup(HSH.stop)
        old, A.CFG_DIR = A.CFG_DIR, os.path.join(cls.tmp.name, "cfg")
        cls.addClassCleanup(setattr, A, "CFG_DIR", old)
        A.make_app()
        A.Shell.remember_start = False
        cls.sh = A.Shell()
        cls.addClassCleanup(cls.sh.deleteLater)
        cls.addClassCleanup(cls.sh.close)
        cls.v = cls.sh.sculpt
        cls.said = []
        cls.sh._notify = lambda _t, text: cls.said.append(text)
        cls.v._warn = cls.v._info = cls.said.append
        cls.drawing = os.path.join(cls.tmp.name, "Brote" + VM.EXT)
        VM.save(SD.character(), cls.drawing)

    def setUp(self):
        self.said.clear()
        self.sh._entitlements = lambda: ENT.Entitlements(None)
        self.sh.apply_rights()
        self.v.new_doc()
        self.sh.switch("events", quiet=True)

    def idle(self, view=None):
        end = time.time() + 60
        app.processEvents()
        while (view or self.v).busy and time.time() < end:
            app.processEvents()
            time.sleep(.005)
        app.processEvents()

    def test_la_ia_avisa_desde_otro_modulo_y_salta(self):
        """La figura acaba con otro módulo delante: un aviso junto a las pestañas lleva a verla; y los saltos a VECTOR y EDITS."""
        from unittest import mock

        import cv2
        import numpy as np

        from PySide6.QtWidgets import QLabel, QPushButton, QWidget

        from sculpt import ai as AI
        from sculpt import progress as PG
        from tests.test_sculpt_create import made
        sh, c, go = self.sh, self.v.create, []
        img = os.path.join(self.tmp.name, "bola.png")
        im = np.zeros((200, 200, 4), np.uint8)
        cv2.circle(im, (100, 100), 70, (40, 60, 220, 255), -1)
        cv2.imwrite(img, im)

        def until(f):
            end = time.time() + 30
            while not f() and time.time() < end:
                app.processEvents()
                time.sleep(.005)
            self.assertTrue(f())

        def slow(*_a, **_k):
            until_go = time.time() + 30
            while not go and time.time() < until_go:
                PG.tick(0.4, "Limpiar la figura")
                time.sleep(.02)
            if go == ["mal"]:
                raise RuntimeError("no se puede")
            return made()

        def said():
            b = sh.tabs._notice_box
            return " ".join(x.text() for k in (QLabel, QPushButton) for x in b.itemAt(0).widget().findChildren(k)) if b.count() else ""
        sh.resize(1500, 900)
        sh.show()
        self.assertTrue(sh.switch("sculpt"))
        c.start(img)
        until(lambda: c.pic is not None)
        with mock.patch.object(AI, "model_ready", return_value=True), mock.patch.object(AI, "make", slow):
            c.create()
            until(lambda: c._v >= .4)
            self.assertEqual(said(), "")                        # en SCULPT ya se ve en su sitio
            wide = sh.minimumSizeHint().width()
            sh.switch("events", quiet=True)
            until(said)
            self.assertEqual(said(), "Creando tu figura · 40 % Ver")
            self.assertLessEqual(sh.minimumSizeHint().width(), max(wide, sh.width()))
            other = QWidget()                                   # otro aviso no se tapa; al quitarse, vuelve este
            sh.tabs.set_notice(other)
            c._clock()
            self.assertIs(sh.tabs._notice_box.itemAt(0).widget(), other)
            sh.tabs.set_notice(None)
            c._clock()
            self.assertIn("40 %", said())
            c.cancel.set()                                      # cancelada: desaparece
            until(lambda: not c.job)
            self.assertEqual(said(), "")
            c.create()                                          # y si falla, lo dice
            until(said)
            go.append("mal")
            until(lambda: not c.job)
            self.assertEqual(said(), "No se ha podido crear tu figura Ver")
            go.clear()
            c.create()
            until(lambda: "Creando" in said())
            go.append(1)
            until(lambda: not c.job)
        self.assertEqual(said(), "Tu figura ya está hecha Verla")
        next(b for b in sh.tabs._notice_box.itemAt(0).widget().findChildren(QPushButton)).click()
        until(lambda: sh.stack.currentWidget() is self.v)
        self.assertIsNotNone(c.look)
        self.assertEqual(sh.tabs._notice_box.count(), 0)
        c.drop()
        for card, text, view in ((lambda: c._made(None, AI.NoFigure("x")), "Abrir VECTOR", "vector"), (c._no_figure, "Abrir en EDITS", "edits")):
            sh.switch("sculpt")
            card()
            next(b for b in c.shade.box.findChildren(QPushButton) if b.text() == text).click()
            until(lambda: SO.current(sh) == view)
            self.assertFalse(c.shade.isVisible())
        SO.go_back(sh, False)

    def test_en_el_carril_y_para_todos(self):
        self.assertIn("sculpt", BI.MODULES)
        self.assertEqual(self.sh.rail.coming_buttons, {})
        self.sh._entitlements = lambda: ENT.Entitlements({"environment.events.access": None})
        self.sh.apply_rights()
        b = self.sh.env_btn["sculpt"]
        self.assertFalse(b.property("locked"))
        b.click()
        self.assertEqual(self.sh.env, "sculpt")
        self.assertIs(self.sh.stack.currentWidget(), self.v)
        self.sh.export_current()                                # sin figura, lo dice
        self.assertIn("trae un dibujo", self.v.ui.toast.text())

    def test_un_dibujo_su_pestana_y_sus_menus(self):
        self.assertTrue(self.sh.open_in("sculpt", self.drawing, "vector"))
        self.idle()
        self.assertEqual((self.sh.env, len(self.v.model.doc["parts"])), ("sculpt", 15))
        self.assertTrue(self.v.step)                            # lo primero, la profundidad
        self.assertEqual(self.sh.tabs.tabs["sculpt"].name.text(), "Brote")
        for fill, want in ((SW._fill_photo_extras, "Enviar la figura a RENDER"), (SW._fill_window_extras, "Atajos de SCULPT")):
            m = QMenu()
            fill(self.sh, m)
            self.assertIn(want, " ".join(a.text() for a in m.actions()))
        self.v.save_now(wait=True)
        path = SO.current_ref(self.sh)
        self.assertTrue(path.endswith(".pfsculpt"))
        # desde fuera, por su extensión
        self.v.new_doc()
        self.sh.switch("events", quiet=True)
        self.assertTrue(self.sh.open_in(None, path))
        self.idle()
        self.assertEqual((self.sh.env, self.v.path()), ("sculpt", path))
        import history.live as HL
        self.assertIsNotNone(HL.tracker("sculpt").current()[0])
        self.assertEqual(self.said, [])

    def test_a_render_con_vuelta(self):
        self.sh.open_in("sculpt", self.drawing, "vector")
        self.idle()
        rv = self.sh.render

        def until(ok):
            end = time.time() + 60
            while not ok() and time.time() < end:
                app.processEvents()
                time.sleep(.005)
            self.assertTrue(ok(), self.said)
        self.v.to_render()
        until(lambda: self.sh.env == "render" and not rv.empty)
        (mid, model), = rv.doc["models"].items()
        self.assertEqual({k: model["source"][k] for k in ("kind", "item", "linked")}, {"kind": "figure", "item": self.v.model.doc["id"], "linked": True})
        self.assertEqual(rv.states[mid], "ok")
        # cambia aquí: allí avisa; y al volver a enviarla se pone al día, no llega otra
        SO.go_back(self.sh, False)
        self.v.select(self.v.model.doc["parts"][0]["id"])
        self.v.change("Color de la parte", color="#123456")
        self.idle()
        self.v.save_now(wait=True)
        rv.check_links()
        self.assertEqual(rv.states[mid], "modified")
        self.v.to_render()
        until(lambda: self.sh.env == "render" and rv.states.get(mid) == "ok")
        self.assertEqual(list(rv.doc["models"]), [mid])
        self.assertEqual(SO.trip(self.sh)["desde"], "sculpt")
        SO.go_back(self.sh, False)
        self.assertEqual(self.sh.env, "sculpt")

    def test_a_impresion_3d_entera_y_con_vuelta(self):
        self.sh.open_in("sculpt", self.drawing, "vector")
        self.idle()

        def until(ok):
            end = time.time() + 60
            while not ok() and time.time() < end:
                app.processEvents()
                time.sleep(.005)
            self.assertTrue(ok(), self.said)
        self.assertTrue(self.v.to_print())
        until(lambda: self.sh.env == "ws:print3d")
        p = self.sh._ws_views()["ws:print3d"]
        p.ask = False
        p._warn = p._info = self.said.append
        until(lambda: p.doc and p.doc["pieces"] and not p.run.busy())
        x, = p.doc["pieces"]                                      # los 15 dibujos, una sola pieza
        self.assertEqual((x["name"], x["from"]["kind"], x["from"]["item"]), ("Brote", "figure", self.v.model.doc["id"]))
        first = p.doc["id"]
        # sin cambiar nada, otra vez al mismo trabajo; si la figura ha cambiado, a uno nuevo
        SO.go_back(self.sh, False)
        self.assertEqual(self.sh.env, "sculpt")
        self.v.to_print()
        until(lambda: self.sh.env == "ws:print3d")
        self.assertEqual((p.doc["id"], len(p.doc["pieces"])), (first, 1))
        SO.go_back(self.sh, False)
        self.v.select(self.v.model.doc["parts"][0]["id"])
        self.v.change("Color de la parte", color="#123456")
        self.idle()
        self.v.to_print()
        until(lambda: self.sh.env == "ws:print3d" and p.doc["id"] != first and p.doc["pieces"] and not p.run.busy())
        self.assertEqual(self.said, [])
        self.sh.switch("events", quiet=True)

    def test_teclas(self):
        """Los atajos, con el teclado: si el menú del Shell tuviera la misma tecla, no llegaría ninguna."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest

        def key(*k):
            """Una tecla. Si otra ventana del equipo está delante, Windows no deja activar la nuestra y Qt no mira los atajos: se activa solo para Qt."""
            app.setActiveWindow(self.sh)
            self.assertIs(app.focusWidget(), self.v.viewer)     # y el foco sigue en la figura: nada del programa se lo ha llevado
            QTest.keyClick(self.sh, *k)
        self.sh.show()
        self.addCleanup(self.sh.hide)
        self.sh.activateWindow()
        self.sh.open_in("sculpt", self.drawing, "vector")
        self.idle()
        v = self.v
        v.set_step(False)
        v.select(v.model.doc["parts"][0]["id"])
        v.viewer.setFocus()
        key(Qt.Key_G)
        key(Qt.Key_G)                       # otra vez no lo suelta
        self.assertEqual(v.kind, "grab")
        px = v.viewer.px
        key(Qt.Key_BracketRight)
        self.assertGreater(v.viewer.px, px)
        v.flip(v.sel, "visible")
        self.idle()
        n = len(v.history.done)
        self.assertGreater(n, 0)
        key(Qt.Key_Z, Qt.ControlModifier)
        self.idle()
        self.assertEqual(len(v.history.done), n - 1)
        key(Qt.Key_Y, Qt.ControlModifier)
        self.idle()
        self.assertEqual(len(v.history.done), n)
        for k in (Qt.Key_Z, Qt.Key_Y, Qt.Key_Z, Qt.Key_Y):      # deprisa: mientras aún se calcula la anterior
            key(k, Qt.ControlModifier)
        self.assertTrue(v.busy)
        self.assertEqual(len(v._next), 3)
        self.idle()
        self.assertEqual((len(v.history.done), len(v.history.undone), v._next), (n, 0, []))
        key(Qt.Key_S, Qt.ControlModifier)
        end = time.time() + 20
        while not v.versions() and time.time() < end:
            app.processEvents()
            time.sleep(.01)
        self.assertEqual(len(v.versions()), 1)

    def test_library(self):
        from library import catalog as C
        from library import link as LK
        from library import modules as LM
        from sculpt import source as S
        m = D.Model(*D.from_drawing(S.read(self.drawing)))
        ST.save(self.v.cfg, m)
        a = LM.SculptAdapter(self.v.cfg)
        path = ST.STORE.path_of(self.v.cfg, m.doc["id"])
        self.assertIn(path, a.files())
        doc = a.load(path)
        self.assertEqual((a.used(doc), a.meta(doc)), ([self.drawing], {"parts": 15}))
        cat = C.Catalog.for_cfg(self.v.cfg, False)
        self.addCleanup(cat.close)
        aid = cat.add_asset(path)
        t = LK.open_target(cat, aid if isinstance(aid, str) else aid["id"])
        self.assertEqual((t.kind, t.env), ("env", "sculpt"))


if __name__ == "__main__":
    unittest.main()
