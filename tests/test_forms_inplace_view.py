"""«Editar aquí» en la ventana de verdad (D-301, lámina «FormsEditar»)."""
import copy
import os
import shutil
import unittest

import numpy as np
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from actions import bind as AB
from forms import assembly as A
from forms import doc as D
from forms import inplace as IP
from forms import store as ST
from forms_canvas import UP
from render3d import gizmo as GZ
from tests import test_forms_assembly_view as TA
from tests.test_forms_combine import box, rod
from tests.test_forms_inplace import prints
from tests.test_forms_mass_view import shoot
from tests.test_forms_view import wait


class Aqui(TA.Base):
    def setUp(self):
        super().setUp()
        import theme as T
        self.w.setStyleSheet(T.QSS + self.w.styleSheet())
        self.asked, self.answers = [], []
        self.w._three = lambda text, opts: (self.asked.append(text), self.answers.pop(0))[1]
        self.w._copies = lambda name, n, taken: (self.asked.append((name, n)), self.answers.pop(0))[1]
        self.w._ask = lambda text: (self.asked.append(text), self.answers.pop(0))[1]
        self.foot = self.form("Pie", lambda p: box(p, 0, 0, 10, 10, 10))
        self.c1, self.c2, self.p1, self.p2 = self.add(self.box, self.lid, self.foot, self.foot)
        self.place({self.c2: (0, 0, 20), self.p1: (0, 0, -10), self.p2: (50, 0, -10)})

    def add(self, *forms):
        out = []
        for f in forms:
            self.a.add_form(f)
            self.idle()
            out.append(self.a.doc["copies"][-1]["id"])
        return out

    def place(self, at):
        def go(a):
            def put(d):
                for cid, (x, y, z) in at.items():
                    A.item(d, "copies", cid)["m"] = [1.0, 0, 0, x, 0, 1.0, 0, y, 0, 0, 1.0, z]
            a.change("Colocar", put)
        self.a.do("Colocar", go, refit=True)
        self.idle()
        self.a.save_now()

    def enter(self, cid, *answers):
        self.answers += answers
        self.a.edit_here(cid)
        self.idle()
        return self.w.inside

    def taller(self, t):
        self.w.change("Más alta", lambda p: p["features"][1].__setitem__("distance", t) and None)
        self.idle()

    def volume(self, cid):
        return self.a.got["shown"][A.item(self.a.doc, "copies", cid)["part"]].result["body"]["volume"]

    def test_cancel_and_the_rest(self):
        v = self.w.v
        self.w.save_now()
        before, doc, mine = prints(self.cfg), copy.deepcopy(self.a.doc), self.w.s
        self.assertIsNotNone(self.enter(self.c2))
        self.assertEqual((self.w.asm, self.w.front, self.asked), (None, self.w, []))      # una sola: no se pregunta nada
        self.assertEqual({a["id"] for a in v.around}, {self.c1, self.p1, self.p2})
        self.assertAlmostEqual(next(a for a in v.around if a["id"] == self.c1)["m"][2][3], -20)      # en su sitio, visto desde la tapa
        self.assertIn("Editando «Tapa»", self.w.inside.text.text().replace("<b>", "").replace("</b>", ""))
        shoot(self.w, "ed_dentro")
        AB.run("forms.file.new", external=False)                                          # nada que saque de aquí sin terminar
        self.assertIsNotNone(self.w.inside)
        self.assertFalse(self.w.open_id(self.box))
        self.w.inside.set_mode("off")
        self.assertEqual(v.around, [])
        self.w.inside.set_mode("full")
        self.idle()
        self.taller(9)
        self.assertEqual({k: x for k, x in prints(self.cfg).items() if IP.FOLDER not in k}, before)
        self.answers.append(False)
        self.assertFalse(self.w.inside.cancel())
        self.answers.append(True)
        self.assertTrue(self.w.inside.cancel())
        self.idle()
        self.assertEqual((prints(self.cfg), self.a.doc, self.w.asm, self.w.inside), (before, doc, self.a, None))
        self.assertIs(self.w.s, mine)
        self.assertTrue(self.w.ui.name.isVisibleTo(self.w.ui.work))
        self.assertEqual(self.said, [])

    def test_all_of_them_or_only_this(self):
        self.enter(self.p1, None)
        self.assertIsNone(self.w.inside)
        self.assertEqual(self.asked, [("Pie", 2)])
        self.enter(self.p2, (True, "Pie (alto)"))
        n = len(self.a.a._undo)
        self.taller(8)
        AB.run("forms.asm.finish", external=False)
        self.idle()
        self.assertEqual((len(self.a.a._undo), self.w.asm), (n + 1, self.a))
        self.assertEqual((round(self.volume(self.p1)), round(self.volume(self.p2))), (1000, 800))
        self.assertIn("sin choques nuevos", self.a.ui.toast.text())
        self.assertIsNone(self.a.after)
        AB.run("forms.edit.undo", external=False)
        self.idle()
        self.assertEqual(round(self.volume(self.p2)), 1000)

    def test_what_no_longer_fits(self):
        self.enter(self.p1, (False, ""))
        self.taller(14)                                                                   # los dos se meten en la caja
        self.w.inside.finish()
        self.idle()
        kinds = [k for k, _x in __import__("forms_inplace_view").problems(self.a)]
        self.assertEqual(kinds, ["clash", "clash"])
        shoot(self.w, "ed_no_cuadra")
        self.press("Es a propósito")
        self.idle()
        self.assertEqual(len(__import__("forms_inplace_view").problems(self.a)), 1)
        self.press("Deshacer el cambio")
        self.idle()
        self.assertIsNone(self.a.after)
        self.assertEqual(round(self.volume(self.p1)), 1000)
        self.assertEqual(D.first(ST.STORE.load(self.cfg, self.foot))["features"][1]["distance"], 10)
        self.assertEqual(set(self.a.a.states().values()), {"ok"})

    def test_closed_half_way(self):
        aid = self.a.doc["id"]
        self.enter(self.c2)
        self.taller(9)
        self.w.save_now()
        self.w.close()
        from forms_view import FormsView
        self.w = w = FormsView(self.cfg, self.e)
        w.resize(1340, 820)
        w._warn = w._info = self.said.append
        w.show()
        w._three = lambda text, opts: (self.asked.append(text), "go")[1]
        self.assertTrue(w.open_assembly(aid))
        self.a = w.asm
        self.assertTrue(wait(until=lambda: w.inside is not None))
        self.idle()
        self.assertIn("Tapa", self.asked[-1])
        self.assertEqual(w.part["features"][1]["distance"], 9)
        w.inside.finish()
        self.idle()
        self.assertEqual(round(self.volume(self.c2)), 60 * 40 * 9)
        self.assertEqual(self.said, [])

    def test_someone_else_changed_it(self):
        self.enter(self.c2)
        self.taller(9)
        self.edit(self.lid, lambda p: p["features"][1].update(distance=7.0))
        self.answers.append("")
        self.w.inside.finish()
        self.idle()
        self.assertIsNotNone(self.w.inside)                                               # se dice y se sigue dentro
        self.assertIn("en otro sitio", self.asked[-1])
        self.assertEqual(D.first(ST.STORE.load(self.cfg, self.lid))["features"][1]["distance"], 7.0)
        self.answers.append(IP.NEW)
        self.w.inside.finish()
        self.idle()
        self.idle()
        self.assertIsNone(self.w.inside)
        self.assertEqual(D.first(ST.STORE.load(self.cfg, self.lid))["features"][1]["distance"], 7.0)
        self.assertEqual(round(self.volume(self.c2)), 60 * 40 * 9)

    def at(self, p):
        """Un punto de la pieza que se edita (mm) → dónde está en el lienzo."""
        v = self.w.v
        i = v.layout3d.active
        x, y, w, h = v._rect(i)
        q, ok = GZ.project(v.layout3d.cams[i], w, h, UP @ np.array(p, float))
        self.assertTrue(ok[0])
        return round(x + q[0][0]), round(y + q[0][1])

    def tap(self, p):
        QTest.mouseClick(self.w.v, Qt.LeftButton, Qt.NoModifier, QPoint(*self.at(p)))
        self.idle()

    def test_leaning_on_the_others(self):
        w = self.w
        tube = self.form("Taco", lambda p: rod(p, "XY", 6, 10))
        cid, = self.add(tube)
        self.place({cid: (30, 20, 30)})                                                   # flota 5 mm por encima de la tapa
        self.enter(self.c2)
        v = w.v
        v.layout3d.cams[0].set_view("top")
        v.fit()
        wait(30)
        top = next(f for f in w.s.shown["topology"]["faces"] if f["kind"] == "plane" and f["frame"]["n"][2] > 0.9)
        fr = top["frame"]
        flat = lambda q: tuple(float((np.array(q, float) - fr["o"]) @ np.array(fr[k])) for k in "xy")
        w.set_tool("circle")
        w.enter_sketch(top)
        self.idle()
        self.assertTrue(w.inside.lean.isVisibleTo(w))
        x, y = self.at((30, 20, 5))
        s = v._point(x + 3, y + 2, top)
        self.assertEqual(s.text, "Centro · Taco")
        for a, b in zip(s.p, flat((30, 20, 5))):
            self.assertAlmostEqual(a, b, places=6)
        x, y = self.at((25, 0, 5))
        self.assertIn(v._point(x + 1, y, top).text, ("Arista · Caja", "Arista · Pie"))     # la esquina no está cerca: la arista
        w.inside.magnet.setChecked(False)
        self.assertNotIn("·", v._point(*self.at((30, 20, 5)), top).text)
        w.inside.magnet.setChecked(True)
        # copiar el borde del taco en la cara de arriba
        AB.run("forms.asm.project", external=False)
        self.tap((10, 10, 5))
        self.assertIsNotNone(v.onto)
        self.tap((36, 20, 20))
        f = w.part["features"][-1]
        self.assertEqual((f["name"], f["taken"]), ("Arista proyectada 1", "Taco"))
        c = next(e for e in f["sketch"]["entities"] if e["type"] == "circle")
        self.assertAlmostEqual(c["r"], 6)
        self.assertEqual((w.s.failed, w.tool), ([], "project"))
        self.assertIn("Arista proyectada 1 (Taco)", w.inside.taken.text())
        self.assertIsNotNone(v.onto)                                                      # se puede seguir con otra
        shoot(w, "ed_apoyarse")
        w.set_tool("select")
        w.inside.finish()
        self.idle()
        self.assertEqual(round(self.volume(self.c2)), 60 * 40 * 5)                         # una línea de apoyo no cambia el sólido
        self.w.leave_assembly()
        self.w.set_tool("project")
        self.assertEqual(self.w.tool, "select")

    def test_a_step_with_my_changes_on_top(self):
        from forms import gestures as G
        path = os.path.join(self.cfg, "Regleta.step")

        def write(fn):
            d = D.new_part("Regleta")
            fn(d)
            r = self.e.call("rebuild", {**D.plan(d), "step": "Regleta"})
            shutil.copy(os.path.join(r["dir"], r["step"]["file"]), path)
        write(lambda p: box(p, 0, 0, 50, 10, 10))
        self.a.do("Añadir", lambda a: a.add_file(path))
        self.idle()
        cid = self.a.doc["copies"][-1]["id"]
        self.place({cid: (0, 100, 0)})
        self.enter(cid)
        w, sha = self.w, A.IM._sha(path)
        self.assertIn("importada", w.inside.text.text())
        self.assertIn("Regleta.step", w.inside.came.text())
        self.assertTrue(w.inside.off.isHidden())
        end = next(f for f in w.s.shown["topology"]["faces"] if f["kind"] == "plane" and f["frame"]["n"][0] > 0.9)
        w.change("Agujero", lambda p: G.drill(p, end, (0, 0), 4, 20) and None)
        self.idle()
        self.assertEqual(w.s.failed, [])
        self.assertIn("1 operación tuya", w.inside.came.text())
        self.assertFalse(w.inside.off.isHidden())
        w.v.fit()
        shoot(w, "ed_importada")
        w.inside.finish()
        self.idle()
        self.assertEqual(A.IM._sha(path), sha)
        vol = self.volume(cid)
        self.assertLess(vol, 5000)
        write(lambda p: rod(p, "XY", 5, 50))                                              # llega otro, ya sin esa cara
        pid = A.item(self.a.doc, "copies", cid)["part"]
        self.a.got["states"] = self.a.a.states()
        self.assertEqual(self.a.got["states"][pid], "changed")
        self.a.refresh(pid)
        self.idle()
        self.assertIn(pid, self.a.got["stopped"])                                         # se para y se dice; no se pone en otra
        self.a.select([])
        self.assertIn("se ha parado", self.texts())
        shoot(w, "ed_parada")
        self.enter(cid)
        self.assertIsNotNone(w.inside)
        self.assertIsNotNone(w.s.shown)                                                   # se ve lo que sí sale, para poder arreglarlo
        self.assertTrue(w.s.stale)
        shoot(w, "ed_parada_dentro")
        self.assertFalse(w.inside.finish())                                               # así no se termina
        self.assertIsNotNone(w.inside)
        self.answers.append(True)
        w.inside.only_file()
        self.idle()
        self.assertEqual((w.s.failed, w.s.stale), ([], False))
        w.inside.finish()
        self.idle()
        self.assertEqual(self.a.got["stopped"], {})
        self.assertAlmostEqual(self.volume(cid), np.pi * 25 * 50, places=3)

    def test_the_question(self):
        import forms_inplace_view as FIV
        d = FIV.CopiesDialog(self.w, "Pie", 4, {"Pie (2)"})
        self.assertFalse(d.only)
        self.assertEqual(d.ok.text(), "Editar las 4")
        d.show()
        shoot(d, "ed_copias")
        d.g.button(1).setChecked(True)
        self.assertEqual((d.only, d.name.text(), d.ok.text()), (True, "Pie (3)", "Editar solo esta"))
        d.close()

    def test_double_click(self):
        self.a.select([])
        self.a.v.did.emit("edit", {"copy": self.c2})
        self.idle()
        self.assertEqual(self.w.inside.draft["copy"], self.c2)
        self.assertTrue(os.path.isdir(IP.folder(self.cfg, self.a.doc["id"])))


if __name__ == "__main__":
    unittest.main()
