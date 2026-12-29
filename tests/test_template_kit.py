"""Biblioteca de plantillas de GRAPHICS (D-434/D-435): usos, piezas, receta → plantilla, revisión automática y muestra."""
import copy
import json
import os
import sys
import unittest
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication  # noqa: E402

import graphics_engine as G  # noqa: E402
import graphics_mytemplates as GT  # noqa: E402
import graphics_versions as GV  # noqa: E402
import template_art as TA  # noqa: E402
import template_check as TC  # noqa: E402
import template_kit as K  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = [os.path.join(K.OUT, n + ".json") for n in ("deporte_celebraciones", "retrato_noche_comida_producto", "casas_marca_moda_rotulos_dtf")]


def setUpModule():
    global APP
    APP = QApplication.instance() or QApplication([])


_MADE: dict = {}


def _made() -> dict:
    """Todas montadas, una vez para todo el archivo."""
    if not _MADE:
        comps, styles = K.load("composiciones"), K.load("estilos")
        _MADE.update({i: K.build(r, comps, styles) for i, r in K.load("recetas").items()})
    return _MADE


WORKERS = 4


def _errors(ids: list) -> list:
    """Los errores de esas plantillas, en las cuatro medidas (se llama en otro proceso)."""
    app = QApplication.instance() or QApplication([])
    comps, styles, recipes = K.load("composiciones"), K.load("estilos"), K.load("recetas")
    cache = G.ImageCache()
    out = [f"{i} · {f['size']} · {f['name']}: {f['text']}" for i in ids for f in TC.review(recipes[i], comps, styles, cache) if f["level"] == "error"]
    app.processEvents()
    return out


class TestUses(unittest.TestCase):
    def test_uses_are_unique_and_the_doc_says_the_same(self):
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import plantillas_usos as U
        d = U.load()
        names = [u["name"].lower() for u in d["uses"]]
        self.assertEqual(len(names), len(set(names)))
        uses, pairs = U.counts(d)
        self.assertTrue(all(u["fields"] and u["formats"] for u in uses.values()))
        self.assertEqual(len(pairs), len(set(pairs)))
        with open(U.OUT, encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), U.text(d).strip())


class TestKit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.comps, cls.styles, cls.recipes = K.load("composiciones"), K.load("estilos"), K.load("recetas")
        cls.made = _made()

    def test_recipes_point_to_things_that_exist(self):
        with open(os.path.join(K.KIT, "usos.json"), encoding="utf-8") as f:
            d = json.load(f)
        uses, spaces = {u["id"] for u in d["uses"]}, {s["id"] for s in d["spaces"]}
        for r in self.recipes.values():
            self.assertIn(r["use"], uses)
            self.assertIn(r["space"], spaces)
            if r.get("photo"):
                self.assertTrue(os.path.isfile(os.path.join(K.OUT, r["photo"])), r["photo"])
            texts = {p["id"] for p in self.comps[r["composition"]]["parts"] if p["kind"] in ("text", "qr")}
            self.assertEqual(set(r["texts"]), texts, r["id"])

    def test_every_drawing_is_editable_and_repeatable(self):
        for d in self.made.values():
            for e in d["elements"]:
                if e["type"] == "vector":
                    self.assertTrue(e["paths"])
                    self.assertTrue(all(p["d"].startswith("M") for p in e["paths"]))
        self.assertEqual(TA.confetti(["#111111"]), TA.confetti(["#111111"]))

    def test_four_sizes_nothing_locked_and_only_geometry_changes(self):
        for i, d in self.made.items():
            self.assertEqual([v["id"] for v in d["versions"]], list(K.VERSIONS), i)
            self.assertFalse([e["name"] for e in d["elements"] if e.get("locked")], i)
            self.assertTrue(all(e["name"] and e["role"] for e in d["elements"]))
            for v in d["versions"]:
                w = GV.view(d, v["id"])
                self.assertEqual((w["w"], w["h"]), tuple(map(float, K.SIZES[v["id"]][1:])))
                for a, b in zip(d["elements"], w["elements"]):
                    self.assertEqual({k: x for k, x in a.items() if k not in GV.GEO_KEYS}, {k: x for k, x in b.items() if k not in GV.GEO_KEYS})

    def test_text_sits_by_its_letter(self):
        d = self.made["deporte-partido-derbi"]
        e = next(x for x in d["elements"] if x["name"] == "Palabra grande")
        x, y, w, h = TC.ink({**e, "text": "DERBI"})
        self.assertAlmostEqual(y, 118, delta=4)
        self.assertGreater(w, 960)
        self.assertLessEqual(w, 1000)

    def test_same_recipe_other_style_works(self):
        """Lo que hará posibles las tandas: cualquier composición con otro estilo que tenga sus colores."""
        r = {**self.recipes["deporte-partido-derbi"], "style": "otro"}
        s = copy.deepcopy(self.styles["bloque"])
        s["id"], s["colors"]["bg"], s["fonts"]["display"]["family"] = "otro", "#222222", "Bungee"
        d = K.build(r, self.comps, {**self.styles, "otro": s})
        self.assertEqual(d["bg"], "#222222")
        self.assertIn("Bungee", {e.get("font") for e in d["elements"]})
        del s["colors"]["accent"]
        with self.assertRaises(KeyError):
            K.build(r, self.comps, {"otro": s})


class TestReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.comps, cls.styles, cls.recipes = K.load("composiciones"), K.load("estilos"), K.load("recetas")

    def test_the_sample_passes(self):
        ids = list(self.recipes)
        with ProcessPoolExecutor(WORKERS) as pool:                                           # repartidas: cada proceso, con su Qt
            for bad in pool.map(_errors, [ids[n::WORKERS] for n in range(WORKERS)]):
                self.assertEqual(bad, [])

    def _found(self, change, rid="deporte-resultado-final", size="post"):
        comps, styles, r = copy.deepcopy(self.comps), copy.deepcopy(self.styles), copy.deepcopy(self.recipes[rid])
        parts = {p["id"]: p for p in comps[r["composition"]]["parts"]}
        change(parts, styles[r["style"]], r)
        return {(f["what"], f["name"]) for f in TC.review(r, comps, styles, sizes=[size]) if f["level"] == "error"}

    def test_it_catches_what_is_wrong(self):
        self.assertIn(("contraste", "Goleadores"), self._found(lambda p, s, r: p["goles"].update(color="soft")))
        self.assertIn(("cabe", "Próximo partido"), self._found(lambda p, s, r: p["proximo"]["post"].update(y=1330)))
        self.assertIn(("cabe", "Competición"), self._found(lambda p, s, r: p["competicion"]["story"].update(y=90), size="story"))
        self.assertIn(("cabe", "Equipo visitante"), self._found(lambda p, s, r: p["visitante"]["post"].update(x=70)))
        self.assertIn(("letra", "Goleadores"), self._found(lambda p, s, r: s["fonts"]["text"].update(bold=True)))
        self.assertIn(("letra", "Goleadores"), self._found(lambda p, s, r: s["fonts"]["text"].update(family="Letra Inventada")))
        self.assertIn(("hueco", "Foto"), self._found(lambda p, s, r: r.pop("photo")))
        self.assertIn(("tapado", "Palabra grande"), self._found(lambda p, s, r: p["figura"]["post"].update(x=-620, y=-330, w=2200, h=1911), "deporte-partido-derbi"))

    def test_recolouring_is_not_another_template(self):
        r = self.recipes["celebracion-bodas-oro"]
        s = copy.deepcopy(self.styles)
        s["deco"]["colors"]["bg"] = "#30101C"
        made = dict(_made())
        self.assertEqual(TC.twins(made), [])
        made["otro-color"] = K.build({**r, "texts": {**r["texts"], "nombres": "Elena y Tomás"}}, self.comps, s)
        self.assertEqual([t[:2] for t in TC.twins(made)], [("celebracion-bodas-oro", "otro-color")])


class TestSample(unittest.TestCase):
    def test_graphics_reads_and_fills_them(self):
        raw, got = [], []
        for path in SAMPLES:
            with open(path, encoding="utf-8") as f:
                raw += json.load(f)["templates"]
            got += GT._read_catalog_file(path)
        self.assertEqual(sorted(t["id"] for t in raw), sorted(K.load("recetas")))
        self.assertEqual(len(got), len(raw))
        for t in got:
            self.assertFalse([f["key"] for f in t["fields"] if f.get("locked")], t["name"])
            self.assertTrue(os.path.isfile(t["thumb"]), t["thumb"])
            keys = {f["key"] for f in t["fields"]}
            self.assertTrue({"title", "info", "colors"} <= keys, keys)
            d = GT.fill(t, {"title": "Ñandú"})
            self.assertIn("Ñandú", [e.get("text") for e in d["elements"]])
            self.assertFalse([e for e in d["elements"] if e.get("path")])

    def test_the_file_is_up_to_date(self):
        raw = {}
        for path in SAMPLES:
            with open(path, encoding="utf-8") as f:
                raw |= {t["id"]: t for t in json.load(f)["templates"]}
        for i, made in _made().items():
            old, new = raw[i], {"design": made}
            self.assertEqual([(e["id"], e.get("text"), e.get("font"), e.get("color")) for e in old["design"]["elements"]],
                             [(e["id"], e.get("text"), e.get("font"), e.get("color")) for e in new["design"]["elements"]])
            for a, b in zip(old["design"]["elements"], new["design"]["elements"]):
                self.assertAlmostEqual(a["y"], b["y"], delta=2)


if __name__ == "__main__":
    unittest.main()
