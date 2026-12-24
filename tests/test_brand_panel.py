"""Panel «Marca» común (`brand_core.panel` + `brand_panel`) con las vistas reales de Graphics, Flow y Vector."""
import os
import tempfile
import unittest

import tests._qt_env  # noqa: F401

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import graphics_engine as G  # noqa: E402
import vector_model as VM  # noqa: E402
from brand_core import kit as BK  # noqa: E402
from brand_core import model as BM  # noqa: E402
from brand_core import panel as BP  # noqa: E402
from brand_core import store as BS  # noqa: E402

SHOT = os.environ.get("PF_SHOT", "")
_SET_DIR = tempfile.mkdtemp()


def _fake_settings():
    from PySide6.QtCore import QSettings
    return QSettings(os.path.join(_SET_DIR, "ajustes.ini"), QSettings.IniFormat)


import brand_mine_ui as BMU  # noqa: E402
import brand_panel as BPN  # noqa: E402
BPN._settings = _fake_settings       # nunca los ajustes de este equipo
BMU.settings = _fake_settings


def make_brand(cfg, name="Café Solana", cols=("#1F4D3A", "#D9623B", "#F3E9DA")):
    b = BS.create(cfg, name, colors=[BM.new_color(c, "", "primary" if i == 0 else "secondary")
                                     for i, c in enumerate(cols)])
    BM.set_fonts(b, "Georgia", "Segoe UI")
    b = BS.save(cfg, b)
    BK.set_active(cfg, b["id"])
    return b


def recolor(cfg, b, old, new):
    b = BS.load(cfg, b["id"])
    for c in b["colors"]:
        if c["hex"] == old:
            c["hex"] = new
    return BS.save(cfg, b)


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = self.tmp.name
        self.b = make_brand(self.cfg)

    def tearDown(self):
        self.tmp.cleanup()

    def test_states(self):
        self.assertEqual(BP.state(None, self.b)["kind"], "none")
        r = BP.doc_ref(self.b)
        self.assertEqual(BP.state(r, self.b)["kind"], "current")
        self.assertEqual(r["colors"], BM.palette(self.b))
        b2 = recolor(self.cfg, self.b, "#1F4D3A", "#23395B")
        st = BP.state(r, b2)
        self.assertEqual(st["kind"], "stale")
        self.assertEqual(st["parts"], ["colors"])
        self.assertEqual(BP.changed_colors(st), [("#1F4D3A", "#23395B")])
        kept = BP.keep(r, b2)
        self.assertEqual(BP.state(kept, b2)["kind"], "kept", "«Dejarlo así» no vuelve a avisar")
        b3 = recolor(self.cfg, b2, "#D9623B", "#E8A33D")
        self.assertEqual(BP.state(kept, b3)["kind"], "stale", "otro cambio sí avisa")
        other = make_brand(self.cfg, "Bodas Norte")
        self.assertEqual(BP.state(r, other)["kind"], "other")
        self.assertIn("Puesta en este diseño", BP.status_text(BP.state(BP.doc_ref(other), other), "graphics"))

    def test_mine(self):
        self.assertEqual(BP.mine(self.cfg), self.b["id"], "con una sola marca, esa es «Mi marca»")
        self.assertFalse(BP.needs_choice(self.cfg))
        other = make_brand(self.cfg, "Bodas Norte")
        self.assertTrue(BP.needs_choice(self.cfg))
        BP.set_mine(self.cfg, other["id"])
        self.assertFalse(BP.needs_choice(self.cfg))
        self.assertTrue(BP.can_edit(self.cfg, other["id"], studio=False))
        self.assertFalse(BP.can_edit(self.cfg, self.b["id"], studio=False))
        self.assertTrue(BP.can_edit(self.cfg, self.b["id"], studio=True))
        self.assertEqual(len(BS.list_brands(self.cfg)), 2, "nada se borra")

    def test_vector_changes_scope(self):
        d = VM.new_document(400, 300, "Logo")
        lay = VM.layers(d)[0]["children"]
        a = VM.rect(0, 0, 10, 10, st=VM.style(fill="#FF0000"))
        z = VM.rect(0, 0, 10, 10, st=VM.style(fill="#00FF00"))
        t = VM.text("Hola", 0, 0, family="Arial", size=48)
        lay += [a, z, t]
        all_ = BP.vector_changes(d, self.b)
        self.assertEqual({x[0] for x in all_}, {a["id"], z["id"], t["id"]})
        self.assertIn(("family", "Georgia"), [(k, v) for i, k, v in all_ if i == t["id"]])
        only = BP.vector_changes(d, self.b, ids=[a["id"]])
        self.assertEqual([x[0] for x in only], [a["id"]])
        self.assertEqual(BP.vector_changes(d, self.b, colors=False, ids=[a["id"]]), [])
        self.assertEqual(a["style"]["fill"], "#FF0000", "solo dice qué cambiar")


class GraphicsPanelTest(unittest.TestCase):
    def test_marca_creada_sin_elegirla(self):
        """Creada en Brand Studio y sin marca activa: el panel enseña la que sale en la lista, no «Aún no hay»."""
        import brand_panel as BPN

        class NoDoc:
            def has_doc(self):
                return False

            def ref(self):
                return None

        with tempfile.TemporaryDirectory() as cfg:
            BS.save(cfg, BM.new_brand("Faro"))
            p = BPN.BrandPanel(None, "graphics", cfg)
            p.host = NoDoc()
            p.refresh()
            self.assertEqual(p.b["name"], "Faro")
            self.assertNotIn("Aún no hay", p.status.text())

    def test_apply_stale_keep_undo(self):
        import graphics as GV
        with tempfile.TemporaryDirectory() as cfg:
            b = make_brand(cfg)
            v = GV.GraphicsView(cfg)
            v.resize(1500, 900)
            v.brand_studio = True
            v.load_design(G.new_design(800, 1100, name="Cartel"))
            G.sync_page(v.d)
            t = G.text_el(v.d, "Café recién tostado", "title", color="#FF0000", font="Arial")
            v.d["pages"][v.d.get("page", 0)]["elements"].append(t)
            v.rebuild()
            v.commit()
            p = v.brand_panel
            p.refresh()
            self.assertEqual(p.st["kind"], "none")
            self.assertEqual(p.b_apply.text(), "Poner la marca")
            p.apply()
            self.assertEqual(p.st["kind"], "current")
            self.assertIn("al día", p.status.text())
            el = next(e for e in v.d["pages"][v.d.get("page", 0)]["elements"] if e["id"] == t["id"])
            self.assertEqual(el["font"], "Georgia")
            self.assertIn(el["color"], BM.palette(b))
            recolor(cfg, b, "#1F4D3A", "#23395B")
            p.refresh()
            self.assertEqual(p.st["kind"], "stale")
            self.assertTrue(p.warn.isVisibleTo(p))
            if SHOT:
                v.show()
                APP.processEvents()
                v.grab().save(os.path.join(SHOT, "marca_1_graphics_cambio.png"))
            p.keep()
            self.assertEqual(p.st["kind"], "kept")
            self.assertFalse(p.warn.isVisibleTo(p))
            p.c_colors.setChecked(False)
            p.apply()
            self.assertEqual(p.st["kind"], "current")
            v.undo()
            v.deleteLater()


class FlowPanelTest(unittest.TestCase):
    def test_page_only(self):
        import flow
        import flow_model as FM
        import flow_store as FS
        with tempfile.TemporaryDirectory() as cfg:
            make_brand(cfg)
            v = flow.FlowView(cfg)
            v.brand_studio = False
            doc = FM.new_document("Prueba", FM.MULTIPAGE, preset_name="Álbum 30×30 cm", pages=2)
            v.load_doc(doc, FS.doc_path(cfg, doc["id"]))
            t0 = G.text_el(v.doc, "Uno", "title", color="#FF0000", font="Arial")
            t1 = G.text_el(v.doc, "Dos", "title", color="#FF0000", font="Arial")
            v.doc["pages"][0]["elements"].append(t0)
            v.doc["pages"][1]["elements"].append(t1)
            v.commit("Añadir")
            p = v.brand_panel
            p.refresh()
            self.assertEqual(p.b_edit.text().strip(), "Editar mi marca  ›".strip())
            v.set_page(1)
            p.c_only.setChecked(True)
            p.apply()
            e0 = next(e for e in v.doc["pages"][0]["elements"] if e["id"] == t0["id"])
            e1 = next(e for e in v.doc["pages"][1]["elements"] if e["id"] == t1["id"])
            self.assertEqual(e0["font"], "Arial", "solo esta página")
            self.assertEqual(e1["font"], "Georgia")
            self.assertEqual(p.st["kind"], "current")
            v.deleteLater()


class VectorPanelTest(unittest.TestCase):
    def test_selection_only_and_undo(self):
        import vector as V
        import vector_ops as VO
        with tempfile.TemporaryDirectory() as cfg:
            b = make_brand(cfg)
            v = V.VectorView(cfg)
            v.new_document(ask=False)
            c = v.canvas
            a = VM.rect(0, 0, 100, 100, st=VM.style(fill="#FF0000"))
            z = VM.rect(0, 0, 100, 100, st=VM.style(fill="#00FF00"))
            c.do("Añadir", lambda tx: (VO.add_node(tx, c.doc, a), VO.add_node(tx, c.doc, z)))
            c.set_selection([a["id"]])
            p = v.brand_panel
            p.refresh()
            self.assertEqual(p.c_only.text(), "Solo lo elegido")
            p.c_only.setChecked(True)
            p.apply()
            self.assertIn(VM.find(v.doc, a["id"])[0]["style"]["fill"], BM.palette(b))
            self.assertEqual(VM.find(v.doc, z["id"])[0]["style"]["fill"], "#00FF00")
            self.assertEqual(p.st["kind"], "current")
            v.history.undo()
            self.assertEqual(VM.find(v.doc, a["id"])[0]["style"]["fill"], "#FF0000", "un paso de Ctrl+Z")
            v.deleteLater()


class MyBrandTest(unittest.TestCase):
    def test_logo_para_cualquier_fondo_se_ve_y_se_cambia(self):
        import brand_mine_ui as BMU
        import flow_assets as FA
        from PySide6.QtGui import QColor, QPixmap
        with tempfile.TemporaryDirectory() as cfg:
            files = []
            for n in ("uno", "dos"):
                pm = QPixmap(40, 20)
                pm.fill(QColor("#AA3300"))
                files.append(os.path.join(cfg, n + ".png"))
                pm.save(files[-1])
            b = BM.new_brand("Faro")
            b["logos"] = [BM.new_logo(FA.asset_record(files[0], "brand"), "principal", "any")]
            BS.save(cfg, b)
            BP.set_mine(cfg, b["id"])
            scr = BMU.MyBrandScreen(cfg)
            self.assertNotIn("Sin logotipo", [x.text() for x in scr.findChildren(BMU.QLabel)])
            scr.ask_file = lambda: files[1]
            scr.change_logo("light")
            self.assertEqual(BM.logo_for(BS.load(cfg, b["id"]), "light")["asset"]["path"], files[1])

    def test_create_edit_and_choose(self):
        with tempfile.TemporaryDirectory() as cfg:
            scr = BMU.MyBrandScreen(cfg)
            self.assertIsNone(scr.b)
            b = scr.create("Café Solana")
            self.assertEqual(BP.mine(cfg), b["id"])
            scr.ask_color = lambda cur: "#1F4D3A"
            scr.add_color()
            self.assertEqual(BM.palette(BS.load(cfg, b["id"])), ["#1F4D3A"])
            rev = BS.load(cfg, b["id"])["revision"]
            scr.ask_color = lambda cur: "#23395B"
            chip = scr.findChildren(BMU.ColorChip)[0]
            chip.pick()
            self.assertEqual(BM.palette(BS.load(cfg, b["id"])), ["#23395B"], "se guarda solo")
            self.assertGreater(BS.load(cfg, b["id"])["revision"], rev)
            self.assertIn("Mi marca · Café Solana", scr.title())
            # varias marcas de antes: se elige una y las demás siguen
            BP.set_mine(cfg, "")
            BS.create(cfg, "Bodas Norte")
            scr.refresh()
            self.assertTrue(hasattr(scr, "choice"))
            other = next(x for x in BS.list_brands(cfg) if x["name"] == "Bodas Norte")
            scr.choose(other["id"])
            self.assertEqual(BP.mine(cfg), other["id"])
            self.assertEqual(len(BS.list_brands(cfg)), 2, "nada se borra")
            self.assertFalse(scr.b_back.isHidden())

    def test_plans_hidden_while_not_sold(self):
        with tempfile.TemporaryDirectory() as cfg:
            make_brand(cfg)
            scr = BMU.MyBrandScreen(cfg)
            self.assertFalse(BMU.sellable())
            self.assertTrue(scr.b_plans.isHidden())

    def test_moved_notice_once(self):
        import graphics as GV
        _fake_settings().remove(BPN.MOVED_KEY)
        with tempfile.TemporaryDirectory() as cfg:
            make_brand(cfg)
            v = GV.GraphicsView(cfg)
            v.brand_studio = False
            p = v.brand_panel
            p.refresh()
            self.assertFalse(p.moved.isHidden())
            self.assertIn("Mi marca", p.moved_title.text())
            p.moved_seen()
            p.refresh()
            self.assertTrue(p.moved.isHidden(), "una sola vez")
            v.deleteLater()


if __name__ == "__main__":
    unittest.main()
