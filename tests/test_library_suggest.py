"""LIBRARY: sugerencias por carpeta, fecha y escena (`library.suggest`, sin Qt). Nada se confirma solo, lo rechazado
no vuelve y sin confirmaciones no se propone nada. Archivos sintéticos."""
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from library import catalog as C  # noqa: E402
from library import modules as M  # noqa: E402
from library import schema as S  # noqa: E402
from library import suggest as LSG  # noqa: E402


def _w(path, data=b"x"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb" if isinstance(data, bytes) else "w", **({} if isinstance(data, bytes) else
                                                                 {"encoding": "utf-8"})) as f:
        f.write(data if isinstance(data, bytes) else json.dumps(data))
    return path


class SuggestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.cat = C.Catalog(C.default_path(os.path.join(self.tmp, "cfg")), S.Schema())
        self.client = self.cat.create_entity("client", "Bodas Ana")
        self.other = self.cat.create_entity("client", "Otra")
        add = self.cat.add_asset
        f = lambda d, n, **m: add(_w(os.path.join(self.tmp, d, n)), type="photo", meta=m)  # noqa: E731
        self.a = [f("boda", f"a{i}.jpg", captured="2026-06-01T12:00:00", scene="Boda") for i in range(4)]
        self.b = f("otra_carpeta", "b.jpg", captured="2026-06-01T18:00:00", scene="Boda")   # mismo día, otra carpeta
        self.c = f("suelta", "c.jpg", captured="2026-07-09T10:00:00")                     # nada que ver
        for x in self.a[:3]:
            self.cat.relate(x["ref"], "belongs_to", self.client["ref"])

    def tearDown(self):
        self.cat.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def props(self):
        return {(p["asset"], p["entity"]): p for p in LSG.proposals(self.cat)}

    def test_carpeta_fecha_y_escena(self):
        pr = self.props()
        p = pr[(self.a[3]["id"], self.client["ref"])]
        self.assertEqual(p["source"], "folder")
        self.assertIn("3 de 3 archivos de esta carpeta", p["note"])
        self.assertIn("misma escena (Boda)", p["note"])
        self.assertLessEqual(p["score"], LSG.MAX_SCORE)
        q = pr[(self.b["id"], self.client["ref"])]                       # solo el día, con la escena
        self.assertIn("del mismo día", q["note"])
        self.assertEqual(q["source"], "scene")
        self.assertLess(q["score"], p["score"])
        self.assertNotIn((self.c["id"], self.client["ref"]), pr)         # otro día, otra carpeta
        self.assertNotIn((self.a[0]["id"], self.client["ref"]), pr)      # ya confirmada

    def test_nada_se_confirma_y_lo_rechazado_no_vuelve(self):
        made = LSG.suggest(self.cat)
        self.assertTrue(made)
        self.assertTrue(all(r["state"] == "suggested" for r in made))
        self.assertEqual(len(self.cat.assets_of(self.client["ref"], deep=False)), 3)   # nada confirmado solo
        r = next(r for r in made if r["subject"] == self.a[3]["ref"])
        self.assertEqual(r["source"], "folder")
        self.cat.reject(r["id"])
        LSG.suggest(self.cat)
        self.assertEqual(self.cat.relation(r["id"])["state"], "rejected")              # no vuelve
        self.assertNotIn((self.a[3]["id"], self.client["ref"]), self.props())
        n = len(self.cat.pending())
        LSG.suggest(self.cat)                                                          # sin duplicar
        self.assertEqual(len(self.cat.pending()), n)

    def test_sin_confirmaciones_ni_mayoria(self):
        cat = C.Catalog(C.default_path(os.path.join(self.tmp, "cfg2")), S.Schema())
        try:
            xs = [cat.add_asset(_w(os.path.join(self.tmp, "x", f"{i}.jpg")), type="photo") for i in range(3)]
            self.assertEqual(LSG.proposals(cat), [])                                   # no inventa grupos
            e1, e2 = cat.create_entity("client", "Uno"), cat.create_entity("client", "Dos")
            cat.relate(xs[0]["ref"], "belongs_to", e1["ref"])
            self.assertEqual(LSG.proposals(cat), [])                                   # uno solo no basta
        finally:
            cat.close()

    def test_escena_de_events(self):
        """El adaptador de Events guarda la escena más probable de la IA en `meta["scene"]`."""
        cfg = os.path.join(self.tmp, "cfg3")
        ses = os.path.join(self.tmp, "Sesion")
        _w(os.path.join(ses, "IMG_1.JPG"))
        _w(os.path.join(ses, "Editadas", ".phootflow", "analisis.json"),
           {"IMG_1.JPG": {"sig": 1, "data": {"when": "2026-06-01T12:00:00",
                                             "scene_ai": {"Boda": 0.7, "Deporte": 0.2}}}})
        M.add_session(cfg, ses)
        cat = C.Catalog.for_cfg(cfg)
        try:
            cat.refresh()
            a = cat.by_path(os.path.join(ses, "IMG_1.JPG"))
            self.assertEqual(a["meta"]["scene"], "Boda")
            self.assertEqual(a["meta"]["captured"], "2026-06-01T12:00:00")
        finally:
            cat.close()


if __name__ == "__main__":
    unittest.main()
