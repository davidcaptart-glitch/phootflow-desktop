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


if __name__ == "__main__":
    unittest.main()
