"""Estilos de pack como datos (D-406): un estilo nuevo vale para las cinco piezas y las tres medidas sin código."""
import copy
import os
import shutil
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication as QGuiApplication

from packs import engine as PE
from packs import kinds as K
from packs import render as PR
from packs import shapes as SH
from packs import styles as ST
from tests.test_packs import data


def tiny_style(sid="prueba"):
    """Un estilo mínimo escrito a mano: solo «post», una capa por hueco obligatorio."""
    pieces = {}
    for pc in K.kind("match")["pieces"]:
        layers = [{"type": "rect", "box": [0, 0.8, 1, 0.2], "fill": "accent"}]
        for i, s in enumerate(pc["slots"]):
            kind = {"text": "text", "list": "list", "photo": "photo", "crest": "crest", "score": "score",
                    "colors": None}[s["kind"]]
            if kind:
                layers.append({"type": kind, "slot": s["id"], "box": [0.05, 0.05 * i, 0.9, 0.05], "size": 0.04,
                               "font": "text", "fit": kind == "text"})
        pieces[pc["id"]] = {"post": layers}
    return {"id": sid, "name": "Prueba", "kind": "match", "palette": {"bg": "#101010", "ink": "#FFFFFF",
                                                                      "accent": "#FFCC00"},
            "club_colors": {"accent": 0}, "fonts": {"text": {"family": "Segoe UI"}}, "pieces": pieces}


class TestStyles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)

    def test_new_style_without_code(self):
        st = ST.normalize(tiny_style())
        self.assertTrue(ST.valid(st), ST.problems(st))
        pack = PE.new_pack("match", st["id"], data())
        for pc in K.kind("match")["pieces"]:
            for sz in PE.SIZE_ORDER:
                d, info = PR.design(pack, pc["id"], sz, st)
                W, H, unit = PR.page_size(sz)
                self.assertAlmostEqual(d["w"] / d["h"], W / H, 2)
                self.assertTrue(any(e.get("pack", {}).get("slot") for e in d["elements"]), (pc["id"], sz))
        d, _ = PR.design(pack, "resultado", "post", st)
        texts = [e["text"] for e in d["elements"] if e["type"] == "text"]
        self.assertIn("3-1", texts)

    def test_builtin_styles(self):
        """Los cinco de fábrica: sin problemas y con las cinco piezas en las tres medidas."""
        ids = [s["id"] for s in ST.all_styles()]
        self.assertEqual(ids[:5], ["grada", "cronica", "retro", "minimalista", "cantera"])
        pack = PE.new_pack("match", "grada", data())
        for sid in ids[:5]:
            st = ST.get(sid)
            self.assertEqual(ST.problems(st), [], sid)
            for pc in K.kind("match")["pieces"]:
                for sz in PE.SIZE_ORDER:
                    d, _ = PR.design(pack, pc["id"], sz, st)
                    inside = [e for e in d["elements"] if e.get("pack", {}).get("slot")]
                    self.assertTrue(inside, (sid, pc["id"], sz))
        d, _ = PR.design(pack, "alineacion", "post", ST.get("grada"))
        self.assertIn("N.º 11", [e.get("text") for e in d["elements"]])      # sin permiso, solo el dorsal
        self.assertNotIn("NIETO", " ".join(str(e.get("text", "")) for e in d["elements"]).upper())
        for sid in ("retro", "cantera", "minimalista"):                     # en rejilla o en lista, igual
            d, _ = PR.design(pack, "alineacion", "post", ST.get(sid))
            texts = " ".join(str(e.get("text", "")) for e in d["elements"]).upper()
            self.assertIn("N.º 11", texts.replace("N.º", "N.º"))
            self.assertNotIn("NIETO", texts)

    def test_new_styles(self):
        """Retro, Cantera y Minimalista (D-409): Cantera trae marcador, goleadores y clasificación apagados; las
        figuras de Cantera son dibujos (vectores) y no se deforman en la historia; Retro vira las fotos a sepia
        y se puede apagar; los títulos de cada estilo con los datos."""
        p = PE.new_pack("match", "cantera", data())
        ca = ST.get("cantera")
        self.assertEqual({k: PE.shown(p, ca, k) for k in ("score", "scorers", "table")},
                         {"score": False, "scorers": False, "table": False})
        d, _ = PR.design(p, "resultado", "post", ca)
        self.assertNotIn("score", {e["pack"].get("slot") for e in d["elements"]})
        PE.set_shown(p, "score", True)
        d, _ = PR.design(p, "resultado", "post", ca)
        self.assertIn("score", {e["pack"].get("slot") for e in d["elements"]})
        for sz in ("post", "story"):
            d, _ = PR.design(p, "mvp", sz, ca)
            fig = [e for e in d["elements"] if e["type"] == "vector" and e.get("pack", {}).get("slot") == "number"]
            self.assertTrue(fig)
            self.assertAlmostEqual(fig[0]["w"] / fig[0]["h"], 100 / 160, places=2)
        re_ = ST.get("retro")
        p = PE.new_pack("match", "retro", data())
        PE.set_photos(p, "previa", [os.path.join(os.path.dirname(__file__), "x.jpg")])
        d, _ = PR.design(p, "previa", "post", re_)
        self.assertTrue([e for e in d["elements"] if e["type"] == "image" and e.get("adj")])
        PE.set_shown(p, "sepia", False)
        d, _ = PR.design(p, "previa", "post", re_)
        self.assertFalse([e for e in d["elements"] if e["type"] == "image" and e.get("adj")])
        d, _ = PR.design(p, "resumen", "post", re_)
        self.assertIn("ÁLBUM · 3-1", [e.get("text") for e in d["elements"]])

    def test_problems(self):
        bad = tiny_style()
        bad["pieces"]["previa"]["post"].append({"type": "text", "slot": "no_existe", "box": [0, 0, 1, 1]})
        bad["pieces"]["mvp"]["post"][0]["fill"] = "violeta"
        del bad["pieces"]["resumen"]
        texts = [p["text"] for p in ST.problems(ST.normalize(bad))]
        self.assertTrue(any("no_existe" in t for t in texts))
        self.assertTrue(any("violeta" in t for t in texts))
        self.assertTrue(any("Resumen" in t for t in texts))
        with self.assertRaises(ValueError):
            ST.save(self.cfg, bad)

    def test_library(self):
        path = ST.save(self.cfg, tiny_style("mio"))
        self.assertTrue(os.path.exists(path))
        self.assertIn("mio", [s["id"] for s in ST.all_styles(self.cfg)])
        dup = ST.duplicate(self.cfg, "mio", "Mío bis")
        self.assertEqual((dup["based_on"], dup["origin"]), ("mio", "user"))
        out = ST.export(self.cfg, dup["id"], os.path.join(self.cfg, "fuera"))
        self.assertTrue(out.endswith(ST.EXT))
        imp = ST.import_file(self.cfg, out)
        self.assertNotEqual(imp["id"], dup["id"])               # nunca pisa
        self.assertEqual(imp["origin"], "imported")
        self.assertTrue(ST.delete(self.cfg, imp["id"]))
        self.assertNotIn(imp["id"], [s["id"] for s in ST.all_styles(self.cfg)])

    def test_club_colors_and_hand(self):
        st = ST.normalize(tiny_style())
        pal = ST.palette(st, ["#1E3FA8"])
        self.assertEqual(pal["accent"], "#1E3FA8")
        self.assertEqual(ST.palette(st, ["#1E3FA8"], use_club=False)["accent"], "#FFCC00")
        pack = PE.new_pack("match", st["id"], data(time=""))
        PE.leave(pack, "previa", "time")
        PE.move(pack, "previa", "rival", [0.5, 0.5, 0.4, 0.1])
        d, _ = PR.design(pack, "previa", "post", st)
        rival = next(e for e in d["elements"] if e.get("pack", {}).get("slot") == "rival")
        self.assertAlmostEqual(rival["x"], 0.5 * d["w"])
        self.assertFalse([e for e in d["elements"] if e.get("pack", {}).get("slot") == "time"])

    def test_export(self):
        st = ST.normalize(tiny_style())
        pack = PE.new_pack("match", st["id"], data())
        for p in ("alineacion", "mvp", "resumen", "previa"):
            PE.set_on(pack, p, False)
        out = PR.export_all(pack, st, os.path.join(self.cfg, "jornada"))
        names = sorted(os.path.basename(f) for f in out["files"])
        self.assertEqual(names, ["01_resultado_cartel.pdf", "01_resultado_historia.png", "01_resultado_post.png"])
        again = PR.export_all(pack, st, os.path.join(self.cfg, "jornada"), sizes=["post"])
        self.assertTrue(again["files"][0].endswith("01_resultado_post-2.png"))


if __name__ == "__main__":
    unittest.main()


class TestOptional(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def test_optional_slots(self):
        """Un estilo puede traer huecos apagados de fábrica; se encienden con un clic en el pack y, apagados, no
        avisan de que faltan."""
        from packs import render as PR
        from tests.test_packs import data
        st = ST.normalize(dict(ST.get("grada"), id="prueba", optional={"score": False, "scorers": True}))
        p = PE.new_pack("match", "prueba", data(score=""))
        self.assertFalse(PE.shown(p, st, "score"))
        self.assertTrue(PE.shown(p, st, "scorers") and PE.shown(p, st, "title"))
        self.assertNotIn("score", [m["slot"] for m in PE.missing(p, st)])
        self.assertIn("score", [m["slot"] for m in PE.missing(p)])
        p2 = PE.new_pack("match", "prueba", data())
        d, _ = PR.design(p2, "resultado", "post", st)
        self.assertNotIn("score", {x["pack"].get("slot") for x in d["elements"]})
        PE.set_shown(p2, "score", True)
        d, _ = PR.design(p2, "resultado", "post", st)
        self.assertIn("score", {x["pack"].get("slot") for x in d["elements"]})
        self.assertTrue(any("no es un hueco" in x["text"] for x in ST.problems(dict(st, optional={"nada": True}))))


class TestPainterRules(unittest.TestCase):
    """Reglas del pintor para cualquier estilo: mínimo de lectura, franja de la historia y encuadre."""
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def test_min_read_and_story_band(self):
        from tests.test_packs import data
        p = PE.new_pack("match", "cronica", data())
        st = ST.get("cronica")
        for sz in ("post", "story"):
            d, _ = PR.design(p, "previa", sz, st)
            texts = [e for e in d["elements"] if e["type"] == "text"]
            self.assertGreaterEqual(min(e["size"] for e in texts), PR.MIN_READ[sz] * d["w"] - 0.1)
        d, _ = PR.design(p, "previa", "story", st)
        top, bottom = PR.SAFE["story"]
        for e in d["elements"]:
            if e["type"] == "text":                     # nada que leer donde tapa Instagram
                self.assertGreaterEqual(e["y"], top * d["h"] - 1)
                self.assertLessEqual(e["y"] + e["h"], bottom * d["h"] + 1)

    def test_focus_keeps_the_person(self):
        """Con lo que guarda el análisis de EVENTS, el encuadre de un hueco apaisado sube a la cara."""
        from packs import photos as PP
        frame = {"aspect": 0.75, "faces": [[0.3, 0.05, 0.45, 0.17]],
                 "objects": [["person", 0.9, 0.2, 0.03, 0.55, 0.95]], "sal": ""}
        fx, fy = PP.focus(frame, 2.0)
        self.assertLess(fy, 0.3)
        self.assertIsNone(PP.focus(None, 2.0))
        self.assertEqual(PR.HEADS, 0.12)

    def test_us_row(self):
        from tests.test_packs import data
        d0 = data()
        d0["table"] = [{"team": "Ribera", "points": 52, "us": True}, {"team": "Otro", "points": 50, "us": False}]
        p = PE.new_pack("match", "cronica", d0)
        d, _ = PR.design(p, "resumen", "post", ST.get("cronica"))
        runs = [e.get("runs") for e in d["elements"] if e.get("pack", {}).get("slot") == "table" and e.get("runs")]
        self.assertTrue(runs and runs[0][0]["b"] and runs[0][0]["color"] == ST.get("cronica")["palette"]["blue"])


class TestPainterRules2(unittest.TestCase):
    """Escudos enteros, confeti que no pisa, dorsales con permiso, fotos en lugar de dibujos, rayas y fotos blandas."""
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def _pack(self, sid, d0=None):
        from tests.test_packs import data
        return PE.new_pack("match", sid, d0 or data())

    def test_crest_keeps_aspect(self):
        import tempfile, os
        from PIL import Image
        tmp = tempfile.mkdtemp()
        p = os.path.join(tmp, "e.png")
        Image.new("RGBA", (100, 200), (200, 0, 0, 255)).save(p)
        els = PR._crest(0, 0, 300, 100, {"path": p}, ST.get("grada"), ST.palette(ST.get("grada"), []), {})
        self.assertAlmostEqual(els[0]["w"] / els[0]["h"], 0.5, places=3)
        self.assertLessEqual(els[0]["h"], 100.01)

    def test_confetti_avoids_texts(self):
        L = {"count": 400, "seed": 1, "_avoid": [(0, 0, 50, 100)], "piece": 0.01}
        v = SH.confetti(0, 0, 100, 100, L, {"accent": "#FF0000"})[0]
        import re
        xs = [float(n) for n in re.findall(r"M\s*(-?[\d.]+)", " ".join(p["d"] for p in v["paths"]))]
        self.assertTrue(xs and min(xs) > 50)

    def test_numbers_only_with_permission(self):
        from tests.test_packs import data
        d0 = data()
        for p in d0["lineup"]:
            p["public"] = p["number"] in ("4", "7")
        pack = self._pack("cantera", d0)
        d, _ = PR.design(pack, "previa", "post", ST.get("cantera"))
        nums = {e["text"] for e in d["elements"] if e["type"] == "text" and e["text"].isdigit()}
        self.assertEqual(nums, {"4", "7"})
        for p in d0["lineup"]:
            p["public"] = False
        d, _ = PR.design(self._pack("cantera", d0), "previa", "post", ST.get("cantera"))
        self.assertFalse([e for e in d["elements"] if e["type"] == "text" and e["text"].isdigit()])

    def test_kid_photos(self):
        pack = self._pack("cantera")
        PE.set_photos(pack, "previa", ["a.jpg"])
        d, _ = PR.design(pack, "previa", "post", ST.get("cantera"))
        self.assertFalse([e for e in d["elements"] if e["type"] == "image"])
        PE.set_shown(pack, "kid_photos", True)
        d2, _ = PR.design(pack, "previa", "post", ST.get("cantera"))
        self.assertTrue([e for e in d2["elements"] if e["type"] == "image"])
        self.assertLess(len(d2["elements"]), len(d["elements"]))          # sin los dibujos

    def test_result_without_score_fills(self):
        st = ST.get("cantera")
        d, _ = PR.design(self._pack("cantera"), "resultado", "post", st)
        figs = [e for e in d["elements"] if e.get("pack", {}).get("layer") is not None and e["type"] == "vector"
                and st["pieces"]["resultado"]["post"][e["pack"]["layer"]]["type"] == "figure"]
        self.assertTrue(figs and min(e["y"] for e in figs) < 0.5 * d["h"])

    def test_rules_and_soft(self):
        d, _ = PR.design(self._pack("cronica"), "alineacion", "post", ST.get("cronica"))
        thin = [e for e in d["elements"] if e["type"] == "shape" and e["h"] <= d["w"] * 0.002]
        self.assertGreaterEqual(len(thin), 3)
        pack = self._pack("minimalista")
        PE.set_photos(pack, "previa", ["blanda.jpg"])
        pack["soft"] = ["blanda.jpg"]
        _, info = PR.design(pack, "previa", "post", ST.get("minimalista"))
        self.assertTrue(any("blanda" in n for n in info["notes"]))

    def test_soft_photos(self):
        from packs import photos as PP
        an = {f"f{i}": {"sharp": 10.0} for i in range(6)}
        an["f0"]["sharp"] = 3.0
        an["c"] = {"sharp": 1.0, "face_sharp": 9.0}
        self.assertEqual(PP.soft_photos(an), {"f0"})
