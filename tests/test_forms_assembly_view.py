"""La ventana de los ensamblajes de FORMS, de verdad (lámina «FormsEnsamblaje», D-264): traer, unir señalando caras, choques y materiales."""
import copy
import os
import shutil
import tempfile
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
import numpy as np
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QPushButton

from actions import bind as AB
from forms import assembly as A
from forms import doc as D
from forms import engine as E
from forms import installer as IN
from forms import store as ST
from forms_canvas import UP
from render3d import gizmo as GZ
from tests import forms_parts as P
from tests.test_forms_combine import box, rod
from tests.test_forms_view import wait

APP = QApplication.instance() or QApplication([])


@unittest.skipUnless(P.HAS and os.environ.get("QT_QPA_PLATFORM") != "offscreen", P.WHY + " o sin OpenGL")
class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine()

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def setUp(self):
        from forms_view import FormsView
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.w = FormsView(self.cfg, self.e)
        self.w.resize(1340, 820)
        self.w.setAttribute(Qt.WA_ShowWithoutActivating)
        self.w.show()
        self.said = []
        self.w._warn = self.w._info = self.said.append
        self.box = self.form("Caja", lambda p: box(p, 0, 0, 60, 40, 20))
        self.lid = self.form("Tapa", lambda p: box(p, 0, 0, 60, 40, 5))
        AB.run("forms.file.new_assembly", external=False)
        self.a = self.w.asm
        self.a._warn = self.a._info = self.said.append
        self.idle()

    def tearDown(self):
        self.idle()
        self.w.close()
        self.w.deleteLater()

    def form(self, name, fn):
        d = D.new_form(name)
        fn(D.first(d))
        ST.STORE.save(self.cfg, d)
        return d["id"]

    def edit(self, fid, fn):
        d = ST.STORE.load(self.cfg, fid)
        fn(D.first(d))
        ST.STORE.save(self.cfg, d)

    def idle(self):
        self.assertTrue(wait(until=lambda: not (self.w.busy or self.w.asm and self.w.asm.busy)))
        wait(30)

    def add(self, *fids):
        for f in fids:
            self.a.add_form(f)
            self.idle()
        return [c["id"] for c in self.a.doc["copies"]]

    def spot(self, cid, p):
        """Un punto de una pieza (mm, en sus ejes) → dónde está en el lienzo."""
        v = self.a.v
        m = v.items[cid]["m"]
        i = v.layout3d.active
        x, y, w, h = v._rect(i)
        q, ok = GZ.project(v.layout3d.cams[i], w, h, UP @ (m[:3, :3] @ np.array(p, float) + m[:3, 3]))
        self.assertTrue(ok[0])
        return QPoint(round(x + q[0][0]), round(y + q[0][1]))

    def click(self, cid, p):
        QTest.mouseClick(self.a.v, Qt.LeftButton, Qt.NoModifier, self.spot(cid, p))
        self.idle()

    def texts(self, root=None):
        return " | ".join(x.text() for x in (root or self.a.ui.right).findChildren(QLabel) if x.isVisibleTo(self.a))

    def press(self, text, root=None):
        b = next(b for b in (root or self.a.ui.right).findChildren(QPushButton) if b.text() == text and b.isVisibleTo(self.a))
        b.click()
        self.idle()

    def z(self, cid):
        return A.item(self.a.doc, "copies", cid)["m"][11]


class Motor(Base):
    def test_install_with_an_assembly_open(self):
        """El motor deja de arrancar a mitad: la pantalla lo dice encima, se instala de nuevo y el montaje sigue como estaba."""
        self.add(self.box, self.lid)
        self.e.kill()
        self.e.broken = "bloqueado"
        self.a.busyChanged.emit(False)
        wait(30)
        self.assertIs(self.w.ui.pages.currentWidget(), self.w.ui.cover)
        good, before = self.e.packages, self.a.doc
        with mock.patch.object(IN, "install", lambda *_: good):
            self.w.ui.c_put.click()
            self.assertTrue(self.a.installing)
            self.assertTrue(wait(until=lambda: not self.w.installing))
        self.idle()
        self.assertIs(self.w.ui.pages.currentWidget(), self.a)
        self.assertIs(self.a.doc, before)
        self.assertEqual(len(self.a.got["shown"]), 2)
        self.assertFalse(self.a.got["errors"])


class Piezas(Base):
    def test_open_add_and_go_back(self):
        a, ui = self.a, self.a.ui
        self.assertIs(self.w.ui.pages.currentWidget(), a)
        self.assertTrue(ui.empty.isVisible())
        a.save_now()
        self.assertEqual(ST.listing(self.cfg, A.STORE), [])                    # abrir y mirar no guarda nada
        a.set_tool("add")
        self.assertEqual((ui.adder.isVisible(), ui.adder.list.count(), ui.empty.isVisible()), (True, 2, False))
        self.assertTrue(wait(until=lambda: len(self.w.pictures.got) == 2))
        self.assertIn("60 × 40 × ", ui.adder.list.item(0).text())
        self.assertFalse(ui.adder.list.item(0).icon().isNull())
        self.assertEqual(len(os.listdir(os.path.join(self.cfg, "forms", "miniaturas"))), 4)
        k = next(k for k, r in enumerate(ui.adder.rows) if r["name"] == "Caja")
        ui.adder.list.setCurrentRow(k)
        self.assertEqual(ui.adder.ok.text(), "Añadir «Caja»")
        ui.adder.ok.click()
        self.idle()
        self.assertEqual((a.tool, ui.tree.topLevelItemCount(), ui.tree.topLevelItem(0).text(1)), ("select", 1, "quieta"))
        self.assertIn("se queda quieta y las demás", self.texts())
        self.assertIn("Aún no hay ninguna", self.texts())
        a.set_tool("add")
        self.assertIn("otra copia", ui.adder.list.item(k).text())
        ui.adder.shut()
        self.add(self.lid)
        c1, c2 = (c["id"] for c in a.doc["copies"])
        self.assertGreater(A.item(a.doc, "copies", c2)["m"][3], 60)              # al lado, no encima
        self.click(c1, (30, 20, 20))
        self.assertEqual(a.sel, [c1])
        self.press("Otra copia")
        self.assertEqual([a.names[k] for k in a.sel], ["Caja 2"])
        AB.run("forms.edit.undo", external=False)                              # Ctrl+Z es del ensamblaje que se ve
        self.idle()
        self.assertEqual(len(a.doc["copies"]), 2)
        a.save_now()
        self.assertEqual([r["copies"] for r in ST.listing(self.cfg, A.STORE)], [2])
        aid = a.doc["id"]
        a.select([c1])
        self.press("Abrir en FORMS")
        self.assertEqual((self.w.asm, self.w.s.doc["id"]), (None, self.box))
        self.assertTrue(self.w.open_path(A.STORE.path_of(self.cfg, aid)))
        self.a = self.w.asm
        self.idle()
        self.assertEqual((len(self.a.v.items), self.w.front), (2, self.a))
        AB.run("forms.volume.push", external=False)                            # lo de una pieza no hace nada aquí, y se dice
        self.assertIn("Eso es de una pieza", self.a.ui.toast.text())
        self.assertEqual(self.said, [])

    def test_tools_with_nothing_say_what_to_do(self):
        a, said = self.a, []
        say = a.ui.say
        a.ui.say = lambda t, *k: (said.append(t), say(t))
        for t in ("copy", "move", "rotate", "fixed", "faces", "axes", "angle", "clash", "laser"):
            said.clear()
            a.set_tool(t)
            self.assertEqual((t, a.tool, said), (t, "select", ["Todavía no hay piezas: añade antes la primera"]))
            self.assertFalse(a.ui.tool_btn[t].isChecked())

    def test_warnings(self):
        c1, c2 = self.add(self.box, self.lid)
        self.edit(self.lid, lambda p: p["features"][-1].update(distance=8.0))
        os.remove(ST.STORE.path_of(self.cfg, self.box))
        self.a.set_tab("piezas")
        self.a.reload()
        self.idle()
        self.assertEqual({self.a.ui.tree.topLevelItem(k).text(1) for k in (0, 1)}, {"falta la pieza", "ha cambiado"})
        self.assertIn("2 piezas necesitan", self.a.ui.hint.text())
        self.assertIn("«Tapa» ha cambiado desde que la pusiste", self.texts())
        self.press("Actualizar")
        self.assertAlmostEqual(self.a.got["rows"][1]["size"][2], 8.0, places=6)
        self.assertIn("Una pieza necesita", self.a.ui.hint.text())

    def test_move_and_type(self):
        c1, c2 = self.add(self.box, self.lid)
        a = self.a
        a.select([c2])
        a.set_tool("move")
        self.assertEqual(a.v.held(), ["copia-" + c2])
        x = A.item(a.doc, "copies", c2)["m"][3]
        m = list(A.item(a.doc, "copies", c2)["m"])
        m[3] = x + 10
        a._moved({"copy": c2, "m": m, "again": False})
        self.idle()
        m[3] = x + 25
        a._moved({"copy": c2, "m": m, "again": True})                          # la medida escrita corrige el arrastre: un solo paso
        self.idle()
        self.assertAlmostEqual(A.item(a.doc, "copies", c2)["m"][3], x + 25)
        a.undo()
        self.idle()
        self.assertAlmostEqual(A.item(a.doc, "copies", c2)["m"][3], x)


class Unir(Base):
    def test_faces_with_preview(self):
        c1, c2 = self.add(self.box, self.lid)
        a, v = self.a, self.a.v
        a.set_tab("unir")
        self.assertEqual((a.tool, a.tab), ("faces", "unir"))                    # sin ninguna unión, empieza por la primera
        before, undo = a.doc, len(a._undo)
        self.click(c1, (30, 20, 20))
        self.assertIn("Una cara de «Caja»", self.texts())
        self.assertIn("Ahora, una cara plana de la otra pieza", self.texts())
        self.assertFalse(a.ui.main.isEnabled())
        self.click(c2, (30, 20, 5))
        t = a.j["trial"]
        self.assertEqual((a.doc is before, len(a._undo), list(t["poses"]), t["bad"]), (True, undo, [c2], ""))
        self.assertTrue(v.ghost["poses"])
        self.assertEqual(v.ghost["text"], "Así quedaría «Tapa»")
        self.assertIn("Distancia", a.ui.m_what.text())
        v.setFocus()
        QTest.keyClicks(v, "3,5")                                              # escribir en el lienzo cambia la casilla y lo que se ve
        self.idle()
        self.assertEqual(a.ui.fields["join"].text(), "3,5")
        ghost = a.j["trial"]["poses"][c2]
        QTest.keyClick(v, Qt.Key_Return)
        self.idle()
        self.assertEqual((len(a.doc["joints"]), a.tool, a.doc["joints"][0]["distance"]), (1, "select", 3.5))
        self.assertTrue(np.allclose(A.item(a.doc, "copies", c2)["m"], ghost, atol=1e-6))      # queda donde se había visto
        self.assertFalse(v.ghost)
        self.assertIn("Es información, no un fallo", self.texts())
        jid = a.doc["joints"][0]["id"]
        e = a.ui.fields[jid]
        e.setText("7")
        e.editingFinished.emit()
        self.idle()
        self.assertEqual(a.doc["joints"][0]["distance"], 7)
        a.undo()
        self.idle()
        self.assertEqual(a.doc["joints"][0]["distance"], 3.5)

    def test_change_an_end_flip_and_escape(self):
        c1, c2 = self.add(self.box, self.lid)
        a = self.a
        a.set_tool("faces")
        self.click(c1, (30, 20, 20))
        self.click(c2, (30, 20, 5))
        one = a.j["trial"]["poses"][c2]
        a.ui.props.findChild(QCheckBox).click()
        self.idle()
        self.assertFalse(np.allclose(a.j["trial"]["poses"][c2], one))
        self.press("Cambiar")
        self.assertIsNone(a.j["ends"][0])
        self.assertIsNone(a.j["trial"])
        self.click(c1, (30, 20, 20))
        self.assertTrue(all(a.j["ends"]))
        a.v.setFocus()
        QTest.keyClick(a.v, Qt.Key_Escape)
        self.assertEqual((a.j["ends"], a.tool), ([None, None], "faces"))
        QTest.keyClick(a.v, Qt.Key_Escape)
        self.assertEqual((a.tool, a.doc["joints"]), ("select", []))

    def test_axis_and_wrong_face(self):
        pin = self.form("Eje", lambda p: rod(p, "XY", 5, 30))
        c1, c2 = self.add(self.box, pin)
        a = self.a
        a.set_tool("faces")
        side = next(k for k, f in enumerate(a.v.items[c2]["shown"].faces) if f["kind"] == "cylinder")
        a._did("end", {"copy": c2, "face": side, "at": np.zeros(3)})
        self.assertIn("necesita dos caras planas", self.texts())
        self.assertEqual(a.j["ends"], [None, None])
        a.set_tool("axes")
        a._did("end", {"copy": c2, "face": side, "at": np.zeros(3)})
        a._did("end", {"copy": c1, "edge": 0, "at": np.zeros(3)})
        self.idle()
        self.press("Unir")
        self.assertEqual(a.doc["joints"][0]["type"], "axes")
        a.select([c2])
        self.assertTrue(a.v.free)
        self.assertIn("gira", self.texts().lower())

    def test_one_that_fails(self):
        c1, c2 = self.add(self.box, self.lid)
        a = self.a
        for value in ("0", "3"):
            a.set_tool("faces")
            for c, z in ((c1, 20.0), (c2, 5.0)):
                k = next(k for k, f in enumerate(a.v.items[c]["shown"].faces) if f["kind"] == "plane" and abs(f["frame"]["o"][2] - z) < 1e-6 and f["frame"]["n"][2] > .9)
                a._did("end", {"copy": c, "face": k, "at": np.array([30, 20, z])})
            self.idle()
            a.set_value(value)
            self.idle()
            a.j["flip"] = False
            a.join()
            self.idle()
        self.assertEqual(len(a.got["report"].failed), 1)
        self.assertIn("una no se cumple", self.texts())
        self.assertIn("Choca con «Cara con cara", self.texts())
        self.press("Ver la otra")
        self.assertNotIn(a.joint, a.got["report"].failed)
        self.press("Quitar esta")
        self.assertEqual((len(a.doc["joints"]), a.got["report"].failed), (1, {}))


class Comprobar(Base):
    def test_clashes(self):
        c1, c2, c3 = self.add(self.box, self.lid, self.lid)
        a = self.a
        m = [1, 0, 0, 10, 0, 1, 0, 0, 0, 0, 1, 18]
        a.do("Mover", lambda s: s.move(c2, m))
        self.idle()
        a.set_tab("choques")
        self.assertIn("Aún no se han buscado", self.texts())
        a.ui.main.click()
        self.idle()
        self.assertEqual([round(x["volume"]) for x in a.hits["pairs"]], [50 * 40 * 2])
        self.assertIn("«Caja» y «Tapa 1» se meten una en otra", self.texts())
        self.assertIn("4 cm³ en común", a.v.crash["text"])
        self.press("Ir al sitio")
        self.press("Es a propósito")
        self.assertIn("A PROPÓSITO", self.texts())
        self.assertFalse(a.v.crash)
        self.press("Volver a avisar")
        self.assertIn("1 por mirar", self.texts())
        a.undo()
        self.idle()
        self.assertIn("ha cambiado desde la última búsqueda", self.texts())
        a.do("Mover", lambda s: s.move(c2, [*m[:11], 60]))
        self.idle()
        a.search()
        self.idle()
        self.assertIn("Ninguna pieza se mete en otra", self.texts())

    def test_materials(self):
        c1, c2, c3 = self.add(self.box, self.lid, self.lid)
        a, ui = self.a, self.a.ui
        a.set_tab("materiales")
        self.assertTrue(ui.table.isVisible())
        self.assertEqual(ui.t_head.text(), "2 piezas distintas · 3 en total")
        self.assertEqual([ui.rows.item(1, k).text() for k in range(4)], ["Tapa", "2", "60 × 40 × 5 mm", "12 cm³"])
        self.assertIn("FORMS · Tapa", ui.rows.item(1, 6).text())
        ui.rows.selectRow(1)
        self.assertEqual((a.sel, sorted(a.v.nodes)), ([c2, c3], sorted("copia-" + k for k in (c2, c3))))
        a.set_tab("piezas")
        self.assertFalse(ui.table.isVisible())


class Empezar(Base):
    """La lámina «FormsEnsamblajeInicio» (D-265)."""

    def names(self, cards):
        return [cards.item(k).data(Qt.UserRole)["name"] for k in range(cards.count())]

    def test_start_goes_away_when_drawing(self):
        w = self.w
        w.leave_assembly()                                                     # nadie ha empezado nada: la pieza vacía, con el inicio encima
        s = w.ui.empty
        self.assertTrue(s.isVisible())
        self.assertEqual(self.names(s.cards), ["Tapa", "Caja"])
        self.assertIn("Dibuja, o elige qué abrir", " ".join(x.text() for x in w.ui.opt_box.findChildren(QLabel)))
        w.set_tool("rect")
        self.assertFalse(s.isVisible())
        w.set_tool("select")
        self.assertFalse(s.isVisible())                                        # no vuelve
        self.assertEqual(len(ST.listing(self.cfg)), 2)

    def test_start_buttons_and_recent(self):
        w = self.w
        w.leave_assembly()
        s = w.ui.empty
        next(b for b in s.findChildren(QPushButton) if b.accessibleName() == "Un ensamblaje").click()
        self.idle()
        self.assertIsNotNone(w.asm)
        w.leave_assembly()
        self.assertTrue(s.isVisible())
        s.cards.itemClicked.emit(s.cards.item(1))                              # un clic abre
        self.idle()
        self.assertEqual((w.s.doc["id"], s.isVisible()), (self.box, False))
        w.new_doc()
        self.assertFalse(s.isVisible())                                        # «Nueva pieza» ya dice lo que se quiere

    def test_new_one_empty_is_not_saved(self):
        a, ui = self.a, self.a.ui
        self.assertIn("Todavía no hay ninguna.", self.texts())
        self.assertIn("Harán falta al menos dos piezas.", self.texts())
        self.assertIn("Si lo dejas vacío, no queda nada", self.texts())
        self.assertEqual((ui.hint.text(), ui.tool_btn["add"].isChecked()), ("Añade la primera pieza", True))
        a._name = lambda *_a: "Mesa"
        a.rename()
        self.idle()
        a.save_now()
        self.assertEqual(ST.listing(self.cfg, A.STORE), [])                    # ni aunque se le ponga nombre
        self.assertTrue(a.drop(ST.STORE.path_of(self.cfg, self.box)))          # soltar una pieza la añade
        self.idle()
        a.save_now()
        self.assertEqual([(r["name"], r["copies"]) for r in ST.listing(self.cfg, A.STORE)], [("Mesa", 1)])
        self.assertFalse(ui.empty.isVisible())
        a.do("Quitar", lambda s: s.remove(a.doc["copies"][0]["id"]))
        self.idle()
        a.save_now()
        self.assertEqual(ST.listing(self.cfg, A.STORE)[0]["copies"], 0)        # el que ya estaba guardado sí se queda como se deja

    def test_with_this_piece(self):
        w = self.w
        w.leave_assembly()
        w.new_assembly_with()
        self.assertIsNone(w.asm)                                               # vacía no hay nada que juntar
        w.open_id(self.box)
        self.idle()
        w.new_assembly_with()
        self.a = w.asm
        self.idle()
        self.idle()
        c = self.a.doc["copies"]
        self.assertEqual((len(c), c[0]["fixed"], self.a.doc["parts"][0]["link"]["id"]), (1, True, self.box))
        self.assertEqual(len(ST.listing(self.cfg)), 2)                         # la pieza sigue siendo la misma

    def test_open_dialog(self):
        import forms_pictures as FP3
        w = self.w
        self.add(self.box, self.lid, self.lid)
        aid = self.a.doc["id"]
        with open(ST.STORE.path_of(self.cfg, self.box), "wb") as f:
            f.write(b"\0" * 200)                                              # como tras un corte de luz
        w.open_dialog()
        d = w.opener
        top = w.window()                                                       # el velo tapa la ventana entera, y la sigue si cambia
        for size in ((1366, 768), (1500, 900)):
            top.resize(*size)
            self.idle()
            self.assertEqual((d.size(), d.pos()), (top.size(), top.mapToGlobal(top.rect().topLeft())))
        self.assertEqual(set(self.names(d.cards)), {"Ensamblaje sin título", "Tapa", "Caja"})
        self.assertEqual(d.cards.count(), 3)
        self.assertTrue(d.cards.warned)                                        # la dañada, a la vista y dicha
        self.assertIn("abierto ahora", d.cards.item(0).data(Qt.AccessibleTextRole))
        self.assertIn("3 piezas", d.cards.item(0).data(Qt.AccessibleTextRole))
        self.assertTrue(wait(until=lambda: len([1 for r in d.rows if w.pictures.of(r)]) == 3))
        got = next(w.pictures.of(r) for r in d.rows if r["kind"] == "assembly")
        self.assertFalse(got["pixmap"].isNull())                               # el ensamblaje también tiene dibujo
        img = got["pixmap"].toImage()
        self.assertGreater(len({img.pixel(x, y) for x in range(0, 224, 4) for y in range(0, 148, 4)}), 5)
        d.tabs["assembly"].click()
        self.assertEqual((d.cards.count(), d.ok.isEnabled()), (1, False))       # el único ya está abierto
        d.tabs["form"].click()
        d.find.setText("TAPÁ")
        self.assertEqual((self.names(d.cards), d.ok.text()), (["Tapa"], "Abrir «Tapa»"))
        d.find.setText("zzz")
        self.assertFalse(d.ok.isEnabled())
        self.assertTrue(d.none.isVisible())
        d.find.setText("tapa")
        d.ok.click()
        self.idle()
        self.assertEqual((w.asm, w.s.doc["id"]), (None, self.lid))
        w.open_row(next(r for r in FP3.listing(self.cfg) if r["id"] == aid))
        self.a = w.asm
        self.idle()
        self.assertEqual(len(self.a.doc["copies"]), 3)

    def test_when(self):
        import time

        import forms_pictures as FP3
        now = time.mktime((2026, 12, 23, 0, 30, 0, 0, 0, -1))
        self.assertEqual([FP3.when(now - s, now) for s in (60, 3600, 3 * 86400, 400 * 86400)], ["hoy", "ayer", "20/12", "18/11/2025"])


class Archivos(Base):
    def test_step_with_several_bodies_and_history(self):
        p = D.new_part("Dos")
        box(p, 0, 0, 10, 10, 10)
        box(p, 30, 0, 10, 10, 20)
        r = self.e.call("rebuild", {**D.plan(p), "step": "Dos"})
        path = os.path.join(self.cfg, "dos.step")
        shutil.copy(os.path.join(r["dir"], r["step"]["file"]), path)
        a = self.a
        self.assertTrue(self.w.open_path(path))                                # soltarlo con un ensamblaje delante: una pieza más
        self.idle()
        n = a.ui.adder.list.count()
        if n:                                                                  # trae varios cuerpos: se pregunta
            self.assertIn("elige cuál entra", a.ui.adder.head.text())
            a.ui.adder.list.setCurrentRow(1)
            a.ui.adder.ok.click()
            self.idle()
        self.assertEqual(len(a.doc["copies"]), 1)
        h = AB.history("forms")
        tok = h.token()
        self.assertEqual(tok[0], a.doc["id"])
        was = copy.deepcopy(a.doc)
        a.another(a.doc["copies"][0]["id"])
        self.idle()
        self.assertTrue(h.rollback(tok))
        self.idle()
        self.assertEqual(a.doc["copies"], was["copies"])
        self.assertEqual(self.said, [])


if __name__ == "__main__":
    unittest.main()
