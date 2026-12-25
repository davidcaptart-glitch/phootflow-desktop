"""Entrelazar trazos: quién pasa por encima, nudos, moverlos después, deshacer, guardar, SVG, PDF y ventana."""
import copy
import math
import os
import sys
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt":
    os.environ.setdefault("QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np  # noqa: E402
from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QImage, QMouseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import vector_geom as VG  # noqa: E402
import vector_history as VH  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_ops as VO  # noqa: E402
import vector_paint as VP  # noqa: E402
import vector_render as VR  # noqa: E402
import vector_svg as VS  # noqa: E402
import vector_weave as VWV  # noqa: E402

app = QApplication.instance() or QApplication([])
RED, BLUE = "#C02020", "#2050C0"


def st(color, w=20):
    return VM.style(fill=None, stroke=color, stroke_w=w)


def rgba(doc):
    img = VR.render_image(doc, 0).convertToFormat(QImage.Format_RGBA8888)
    return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.width(), 4).astype(int)


def at(doc, x, y):
    return "#%02X%02X%02X" % tuple(rgba(doc)[int(y), int(x), :3])


def knot(cx=200, cy=150, k=30, color=BLUE):
    t = np.linspace(0, 2 * math.pi, 241)
    pts = np.stack([cx + k * (np.sin(t) + 2 * np.sin(2 * t)), cy + k * (np.cos(t) - 2 * np.cos(2 * t))], 1)
    return VM.path(VG.fit_curve(pts, 0.3, closed=True), st(color, 12))


class Engine(unittest.TestCase):
    def make(self, *nodes, size=(400, 300)):
        doc = VM.new_document(*size)
        VM.layers(doc)[0]["children"] += nodes
        h = VH.History()
        VWV.install(h, lambda: doc)
        with h.begin("Entrelazar") as tx:
            gid = VWV.create(tx, doc, [n["id"] for n in nodes])
        return doc, h, VM.find(doc, gid)[0] if gid else None

    def rings(self):
        return self.make(VM.ellipse(150, 150, 80, 80, st(RED)), VM.ellipse(250, 150, 80, 80, st(BLUE)))

    def tops(self, doc, g):
        return [at(doc, *VG.apply(VG.world_matrix(doc, g["id"]), *x["p"])) for x in g["weave"]["x"]]

    def test_anillos(self):
        doc, h, g = self.rings()
        self.assertEqual(sorted(self.tops(doc, g)), [BLUE, RED])           # uno por encima y otro por debajo
        self.assertEqual(g["weave"]["gap"], 0)
        with h.begin("Cruce") as tx:
            VWV.flip(tx, g, 0)
        self.assertEqual(len(set(self.tops(doc, g))), 1)
        h.undo()
        self.assertEqual(len(set(self.tops(doc, g))), 2)

    def test_trenza_alterna(self):
        doc, h, g = self.make(*[VM.line(20, 60 + i * 60, 380, 60 + i * 60, st(RED)) for i in range(4)],
                              *[VM.line(80 + i * 80, 20, 80 + i * 80, 280, st(BLUE)) for i in range(4)])
        self.assertEqual(len(g["weave"]["x"]), 16)
        for i in range(4):
            for j in range(4):
                same = at(doc, 80 + i * 80, 60 + j * 60) == at(doc, 80, 60)
                self.assertEqual(same, (i + j) % 2 == 0)

    def test_nudo_de_un_trazo(self):
        """Se cruza consigo mismo: tres cruces, con separación para que se vea, y el trazo nunca se corta por donde va encima."""
        doc, h, g = self.make(knot())
        self.assertEqual(len(g["weave"]["x"]), 3)
        self.assertGreater(g["weave"]["gap"], 0)
        self.assertEqual(self.tops(doc, g), [BLUE] * 3)
        with h.begin("x") as tx:
            VWV.set_params(tx, g, color="#00FF00")
        green = (np.abs(rgba(doc)[..., :3] - (0, 255, 0)).sum(-1) < 30).sum()
        self.assertGreater(green, 60)
        with h.begin("x") as tx:
            VWV.set_params(tx, g, gap=0.0)
        self.assertEqual(VWV.patch_of(g)["children"], [])

    def test_mover_y_cambiar_despues(self):
        doc, h, g = self.rings()
        with h.begin("Cruce") as tx:
            VWV.flip(tx, g, 0)
        want = self.tops(doc, g)
        ring = g["children"][0]
        with h.begin("Mover") as tx:
            VO.transform_world(tx, doc, [ring["id"]], VG.translate(14, 9))
        self.assertEqual(self.tops(doc, g), want)                          # lo decidido a mano sigue en su cruce
        with h.begin("Color") as tx:
            VO.set_style(tx, doc, [ring["id"]], "stroke", "#00A040")
        self.assertNotIn(RED, json_colors(g))
        with h.begin("Lejos") as tx:
            VO.transform_world(tx, doc, [ring["id"]], VG.translate(-400, 0))
        self.assertEqual((g["weave"]["x"], VWV.patch_of(g)["children"]), ([], []))
        h.undo(), h.undo(), h.undo()
        self.assertEqual(self.tops(doc, g), want)

    def test_mover_el_grupo_y_duplicar(self):
        doc, h, g = self.rings()
        want = self.tops(doc, g)
        with h.begin("x") as tx:
            new = VO.duplicate(tx, doc, [g["id"]], 0, 0)
            VO.transform_world(tx, doc, [g["id"]], VG.mul(VG.translate(10, 5), VG.about(VG.rotate(20), 200, 150)))
        self.assertEqual(self.tops(doc, g), want)
        with h.begin("y") as tx:
            VO.delete(tx, doc, [g["id"]]) if hasattr(VO, "delete") else tx.remove(VM.find(doc, g["id"])[1]["children"], g)
        self.assertEqual(self.tops(doc, VM.find(doc, new[0])[0]), want)

    def test_degradado_igual_que_el_de_su_trazo(self):
        """El trozo que pasa por encima lleva el mismo degradado que el trazo entero: no se nota el parche."""
        grad = VP.linear([{"o": 0, "c": "#FF0080"}, {"o": 1, "c": "#2000FF"}])
        r = VM.rect(60, 60, 200, 160, 0, st(grad))
        ref = VM.new_document(400, 300)
        VM.layers(ref)[0]["children"].append(copy.deepcopy(r))
        doc, h, g = self.make(r, VM.ellipse(250, 210, 90, 70, st("#FFB000")))
        k = next(i for i, c in enumerate(self.tops(doc, g)) if c != "#FFB000")
        x, y = g["weave"]["x"][k]["p"]
        self.assertLess(np.abs(rgba(doc) - rgba(ref))[int(y), int(x)].max(), 6)

    def test_nada_que_entrelazar(self):
        self.assertIsNone(self.make(VM.line(0, 0, 50, 0, st(RED)), VM.line(0, 90, 50, 90, st(RED)))[2])
        self.assertIsNone(self.make(VM.image("x.png", 0, 0, 50, 50), VM.line(0, 9, 50, 9, st(RED)))[2])

    def test_quitar_convertir_y_desagrupar(self):
        for what in ("release", "expand", "ungroup"):
            doc, h, g = self.rings()
            seen = rgba(doc)
            with h.begin("x") as tx:
                VO.ungroup(tx, doc, [g["id"]]) if what == "ungroup" else getattr(VWV, what)(tx, g)
            self.assertFalse(any(n.get("weave") or n.get("weave_patch") for n, _, _ in VM.walk(doc["root"])))
            self.assertEqual(sum(n["type"] == "ellipse" for n, _, _ in VM.walk(doc["root"])), 2)
            self.assertEqual(bool(np.abs(rgba(doc) - seen).max() < 8), what != "release")

    def test_guardar_svg_y_pdf(self):
        doc, h, g = self.make(knot(120), VM.ellipse(220, 150, 70, 70, st(RED)))
        want = rgba(doc)
        with tempfile.TemporaryDirectory() as d:
            back = VM.load(VM.save(doc, os.path.join(d, "w.pfvector")))
            import vector_pdf as VPDF
            VPDF.export_pdf(doc, os.path.join(d, "w.pdf"))
            self.assertFalse(VPDF.has_raster(doc))                          # todo en trazados
        self.assertEqual(VM.find(back, g["id"])[0]["weave"], g["weave"])
        for untrusted in (False, True):
            got, _ = VS.parse_svg(VS.to_svg(doc), untrusted=untrusted)
            d2 = VM.new_document(400, 300)
            VM.layers(d2)[0]["children"] = [got]
            VM.normalize(d2)
            self.assertLess(np.abs(rgba(d2) - want).mean(), 0.5)
            w = [n for n, _, _ in VM.walk(d2["root"]) if n.get("weave")]
            self.assertEqual(len(w), 0 if untrusted else 1)
            if w:                                                          # y se sigue pudiendo cambiar
                h2 = VH.History()
                VWV.install(h2, lambda: d2)
                with h2.begin("x") as tx:
                    tx.set(d2, "name", "otro")
                self.assertEqual([x["over"] for x in w[0]["weave"]["x"]], [x["over"] for x in g["weave"]["x"]])
                self.assertLess(np.abs(rgba(d2) - want).mean(), 0.5)


def json_colors(g):
    return [n["style"]["fill"] for n in VWV.patch_of(g)["children"]]


class View(unittest.TestCase):
    def test_ventana(self):
        import actions.bind as AB
        import vector
        import vector_hooks as VHK
        import vector_weave_ui as VWVU
        from PySide6.QtWidgets import QMenu
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            v = vector.VectorView(tmp)
            v.resize(1300, 800)
            v.show()
            c = v.canvas
            ns = [VM.ellipse(400 + i * 200, 500, 160, 160, st(RED, 40)) for i in range(2)]
            c.do("x", lambda tx: [VO.add_node(tx, v.doc, n, c.active_layer) for n in ns])
            c.set_selection([n["id"] for n in ns])
            AB.run("vector.weave.create")
            g = VWVU.group_of(c)
            self.assertEqual((c.tool, len(g["weave"]["x"])), ("direct", 2))
            c.grab()
            before = [x["over"] for x in g["weave"]["x"]]
            q = VWVU._screen(c)[1][0]
            for typ, held in ((QEvent.MouseButtonPress, Qt.LeftButton), (QEvent.MouseButtonRelease, Qt.NoButton)):
                app.sendEvent(c, QMouseEvent(typ, q, QPointF(c.mapToGlobal(q.toPoint())), Qt.LeftButton, held, Qt.NoModifier))
            self.assertEqual([x["over"] for x in g["weave"]["x"]], [not before[0], before[1]])
            v.undo()
            self.assertEqual([x["over"] for x in g["weave"]["x"]], before)
            dlg = VWVU.options(v, run=False)
            gap = g["weave"]["gap"]
            dlg.gap.setValue(20)
            self.assertEqual(g["weave"]["gap"], 20)
            dlg.reject()
            self.assertEqual(g["weave"]["gap"], gap)
            c.set_selection([g["children"][0]["id"]])                      # con un hilo elegido también se sabe cuál es
            AB.run("vector.weave.invert")
            self.assertEqual([x["over"] for x in g["weave"]["x"]], [not b for b in before])
            m = QMenu()
            VHK.fill_object_menu(v, m)
            self.assertTrue(any(a.text() == "Entrelazar" for a in m.actions()))
            AB.run("vector.weave.release")
            self.assertNotIn("weave", g)
            v.close()
            v.deleteLater()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
