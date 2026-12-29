"""Otra versión de toda la serie (D-433, pieza 5). Serie inventada, sin fotos reales ni nombres."""
import os
import tempfile
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication

import graphics_engine as G
import graphics_series_versions as GSV
import graphics_versions as GV
import team_series as TS
from tests.test_team_series import _cut

APP = QApplication.instance() or QApplication([])
FORMATS = [("Historia", 1080, 1920, "auto"), ("Vertical 4:5", 1080, 1350, "auto")]


def _series(cfg):
    s = TS.new()
    for n, (people, w, cat) in enumerate(((6, 900, "Benjamín"), (7, 900, "Alevín"), (6, 900, "Cadete"),
                                          (16, 2600, "Infantil"))):
        TS.add_team(s, _cut(os.path.join(cfg, f"e{n}.png"), people, w), cat)
    TS.update_all(s, cfg)
    TS.save(s, cfg)
    return s


class TestSeriesVersions(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.s = _series(self.cfg)

    def test_plan_touches_nothing(self):
        before = [open(it["design"], encoding="utf-8").read() for it in self.s["items"]]
        p = GSV.plan(self.s, FORMATS)
        self.assertEqual(p["count"], 8)                                     # 4 equipos × 2 formatos
        self.assertEqual([r["label"] for r in p["rows"]], ["Benjamín", "Alevín", "Cadete", "Infantil"])
        self.assertEqual(p["notes"], [("Infantil", "Su foto es más ancha: en historia y vertical 4:5, el equipo "
                                                    "sale más pequeño que los demás.")])   # la foto ancha, una vez
        self.assertEqual(before, [open(it["design"], encoding="utf-8").read() for it in self.s["items"]])

    def test_apply_undo(self):
        step = GSV.apply(self.s, FORMATS, self.cfg)
        for it in self.s["items"]:
            d = G.load(it["design"])
            self.assertEqual([v["name"] for v in d["versions"]], ["Historia", "Vertical 4:5"])
        self.assertEqual(GSV.formats_of(TS.load(os.path.join(TS.folder_of(self.cfg), self.s["id"] + ".json"))),
                         FORMATS)
        self.assertEqual(GSV.plan(self.s, FORMATS)["count"], 0)            # ya las tienen
        # retocar uno después: deshacer quita solo las versiones del paso
        d = G.load(self.s["items"][0]["design"])
        d["elements"][0]["opacity"] = 0.5
        G.save(d, os.path.dirname(self.s["items"][0]["design"]))
        self.assertEqual(GSV.undo(self.s, self.cfg, step), 8)
        d = G.load(self.s["items"][0]["design"])
        self.assertFalse(d.get("versions"))
        self.assertEqual(d["elements"][0]["opacity"], 0.5)                  # lo de después se queda
        self.assertNotIn("versions", self.s)

    def test_cancel_halfway(self):
        before = [open(it["design"], encoding="utf-8").read() for it in self.s["items"]]
        calls = []

        def cancel():
            calls.append(1)
            return len(calls) > 2                                           # para en el tercer cartel
        with self.assertRaises(GSV.Cancelled):
            GSV.apply(self.s, FORMATS, self.cfg, cancel=cancel)
        self.assertEqual(before, [open(it["design"], encoding="utf-8").read() for it in self.s["items"]])
        self.assertNotIn("versions", self.s)

    def test_new_team_is_missing(self):
        GSV.apply(self.s, FORMATS, self.cfg)
        it = TS.add_team(self.s, _cut(os.path.join(self.cfg, "n.png"), 6), "Sénior")
        TS.update_all(self.s, self.cfg)
        self.assertEqual(GSV.missing(self.s), [{"item": it["id"], "label": "Sénior",
                                                "formats": ["Historia", "Vertical 4:5"]}])
        GSV.apply(self.s, GSV.formats_of(self.s), self.cfg)
        self.assertEqual(GSV.missing(self.s), [])

    def test_hand_work_kept(self):
        it = self.s["items"][1]
        d = G.load(it["design"])
        GV.add(d, "Historia", 1080, 1920)                                   # ya tenía una suya
        hand = d["versions"][0]
        first = next(iter(hand["place"]))
        hand["place"][first]["x"] = 123.0                                   # retocada a mano
        G.save(d, os.path.dirname(it["design"]))
        GSV.apply(self.s, FORMATS, self.cfg)
        d = G.load(it["design"])
        self.assertEqual([v["name"] for v in d["versions"]], ["Historia", "Vertical 4:5"])
        self.assertEqual(d["versions"][0]["place"][first]["x"], 123.0)     # no se pisa


if __name__ == "__main__":
    unittest.main()


class SeriesDialogTest(unittest.TestCase):
    """Con la vista real: desde un cartel de la serie, la ventana, crear para todos y deshacer."""

    def test_dialog(self):
        import graphics
        import graphics_series_versions_ui as GSVU
        import graphics_versions_ui as GVU
        cfg = tempfile.mkdtemp()
        s = _series(cfg)
        v = graphics.GraphicsView(cfg)
        self.addCleanup(v.shutdown)
        v.load_design(G.load(s["items"][0]["design"]))
        self.assertIsNotNone(GVU.CreateDialog(v).b_series)                 # «Para toda la serie…»
        dlg = GSVU.SeriesDialog(v, s)
        for n in ("Historia", "Vertical 4:5", "A3"):
            self.assertTrue(dlg.checks[n][0].isChecked())
        dlg.checks["A3"][0].setChecked(False)
        self.assertEqual(dlg.count.text(), "4 equipos × 2 formatos = 8 versiones")
        self.assertEqual(dlg.b_create.text(), "Crear 8 versiones")
        self.assertEqual(dlg.review.text(), "● 1 por revisar")
        dlg.resize(1280, 720)
        dlg.show()
        APP.processEvents()
        dlg.thumbs_now()
        dlg.create(ask=False)
        self.assertEqual([x["name"] for x in v.d.get("versions") or []], ["Historia", "Vertical 4:5"])   # el abierto
        for it in s["items"]:
            self.assertEqual(len(G.load(it["design"])["versions"]), 2)
        self.assertEqual(GSVU.undo_series(v), 8)
        self.assertFalse(v.d.get("versions"))
        with mock.patch.object(v, "_nothing") as said:                        # ya no queda nada que deshacer: lo dice
            v.action_handlers()["graphics.file.series_versions_undo"]()
        said.assert_called_once()
