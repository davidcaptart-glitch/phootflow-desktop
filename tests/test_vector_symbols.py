"""VECTOR: símbolos (vector_symbols, vector_symbols_ui)."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import vector_geom as VG  # noqa: E402
import vector_history as VH  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_ops as VO  # noqa: E402
import vector_svg as VS  # noqa: E402
import vector_symbols as VSYM  # noqa: E402


def _setup():
    d = VM.new_document(800, 600)
    a = VM.rect(10, 10, 40, 40)
    b = VM.ellipse(80, 30, 20, 20)
    VM.layers(d)[0]["children"] += [a, b]
    h = VH.History()
    VSYM.install(h, lambda: d)
    with h.begin("c") as tx:
        gid = VSYM.create(tx, d, [a["id"], b["id"]], "Sello")
    return d, h, gid


def _g(d, i):
    return VM.find(d, i)[0]


class EngineTest(unittest.TestCase):
    def test_create_place_and_sync(self):
        d, h, g1 = _setup()
        sid = _g(d, g1)["symbol"]
        self.assertEqual(VSYM.symbols(d)[sid]["name"], "Sello")
        with h.begin("p") as tx:
            g2 = VSYM.place(tx, d, sid, None, 500, 400)
        box = VG.world_bbox(d, g2)
        self.assertAlmostEqual((box[0] + box[2]) / 2, 500, delta=1)
        # editar dentro de una copia cambia las demás y el original, en el mismo paso
        r2 = _g(d, g2)["children"][0]
        with h.begin("e") as tx:
            tx.set(r2, "w", 90.0)
        self.assertEqual(_g(d, g1)["children"][0]["w"], 90.0)
        self.assertEqual(VSYM.symbols(d)[sid]["children"][0]["w"], 90.0)
        ids = {n["id"] for n, _, _ in VM.walk(_g(d, g1))} & {n["id"] for n, _, _ in VM.walk(_g(d, g2))}
        self.assertFalse(ids)  # cada copia con ids propios
        h.undo()
        self.assertEqual(_g(d, g1)["children"][0]["w"], 40.0)
        self.assertEqual(_g(d, g2)["children"][0]["w"], 40.0)

    def test_deshacer_lo_cambiado_en_dos_copias(self):
        """Editar una copia y luego otra, y deshacer las dos veces: todas vuelven a como estaban."""
        d, h, g1 = _setup()
        with h.begin("p") as tx:
            g2 = VSYM.place(tx, d, _g(d, g1)["symbol"], None, 500, 400)
        for g, w in ((g1, 70.0), (g2, 90.0)):
            with h.begin("e") as tx:
                tx.set(_g(d, g)["children"][0], "w", w)
        h.undo(), h.undo()
        self.assertEqual([_g(d, g)["children"][0]["w"] for g in (g1, g2)], [40.0, 40.0])
        h.redo(), h.redo()
        self.assertEqual([_g(d, g)["children"][0]["w"] for g in (g1, g2)], [90.0, 90.0])

    def test_own_transform_is_not_shared(self):
        d, h, g1 = _setup()
        sid = _g(d, g1)["symbol"]
        with h.begin("p") as tx:
            g2 = VSYM.place(tx, d, sid)
        with h.begin("m") as tx:
            VO.transform_world(tx, d, [g2], VG.translate(100, 0))
            tx.set(_g(d, g2), "opacity", 0.5)
        self.assertEqual(_g(d, g1).get("opacity", 1.0), 1.0)
        self.assertNotEqual(_g(d, g1).get("transform"), _g(d, g2).get("transform"))

    def test_duplicate_stays_linked_and_detach(self):
        d, h, g1 = _setup()
        with h.begin("d") as tx:
            g2 = VO.duplicate(tx, d, [g1], 50, 50)[0]
        self.assertEqual(_g(d, g2)["symbol"], _g(d, g1)["symbol"])
        with h.begin("x") as tx:
            VSYM.detach(tx, d, [g2])
        with h.begin("e") as tx:
            tx.set(_g(d, g1)["children"][0], "w", 70.0)
        self.assertEqual(_g(d, g2)["children"][0]["w"], 40.0)  # suelta: no cambia

    def test_delete_symbol_and_rename(self):
        d, h, g1 = _setup()
        sid = _g(d, g1)["symbol"]
        with h.begin("r") as tx:
            VSYM.rename(tx, d, sid, "Logo")
        self.assertEqual(_g(d, g1)["name"], "Logo")
        with h.begin("q") as tx:
            self.assertEqual(VSYM.delete_symbol(tx, d, sid), 1)
        self.assertNotIn("symbol", _g(d, g1))
        h.undo()
        self.assertEqual(_g(d, g1)["symbol"], sid)

    def test_svg_round_trip_and_adopt(self):
        d, h, g1 = _setup()
        sid = _g(d, g1)["symbol"]
        svg = VS.to_svg(d, None)
        self.assertIn("data-pf-symbol", svg)
        g, _rep = VS.parse_svg(svg)
        d2 = VM.new_document(800, 600)
        h2 = VH.History()
        VSYM.install(h2, lambda: d2)
        with h2.begin("i") as tx:
            VO.add_node(tx, d2, g)
            g2 = VO.add_node(tx, d2, VM.clone(g))
        self.assertIn(sid, VSYM.symbols(d2))
        self.assertEqual(len(VSYM.instances(d2, sid)), 2)
        a = next(n for n in VSYM.instances(d2, sid) if n["id"] != g2 and n is not _g(d2, g2))
        with h2.begin("e") as tx:
            tx.set(a["children"][0], "w", 33.0)
        self.assertTrue(all(i["children"][0]["w"] == 33.0 for i in VSYM.instances(d2, sid)))

    def test_install_once(self):
        h = VH.History()
        self.assertTrue(VSYM.install(h, lambda: None))
        self.assertFalse(VSYM.install(h, lambda: None))
        self.assertEqual(len(h.before_commit), 1)


class UiTest(unittest.TestCase):
    def test_actions_and_panel(self):
        import vector as V
        import vector_symbols_ui as VSU
        v = V.VectorView(tempfile.mkdtemp())
        c = v.canvas
        r = VM.rect(100, 100, 30, 30)
        c.do("forma", lambda tx: VO.add_node(tx, c.doc, r, c.active_layer))
        c.set_selection([r["id"]])
        gid = VSU.create(v)
        self.assertTrue(VSU.selected_instance(c))
        sid = VM.find(c.doc, gid)[0]["symbol"]
        g2 = VSU.place(v, sid)
        p = VSU.SymbolsPanel(v)
        self.assertEqual(p.list.count(), 1)
        self.assertIn("2", p.list.item(0).text())
        inner = VM.find(c.doc, g2)[0]["children"][0]
        c.do("e", lambda tx: tx.set(inner, "w", 77.0))
        self.assertEqual(VM.find(c.doc, gid)[0]["children"][0]["w"], 77.0)
        c.set_selection([g2])
        self.assertEqual(VSU.detach(v), [g2])


if __name__ == "__main__":
    unittest.main()
