"""Capa técnica de VECTOR (D-216, pieza 1): crear, hacer técnica, volver a normal, guardar y reabrir, copiar,
deshacer, archivos de antes y lo que ve una versión anterior del programa."""
import copy
import json
import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import vector_history as VH  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_technical as VT  # noqa: E402
from sketch2d import geom as GE  # noqa: E402
from sketch2d import model as SM  # noqa: E402
from sketch2d import tol as STOL  # noqa: E402
from sketch2d import vector_bridge as VB  # noqa: E402

PX = STOL.PX_PER_MM


def tx_do(hist, label, fn, *a, **kw):
    with hist.begin(label) as tx:
        return fn(tx, *a, **kw)


def lengths(sk):
    return sorted(round(GE.curve(sk, e).length(), 9) for e in SM.curves(sk))


class TechnicalLayerTest(unittest.TestCase):
    def setUp(self):
        self.doc = VM.new_document(800, 600)
        self.hist = VH.History()

    def put(self, layer_id, nodes):
        lay, _, _ = VM.find(self.doc, layer_id)
        with self.hist.begin("dibujar") as tx:
            for n in nodes:
                tx.append(lay["children"], n)

    def test_new_layer_is_empty_technical_and_undoable(self):
        base = json.dumps(self.doc, sort_keys=True)
        lid = tx_do(self.hist, "Capa técnica", VT.new_layer, self.doc)
        lay, _, _ = VM.find(self.doc, lid)
        self.assertTrue(VT.is_technical(lay))
        self.assertEqual(lay["name"], "Capa técnica 1")
        self.assertEqual(lay["sketch_meta"]["origin"], [0.0, 600.0])       # abajo a la izquierda de la mesa
        sk, rep = VT.sketch_of(self.doc, lay)
        self.assertEqual(sk["entities"], [])
        self.hist.undo()
        self.assertEqual(json.dumps(self.doc, sort_keys=True), base)
        self.hist.redo()
        self.assertTrue(VT.technical_layers(self.doc))

    def test_entities_round_trip_in_mm(self):
        lid = tx_do(self.hist, "Capa técnica", VT.new_layer, self.doc)
        sk = SM.new_sketch()
        SM.add_line(sk, (0, 0), (100, 0))
        SM.add_circle(sk, (50, 30), 12.5)
        SM.add_arc_angles(sk, (0, 0), 20, 0.0, 1.0)
        g = VB.to_vector(sk, origin=VT.default_origin(self.doc), st=VT.ink())
        self.put(lid, g["children"])
        lay, _, _ = VM.find(self.doc, lid)
        back, rep = VT.sketch_of(self.doc, lay)
        self.assertEqual(rep["stale"], [])
        self.assertEqual(lengths(back), lengths(sk))
        line = [e for e in SM.curves(back) if e["type"] == "line"][0]
        self.assertEqual(SM.xy(back, line["a"]), (0.0, 0.0))                   # el cero, abajo a la izquierda
        self.assertTrue(all(n["style"]["stroke"] == "#05070F" for n in lay["children"]))   # sin tinta azul

    def test_make_technical_and_back(self):
        lay = VM.layers(self.doc)[0]
        rect = VM.rect(0, 0, 10 * PX, 5 * PX)                                   # con relleno
        txt = VM.text("Hola", 0, 0) if hasattr(VM, "text") else VM._node("text", "", None, text="Hola", x=0, y=0)
        hidden = VM.line(0, 0, 50, 50)
        hidden["visible"] = False
        grp = VM.group([VM.line(0, 0, 20 * PX, 0)], name="Grupo")
        grp["transform"] = [1, 0, 0, 1, 0, -10 * PX]
        self.put(lay["id"], [rect, txt, hidden, grp])
        before = json.dumps(self.doc, sort_keys=True)
        rep = tx_do(self.hist, "Hacer técnica", VT.make_technical, self.doc, lay["id"])
        self.assertTrue(VT.is_technical(lay))
        self.assertEqual(rep["entities"], 5)                                    # 4 lados + la línea del grupo
        self.assertEqual(set(rep["kept"]), {txt["id"], hidden["id"]})
        self.assertEqual(rep["unfilled"], 1)
        self.assertIn("5 elementos exactos", VT.describe_technical(rep))
        self.assertNotIn(grp, lay["children"])                                  # el grupo vacío se quita
        sk, srep = VT.sketch_of(self.doc, lay)
        self.assertEqual(srep["stale"], [])
        self.assertEqual(lengths(sk), sorted([5.0, 5.0, 10.0, 10.0, 20.0]))
        # el grupo estaba 10 mm por encima en pantalla: y = +10 mm en el plano (y hacia arriba)
        ys = sorted(SM.xy(sk, e["a"])[1] for e in SM.curves(sk) if e["type"] == "line")
        self.assertAlmostEqual(ys[-1], 600 / PX + 10, places=9)
        # deshacer lo deja todo como estaba
        self.hist.undo()
        self.assertEqual(json.dumps(self.doc, sort_keys=True), before)
        self.hist.redo()
        rep2 = tx_do(self.hist, "Capa normal", VT.make_normal, self.doc, lay["id"])
        self.assertEqual(rep2["exact"], 5)
        self.assertFalse(VT.is_technical(lay))
        self.assertFalse(any("sketch" in n for n, _, _ in VM.walk(lay)))
        self.assertIn("dejan de ser exactas", VT.describe_normal(rep2))
        drawn = [n for n in lay["children"] if n["type"] in ("line", "path")]
        self.assertEqual(len(drawn), 6)                                         # las 5 de antes + la oculta

    def test_save_reopen_copy(self):
        lid = tx_do(self.hist, "Capa técnica", VT.new_layer, self.doc)
        sk = SM.new_sketch()
        SM.add_circle(sk, (10, 10), 5)
        SM.add_dim(sk, "radius", [SM.curves(sk)[0]["id"]]) if "radius" in SM.DIM_TYPES else None
        g = VB.to_vector(sk, origin=VT.default_origin(self.doc), st=VT.ink())
        lay, _, _ = VM.find(self.doc, lid)
        self.put(lid, g["children"])
        with self.hist.begin("meta") as tx:
            tx.set(lay, "sketch_meta", dict(g["sketch_meta"]))
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "t.pfvector")
            doc2 = VM.load(VM.save(self.doc, p))
        lay2 = VT.technical_layers(doc2)[0]
        back, rep = VT.sketch_of(doc2, lay2)
        self.assertEqual(rep["stale"], [])
        self.assertEqual(lengths(back), lengths(sk))
        self.assertEqual(len(back["dims"]), len(sk["dims"]))
        # copiar la capa (duplicar) y copiar un nodo a otra capa técnica con otro origen
        dup = VM.clone(lay2)
        self.assertTrue(VT.is_technical(dup))
        self.assertEqual(lengths(VT.sketch_of(doc2, dup)[0]), lengths(sk))
        other = VM.find(doc2, tx_do(VH.History(), "otra", VT.new_layer, doc2, origin=[100.0, 100.0]))[0]
        node = VM.clone(lay2["children"][0])
        node["transform"] = [1, 0, 0, 1, 5 * PX, 0]
        other["children"].append(node)
        b2, r2 = VT.sketch_of(doc2, other)
        self.assertEqual(r2["stale"], [])
        self.assertAlmostEqual(GE.curve(b2, SM.curves(b2)[0]).r, 5, places=9)

    def test_old_files_and_old_program(self):
        # un .pfvector de antes (sin nada técnico) se abre y se guarda igual
        doc = VM.new_document(400, 300)
        VM.layers(doc)[0]["children"].append(VM.line(0, 0, 10, 10))
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "old.pfvector")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(doc, f)
            with open(p, encoding="utf-8") as f:
                raw = f.read()
            again = VM.load(p)
            VM.save(again, p)
            with open(p, encoding="utf-8") as f:
                self.assertEqual(json.loads(f.read()), json.loads(raw))
        # una versión anterior: no conoce la capa técnica, la ve normal y guarda el dict tal cual; si mueve algo,
        # al volver manda lo que se ve y la entidad exacta queda propuesta con su error
        lid = tx_do(self.hist, "Capa técnica", VT.new_layer, self.doc)
        sk = SM.new_sketch()
        SM.add_circle(sk, (20, 20), 8)
        g = VB.to_vector(sk, origin=VT.default_origin(self.doc), st=VT.ink())
        self.put(lid, g["children"])
        old_view = json.loads(json.dumps(self.doc))             # lo que lee y escribe una versión anterior
        self.assertEqual(old_view["version"], 1)                # sin subir la versión: la anterior lo abre
        node = [n for n in VM.walk(old_view["root"]) if n[0].get("sketch")][0][0]
        self.assertEqual(node["type"], "ellipse")               # dibujo normal, con trazo negro
        node["cx"] += 3 * PX                                    # lo movieron allí cambiando la geometría
        back = VM.normalize(json.loads(json.dumps(old_view)))
        lay = VT.technical_layers(back)[0]
        s2, rep = VT.sketch_of(back, lay)
        self.assertEqual(len(rep["stale"]), 1)
        self.assertAlmostEqual(rep["stale"][0]["error"], 3, places=6)

    def test_normalize_fixes_broken_meta(self):
        doc = VM.new_document(100, 100)
        lay = VM.layers(doc)[0]
        lay["technical"] = {"units": "furlong"}
        lay["sketch_meta"] = "roto"
        VM.layers(doc).append(dict(VM.group(name="X", layer=True), technical="sí"))
        VM.normalize(doc)
        self.assertEqual(lay["technical"]["units"], "mm")
        self.assertEqual(lay["sketch_meta"]["origin"], [0.0, 100.0])
        self.assertNotIn("technical", VM.layers(doc)[1])


if __name__ == "__main__":
    unittest.main()
