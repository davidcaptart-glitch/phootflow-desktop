"""La pieza soldada en la ventana de FORMS de verdad (D-285): dibujar, perfiles, esquinas, placas, cordones, lista y biblioteca (D-286)."""
import csv
import math
import os
import shutil
import tempfile
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

import forms_prefs as FPR
import forms_weld_view as VW
import theme as T
from forms import engine as E
from forms import profiles as PF
from forms import weld as W
from forms import weld_pick as WP
from tests import forms_parts as P
from tests.test_forms_view import wait
from tests.test_forms_weld import table, two

APP = QApplication.instance() or QApplication([])


class Elegir(unittest.TestCase):
    """Lo que se puede tocar, sin ventana ni motor."""

    def test_corners_of_the_frame(self):
        _d, w, m = table()
        s = W.solve(w)
        cs = WP.corners(s)
        self.assertEqual(len(cs), 14)
        mitre = next(c for c in cs if c["pair"] and {c["a"], *c["b"]} == set(m["top"][:2]))
        self.assertEqual(WP.now(s, mitre)[0], "miter")
        self.assertEqual(len(WP.alike(cs, mitre)), 4)
        WP.set_corner(w, mitre, "a", 2)
        s = W.solve(w)
        self.assertEqual((s["errors"], WP.now(s, next(c for c in WP.corners(s) if c["p"] == mitre["p"] and c["pair"]))[0]), ({}, "a"))

    def test_places_for_plates(self):
        _d, w, m = table()
        s = W.solve(w)
        self.assertEqual({t["key"][1] for t in WP.tips(s)}, set(m["legs"]))
        keys = {q["key"] for q in WP.nooks(s)}
        for g in w["plates"]:
            if g["type"] == "gusset":
                self.assertIn(WP.spot_of(w, g), keys)
        foot = next(g for g in w["plates"] if g["type"] == "foot")
        self.assertEqual(len(WP.same_plates(w, foot)), 4)

    def test_reach(self):
        d, w, a, b = two("40x40x3", b=(0, 0, -500))
        w2 = W.new_doc()["parts"][0]["weld"]
        prof = next(iter(w["profiles"].values()))
        i = W.add_member(w2, W.add_line(w2, (0, 0, 0), (700, 0, 0)), prof)
        j = W.add_member(w2, W.add_line(w2, (350, 0, -500), (350, 0, -28)), prof)
        WP.reach(w2, W.solve(w2), i, j)
        s = W.solve(w2)
        self.assertEqual((s["errors"], round(s["members"][j].length, 6)), ({}, 480))

    def test_csv(self):
        _d, w, _m = table()
        cut = W.cutlist(w, W.solve(w))
        with tempfile.TemporaryDirectory() as t:
            p = os.path.join(t, "lista.csv")
            WP.write_csv(p, cut, W.bars(w, cut))
            with open(p, encoding="utf-8-sig", newline="") as f:
                text = f.read()
        rows = list(csv.reader(text.splitlines(), delimiter=";"))
        self.assertTrue(any("Marco, lado largo" in r and "1200" in r for r in rows), text)


@unittest.skipUnless(P.HAS and os.environ.get("QT_QPA_PLATFORM") != "offscreen", P.WHY + " o sin OpenGL")
class Ventana(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.e = E.Engine(test=True)

    @classmethod
    def tearDownClass(cls):
        cls.e.close()

    def setUp(self):
        from forms_view import FormsView
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        ini = QSettings(os.path.join(self.cfg, "ajustes.ini"), QSettings.IniFormat)      # nunca los del equipo
        keep = mock.patch.object(FPR, "_q", lambda: ini)
        keep.start()
        self.addCleanup(keep.stop)
        self.w = w = FormsView(self.cfg, self.e)
        w.setStyleSheet(T.QSS + w.styleSheet())
        self.said = []
        say = w.ui.say
        w.ui.say = lambda t, *a: (self.said.append(t), say(t))
        w._warn = w._info = self.said.append
        w._ask = lambda t: (self.said.append(t), True)[1]
        w.resize(1330, 780)
        w.show()
        wait(120)
        self.v, self.k = w.v, w.ui.weld
        self.addCleanup(self.close)
        if not self.v.r.ok:
            self.skipTest("sin OpenGL")

    def close(self):
        wait(until=lambda: not self.w.busy)
        self.w.close()
        self.w.shutdown()
        wait(30)

    def calm(self):
        wait(60)
        wait(until=lambda: not self.w.busy and not self.k._late.isActive())
        self.assertEqual(self.w.s.failed, [])

    def test_laser_on_an_empty_weld_says_what_fits_here(self):
        self.w.new_weld()
        self.calm()
        self.said.clear()
        self.w.set_tool("laser")
        self.assertIn("cartela", " ".join(self.said))
        self.assertNotIn("Empujar", " ".join(self.said))

    def test_after_a_weld_another_part_is_framed_by_itself(self):
        from forms import doc as D
        self.table()
        big = self.v.layout3d.cams[self.v.layout3d.active].dist
        self.w._set_doc(D.new_form("Pieza"), True)
        self.calm()
        self.w.ui.fit()
        self.assertEqual(self.v.skel.points(), [])
        self.assertLess(self.v.layout3d.cams[self.v.layout3d.active].dist, big / 3)

    def px(self, p):
        q, _ok = self.v.skel._px(self.v.layout3d.active, [p])
        return QPoint(*(round(float(x)) for x in q[0]))

    def move(self, p):
        at = QPointF(self.px(p))
        APP.sendEvent(self.v, QMouseEvent(QEvent.MouseMove, at, self.v.mapToGlobal(at), Qt.NoButton, Qt.NoButton, Qt.NoModifier))

    def click(self, p):
        self.move(p)
        QTest.mouseClick(self.v, Qt.LeftButton, pos=self.px(p))

    def table(self):
        d, w, m = table()
        self.w._set_doc(d, False)
        self.w.started = True
        self.calm()
        return m

    def main(self):
        self.calm()
        self.k.primary.click()
        self.calm()

    def members(self):
        return self.w.part["weld"]["members"]

    def lines(self, rows, *names):
        self.w.new_weld()
        self.calm()
        for a, b in rows:
            self.k.did("wl_draw", (a, b))
        self.calm()
        self.w.set_tool("wl_member")
        for i, q in zip(list(self.k.lines), names):
            self.k.sel = {i}
            self.k._load_member()
            self.k.use_profile(self.k.lib.search(q)[0])
            self.k.m["align"] = (0, 0)
            self.k.put_member()
            self.calm()

    # --- dibujar
    def test_start_has_four_ways(self):
        names = [b.accessibleName() for b in self.w.findChildren(QPushButton)]
        for t in ("Una pieza", "Una chapa", "Una pieza soldada", "Un ensamblaje"):
            self.assertIn(t, names)
        next(b for b in self.w.findChildren(QPushButton) if b.accessibleName() == "Una pieza soldada").click()
        self.calm()
        self.assertTrue(self.k.on)
        self.assertEqual((self.w.s.doc["kind"], self.w.tool, self.k.tab), ("weld", "wl_line", "lines"))

    def test_draw_a_frame_with_the_mouse(self):
        self.w.new_weld()
        self.calm()
        self.v.set_view("top")
        self.w.set_tool("wl_rect")
        self.click((0, 0, 0))
        self.move((300, 200, 0))
        QTest.keyClicks(self.v, "1200x600")
        QTest.keyClick(self.v, Qt.Key_Return)
        self.calm()
        self.assertEqual(len(self.k.lines), 4)
        self.v.set_view("persp")
        self.w.ui.fit()
        self.w.set_tool("wl_line")
        self.click((1200, 600, 0))
        self.move((1200, 600, -100))
        self.assertEqual(self.v.skel.now["axis"], 2)                               # va por Z sin decirlo
        QTest.keyClicks(self.v, "760")
        QTest.keyClick(self.v, Qt.Key_Return)
        QTest.keyClick(self.v, Qt.Key_Escape)
        self.calm()
        self.assertEqual(list(self.k.lines.values())[-1][:2], ((1200, 600, 0), (1200, 600, -760)))
        self.w.set_tool("wl_member")
        self.k.sel = set(self.k.lines)
        self.k._load_member()
        self.k.use_profile(self.k.lib.search("40x40x3")[0])
        self.k.show()
        self.main()
        self.assertEqual((len(self.members()), self.k.s["errors"]), (5, {}))
        self.assertEqual(sorted(r["length"] for r in self.k.cut["rows"]), [600, 720, 1200])
        self.w.undo()
        self.calm()
        self.assertEqual(self.members(), [])

    # --- el croquis en 3D (D-292)
    def frame(self):
        """Un marco de 1200 × 600 con una pata, dibujado con el ratón."""
        self.w.new_weld()
        self.calm()
        self.w.set_tool("wl_rect")
        self.click((0, 0, 0))
        self.move((150, 100, 0))
        QTest.keyClicks(self.v, "1200x600")
        QTest.keyClick(self.v, Qt.Key_Return)
        self.calm()
        self.w.ui.fit()
        self.w.set_tool("wl_line")
        self.click((1200, 0, 0))
        self.move((1200, 0, -100))
        QTest.keyClicks(self.v, "760")
        QTest.keyClick(self.v, Qt.Key_Return)
        QTest.keyClick(self.v, Qt.Key_Escape)
        self.calm()

    def rules(self, kind):
        return [r for r in self.w.part["weld"]["rules"] if r["type"] == kind]

    def test_drawing_leaves_the_sketch_fixed(self):
        self.frame()
        self.assertEqual((len(self.rules("fixed")), len(self.rules("axis"))), (1, 5))
        self.assertEqual([r["value"] for r in self.rules("length")], [1200, 600, 760])
        self.assertEqual((self.k.rep.dof, self.k.rep.free), (0, []))
        self.w.set_tool("select")
        self.w.ui.fit()
        self.calm()
        self.click((600, 0, 0))
        self.assertEqual(self.k.sel, {next(iter(self.k.lines))})
        self.click((1200, 0, -760))
        self.assertEqual(len(self.k.psel), 1)

    def test_tab_changes_the_plane(self):
        self.frame()
        self.w.set_tool("wl_line")
        self.click((1200, 600, 0))
        for _ in range(2):
            QTest.keyClick(self.v, Qt.Key_Tab)
        self.assertEqual((self.v.skel.plane, self.v.skel.last), (1, (1200, 600, 0)))
        self.move((1100, 600, -300))
        self.assertEqual(self.v.skel.now["p"][1], 600)
        for _ in range(2):
            QTest.keyClick(self.v, Qt.Key_Tab)
        self.assertIsNone(self.v.skel.plane)

    def test_a_dimension_commands_and_a_clash_does_not(self):
        self.frame()
        k = self.k
        a, _b, c = list(k.lines)[:3]
        self.w.set_tool("select")
        k.sel = {a}
        k.show()
        self.calm()
        e = k.fields["length"]
        e.setText("1500")
        e.editingFinished.emit()
        self.calm()
        self.assertEqual(self.rules("length")[0]["value"], 1500)
        self.assertEqual({round(p[0]) for p, _f in k.nodes.values()}, {0, 1500})
        was = self.w.part["weld"]
        self.assertFalse(k.put_rule("length", [c], 900))
        self.calm()
        self.assertEqual(self.w.part["weld"], was)
        self.assertEqual(k.clash[2][0], self.rules("length")[0]["id"])
        self.w.undo()
        self.calm()
        self.assertEqual({round(p[0]) for p, _f in k.nodes.values()}, {0, 1200})

    def test_a_bent_tube_is_one_piece(self):
        self.frame()
        self.w.set_tool("select")
        ls = list(self.k.lines)[1:]                                                   # en la primera esquina hay pata: ahí no se dobla
        self.k.sel = set(ls[:2])
        self.k.show()
        self.calm()
        e = self.k.fields["bend"]
        e.setText("120")
        e.editingFinished.emit()
        self.calm()
        self.w.set_tool("wl_member")
        self.k.sel = set(ls[:2])
        self.k.put_member()
        self.calm()
        w = self.w.part["weld"]
        self.assertEqual((len(w["bends"]), len(w["members"]), self.k.s["errors"]), (1, 1, {}))
        self.assertEqual(self.k.cut["rows"][0]["bends"], "curva de 90°, radio 120")
        self.w.set_tool("select")
        self.k.tab = "lines"
        node = w["bends"][0]["at"]
        pts = VW._arc(self.k.lines, w, w["bends"][0], {})
        p = self.k.nodes[node][0]
        self.assertLess(max(math.dist(q, p) for q in pts), 120.001)                  # por dentro de la esquina
        self.k.bend(node, "")
        self.calm()
        self.assertEqual(len(self.w.part["weld"]["members"]), 2)

    def test_it_asks_before_bending_other_lines(self):
        self.w.new_weld()
        self.calm()
        for d in (((0, 0, 0), (500, 0, 0)), ((500, 0, 0), (700, 300, 0)), ((700, 300, 0), (0, 0, 0))):
            self.k.did("wl_draw", d)
            self.calm()
        self.w._ask = lambda t: (self.said.append(t), False)[1]
        was = self.w.part["weld"]
        self.k.put_rule("perpendicular", list(self.k.lines)[:2])
        self.assertIn("se tuercen", self.said[-1])
        self.assertEqual(self.w.part["weld"], was)

    # --- unir
    def test_corner_plates_and_beads(self):
        m = self.table()
        k = self.k
        k.go("corners")
        self.calm()
        self.assertEqual(len(k.corner), 14)
        k.go("weld")
        wait(until=k.touch_ok)
        self.calm()
        n = len(k.places())
        self.assertGreater(n, 20)
        k.did("wl_seam", next(q for q in k.places() if q["kind"] == "fillet")["key"])
        self.main()
        self.assertEqual(len(self.w.part["weld"]["beads"]), 1)
        k.weld_all()
        self.calm()
        self.assertEqual(len(self.w.part["weld"]["beads"]), n)
        self.assertEqual({q["key"] for q in k.places() if q["bead"]}, {q["key"] for q in k.places()})
        k.edit = next(g["id"] for g in self.w.part["weld"]["plates"] if g["type"] == "foot")
        k._load_plate(k.edit)
        k.e["t"] = 8.0
        k.all_same = True
        k.put_plates()
        self.calm()
        self.assertEqual([g["t"] for g in self.w.part["weld"]["plates"] if g["type"] == "foot"], [8] * 4)
        self.assertEqual(len(m["legs"]), 4)

    def test_cap_and_plate(self):
        self.lines([((0, 0, 0), (400, 0, 0))], "tubo rectangular 60x40x3")
        k = self.k
        self.w.set_tool("wl_end")
        k.e["what"] = "cap"
        k.show()
        self.calm()
        for q in list(k.spot):
            k.did("wl_spot", q["key"])
        self.main()
        self.assertEqual([g["type"] for g in self.w.part["weld"]["plates"]], ["cap", "cap"])

    def test_gap_is_said_and_mended(self):
        self.lines([((0, 0, 0), (700, 0, 0)), ((350, 0, -500), (350, 0, -28))], "40x40x3", "40x40x3")
        k = self.k
        k.go("weld")
        self.calm()
        k.two = [m["id"] for m in self.members()]
        k._why_not()
        self.calm()
        self.assertIn("8 mm", k.gap)
        k.reach()
        self.calm()
        self.assertIn(480, [round(r["length"], 6) for r in k.cut["rows"]])

    # --- después y lista
    def test_skim_the_top(self):
        self.table()
        self.k.go("after")
        self.w.set_tool("skim")
        self.calm()
        self.click((600, 20, 760))
        QTest.keyClicks(self.v, "0,5")
        QTest.keyClick(self.v, Qt.Key_Return)
        self.calm()
        b = self.w.s.shown["body"]["bbox"]
        self.assertEqual([round(y - x, 3) for x, y in zip(*b)], [1240, 640, 759.5])

    def test_list_to_pdf_and_csv(self):
        self.table()
        k = self.k
        k.go("list")
        self.calm()
        self.assertEqual((k.rows.rowCount(), len(k.plan[0]["bars"])), (5, 2))
        for ext, head in (("pdf", b"%PDF"), ("csv", b"\xef\xbb\xbf")):
            p = os.path.join(self.cfg, "lista." + ext)
            self.w._save_path = lambda *a, p=p: p
            k.save_list()
            with open(p, "rb") as f:
                self.assertEqual(f.read(len(head)), head)
        k.set_bar("1000")
        self.calm()
        self.assertTrue(k.plan[0]["too_long"])
        self.w.new_weld()                                                          # la barra se recuerda
        self.calm()
        self.assertEqual(self.w.part["weld"]["bar"], 1000)

    def test_split_what_does_not_fit(self):
        self.lines([((0, 0, 0), (7300, 0, 0))], "40x40x3")
        self.k.go("list")
        self.calm()
        self.w._name = lambda *a: "3650"
        self.k.split()
        self.calm()
        self.assertEqual([(r["count"], r["length"]) for r in self.k.cut["rows"]], [(2, 3650)])
        self.assertEqual((self.k.plan[0]["too_long"], len(self.w.part["weld"]["beads"])), ([], 1))

    def test_another_document_takes_the_desk_away(self):
        self.table()
        with mock.patch("sys.excepthook") as bad:
            self.w.new_doc()
            self.calm()
        bad.assert_not_called()
        self.assertFalse(self.k.on)
        self.w.set_tool("wl_line")
        self.assertNotEqual(self.w.tool, "wl_line")

    # --- la biblioteca
    def test_library(self):
        from forms_weld_library import LibraryDialog
        self.w.new_weld()
        self.calm()
        k = self.k
        shop = k.shops.add("Taller de prueba")
        d = LibraryDialog(self.w, k.lib, k.shops)
        self.addCleanup(d.deleteLater)
        d.find.setText("40x40x3")
        self.assertEqual(d.pick()["id"], "shs/40×40×3")
        d._shops(shop["id"])
        d.have.setChecked(True)
        d._have(True)
        d.bar.setText("5800")
        d._bar()
        self.assertEqual(k.shops.bars(shop["id"]), {"shs/40×40×3": 5800})
        d.find.clear()
        d.only.setChecked(True)
        self.assertEqual([p["id"] for p in d.rows()], ["shs/40×40×3"])
        d.only.setChecked(False)
        svg = os.path.join(self.cfg, "mio.svg")
        with open(svg, "w", encoding="utf-8") as f:
            f.write('<svg xmlns="http://www.w3.org/2000/svg" width="30mm" height="20mm" viewBox="0 0 30 20"><path d="M0 0H30V20H0Z"/></svg>')
        self.w._open_path = lambda *a: svg
        self.w._name = lambda *a: "El mío"
        d.from_drawing()
        p = d.pick()
        self.assertTrue(p["own"], self.said)
        self.assertEqual([round(x, 3) for x in PF.box(p)], [30, 20])
        d.delete()
        self.assertFalse(any(p["own"] for p in k.lib.items))


if __name__ == "__main__":
    unittest.main()
