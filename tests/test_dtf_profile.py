"""DTF PRODUCTION fase 5: el perfil DTF del taller (lo dicho, lo que falta y el punto de partida) y su efecto en
preparar, tinta blanca, planchas y la ventana. Sin fotos reales ni red."""
import copy
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_dtf as T  # noqa: E402

import dtf.model as DM  # noqa: E402
import dtf.prep as DP  # noqa: E402
import dtf.profile as DPF  # noqa: E402
import dtf.sheet as DSH  # noqa: E402
import dtf.white as DW  # noqa: E402
import production as PR  # noqa: E402


class TestProfile(T.Tmp):
    def test_nada_inventado(self):
        g = PR.generic_profile()
        self.assertEqual(g["dtf"], {})
        self.assertEqual(len(DPF.unknown(g)), len(DPF.NUMBERS) + len(DPF.CHOICES) + len(DPF.WHITE_KEYS))
        self.assertEqual(DPF.value(g, "roll_width_mm"), (600.0, DPF.STARTING))
        self.assertEqual(DPF.value(g, "price_per_m"), (None, DPF.STARTING))      # un precio no se supone
        self.assertEqual(DPF.value(g, "max_side_px"), (None, DPF.STARTING))
        self.assertFalse(DPF.verified(g))
        self.assertIn("punto de partida", DPF.describe(g))
        self.assertIn("Sin comprobar", DPF.describe(g))
        self.assertEqual(DPF.sheet(g), {})
        self.assertEqual(DPF.white(g), {})
        for k in (*DPF.NUMBERS, *DPF.CHOICES, *DPF.WHITE_KEYS):
            self.assertTrue(DPF.label(k))

    def test_guardar_y_volver(self):
        st = PR.Profiles(self.cfg)
        p = st.save({"name": "Taller", "dtf": {"roll_width_mm": 560, "gap_mm": 0, "raro": 7,
                                               "white": {"choke_mm": 0.1}}})
        q = st.load(p["id"])
        s = DPF.section(q)
        self.assertEqual((s["roll_width_mm"], s["gap_mm"], s["margin_mm"], s["raro"]), (560.0, 0.0, None, 7))
        self.assertEqual(DPF.value(q, "gap_mm"), (0.0, DPF.SHOP))                # un cero dicho es un cero
        self.assertEqual(DPF.value(q, "choke_mm"), (0.1, DPF.SHOP))
        self.assertEqual(DPF.white(q), {"choke_mm": 0.1})
        self.assertIn("3 de", DPF.describe(q))
        with self.assertRaises(ValueError):
            st.save(PR.generic_profile())                                        # el genérico no se toca

    def test_sanear(self):
        s = DPF.clean({"dpi": "x", "min_dpi": float("nan"), "roll_width_mm": 99999, "semi_lo": True, "mirror": "ay",
                       "white": {"density": 500, "edits": [1], "garment": "#000000"}, "price_per_m": "4.5"})
        self.assertEqual((s["dpi"], s["min_dpi"], s["roll_width_mm"], s["semi_lo"], s["mirror"]),
                         (None, None, 3000.0, None, None))
        self.assertEqual((s["white"], s["price_per_m"]), ({"density": 100}, 4.5))
        self.assertEqual(DPF.clean(s), s)
        self.assertEqual(DPF.clean("nada")["verified"], False)
        self.assertTrue(DPF.conflicts({"dtf": {"dpi": 150, "min_dpi": 200}}))

    def test_ppp_del_perfil_de_imprenta(self):
        p = PR.normalize_profile({"name": "x", "rec_dpi": 360, "min_dpi": 180})
        self.assertEqual((DPF.dpi(p), DPF.get(p, "min_dpi")), (360, 180))
        p["dtf"] = {"dpi": 720}
        self.assertEqual(DPF.value(p, "dpi"), (720, DPF.SHOP))

    def test_blanco_por_capas(self):
        prof = {"dtf": {"white": {"choke_mm": 0.2, "density": 90}}}
        job = DM.new_job()
        job["designs"].append({"id": "d1", "asset": "a", "white": {}})
        d = job["designs"][0]
        e = DM.white_settings(job, d, prof)
        self.assertEqual((e["choke_mm"], e["density"], e["alpha_threshold"]), (0.2, 90, 128))
        DM.set_white(job, None, density=100)                     # el trabajo manda, aunque sea el punto de partida
        self.assertEqual(DM.white_settings(job, d, prof)["density"], 100)
        self.assertEqual(DM.normalize(job)["white"]["density"], 100)
        DM.set_white(job, "d1", choke_mm=0.0)
        self.assertEqual(DM.white_settings(job, d, prof)["choke_mm"], 0.0)
        DM.reset_white(job, None)
        self.assertEqual(DM.white_settings(job, d, prof)["density"], 90)

    def test_trabajo_de_antes(self):
        """Antes el trabajo guardaba todas las claves: lo que no se tocó no tapa al perfil; lo cambiado sigue."""
        old = DM.new_job()
        old.pop("white_own")
        old["white"] = dict(copy.deepcopy(DW.DEFAULTS), choke_mm=0.3)
        n = DM.normalize(old)
        self.assertEqual(n["white"], {"choke_mm": 0.3, "edits": []})
        self.assertEqual(DM.white_settings(n, None)["choke_mm"], 0.3)
        self.assertEqual(DM.white_settings(n, None), dict(DW.DEFAULTS, choke_mm=0.3))

    def test_umbrales_de_semitransparencia(self):
        a = np.zeros((10, 30, 4), np.uint8)
        a[:, 10:20, 3], a[:, 20:, 3] = 20, 235
        self.assertEqual(set(np.unique(DW.build(a, {"semi": "keep"}, 10).mask)), {0, 20, 235})
        self.assertEqual(set(np.unique(DW.build(a, {"semi": "keep"}, 10, (25, 240)).mask)), {0, 235})
        self.assertEqual(int(DW.build(a, {"semi": "halftone"}, 10, (25, 230)).mask[:, 20:].min()), 255)
        r = DP.Result(a, (30, 10), (30, 10), [])
        rec, d = {"kind": "image"}, {"size_mm": [30, 10], "steps": []}
        codes = {i["code"] for i in DP.issues(d, rec, r, profile={"semi": (25, 230)})}
        self.assertNotIn("semi", codes)
        self.assertIn("semi", {i["code"] for i in DP.issues(d, rec, r)})

    def test_plancha_nueva(self):
        prof = {"dtf": {"roll_width_mm": 330, "gap_mm": 6}}
        job = DM.new_job()
        s = DM.add_sheet(job, profile=prof)
        self.assertEqual((s["width_mm"], s["gap_mm"], s["margin_mm"]), (330.0, 6.0, DSH.DEFAULT["margin_mm"]))
        s["width_mm"] = 400.0
        self.assertEqual(DM.add_sheet(job, like=s, profile=prof)["width_mm"], 400.0)   # como la de al lado


class TestProfileView(T.ViewCase):
    def test_editar_desde_el_trabajo(self):
        import dtf.profile_ui as DFU
        v = self.v
        v.sync_render = True
        v.new_job()
        self.assertIn("no ha dicho ningún valor", v.j_profile.text())

        class Dlg(DFU.ProfileDialog):
            def exec(dlg):
                self.assertIn("se usa 600 mm", dlg.nums["roll_width_mm"].text())
                self.assertIsNone(dlg.nums["gap_mm"].said())
                self.assertEqual(dlg.nums["price_per_m"].text(), DFU.UNSAID)
                dlg.nums["roll_width_mm"].put(560)
                dlg.nums["price_per_m"].put(4)
                dlg.nums["gap_mm"].put(0)
                dlg.white["choke_mm"].put(0)
                dlg.white["density"].put(80)
                dlg.choices["mirror"].setCurrentIndex(dlg.choices["mirror"].findData("file"))
                dlg.name.setText("Taller de prueba")
                return True
        p = v.edit_profile(Dlg)
        self.assertEqual(v.doc["profile"], p["id"])
        self.assertNotEqual(p["id"], PR.GENERIC_ID)
        s = DPF.section(PR.Profiles(self.cfg).load(p["id"]))
        self.assertEqual((s["roll_width_mm"], s["price_per_m"], s["gap_mm"], s["mirror"], s["margin_mm"]),
                         (560.0, 4.0, 0.0, "file", None))
        self.assertEqual(s["white"], {"choke_mm": 0.0, "density": 80})
        self.assertIn("6 de", v.j_profile.text())
        self.assertEqual(v.profile.currentText(), "Taller de prueba")
        # y se usa: plancha, coste y tinta blanca
        v.add_paths([self.png(dpi=300)])
        v.show_section("sheets")
        v.sheets.auto(False)
        self.assertEqual(v.sheets.sheet()["width_mm"], 560.0)
        self.assertIn("coste del film", v.sheets.info.text())
        v.show_section("white")
        self.assertEqual(v.white.settings()["density"], 80)
        self.assertIn("Densidad", v.white.source.text())
        v.white.fields["density"].setValue(60)
        self.assertEqual((v.doc["white"]["density"], v.white.b_reset.text()), (60, "Volver a los del perfil"))
        v.white.reset_design()
        self.assertEqual(v.white.settings()["density"], 80)
        dlg = DFU.ProfileDialog(v.cur_profile())
        self.assertEqual(dlg.result_section(), s)                # abrir y guardar no cambia nada
        dlg.deleteLater()


if __name__ == "__main__":
    unittest.main()
