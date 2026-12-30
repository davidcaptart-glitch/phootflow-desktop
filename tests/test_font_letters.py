"""LETRA, el generador de fuentes (D-540), sin ventanas: esqueletos, cambios de una letra o de todas, licencias, mezclas y el archivo que sale."""
import copy
import hashlib
import os
import shutil
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QFont, QFontDatabase, QFontMetricsF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import font_files as FF  # noqa: E402
import font_letters as F  # noqa: E402
import font_model as FM  # noqa: E402

FONTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "graphics", "fuentes")
JOST, KANIT, MONOTON = (os.path.join(FONTS, n + ".ttf") for n in ("jost", "kanit", "monoton"))


def _read(path) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="phootflow-letra-")
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)

    @staticmethod
    def same(a, b):
        return a[0] == b[0] and abs(a[1] - b[1]) < 1e-6


class Letras(Base):
    def test_every_letter_has_a_shape_in_every_base(self):
        for k in F.KINDS:
            f = FM.new([(k, 100)])
            for c in F.CHARS:
                q, w = FM.rough(f, None, c)
                self.assertGreater(q.boundingRect().height(), 20, (k, c))
                self.assertGreater(w, 20, (k, c))
        self.assertEqual(len(F.CHARS), len(set(F.CHARS)))
        self.assertTrue(set(F.SPANISH + "áéíóúàèòçñÑ€") <= set(F.CHARS))

    def test_a_mix_of_ours_is_the_mean_of_its_measures(self):
        s = F.mixed([("palo", 50), ("cuadrada", 30), ("gorda", 20)])
        self.assertAlmostEqual(s["w"], .5 * 88 + .3 * 84 + .2 * 172)
        self.assertAlmostEqual(s["x"], 506)
        self.assertEqual(s["end"], "flat")

    def test_moving_a_shared_point_changes_the_letters_that_share_it(self):
        f = FM.new()
        subs, _w = FM.letter(f, None, "b")
        i = next(i for i, s in enumerate(subs) if s["part"] == "bowl")
        subs[i]["nodes"][1]["p"][1] += 40
        g = FM.with_nodes(f, None, "b", subs, False)
        self.assertEqual(set(FM.follows(f, "b")), set("dgopq"))
        for c in "bdgopq":
            self.assertFalse(self.same(FM.rough(f, None, c), FM.rough(g, None, c)), c)
        for c in "acn":
            self.assertTrue(self.same(FM.rough(f, None, c), FM.rough(g, None, c)), c)
        self.assertEqual(f["moves"], {})                   # la de antes no se toca: Ctrl+Z vale
        g = FM.with_spec(g, None, "w", 140.0)              # y sigue a las medidas de todas
        self.assertAlmostEqual(FM.letter(g, None, "b")[0][i]["nodes"][1]["p"][1] - FM.letter(FM.with_spec(f, None, "w", 140.0), None, "b")[0][i]["nodes"][1]["p"][1], 40)

    def test_only_this_letter_stays_as_it_is_until_released(self):
        f = FM.new()
        subs, _w = FM.letter(f, None, "a")
        subs[0]["nodes"][0]["p"][0] -= 26
        g = FM.with_nodes(f, None, "a", subs, True)
        h = FM.with_spec(g, None, "w", 150.0)
        self.assertTrue(self.same(FM.rough(g, None, "a"), FM.rough(h, None, "a")))
        self.assertFalse(self.same(FM.rough(g, None, "e"), FM.rough(h, None, "e")))
        k = FM.with_spec(h, None, "w", 60.0, "a")
        self.assertFalse(self.same(FM.rough(h, None, "a"), FM.rough(k, None, "a")))
        self.assertTrue(self.same(FM.rough(FM.release(k, "a"), None, "a"), FM.rough(FM.with_spec(f, None, "w", 150.0), None, "a")))

    def test_a_new_point_makes_the_letter_its_own(self):
        f = FM.new()
        subs, _w = FM.letter(f, None, "l")
        subs[0]["nodes"].insert(1, FF.VGN([80, 300]))
        g = FM.with_nodes(f, None, "l", subs, False)
        self.assertIn("l", g["hand"])
        self.assertEqual(len(FM.letter(g, None, "l")[0][0]["nodes"]), 3)
        wide = FM.with_spec(g, None, "wd", 1.3, "l")
        self.assertAlmostEqual(FM.letter(wide, None, "l")[0][0]["nodes"][1]["p"][0], 104, places=1)

    def test_the_mirror_takes_d_p_and_q_from_b(self):
        f = {**FM.new(), "mirror": True}
        b, d = FM.rough(f, None, "b"), FM.rough(f, None, "d")
        rb, rd = b[0].boundingRect(), d[0].boundingRect()
        self.assertAlmostEqual(rb.left(), d[1] - rd.right(), delta=1)
        subs, _w = FM.letter(f, None, "b")
        subs[0]["nodes"][0]["p"][0] -= 30
        g = FM.with_nodes(f, None, "b", subs, False)
        for c in "dpq":
            self.assertFalse(self.same(FM.rough(f, None, c), FM.rough(g, None, c)), c)
        self.assertEqual(FM.source_of(g, "d"), "b")
        self.assertEqual(FM.source_of(FM.own_it(g, None, "d"), "d"), "d")

    def test_flipping_twice_leaves_it_as_it_was(self):
        f = FM.new()
        g = FM.flipped(FM.flipped(f, None, "a"), None, "a")
        self.assertTrue(self.same(FM.rough(FM.own_it(f, None, "a"), None, "a"), FM.rough(g, None, "a")))
        self.assertFalse(self.same(FM.rough(FM.flipped(f, None, "a"), None, "a"), FM.rough(f, None, "a")))

    def test_what_comes_from_a_file_is_cleaned(self):
        f = FM.new([("gorda", 100)], "Muelle")
        self.assertEqual(FM.clean(copy.deepcopy(f)), f)
        self.assertIsNone(FM.clean({"base": 3}))
        self.assertIsNone(FM.clean(None))
        raro = {**f, "spec": {**f["spec"], "w": float("nan"), "x": "ancho"}, "gap": None, "moves": 3, "nuevo": 1}
        g = FM.clean(raro)
        self.assertEqual((g["spec"]["w"], g["gap"], g["moves"], g["nuevo"]), (F.BASE["w"], FM.GAP, {}, 1))


class Licencias(Base):
    def test_only_what_lets_you_change_it(self):
        ok = lambda t, **k: FF.licence_of({13: t}, **k)[0]  # noqa: E731
        self.assertEqual(ok("This Font Software is licensed under the SIL Open Font License, Version 1.1."), FF.OFL)
        self.assertEqual(ok("Licensed under the Apache License, Version 2.0"), FF.APACHE)
        self.assertEqual(ok("You may use this font as permitted by the EULA. Nothing here shall permit licensees to modify it."), "")     # «permit license…» no es la MIT
        self.assertEqual(ok("SIL Open Font License", note="personal"), "")
        self.assertEqual(ok("Free for commercial use", note="libre"), "")
        self.assertEqual(ok("", catalog="OFL-1.1"), FF.OFL)
        self.assertEqual(ok("", catalog="ITF FFL (uso comercial)"), "")
        self.assertEqual(ok("Todos los derechos reservados", catalog="OFL-1.1"), "")      # manda lo que dice la fuente
        for t in ("", "Todos los derechos reservados"):
            self.assertIn("licencia", FF.licence_of({13: t})[1])

    def test_the_real_files(self):
        self.assertEqual(FF.info(JOST)["lic"], FF.OFL)
        i = FF.info(MONOTON)
        self.assertEqual(i["lic"], "")
        self.assertTrue(i["why"])
        d = FF._system_dirs()[0]
        for n in ("arial.ttf", "segoeui.ttf", "georgia.ttf"):
            if os.path.exists(os.path.join(d, n)):
                self.assertEqual(FF.info(os.path.join(d, n))["lic"], "", n)
                copia = shutil.copy(os.path.join(d, n), self.dir)          # sacarla de su carpeta no la hace libre
                self.assertEqual(FF.info(copia)["lic"], "", n)

    def test_damaged_files_say_so(self):
        p = os.path.join(self.dir, "rota.ttf")
        for data in (b"", b"no soy una fuente", _read(JOST)[:3000]):
            with open(p, "wb") as fh:
                fh.write(data)
            self.assertTrue(FF.info(p)["why"])
            with self.assertRaises(FF.FontError):
                FF.read(p)
        self.assertTrue(FF.info(os.path.join(self.dir, "no_esta.ttf"))["why"])

    def test_reserved_names_and_names_in_use(self):
        r = FF.reserved('Copyright (c) 2011, Ana (ana@x.es), with Reserved Font Name "Marea" and "Marea Fina".')
        self.assertEqual(r, ["Marea", "Marea Fina"])
        self.assertEqual(FF.reserved("Copyright 2012 Juan, with Reserved Font Name Faro."), ["Faro"])
        self.assertEqual(FF.reserved("Copyright 2020 The Jost Project Authors"), [])
        self.assertIn("reservado", FF.name_problem("Marea Mía", r))
        self.assertTrue(FF.name_problem("Jost", families=["Jost"]))
        self.assertTrue(FF.name_problem("muelle", taken=["Muelle"]))
        for n in ("", "  ", "Sin nombre", "¿?"):
            self.assertTrue(FF.name_problem(n), n)
        self.assertEqual(FF.name_problem("Muelle", r, ["Jost"], ["Faro"]), "")

    def test_licences_that_cannot_be_joined(self):
        self.assertEqual(FF.combined([FF.OWN, FF.OFL])[0], FF.OFL)
        self.assertEqual(FF.combined([FF.OWN, FF.PUBLIC])[0], FF.OWN)
        self.assertEqual(FF.combined([FF.OFL, FF.APACHE])[0], "")
        self.assertEqual(FF.combined([FF.OFL, ""])[0], "")


class Mezclar(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.jost, cls.kanit = FF.read(JOST), FF.read(KANIT)

    def test_reading_does_not_touch_the_file(self):
        h = hashlib.sha256(_read(JOST)).hexdigest()
        FF.read(JOST)
        self.assertEqual(h, hashlib.sha256(_read(JOST)).hexdigest())
        self.assertGreater(len(self.jost), 180)

    def test_a_font_with_itself_is_the_same_font(self):
        g, bad = FF.mix([("Jost", self.jost, 50), ("Jost", self.jost, 50)])
        self.assertEqual(bad, {})
        for c in "aBg8ñ":
            a, b = FF._box(self.jost[c]["subs"]), FF._box(g[c]["subs"])
            self.assertTrue(all(abs(x - y) < 1.5 for x, y in zip(a, b)), c)

    def test_what_does_not_fit_is_told_and_comes_whole(self):
        g, bad = FF.mix([("Jost", self.jost, 60), ("Kanit", self.kanit, 40)])
        self.assertIn("g", bad)                            # una con dos pisos y otra con uno
        self.assertTrue(all(bad.values()))
        self.assertEqual(g["g"], self.jost["g"])
        self.assertNotIn("H", bad)
        x = lambda s: FF._box(s["H"]["subs"])[2]  # noqa: E731
        self.assertTrue(min(x(self.jost), x(self.kanit)) <= x(g) <= max(x(self.jost), x(self.kanit)))
        for c, v in g.items():                             # ninguna letra mezclada se cruza ni sale con bultos
            if c not in bad and v["subs"]:
                self.assertLessEqual(FF.bends(v["subs"]), max(FF.bends(self.jost[c]["subs"]), FF.bends(self.kanit[c]["subs"])) + FF.MORE_BENDS + 1, c)

    def test_one_missing_letter(self):
        less = {c: v for c, v in self.kanit.items() if c != "ñ"}
        g, bad = FF.mix([("Jost", self.jost, 50), ("Kanit", less, 50)])
        self.assertIn("solo está en Jost", bad["ñ"])
        self.assertEqual(g["ñ"], self.jost["ñ"])


class Guardar(Base):
    def build(self, f, glyphs=None, **k):
        p = os.path.join(self.dir, FF.file_name(f["name"], f["style"]))
        return p, FF.build(f, glyphs, p, **k)

    def test_the_figures_are_the_ones_in_the_file(self):
        from fontTools.ttLib import TTFont
        f = FM.new([("palo", 50), ("cuadrada", 30), ("gorda", 20)], "Muelle")
        p, out = self.build(f)
        tt = TTFont(p)
        cmap = tt.getBestCmap()
        self.assertEqual(out["letters"], len(F.CHARS))
        self.assertEqual({chr(c) for c in cmap} - {" ", "\u00a0"}, set(F.CHARS))
        self.assertTrue(out["spanish"])
        rules = {(a, r.SecondGlyph, r.Value1.XAdvance) for lk in tt["GPOS"].table.LookupList.Lookup for st in lk.SubTable
                 for st in [getattr(st, "ExtSubTable", st)] if hasattr(st, "PairSet") for a, ps in zip(st.Coverage.glyphs, st.PairSet) for r in ps.PairValueRecord}
        for pair, v in FM.kern(f, None).items():
            self.assertIn((cmap[ord(pair[0])], cmap[ord(pair[1])], v), rules, pair)
        self.assertEqual(out["pairs"], len(FM.kern(f, None)))
        self.assertGreater(out["pairs"], 40)
        self.assertEqual(tt["name"].getDebugName(1), "Muelle")
        self.assertEqual(FF.info(p)["family"], "Muelle")
        self.assertFalse(os.path.exists(p + ".part"))

    def test_qt_writes_it_as_the_preview(self):
        f = FM.new([("palo", 100)], "Prueba Letra Vista")
        p, _out = self.build(f)
        fid = QFontDatabase.addApplicationFont(p)
        self.assertGreaterEqual(fid, 0)
        self.addCleanup(QFontDatabase.removeApplicationFont, fid)
        self.assertEqual(QFontDatabase.applicationFontFamilies(fid), ["Prueba Letra Vista"])
        q = QFont("Prueba Letra Vista")
        q.setPixelSize(500)
        q.setHintingPreference(QFont.PreferNoHinting)
        for t in ("nn", "AV", "Tomás", "Salida a las 10.00"):
            self.assertAlmostEqual(QFontMetricsF(q).horizontalAdvance(t), FM.line(f, None, t, 500)[1], delta=6 + len(t), msg=t)

    def test_from_an_ofl_comes_an_ofl_with_its_authors(self):
        from fontTools.ttLib import TTFont
        g = FF.read(JOST)
        f = {**FM.new(name="Marejada"), "base": {"kind": "fonts", "sig": "jost"}, "spec": dict(FM.FILE_SPEC)}
        i = FF.info(JOST)
        p, out = self.build(f, g, licence=FF.OFL, credits=[i])
        n = TTFont(p)["name"]
        self.assertIn("Open Font License", n.getDebugName(13))
        self.assertIn(i["copyright"][:30], n.getDebugName(0))
        self.assertIn("Jost", n.getDebugName(0))
        self.assertEqual(FF.info(p)["lic"], FF.OFL)         # y de ella se puede volver a partir
        self.assertEqual(out["letters"], sum(1 for c, v in g.items() if v["subs"]))
        back = FF.read(p)
        for c in "aHg":
            self.assertTrue(all(abs(x - y) <= 2 for x, y in zip(FF._box(back[c]["subs"]), FF._box(g[c]["subs"]))), c)

    def test_styles(self):
        from fontTools.ttLib import TTFont
        for st, (en, weight, it) in FF.STYLES.items():
            p, _o = self.build({**FM.new(name="Faro Prueba"), "style": st, "spec": {**F.BASE, "sl": 8.0 if it else 0.0}})
            tt = TTFont(p)
            self.assertEqual((tt["name"].getDebugName(2), tt["OS/2"].usWeightClass, bool(tt["OS/2"].fsSelection & 1)), (en, weight, it))

    def test_cancelling_leaves_the_old_one(self):
        f = FM.new(name="Lonja")
        p, _o = self.build(f)
        was = _read(p)
        with self.assertRaises(FF.FontError):
            FF.build(FM.with_spec(f, None, "w", 160.0), None, p, cancelled=lambda: True)
        self.assertEqual(was, _read(p))


if __name__ == "__main__":
    unittest.main()
