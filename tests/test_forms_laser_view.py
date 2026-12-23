"""«Piezas para láser» en la ventana: una pieza, una soldada y un ensamblaje, con el motor y OpenGL (si no, se salta)."""
import os
import tempfile
import unittest
from unittest import mock

from PySide6.QtWidgets import QLabel, QPushButton

import forms_laser_view as FLV
from forms import doc as D
from forms import gestures as G
from forms import holes as HO
from sketch2d import profile as PF
from tests import test_forms_assembly_view as TA
from tests import test_forms_weld_view as TW
from tests.test_forms_mass_view import shoot
from tests.test_forms_weld import table

M8 = HO.with_thread(HO.plain(), "M", "M8")


def fill_shop(desk, material="Acero"):
    sid = desk.shops.add("Taller de prueba")["id"]
    desk.shops.set_laser(sid, material, [5, 8, 10, 12, 15, 20], 20, 3, 1)
    desk.shops.save(sid, material, 20, {"hole": 12})
    desk.shops.remember(sid, material)
    return sid


class Mira:
    def texts(self):
        return " | ".join(x.text() for x in self.desk.panel.findChildren(QLabel) if x.isVisibleTo(self.win))

    def push(self, text):
        next(b for b in self.desk.panel.findChildren(QPushButton) if b.text() == text and b.isVisibleTo(self.win)).click()
        self.calm()


class Pieza(Mira, TW.Ventana):
    win = property(lambda s: s.w)
    desk = property(lambda s: s.w.ui.laser)

    def bracket(self):
        d = D.new_form("Soporte del eje")
        p = D.first(d)
        G.draw_rect(p, "XY", (0, 0), (140, 90))
        D.add(p, "extrude", sketch="f1", distance=16.0)
        self.w._set_doc(d, False)
        self.w.started = True
        self.calm()

        def top(z):
            return max((f for f in self.w.s.shown["topology"]["faces"] if f["kind"] == "plane" and abs(f["center"][2] - z) < 1e-6), key=lambda f: f["area"])
        edges = [x["ref"] for x in self.w.s.shown["topology"]["edges"] if abs(x["length"] - 16) < 1e-6]
        self.w.change("r", lambda p: D.add(p, "fillet", radius=12.0, edges=edges) and None)
        self.calm()

        def pocket(p):
            G.draw_rect(p, top(16), (45, 25), (95, 65))
            D.add(p, "extrude", sketch=p["features"][-1]["id"], distance=-6.0, op="cut")
        self.w.change("p", pocket)
        self.calm()
        for z, at, dia, th in ((10, (70, 45), 25, None), (16, (20, 45), 18, None), (16, (120, 45), 18, None), (16, (32, 18), M8["diameter"], M8["thread"]), (16, (108, 72), M8["diameter"], M8["thread"])):
            self.w.change("h", lambda p, z=z, at=at, dia=dia, th=th: G.drill(p, top(z), at, dia, thread=th) and None)
            self.calm()
        self.w.set_material({**self.w.materials().get("pf.s235")}, None)
        self.calm()

    def test_a_part_inside_its_blank(self):
        self.bracket()
        fill_shop(self.desk)
        self.w.set_tool("laser")
        self.calm()
        self.assertEqual(self.w.ui.r_title.text(), "Piezas para láser")
        self.assertTrue(self.w.ui.std.isHidden() and self.desk.pane.isHidden())
        t = self.texts()
        self.assertIn("El bruto contiene la pieza entera", t)
        self.assertIn("146 × 96 mm", t)
        self.assertTrue(self.v.blank["ok"])
        self.assertIn("20 mm", self.v.blank["text"])
        shoot(self.w, "la_bruto")
        # elegir cantos, con un clic en el 3D
        self.push("Elegir")
        r = self.desk.row()
        i = next(i for i, e in enumerate(r["o"]["edges"]) if e["e"]["type"] == "line")
        self.desk.turn_edge(i)
        self.calm()
        self.assertEqual(self.desk.row()["p"]["grow"][i], 0)
        self.assertLess(self.desk.row()["size"][0] * self.desk.row()["size"][1], 146 * 96)
        self.w.undo()
        self.calm()
        self.assertEqual(set(self.desk.row()["p"]["grow"]), {3.0})
        self.push("Todos")
        solid, top = self.w.s.shown, next(f["id"] for f in self.w.part["features"] if f["type"] == "hole")
        # una plancha que no llega: se dice y no se puede sacar
        self.push("15")
        self.assertIn("La pieza se sale del bruto", self.texts())
        self.assertFalse(self.desk.to_vector.isEnabled())
        shoot(self.w, "la_asoma")
        self.push("Volver a lo propuesto")
        # los agujeros
        self.push("Agujeros")
        self.assertTrue(self.desk.pane.isVisible() and self.desk.list.isVisible())
        key = next(t["key"] for t in self.desk.row()["p"]["things"] if t["name"] == "Agujero Ø 25")
        self.desk.pick[key]["less"].click()
        self.calm()
        self.assertEqual(next(t["do"] for t in self.desk.row()["p"]["things"] if t["key"] == key), "less")
        shoot(self.w, "la_agujeros")
        self.assertIs(self.w.s.shown, solid)                                # la pieza no se ha rehecho
        self.assertTrue(self.desk.send_vector())
        self.assertEqual(len(os.listdir(os.path.join(self.cfg, "vectores"))), 1)
        self.in_vector(os.path.join(self.cfg, "vectores", os.listdir(os.path.join(self.cfg, "vectores"))[0]), top)
        self.w.set_tool("select")
        self.calm()
        self.assertTrue(self.desk.panel.isHidden() and self.desk.pane.isHidden() and self.desk.list.isHidden() and self.w.ui.std.isVisible())
        self.assertIsNone(self.v.blank)

    def in_vector(self, path, hole):
        """El dibujo, enlazado: la pieza cambia, VECTOR lo dice y se actualiza en un paso."""
        from vector import VectorView
        view = VectorView(self.cfg)
        self.addCleanup(view.deleteLater)
        view.setStyleSheet(TW.T.QSS)
        view.resize(1330, 780)
        view.show()
        self.assertTrue(view.open_path(path))
        TW.wait(200)
        note = view.vx_laser
        self.assertTrue(note.isHidden())
        shoot(view, "la_vector")
        # el DXF guardado antes también queda viejo
        with tempfile.TemporaryDirectory() as t, mock.patch("free_export_ui.deny", lambda *a: False), mock.patch.object(FLV.LaserDesk, "_dir", lambda s: t), \
                mock.patch.object(FLV.DxfDialog, "exec", lambda d: 1):
            self.assertTrue(self.desk.save_dxf())
        self.assertNotIn("antes del cambio", self.texts())
        self.w.change("x", lambda p: D.get(p, hole).__setitem__("diameter", 30) and None)
        self.calm()
        self.assertIn("antes del cambio", self.texts())
        self.w.save_now()
        note.look()
        self.assertFalse(note.isHidden())
        TW.wait(until=lambda: note.b_new.isEnabled())
        self.assertIn("Ø 30", note.what.text())
        shoot(view, "la_vector_cambio")
        self.assertTrue(note.update_all())
        self.assertTrue(note.isHidden())
        note.look()
        self.assertTrue(note.isHidden())
        view.undo() if hasattr(view, "undo") else view.history.undo()
        note.look()
        self.assertFalse(note.isHidden())
        note.leave()
        note.look()
        self.assertTrue(note.isHidden())
        view.close()

    def test_another_way_by_touching_a_face(self):
        self.bracket()
        self.w.set_tool("laser")
        self.calm()
        self.assertIn("No has escrito", self.texts())
        self.desk.ways["front"].click()
        self.calm()
        self.assertEqual(self.desk.row()["p"]["dir"], "front")
        f = next(i for i, f in enumerate(self.v.shown.faces) if f["kind"] == "plane" and abs(f["center"][2] - 16) < 1e-6)
        with mock.patch.object(self.v, "face_at", lambda x, y: (f, None)):
            self.assertTrue(self.desk.click(300, 300))
        self.calm()
        self.assertEqual(self.desk.row()["p"]["dir"], "top")

    def test_the_shop_dialog(self):
        self.bracket()
        self.w.set_tool("laser")
        self.calm()

        def answer(d):
            d.f["plates"].setText("10, 20 25")
            d.f["max"].setText("x")
            d.save()
            self.assertTrue(d.bad.text())
            d.f["max"].setText("25")
            d.f["hole"].setText("4")
            d.save()
            return d.result()
        with mock.patch.object(FLV.ShopDialog, "exec", answer):
            self.push("Cambiar cifras…")
        r = self.desk.row()
        self.assertEqual((r["p"]["plate"], r["p"]["least"]), (20.0, 20.0))        # lo del agujero era para el grueso de antes, 18
        self.assertEqual(self.desk.shops.all()[0]["name"], "Mi taller")

    def test_a_welded_frame(self):
        d, _w, _m = table()
        self.w._set_doc(d, False)
        self.w.started = True
        self.calm()
        self.w.set_tool("laser")
        self.calm()
        self.assertEqual(self.w.ui.r_title.text(), "Piezas para láser")
        self.assertIn("8 piezas listas", self.texts())
        self.assertIn("NO VAN AL LÁSER · 11", self.texts())
        self.assertTrue(self.desk.list.isVisible() and self.k.table.isHidden() and self.k.panel.isHidden())
        self.assertEqual(self.desk.table.rowCount(), 3)
        shoot(self.w, "la_soldada")
        self.desk.table.selectRow(1)
        self.calm()
        self.assertTrue(self.desk.pane.isVisible())
        shoot(self.w, "la_soldada_fila")
        self.desk.open(self.desk.sel)
        self.calm()
        self.assertIsNotNone(self.v.blank)
        self.push("‹ Todas las piezas")
        with tempfile.TemporaryDirectory() as t, mock.patch("free_export_ui.deny", lambda *a: False), mock.patch.object(FLV.LaserDesk, "_dir", lambda s: t), \
                mock.patch.object(FLV.DxfDialog, "exec", lambda d: (shoot(d, "la_dxf"), 1)[1]):
            out = self.desk.save_dxf()
            self.assertEqual(len(out), 3)
            from sketch2d import dxf
            for f in out[:2]:
                self.assertFalse(PF.profiles(dxf.read(f)[0]).issues)
        with mock.patch("free_export_ui.deny", lambda *a: True):
            self.assertEqual(self.desk.save_dxf(), [])
        self.w.set_tool("wl_list")
        self.calm()
        self.assertTrue(self.k.table.isVisible() and self.desk.list.isHidden() and self.desk.panel.isHidden())


class Conjunto(Mira, TA.Base):
    win = property(lambda s: s.a)
    desk = property(lambda s: s.a.ui.laser)

    def calm(self):
        for _ in range(400):
            TA.wait(15)
            if not self.a.busy and not self.desk._again.isActive():
                break

    def test_the_whole_assembly(self):
        self.add(self.box, self.lid)
        a = self.a
        a.set_tool("laser")
        self.calm()
        self.assertEqual(a.ui.title.text(), "Piezas para láser")
        self.assertTrue(a.ui.area.isHidden() and a.ui.table.isHidden() and self.desk.list.isVisible())
        self.assertEqual(len(self.desk.rows), 2)
        shoot(a, "la_conjunto")
        key = next(r["key"] for r in self.desk.rows if r["p"])
        self.desk.open(key)
        self.calm()
        steps = len(a._undo)
        self.desk.set("Cómo sale", how="raw", plate=None)
        self.calm()
        self.assertEqual((len(a._undo), self.desk.row()["p"]["flat"]), (steps + 1, False))
        shoot(a, "la_conjunto_una")
        a.undo()
        self.calm()
        self.assertTrue(self.desk.row()["p"]["flat"])
        a.set_tool("mass")
        self.calm()
        self.assertTrue(a.ui.area.isVisible() and self.desk.panel.isHidden() and a.ui.table.isVisible())


for _n in [n for n in dir(TW.Ventana) if n.startswith("test")]:      # las suyas ya se pasan en su archivo
    setattr(Pieza, _n, None)


if __name__ == "__main__":
    unittest.main()
