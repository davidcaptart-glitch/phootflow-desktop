"""Pantalla del estilo de la serie (lámina «Estilo de la serie», D-423) con la vista real de GRAPHICS: la banda,
«Aplicar a todos…» (antes y después, igualar uno a uno, aplicar en un paso, «Deshacer todo»), «Solo en este» y
«Volver a la serie». Equipos inventados y recortes sintéticos."""
import json
import os
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402

APP = tests._qt_env.app()

import graphics  # noqa: E402
import graphics_engine as G  # noqa: E402
import team_series as TS  # noqa: E402
import team_series_style_ui as TSU  # noqa: E402
from tests.test_team_series import _cut  # noqa: E402


def text(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def word(d):
    return next(e for e in d["elements"] if (e.get("champ") or {}).get("role") == "word")


class StyleScreenTest(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.s = TS.new()
        self.s["size"] = "screen"
        self.its = [TS.add_team(self.s, _cut(os.path.join(self.cfg, f"{i}.png")), w)
                    for i, w in enumerate(("Uno", "Dos", "Tres"))]
        TS.update_all(self.s, self.cfg)
        TS.save(self.s, self.cfg)
        self.v = graphics.GraphicsView(self.cfg)
        self.addCleanup(self.v.shutdown)

    def open(self, it):
        self.v.load_design(G.load(it["design"]))
        self.v.series_band.refresh()

    def test_band_and_apply_all(self):
        # un retoque a mano en «Tres» (el color), para decidir uno a uno
        d3 = G.load(self.its[2]["design"])
        word(d3)["color"] = "#00FF00"
        with open(self.its[2]["design"], "w", encoding="utf-8") as f:
            json.dump(d3, f)
        self.open(self.its[0])
        band = self.v.series_band
        self.assertTrue(band.isHidden())                               # sin cambios a mano, no sale
        word(self.v.d).update(font="Arial", color="#FF0000")
        self.v.commit()
        band.refresh()
        self.assertFalse(band.isHidden())
        self.assertEqual(band.title.text(), "Este cartel es de una serie de 3")
        self.assertIn("la letra", band.sub.text())
        self.assertIn("el color", band.sub.text())
        dlg = band.apply_all(sync=True)
        self.addCleanup(dlg.deleteLater)
        self.assertEqual(set(dlg.checks), {"font", "color"})
        self.assertEqual(len(dlg.rows), 3)
        self.assertIsNotNone(dlg.rows[1]["img_after"])
        self.assertEqual([bool(r["hand"]) for r in dlg.rows], [False, False, True])
        self.assertIn("1 tiene retoques tuyos", dlg.hand_count.text())
        self.assertEqual(dlg.b_apply.text(), "Cambiar 1 cartel")          # «Dos»; «Uno» ya lo tiene, «Tres» se queda
        self.assertIn("Tres se queda como está", dlg.foot_note.text())
        # sin el color: solo la letra
        dlg.checks["color"].setChecked(False)
        self.assertEqual(TSU.filter_part(dlg.part, dlg.groups()), {"word": {"font": "Arial"}})
        dlg.checks["color"].setChecked(True)
        dlg.cards[self.its[2]["id"]].equal.setChecked(True)            # igualar «Tres»
        self.assertEqual(dlg.equalize, {self.its[2]["id"]})
        self.assertEqual(dlg.foot_note.text(), "")
        self.assertEqual(dlg.b_apply.text(), "Cambiar 2 carteles")
        before = {it["id"]: text(it["design"]) for it in self.its}
        dlg.apply()
        self.assertEqual(dlg.pages.currentIndex(), 1)
        for it in self.its:
            w = word(G.load(it["design"]))
            self.assertEqual((w["font"], w["color"]), ("Arial", "#FF0000"))
        self.assertEqual(word(self.v.d)["font"], "Arial")              # la vista abierta lo tiene
        self.assertIn("2 carteles cambiados", dlg.done_text.text())
        self.assertEqual(dlg.b_go.text(), "Seguir con Uno")
        dlg.undo_all()                                                  # «Deshacer todo»
        after_undo = {it["id"]: word(G.load(it["design"])) for it in self.its}
        self.assertNotEqual(after_undo[self.its[1]["id"]]["font"], "Arial")
        self.assertEqual(after_undo[self.its[2]["id"]]["color"], "#00FF00")
        self.assertEqual(text(self.its[1]["design"]), before[self.its[1]["id"]])

    def test_leave_as_it_is(self):
        """«Dejarlo como está»: ese cartel no cambia nada y lo suyo queda como propio."""
        d3 = G.load(self.its[2]["design"])
        word(d3)["color"] = "#00FF00"
        font = word(d3)["font"]
        with open(self.its[2]["design"], "w", encoding="utf-8") as f:
            json.dump(d3, f)
        dlg = TSU.ApplyDialog(None, self.cfg, self.s, self.its[0]["id"],
                              {"word": {"font": "Arial", "color": "#FF0000"}}, sync=True)
        self.addCleanup(dlg.deleteLater)
        dlg.apply()
        w = word(G.load(self.its[2]["design"]))
        self.assertEqual((w["font"], w["color"]), (font, "#00FF00"))
        self.assertEqual(set(TS.own_keys(self.its[2])["word"]), {"font", "color"})
        self.assertEqual(word(G.load(self.its[1]["design"]))["font"], "Arial")
        self.assertIn("Tres se quedó como estaba", dlg.done_text.text())

    def test_only_here_and_back_to_series(self):
        self.open(self.its[1])
        band = self.v.series_band
        word(self.v.d)["font"] = "Arial"
        self.v.commit()
        band.refresh()
        band.only_here()
        band.refresh()
        self.assertTrue(band.isHidden())                               # «Solo en este»: no vuelve a salir…
        word(self.v.d)["color"] = "#123456"
        self.v.commit()
        band.refresh()
        self.assertFalse(band.isHidden())                              # …hasta otro cambio
        n = len(self.v.undo_st)
        band.back_to_series(ask=False)                                  # «Volver a la serie»
        self.assertNotEqual(word(self.v.d)["font"], "Arial")
        self.assertEqual(len(self.v.undo_st), n + 1)                    # un paso de su Ctrl+Z
        band.refresh()
        self.assertTrue(band.isHidden())

    def test_warning_fix_is_only_for_that_team(self):
        dlg = TSU.ApplyDialog(None, self.cfg, self.s, self.its[0]["id"], {"word": {"font": "Arial"}}, sync=True)
        self.addCleanup(dlg.deleteLater)
        dlg.apply()
        dlg.fix(self.its[1]["id"], "narrow")
        self.assertIn("cap", TS.own_keys(self.its[1])["word"])
        self.assertNotIn("style", self.its[0])



class StyleTabTest(unittest.TestCase):
    """«Estilo de todos» en la ventana de la serie: los mandos cambian la vista previa, no los carteles."""

    def setUp(self):
        import team_series_ui as TSUI
        self.cfg = tempfile.mkdtemp()
        self.s = TS.new()
        self.s["size"] = "screen"
        self.s["colors"] = ["#1F4FD1", "#F2C230"]
        self.its = [TS.add_team(self.s, _cut(os.path.join(self.cfg, f"{i}.png")), w)
                    for i, w in enumerate(("Uno", "Dos"))]
        TS.update_all(self.s, self.cfg)
        self.dlg = TSUI.SeriesDialog(None, self.cfg, self.s)
        self.addCleanup(self.dlg.deleteLater)
        self.page = self.dlg.style_page
        self.page.sync = True

    def test_controls_preview_and_apply(self):
        self.dlg.tabs.setCurrentWidget(self.page)
        page = self.page
        self.assertEqual(self.dlg.tabs.tabText(1), "Estilo de todos")
        self.assertIsNotNone(page.big.pixmap())
        self.assertEqual(len(page.strip_btns), 2)
        before = {it["id"]: text(it["design"]) for it in self.its}
        page.cap.bar.setValue(30)
        page.width.bar.setValue(90)
        page.space.bar.setValue(10)
        page.set_color("#1F4FD1")
        page.grad.setChecked(True)
        page.fx.setCurrentIndex(1)
        page.fx.activated.emit(1)
        page.shape_btns["arc"].click()
        page.place_btns["up"].click()
        part = page.part()["word"]
        self.assertEqual(part["cap"], 0.3)
        self.assertEqual(part["letter_w"], 0.9)
        self.assertEqual(part["spacing"], 2.0)
        self.assertEqual(part["color"], "#1F4FD1")
        self.assertEqual(part["grad"]["c2"], "#1F4FD1")
        self.assertEqual(part["tfx"], {"type": "outline", "thick": 50, "color": "#1F4FD1"})
        self.assertGreater(part["curve"], 0)
        self.assertLess(part["y"], page.base["y"])
        self.assertTrue(page.shape_btns["wave"].isEnabled())            # Onda (D-432)
        page.shape_btns["wave"].click()
        self.assertEqual((page.part()["word"]["curve"], page.part()["word"]["wave"]["waves"]), (0.0, 1.5))
        page.shape_btns["arc"].click()
        self.assertIs(page.part()["word"]["wave"], False)
        self.assertEqual({it["id"]: text(it["design"]) for it in self.its}, before)   # nada cambió aún
        dlg = page.apply_all()
        self.addCleanup(dlg.deleteLater)
        dlg.apply()
        w = word(G.load(self.its[1]["design"]))
        self.assertEqual((w["color"], w["tfx"]["type"]), ("#1F4FD1", "outline"))
        self.assertEqual(page.part(), {})
        page.set_key("font", "Arial")
        page.back()                                                     # «Volver al de antes»
        self.assertEqual(page.part(), {})

    def test_exceptions_column(self):
        """La columna «Estilo»: lo propio (violeta), lo retocado a mano (ámbar) o «El de todos», y volver."""
        import team_series_style_ui as TSU
        tab = self.dlg
        self.assertEqual(tab.table.columnCount(), 10)
        self.assertEqual(TSU.row_state(self.s, self.its[0]), ("all", "El de todos"))
        tab.table.cellWidget(0, 7).setValue(6.5)                        # Mover %
        self.assertEqual(self.its[0]["team_dx"], 0.065)
        self.assertEqual(TSU.row_state(self.s, self.its[0]), ("own", "Propio · mover"))
        tab.table.cellWidget(0, 3).setValue(0.9)                        # Letra ×
        self.assertEqual(TSU.row_state(self.s, self.its[0]), ("own", "Propio · 2 cosas"))
        self.assertTrue(tab.table.cellWidget(0, 3).font().bold())
        d = G.load(self.its[1]["design"])
        word(d)["color"] = "#00FF00"
        with open(self.its[1]["design"], "w", encoding="utf-8") as f:
            json.dump(d, f)
        self.assertEqual(TSU.row_state(self.s, self.its[1]), ("hand", "El color, a mano"))
        tab.back_to_all(self.its[0], ask=False)
        tab.back_to_all(self.its[1], ask=False)
        self.assertNotIn("team_dx", self.its[0])
        self.assertEqual(TSU.row_state(self.s, self.its[0]), ("all", "El de todos"))
        self.assertEqual(TSU.row_state(self.s, self.its[1]), ("all", "El de todos"))

    def test_new_team_gets_the_style(self):
        self.assertFalse(self.dlg.new_team_notice(self.its[0], ask=False))
        self.s["style"] = {"word": {"font": "Arial"}}
        it = TS.add_team(self.s, _cut(os.path.join(self.cfg, "n.png")), "Nuevo")
        self.assertTrue(self.dlg.new_team_notice(it, ask=False))
        TS.update_all(self.s, self.cfg)
        self.assertEqual(word(G.load(it["design"]))["font"], "Arial")

    def test_after_apply_warning_cards(self):
        """Avisos con su salida: «Palabra larga» con «Bajar el alto» (solo ese equipo) o «Dejarla»."""
        self.its[1]["category"] = "Prebenjamín"
        dlg = TSU.ApplyDialog(None, self.cfg, self.s, self.its[0]["id"], {"word": {"cap": 0.55}}, sync=True)
        self.addCleanup(dlg.deleteLater)
        dlg.apply()
        kinds = [x["kind"] for r in dlg.result_rows for x in r["warn"]]
        self.assertIn("narrow", kinds)
        r = next(r for r in dlg.result_rows if any(x["kind"] == "narrow" for x in r["warn"]))
        issue = next(x for x in r["warn"] if x["kind"] == "narrow")
        self.assertRegex(issue["text"], r"^Son \d+ letras y no caben a su ancho normal\.$")
        self.assertEqual(issue["title"], "La letra queda muy estrecha")
        dlg.fix(r["item"], "narrow")
        it = next(i for i in self.s["items"] if i["id"] == r["item"])
        self.assertLess(it["style"]["word"]["cap"], 0.55)
        self.assertEqual(self.s["style"]["word"]["cap"], 0.55)              # el de todos no cambia

    def test_update_in_background(self):
        self.its[0]["team_dx"] = 0.05
        old = text(self.its[0]["design"])
        self.dlg.update_all_bg(sync=True)
        self.assertNotEqual(text(self.its[0]["design"]), old)
        self.assertEqual(self.dlg.apply_btn.text(), "Poner al día los carteles ✓")
        self.assertIsNotNone(self.dlg.table.item(0, 0).icon())

    def test_saved_styles(self):
        """«Guardar el estilo con nombre»: los colores siguen al club (o no), otro club, tus estilos y «Usar este»."""
        import team_series_style_ui as TSU
        self.dlg.tabs.setCurrentWidget(self.page)
        self.page.set_color("#F2C230")                                   # el 2.º color del club
        sv = self.page.save_style()
        self.addCleanup(sv.deleteLater)
        self.assertFalse(sv.save_btn.isEnabled())
        self.assertIsNotNone(sv.here.pixmap())
        self.assertIsNotNone(sv.there.pixmap())
        self.assertIn("Windows", sv.licence_title.text())
        caps = [sv.cards.itemAt(i).widget().cap.text() for i in range(sv.cards.count() - 1)]
        self.assertEqual(caps, ["Sin guardar", "De fábrica", "De fábrica"])
        sv.name.setText("Oro")
        sv.save(ask=False)
        with open(os.path.join(TS._styles_dir(self.cfg), "Oro.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["style"]["word"]["color"], "@club1")      # en otro club, el suyo
        other, st = TSU.other_part(self.s, {}, True)
        sv.fixed.setChecked(True)
        sv.name.setText("Oro fijo")
        sv.save(ask=False)
        with open(os.path.join(TS._styles_dir(self.cfg), "Oro fijo.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["style"]["word"]["color"], "#F2C230")    # siempre este
        caps = [sv.cards.itemAt(i).widget().cap.text() for i in range(sv.cards.count() - 1)]
        self.assertIn("Tuyo", caps)
        self.page.back()
        sv.choose("Oro")                                                 # «Usar este»
        self.assertEqual(self.page.part()["word"]["color"], "#F2C230")
        self.page.use_named("Clásico")
        self.assertEqual(self.page.part()["word"]["font"], "Georgia")


if __name__ == "__main__":
    unittest.main()
