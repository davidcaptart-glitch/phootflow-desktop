"""Recorrido de cierre de FASHION con la ventana real: prenda nueva, arte y texto en varias piezas, diseño de GRAPHICS
enlazado que cambia, combinaciones de color, equipación con nombre y número, pasar el diseño a otra prenda,
colección, ficha técnica, enviar a DTF, GLB, deshacer, cerrar y abrir. Todo inventado (nombres, colores, diseño)."""
import json
import os
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication

APP = QApplication.instance() or QApplication([])


def _design(folder, fill):
    import graphics_engine as G
    d = G.new_design(400, 200, name="Escudo inventado", bg="#FFFFFF")
    d["elements"].append({"id": "e1", "type": "shape", "shape": "rect", "x": 100, "y": 50, "w": 200, "h": 100,
                          "fill": fill})
    return d, G.save(d, folder)


class TestFashionWalkthrough(unittest.TestCase):
    def test_full_walkthrough(self):
        import fashion
        import fashion_collection as FC
        import fashion_design as DZ
        import fashion_doc as FD
        import fashion_dtf as FX
        import fashion_export3d as X
        import fashion_garments as FG
        import fashion_mesh as FM
        import fashion_techpack as TP
        import fashion_transfer as FT
        import graphics_engine as G
        cfg = tempfile.mkdtemp()
        v = fashion.FashionView(cfg)
        v.set_doc(FD.new_project("Club inventado"), new=True)
        cat = FG.catalog(cfg)

        # prenda nueva
        tee = FD.add_garment(v.doc, cat["tee-classic"], color="#B71F2A")
        v.doc["active"] = tee["id"]
        v.commit("Prenda nueva", what="all")
        pieces = v.pieces_of(tee)
        names = {p["id"] for p in pieces}
        self.assertTrue({"front", "back"} <= names, names)

        # arte y texto en varias piezas
        DZ.add_layer(tee, DZ.new_layer("text", "front", text="ROJOS", color="#FFFFFF"))
        DZ.add_layer(tee, DZ.new_layer("shape", "back"))
        sleeve = next(p["id"] for p in pieces if "sleeve" in p["id"])
        DZ.add_layer(tee, DZ.new_layer("stripes", sleeve))
        v.commit("Arte", what="art")
        # diseño de GRAPHICS enlazado, que luego cambia
        gd, gpath = _design(cfg, "#C8102E")
        f = DZ.import_design(cfg, gpath, vector=False)
        crest = DZ.add_layer(tee, DZ.new_layer("image", "front", name="Escudo", **f))
        v.commit("Escudo", what="art")
        self.assertFalse(DZ.original_changed(crest))
        gd["elements"][0]["fill"] = "#1040C0"
        G.save(gd, cfg)
        self.assertTrue(DZ.original_changed(crest), "el cambio en GRAPHICS no se ve")
        DZ.update_from_original(cfg, crest)
        v.commit("Actualizar escudo", what="art")
        self.assertFalse(DZ.original_changed(crest))

        # combinaciones de color
        FD.add_colorway(tee, "Local")
        tee["material"]["color"] = "#FFFFFF"
        away = FD.add_colorway(tee, "Visitante")
        self.assertTrue(FD.apply_colorway(tee, away["id"]))
        v.commit("Combinaciones", what="look")

        # equipación con nombre y número
        jersey = DZ.add_jersey(tee, pieces, "MARTA", "10")
        self.assertTrue(jersey)
        v.commit("Dorsal", what="art")
        n_layers = len(tee["layers"])

        # pasar el diseño a otra prenda
        hood = FD.add_garment(v.doc, cat["hoodie"], color="#05070F")
        v.commit("Sudadera", what="list")
        res = FT.apply(tee, pieces, hood, v.pieces_of(hood))
        self.assertTrue(res["added"], res)
        v.commit("Pasar a la sudadera", what="art")

        # colección
        c = FC.new_collection(v.doc, "Equipaciones 27", "PV27", "Equipación deportiva")
        self.assertEqual(len(FC.add_all_colorways(v.doc, c["id"], tee["id"])), 2)
        self.assertIsNotNone(FC.add_item(v.doc, c["id"], hood["id"]))
        v.commit("Colección", what="all")

        out = tempfile.mkdtemp()
        # ficha técnica
        s = TP.export(os.path.join(out, "ficha.pdf"), v.doc, tee, v.defn(tee), "dtf", pieces)
        self.assertGreater(os.path.getsize(os.path.join(out, "ficha.pdf")), 1000)
        self.assertTrue(s)
        # enviar a DTF (y otra vez: no se duplica)
        job, zones = FX.send(cfg, v.doc, tee, v.defn(tee), job_name="Pedido inventado")
        self.assertTrue(zones)
        job2, _ = FX.send(cfg, v.doc, tee, v.defn(tee), job_id=job["id"])
        self.assertEqual(len(job2["designs"]), len(job["designs"]), "reenviar duplica")
        # GLB
        mesh = FM.build(v.defn(tee), tee["size"], spacing=16)
        glb = X.export_glb(os.path.join(out, "camiseta.glb"), tee, v.defn(tee), mesh, pieces)
        with open(glb, "rb") as fh:
            gl, _bin = X.read_glb(fh.read())
        self.assertGreaterEqual(len(gl["meshes"]), len(pieces))

        # fotos de producto (necesitan OpenGL 3.3: sin él, se dice y se sigue)
        import fashion_gl as GL
        import fashion_shots as SH
        off = GL.OffscreenRenderer()
        if off.ok:
            shots = SH.product_shots(off, tee, v.defn(tee), mesh, pieces, long_side=800)
            files = SH.save_all(shots, out, "Camiseta")
            self.assertEqual(len(files), 3)
            self.assertTrue(all(not img.isNull() for _n, img in shots))
        else:
            print("\n[FASHION] fotos de producto sin probar aquí: sin OpenGL 3.3 (" + str(off.err) + ")")

        # deshacer y rehacer
        before = json.dumps(v.doc, sort_keys=True, default=str)
        v.undo()
        self.assertNotEqual(json.dumps(v.doc, sort_keys=True, default=str), before)
        v.redo()
        self.assertEqual(json.dumps(v.doc, sort_keys=True, default=str), before)

        # cerrar y abrir
        FD.save(cfg, v.doc, version=False)
        pid = v.doc["id"]
        v.shutdown()
        v = fashion.FashionView(cfg)
        self.addCleanup(v.shutdown)
        self.assertTrue(v.open_path(FD.path_of(cfg, pid), quiet=True))
        t2 = next(g for g in v.doc["garments"] if g["id"] == tee["id"])
        self.assertEqual(len(t2["layers"]), n_layers)
        self.assertEqual(len(t2["colorways"]), 2)
        self.assertTrue(any(L.get("text") == "MARTA" for L in t2["layers"]))
        self.assertTrue(any(L.get("orig") == gpath for L in t2["layers"]))
        self.assertEqual(len(v.doc["collections"][0]["items"]), 3)
        h2 = next(g for g in v.doc["garments"] if g["id"] == hood["id"])
        self.assertTrue(any(L.get("from") for L in h2["layers"]))


if __name__ == "__main__":
    unittest.main()
