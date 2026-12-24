"""DTF PRODUCTION fase 6: preflight del trabajo, de los diseños y de las planchas (dice qué, dónde, por qué y cómo;
nunca cambia nada) y su página. Sin fotos reales ni red."""
import copy
import json
import os
import sys
import threading
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from tests import test_dtf as T  # noqa: E402

import dtf.model as DM  # noqa: E402
import dtf.preflight as DF  # noqa: E402
import dtf.prep as DP  # noqa: E402
import dtf.sheet as DSH  # noqa: E402
import production as PR  # noqa: E402
import production_core as PC  # noqa: E402

SAID = {"roll_width_mm": 560, "max_length_mm": 3000, "margin_mm": 5, "gap_mm": 3, "price_per_m": 4, "dpi": 300,
        "min_dpi": 150, "max_side_px": 40000, "semi_lo": 8, "semi_hi": 247, "cut_offset_mm": 2, "cut_min_line_mm": 1,
        "cut_min_gap_mm": 1, "mirror": "rip", "mask": "light", "verified": True,
        "white": {"alpha_threshold": 128, "semi": "threshold", "lpi": 45, "angle": 22.5, "choke_mm": 0, "min_line_mm": 0,
                  "density": 100}}


def codes(iss, level=None):
    return {i["code"] for i in iss if level in (None, i["level"])}


class TestPreflight(T.Tmp):
    def setUp(self):
        super().setUp()
        self.prof = PR.normalize_profile({"id": "t", "name": "Taller", "dtf": SAID})
        self.doc = DM.new_job("Pedido")
        self.path = T.logo(os.path.join(self.dir, "logo.png"), (800, 600))         # 67,7 × 50,8 mm a 300 ppp
        self.d = DM.add_design(self.doc, self.path, qty=3)
        self.d["steps"] = [DP.new_step("remove_bg", method="color"), DP.new_step("trim"), DP.new_step("alpha")]
        self.d["size_mm"] = [33.8, 25.35]                                         # 400 × 300 px a 300 ppp
        self.s = DM.add_sheet(self.doc, profile=self.prof)
        DSH.auto_layout(self.doc, self.s)

    def run_(self, prof=None):
        return DF.run(self.doc, prof or self.prof)

    def test_todo_bien(self):
        before, sha = copy.deepcopy(self.doc), T.sha(self.path)
        r = self.run_()
        self.assertEqual(r["issues"], [], [i["message"] for i in r["issues"]])
        self.assertEqual(DF.headline(r), "Nada que revisar")
        self.assertEqual((self.doc, T.sha(self.path)), (before, sha))            # revisar no toca nada
        self.assertEqual(json.loads(json.dumps(r)), r)

    def test_formato_comun(self):
        self.d["size_mm"] = [300, 100]                                            # poca resolución y deformado
        DM.set_cut(self.doc, None, on=True, offset_mm=0)
        self.s["items"][1].update(x=self.s["items"][0]["x"] + 5, y=self.s["items"][0]["y"])
        self.s["width_mm"] = 700
        r = self.run_(PR.generic_profile() | {"dtf": {"roll_width_mm": 560}})
        self.assertGreaterEqual(codes(r["issues"], PC.ERROR), {"low_dpi", "overlap", "too_wide", "cut_cross"})
        self.assertGreaterEqual(codes(r["issues"]), {"aspect", "mirror_unknown", "profile_unknown", "profile_unverified"})
        for i in r["issues"]:
            self.assertTrue(i["message"] and i["where"] and i["why"] and i["fix"] and i["go"], i)
        order = [i["level"] for i in r["issues"]]
        self.assertEqual(order, sorted(order, key=[PC.ERROR, PC.WARNING, PC.INFO].index))
        t = DF.text(self.doc, r)
        self.assertIn("no ha comprobado", t)
        self.assertIn("Cómo arreglarlo", t)

    def test_trabajo(self):
        self.assertEqual(codes(DF.run(DM.new_job(), self.prof)["issues"]), {"no_designs"})
        self.d["qty"] = 5
        self.assertIn("missing_copies", codes(self.run_()["issues"]))
        self.d["qty"] = 1
        self.assertEqual(codes(self.run_()["issues"]), {"extra_copies"})
        self.d.update(qty=3, mirror=True)
        i = next(i for i in self.run_()["issues"] if i["code"] == "design_mirror")
        self.assertNotIn("se anulan", i["message"])
        self.prof["dtf"] = dict(SAID, mirror="file")
        i = next(i for i in self.run_()["issues"] if i["code"] == "design_mirror")
        self.assertIn("se anulan", i["message"])
        self.doc["sheets"] = []
        self.assertIn("no_sheets", codes(self.run_()["issues"], PC.ERROR))

    def test_plancha(self):
        def c(**kw):
            s = dict(copy.deepcopy(self.s), **kw)
            return codes(DF.sheet_issues(self.doc, s, self.prof))
        self.assertEqual(c(), set())
        self.assertEqual(c(items=[]), {"sheet_empty"})
        self.assertEqual(c(length_mm=3200), {"too_long"})
        self.assertEqual(c(gap_mm=1.0, margin_mm=2.0), {"small_gap", "small_margin"})
        self.prof["dtf"] = dict(SAID, max_side_px=5000)
        self.assertEqual(c(), {"too_many_px"})                                    # 560 mm a 300 ppp = 6614 px
        self.prof["dtf"] = SAID
        a, b = copy.deepcopy(self.s["items"][:2])
        b.update(x=a["x"] + self.d["size_mm"][0] + 1.0, y=a["y"])                                 # sin tocarse, a menos de 3 mm
        self.assertEqual(c(items=[a, b]), {"near"})
        a.update(x=1)
        self.assertIn("outside", c(items=[a]))

    def test_diseno_perdido_o_roto(self):
        os.remove(self.path)
        r = self.run_()
        self.assertEqual(codes(r["issues"], PC.ERROR), {"missing"})
        self.assertEqual(r["issues"][0]["go"], "designs")
        with open(self.path, "wb") as f:
            f.write(b"esto no es una imagen")
        self.assertIn("unreadable", codes(self.run_()["issues"], PC.ERROR))
        self.doc["sheets"][0]["items"] = []                                       # si no se imprime, solo avisa
        self.assertNotIn("unreadable", codes(self.run_()["issues"], PC.ERROR))

    def test_huella(self):
        self.assertEqual(DF.state(self.doc, self.prof), "never")
        self.doc["preflight"] = [self.run_()]
        self.assertEqual(DF.state(self.doc, self.prof), "current")
        self.doc["notes"], self.doc["name"] = "da igual", "Otro nombre"
        self.assertEqual(DF.state(DM.normalize(self.doc), self.prof), "current")
        self.assertEqual(DF.state(self.doc, dict(self.prof, dtf=dict(SAID, dpi=360))), "outdated")
        self.s["items"][0]["x"] += 1
        self.assertEqual(DF.state(self.doc, self.prof), "outdated")
        self.s["items"][0]["x"] -= 1
        self.assertEqual(DF.state(self.doc, self.prof), "current")
        os.utime(self.path, (1, 1))
        self.assertEqual(DF.state(self.doc, self.prof), "outdated")

    def test_cancelar_y_progreso(self):
        seen = []
        DF.run(self.doc, self.prof, progress=lambda *a: seen.append(a))
        self.assertEqual((seen[0][:2], seen[-1][:2]), ((0, 2), (2, 2)))
        with self.assertRaises(DF.Cancelled):
            DF.run(self.doc, self.prof, cancelled=lambda: True)


class TestPreflightView(T.ViewCase):
    def test_pagina(self):
        v = self.v
        v.show_section("preflight")
        p = v.preflight
        self.assertFalse(p.b_run.isEnabled())
        v.sync_render = True
        v.new_job()
        v.show_section("preflight")
        self.assertEqual(p.head.text(), "Sin revisar")
        v.add_paths([T.logo(os.path.join(self.dir, "l.png"))])
        v.sheets.refresh()
        v.sheets.auto(False)
        steps = len(v.hist.undo_stack)
        p.run()
        self.assertEqual(len(v.hist.undo_stack), steps)                          # revisar no es un paso que deshacer
        self.assertIn("aviso", p.head.text())
        self.assertEqual(p.old.text(), "")
        row = next(i for i in range(p.list.count()) if p.list.item(i).data(256)["code"] == "opaque")
        p.list.setCurrentRow(row)
        self.assertEqual((p.parts["where"][1].text(), p.b_go.text()), ("l", "Ir a Preparar"))
        p.go_fix()
        self.assertEqual((v.frame.current(), v.prep.did), ("prep", v.doc["designs"][0]["id"]))
        v.save_now()
        self.assertTrue(T.DS.STORE.load(self.cfg, v.doc["id"])["preflight"])      # queda con el trabajo
        v.doc["designs"][0]["qty"] = 4
        v._changed("Copias")
        v.show_section("preflight")
        self.assertIn("vuelve a revisar", p.old.text())
        v.undo()
        self.assertEqual(p.old.text(), "")
        self.assertEqual(len(v.doc["preflight"]), 1)
        p.filter.setCurrentIndex(1)
        p._fill()
        self.assertIn("Nada con este filtro", p.list.item(0).text())
        out = p.export_report(os.path.join(self.dir, "r.txt"))
        with open(out, encoding="utf-8") as f:
            self.assertIn("ningún RIP", f.read())

    def test_en_un_hilo_y_otro_trabajo(self):
        import time
        v = self.v
        v.sync_render = True
        v.new_job()
        v.add_paths([T.logo(os.path.join(self.dir, "l.png"))])
        v.show_section("preflight")
        v.sync_render = False
        p = v.preflight
        gate, real = threading.Event(), DF.run

        def slow(*a, **k):
            gate.wait(60)
            return real(*a, **k)
        DF.run = slow
        try:
            p.run()
            self.assertTrue(p.busy and p.bar.isVisibleTo(p) and not p.b_run.isEnabled())
            v.new_job()                                                          # cambia el trabajo a mitad
            gate.set()
            end = time.time() + 60
            while threading.active_count() > 1 and time.time() < end:
                T.app.processEvents()
                time.sleep(0.01)
            T.app.processEvents()
        finally:
            DF.run = real
        self.assertFalse(p.busy)
        self.assertEqual(v.doc["preflight"], [])                                 # el informe del otro no entra aquí


if __name__ == "__main__":
    unittest.main()
