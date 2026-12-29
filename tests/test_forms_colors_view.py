"""Colores de trabajo y grupos en la ventana de FORMS (D-294), con el motor y OpenGL (si no, se salta)."""
import collections

from PySide6.QtCore import Qt

import forms_colors_ui as CUI
import forms_panels as FP
from forms import colors as C
from forms import doc as D
from forms import gestures as G
from tests import test_forms_assembly_view as TA
from tests import test_forms_weld_view as TW
from tests.test_forms_colors import BLUE, GREEN, RED, board
from tests.test_forms_mass_view import shoot

VIOLET = "#B287F0"


class Pieza(TW.Ventana):
    def setUp(self):
        super().setUp()
        w = self.w
        w._set_doc(board(), False)
        w.started = True
        self.calm()
        for x, r in ((20, 4.0), (80, 4.0), (50, 9.0)):
            top = next(f for f in self.v.shown.faces if "f2/end" in f["names"])
            w.change("Agujero", lambda p, top=top, x=x, r=r: G.drill(p, top, (x, 30), 2 * r, None) and None)
            self.calm()
        self.assertFalse(w.s.failed)
        self.holes = [f["id"] for f in w.part["features"] if f["type"] == "hole"]
        self.said = []
        w._name = lambda _t, d: self.name
        w._ask = lambda t: self.said.append(t) or True
        w._info = self.said.append
        w._choose = lambda a, b, c: self.said.append((a, b, c)) or True
        self.name = "Agujeros para atornillar"

    def row(self, fid=None, gid=None):
        t, todo = self.w.ui.tree, []
        todo = [t.topLevelItem(0)]
        while todo:
            it = todo.pop()
            if fid and it.data(0, Qt.UserRole) == fid or gid and it.data(0, FP.GROUP) == gid:
                return it
            todo += [it.child(k) for k in range(it.childCount())]

    def pick(self, *fids):
        self.w.select_many(list(fids)) if len(fids) > 1 else self.w.select(fids[0])
        self.calm()

    def cols(self):
        return collections.Counter(c for c, _ in self.v.shown.colors(self.w.part))

    def test_groups_and_colors(self):
        w, ui, (a, b, big) = self.w, self.w.ui, self.holes
        t = ui.tree
        t.setCurrentItem(self.row(a))
        self.row(b).setSelected(True)                                          # con Ctrl
        self.calm()
        self.assertEqual(w.picked, [a, b])
        self.assertEqual(len(t.selectedItems()), 2)
        ui.group_btn.click()
        self.calm()
        g = C.groups(w.part)[0]
        self.assertEqual((g["name"], len(g["ops"]), w.group), (self.name, 4, g["id"]))      # cada agujero con su croquis
        it = self.row(gid=g["id"])
        self.assertEqual((it.text(0), it.text(1), it.childCount(), it.isExpanded(), t.currentItem() is it), (self.name, "4", 2, True, True))      # cada croquis, dentro de su agujero
        self.assertEqual(ui.color_box.title.text(), "COLOR DEL GRUPO")
        n = w.s.result
        ui.color_box.dots[VIOLET].click()
        self.calm()
        self.assertIs(w.s.result, n)                                           # pintar no recalcula
        self.assertEqual(self.cols()[VIOLET], 2)
        self.assertEqual([x["text"] for x in self.v.tags], [self.name])
        self.assertEqual(w.group, g["id"])
        self.name = "Paso del cable"
        self.pick(big)
        ui.group_btn.click()
        self.calm()
        ui.color_box.dots["#F0A04B"].click()
        self.calm()
        ui.fold_group(w.group)
        self.assertFalse(self.row(gid=w.group).isExpanded())
        w.set_tool("bucket")                                                   # y una cara, a mano
        side = next(i for i, f in enumerate(self.v.shown.faces) if f["kind"] == "plane" and f["frame"]["n"][1] < -0.9)
        self.v.select([], [(self.v.shown.oid, 0, side)])
        self.v.chosen.emit()
        self.calm()
        self.assertEqual(ui.color_box.title.text(), "COLOR DE LA CARA")
        ui.color_box.dots["#52C7A8"].click()
        self.calm()
        self.assertEqual((self.cols()["#52C7A8"], [f[2] for f in self.v.faces]), (1, [side]))
        self.assertIn("Una cara, a mano", [x["text"] for x in self.v.tags])
        shoot(w, "co_pieza")
        w.set_tool("select")
        w.select_group(g["id"])
        self.calm()
        shoot(w, "co_grupo")
        w.undo()
        self.calm()
        self.assertEqual(self.cols()["#52C7A8"], 0)

    def test_copy_paste_clear(self):
        w, ui, (a, b, _) = self.w, self.w.ui, self.holes
        self.pick(a)
        self.assertFalse(ui.color_box.copy.isEnabled() or ui.color_box.paste.isEnabled() or ui.color_box.clear.isEnabled())
        ui.color_box.dots[RED].click()
        self.calm()
        ui.color_box.copy.click()
        self.pick(b)
        ui.color_box.paste.click()
        self.calm()
        self.assertEqual(C.paint(w.part)["ops"], {a: RED, b: RED})
        ui.color_box.clear.click()
        self.calm()
        self.assertEqual(C.paint(w.part)["ops"], {a: RED})
        w.select("")
        self.calm()
        self.assertEqual(ui.color_box.title.text(), "COLOR DE LA PIEZA")
        ui.color_box.dots[BLUE].click()
        self.calm()
        self.assertEqual((w.part["color"], self.cols()[RED]), (BLUE, 1))
        self.pick(next(f["id"] for f in w.part["features"] if f["type"] == "sketch"))
        ui.color_box.dots[RED].click()
        self.assertEqual(C.paint(w.part)["ops"], {a: RED})                     # un croquis no tiene caras

    def test_only_consecutive(self):
        w, (a, b, big) = self.w, self.holes
        self.pick("f2", b, big)
        CUI.make_group(w)
        self.calm()
        self.assertIn("va después de «" + w.op_name(a), self.said[0][1])
        self.assertEqual(self.said[0][2], "Agrupar solo las 4 seguidas")
        self.assertEqual(len(C.groups(w.part)[0]["ops"]), 4)
        self.assertEqual([f["id"] for f in w.part["features"] if f["type"] == "hole"], self.holes)

    def test_hide_and_turn_off(self):
        w, (a, b, _) = self.w, self.holes
        self.pick(a, b)
        CUI.make_group(w)
        self.calm()
        gid, vol = w.group, w.s.shown["body"]["volume"]
        names = [x.text() for x in CUI.menu(w, gid, w).actions() if x.text()]
        self.assertEqual(names, ["Cambiar el nombre", "Copiar color", "Pegar color", "Ocultar en la vista", "Desactivar las 4", "Deshacer el grupo"])
        n = sum(len(p["tri"]) for m in self.v.sc["meshes"].values() for p in m["prims"])
        CUI.hide(w, gid)
        self.calm()
        self.assertLess(sum(len(p["tri"]) for m in self.v.sc["meshes"].values() for p in m["prims"]), n)
        self.assertEqual(w.s.shown["body"]["volume"], vol)
        CUI.hide(w, gid)
        CUI.toggle_off(w, gid)
        self.calm()
        self.assertGreater(w.s.shown["body"]["volume"], vol + 1)
        self.assertEqual(self.said, [])
        CUI.toggle_off(w, gid)
        self.calm()
        self.assertAlmostEqual(w.s.shown["body"]["volume"], vol, 6)
        w.select_group(gid)
        CUI.ungroup(w, gid)
        self.calm()
        self.assertEqual((C.groups(w.part), len(w.part["features"])), ([], 8))

    def test_turning_off_what_another_needs(self):
        w = self.w
        self.pick("f1", "f2")
        CUI.make_group(w)
        self.calm()
        w._ask = lambda t: self.said.append(t) and False
        CUI.toggle_off(w, w.group)
        self.calm()
        self.assertIn(w.op_name(self.holes[0]), self.said[0])
        self.assertFalse(any(f.get("off") for f in w.part["features"]))        # dijo que no

    def test_a_lost_color_is_told(self):
        w, a = self.w, self.holes[0]
        wall = next(i for i, f in enumerate(self.v.shown.faces) if any(n.startswith(a + "/") for n in f["names"]))
        self.v.select([], [(self.v.shown.oid, 0, wall)])
        self.v.chosen.emit()
        CUI.put(w, GREEN)
        self.calm()
        self.assertTrue(w.ui.lost.isHidden())
        w.delete(a)
        self.calm()
        self.assertFalse(w.ui.lost.isHidden())
        self.assertIn("Se ha perdido el color de 1 cara", w.ui.lost.text.text())
        w.ui.lost.where.click()
        self.assertEqual(len(self.v.lost_at), 1)
        shoot(w, "co_perdido")
        w.ui.lost._forget()
        self.calm()
        self.assertTrue(w.ui.lost.isHidden())


class Conjunto(TA.Base):
    def test_colors_go_with_the_piece(self):
        self.add(self.box, self.lid)
        v = self.a.v
        self.assertEqual(len(v.sc["textures"]), 0)
        pid = self.a.doc["copies"][0]["part"]
        got = self.a.got["recipes"][pid]
        C.set_op(got, next(f["id"] for f in got["features"] if f["type"] == "extrude"), RED)
        got["groups"] = [{"id": "g1", "ops": [got["features"][0]["id"]], "hide": True}]
        self.a._show()
        self.assertIn(RED, [m["color"] for m in v.sc["materials"].values()])
