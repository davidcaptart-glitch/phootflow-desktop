"""FASHION fase 5: un diseño en varios modelos (fashion_transfer), sin ventanas."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtWidgets import QApplication  # noqa: E402

import fashion_design as DZ  # noqa: E402
import fashion_doc as FD  # noqa: E402
import fashion_garments as FG  # noqa: E402
import fashion_transfer as FT  # noqa: E402

app = QApplication.instance() or QApplication([])
CAT = FG.catalog()


def pieces(g):
    return FD.garment_pieces(g, CAT[g["garment"]])


class Transfer(unittest.TestCase):
    def setUp(self):
        self.doc = FD.new_project("Club")
        self.tee = FD.add_garment(self.doc, CAT["tee-classic"])
        self.hood = FD.add_garment(self.doc, CAT["hoodie"])
        self.polo = FD.add_garment(self.doc, CAT["polo"])
        tp = pieces(self.tee)
        self.chest = DZ.new_layer("shape", "front", name="Escudo", w=100.0, h=100.0)
        DZ.place(self.chest, "logo_l", tp)
        self.sleeve = DZ.new_layer("text", "sleeve_l", text="10", w=50.0)
        DZ.place(self.sleeve, "sleeve_l", tp)
        self.trim = DZ.new_layer("trim", "front", edge="hem")
        self.label = DZ.new_layer("shape", "label_in", w=30.0, h=20.0)
        for L in (self.chest, self.sleeve, self.trim, self.label):
            DZ.add_layer(self.tee, L)

    def test_keeps_size_and_distance_to_neck(self):
        tp, hp = pieces(self.tee), pieces(self.hood)
        res = FT.apply(self.tee, tp, self.hood, hp)
        self.assertEqual(res["added"], 4)
        c = next(L for L in DZ.layers(self.hood) if L.get("from", {}).get("layer") == self.chest["id"])
        self.assertEqual((c["piece"], c["w"], c["h"]), ("front", self.chest["w"], self.chest["h"]))
        d_src = DZ._neck_y(DZ._piece(tp, "front")) - self.chest["y"]
        d_dst = DZ._neck_y(DZ._piece(hp, "front")) - c["y"]
        self.assertAlmostEqual(d_src, d_dst, places=6)
        self.assertGreater(c["x"], 0)                                   # mismo lado del cuerpo
        # la manga: misma distancia a la copa
        s = next(L for L in DZ.layers(self.hood) if L.get("from", {}).get("layer") == self.sleeve["id"])
        top = lambda ps: float(max(p[1] for p in FT.P.outline(DZ._piece(ps, "sleeve_l"))))  # noqa: E731
        self.assertAlmostEqual(top(tp) - self.sleeve["y"], top(hp) - s["y"], places=6)
        self.assertEqual(len(self.tee["layers"]), 4)                     # el origen no cambia

    def test_reapply_replaces_and_skips_what_has_no_place(self):
        tp, hp = pieces(self.tee), pieces(self.hood)
        FT.apply(self.tee, tp, self.hood, hp)
        ids = [L["id"] for L in DZ.layers(self.hood)]
        self.chest["w"] = 80.0
        res = FT.apply(self.tee, tp, self.hood, hp, lids=[self.chest["id"]])
        self.assertEqual((res["added"], res["updated"]), (0, 1))
        self.assertEqual([L["id"] for L in DZ.layers(self.hood)], ids)
        self.assertEqual(DZ.find(self.hood, ids[0])["w"], 80.0)
        # un logo en la capucha no cabe en una camiseta
        hood_art = DZ.add_layer(self.hood, DZ.new_layer("shape", "hood_l", w=60.0, h=60.0))
        res = FT.apply(self.hood, hp, self.tee, tp, lids=[hood_art["id"]])
        self.assertEqual(res["added"], 0)
        self.assertIn("hood_l", res["skipped"][0][1])
        self.assertEqual(FT.copies_of(self.doc, self.tee["id"], self.chest["id"]), [(self.hood["id"], ids[0])])
        with self.assertRaises(ValueError):
            FT.apply(self.tee, tp, self.tee, tp)

    def test_too_big_shrinks_and_fit_scales(self):
        tp, pp = pieces(self.tee), pieces(self.polo)
        big = DZ.add_layer(self.tee, DZ.new_layer("shape", "front", w=500.0, h=200.0))
        r = FT.plan(self.tee, tp, self.polo, pp, lids=[big["id"]])[0]["new"]
        lo, hi = FT._box(DZ._piece(pp, "front"))
        self.assertLessEqual(r["w"], FT.FIT_MARGIN * (hi[0] - lo[0]) + 1e-6)
        self.assertAlmostEqual(r["w"] / r["h"], 2.5)
        f = FT.plan(self.tee, tp, self.polo, pp, lids=[self.chest["id"]], scale="fit")[0]["new"]
        tlo, thi = FT._box(DZ._piece(tp, "front"))
        self.assertAlmostEqual(f["w"], self.chest["w"] * (hi[0] - lo[0]) / (thi[0] - tlo[0]))

    def test_apply_to_many(self):
        res = FT.apply_to_many(self.doc, self.tee["id"], pieces)
        self.assertEqual(set(res), {self.hood["id"], self.polo["id"]})
        self.assertIn("capas nuevas", FT.summary(res))
        self.assertTrue(all(r["added"] == 4 for r in res.values()))


class Ventana(unittest.TestCase):
    def test_changing_size_keeps_the_distance_to_the_neck(self):
        """D-353: el estampado del pecho queda a la misma distancia del cuello en cada talla, la manga a la misma de la
        copa; el tamaño no cambia, el ribete sigue su borde y volver a la talla de antes lo deja donde estaba."""
        d = CAT["tee-classic"]
        g = FD.new_garment(d, size="M")
        pcs = FD.garment_pieces(g, d)
        chest = DZ.new_layer("shape", "front")
        DZ.place(chest, "chest", pcs)
        sleeve = DZ.new_layer("shape", "sleeve_l")
        DZ.place(sleeve, "sleeve_l", pcs)
        trim = DZ.new_layer("trim", "front")
        for L in (chest, sleeve, trim):
            DZ.layers(g).append(L)
        start = {L["id"]: dict(L) for L in (chest, sleeve, trim)}

        def to_neck():
            return DZ._neck_y(DZ._piece(FD.garment_pieces(g, d), "front")) - chest["y"]

        def to_cap():
            sl = DZ._piece(FD.garment_pieces(g, d), "sleeve_l")
            return float(FT._box(sl)[1][1]) - sleeve["y"]
        neck, cap = to_neck(), to_cap()
        for size in ("XL", "XS", "XXL"):
            y = chest["y"]
            FD.set_size(g, d, size)
            self.assertAlmostEqual(to_neck(), neck, places=6)
            self.assertAlmostEqual(to_cap(), cap, places=6)
            self.assertEqual(chest["w"], start[chest["id"]]["w"])
            self.assertEqual(trim, start[trim["id"]])
        self.assertNotEqual(y, chest["y"])                                      # de la XS a la XXL se ha movido
        FD.set_size(g, d, "M")
        for L in (chest, sleeve):
            self.assertAlmostEqual(L["y"], start[L["id"]]["y"], places=6)
            self.assertAlmostEqual(L["x"], start[L["id"]]["x"], places=6)

    def test_action_from_the_view(self):
        import tempfile
        from unittest import mock
        import fashion
        from actions import bind as AB
        with tempfile.TemporaryDirectory() as cfg:
            v = fashion.FashionView(cfg)
            try:
                v.set_doc(FD.new_project("Club"), new=True)
                hood = FD.add_garment(v.doc, CAT["hoodie"])
                tee = FD.add_garment(v.doc, CAT["tee-classic"])
                v.doc["active"] = tee["id"]
                DZ.add_layer(tee, DZ.new_layer("shape", "front", w=90.0, h=90.0))
                v.commit("Arte", what="all")
                self.assertEqual(AB.missing("fashion"), [])
                with mock.patch.object(fashion.QInputDialog, "getItem",
                                       return_value=("Todas las demás prendas", True)):
                    self.assertTrue(AB.run("fashion.art.to_garments"))
                hood = next(g for g in v.doc["garments"] if g["id"] == hood["id"])
                self.assertEqual(len(hood["layers"]), 1)
                v.undo()
                hood = next(g for g in v.doc["garments"] if g["id"] == hood["id"])
                self.assertEqual(hood.get("layers", []), [])
            finally:
                v.shutdown()
                v.deleteLater()


if __name__ == "__main__":
    unittest.main()
