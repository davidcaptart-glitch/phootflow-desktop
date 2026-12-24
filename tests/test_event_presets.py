"""Biblioteca de presets de eventos (event_presets, D-391): sin ventana, con imágenes sintéticas."""
import datetime as dt
import json
import os
import shutil
import tempfile
import unittest

import cv2
import numpy as np

import engine as E
import event_presets as EP
import luts as L
import studio_engine as SE

XMP = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF><rdf:Description crs:ProcessVersion="15.4" {}>'
       '<crs:Name><rdf:Alt><rdf:li xml:lang="x-default">{}</rdf:li></rdf:Alt></crs:Name></rdf:Description></rdf:RDF></x:xmpmeta>')


def picture(w=360, h=240):
    rng = np.random.default_rng(3)
    y = cv2.resize(rng.random((8, 12, 3), np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    return np.clip(y * 0.8 + 0.1, 0, 1).astype(np.float32)


def photo(name, when=None, **kw):
    p = E.Photo(path=os.path.join("x", name + ".jpg"))
    p.name, p.when, p.thumb, p.keep = name, when, b"x", True
    for k, v in kw.items():
        setattr(p, k, v)
    return p


class Base(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        self.lib = EP.Library(self.cfg)

    def file(self, name, text):
        p = os.path.join(self.cfg, "fuera", name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def cube(self, name="Azul.cube", gain=(0.5, 0.5, 1)):
        rows = [f"{r * gain[0]} {g * gain[1]} {b * gain[2]}" for b in (0, 1) for g in (0, 1) for r in (0, 1)]
        return self.file(name, "LUT_3D_SIZE 2\n" + "\n".join(rows))


class Aplicar(Base):
    def spec(self, **s):
        return {"k": "studio", "s": s}

    def test_igual_que_studio(self):
        y = picture()
        for s in (dict(contrast=25, saturation=-20, grade_sh_hue=220, grade_sh_sat=20, cal_red_hue=20),
                  dict(highlights=-50, shadows=40, whites=10, blacks=-10), dict(clarity=30, vignette=-30, dehaze=15),
                  dict(curve_pts=[[0, 0.05], [0.5, 0.55], [1, 0.95]], hsl_orange_s=-15)):
            ref = SE.render(SE._lin(y), dict(SE.DEFAULTS, sharpen=0, nr_color=0, nr_luma=0, **s), display=True, crop=False)
            out = EP.apply_spec(y, self.spec(**s))
            self.assertLess(float(np.abs(out - ref).mean()), 0.008, s)

    def test_intensidad(self):
        y = picture()
        look = EP.make_look("studio:x", self.spec(contrast=60, saturation=-40))
        full, half = E.apply_look(y, look), E.apply_look(y, EP.with_pct(look, 50))
        np.testing.assert_allclose(half, (y + full) / 2, atol=1e-4)
        self.assertIs(E.apply_look(y, EP.with_pct(look, 0)), y)
        self.assertEqual(EP.label(EP.with_pct(look, 80)).split(" · ")[1], "80 %")

    def test_no_cambia_la_luz_de_events(self):
        s, _ = EP.split({"exposure": 1.0, "wb_k": 4000, "sharpen": 90, "nr_luma": 50, "persp_v": 20, "lens_vig": 30,
                         "crop": [0, 0, .5, .5], "angle": 3, "rating": 5, "contrast": 20})
        self.assertEqual(s, {"contrast": 20})
        self.assertEqual(EP.split({"exposure": 1.0}, light=True)[0], {"exposure": 1.0})

    def test_una_zona_es_la_de_la_foto_entera(self):
        """El zoom al 100 % enseña lo que se exporta: la viñeta no se centra en el trozo."""
        y = picture(800, 600)
        spec = self.spec(vignette=-60, contrast=20)
        part = y[300:500, 500:760]
        zone = EP.zone_of(part, y)
        self.assertEqual(zone, (500, 300, 800, 600))
        np.testing.assert_allclose(EP.apply_spec(part, spec, 100, zone), EP.apply_spec(y, spec)[300:500, 500:760], atol=2e-3)
        self.assertIsNone(EP.zone_of(part.copy(), y))

    def test_foto_grande_como_la_pequena(self):
        y = picture(2600, 1800)                        # por encima de GAIN_PX y de la tabla densa
        spec = self.spec(shadows=50, highlights=-40, contrast=10)
        big = cv2.resize(EP.apply_spec(y, spec), (520, 360), interpolation=cv2.INTER_AREA)
        small = EP.apply_spec(cv2.resize(y, (520, 360), interpolation=cv2.INTER_AREA), spec)
        self.assertLess(float(np.abs(big - small).mean()), 0.01)

    def test_blanco_y_negro(self):
        look = self.lib.get("bw:Editorial").look()
        self.assertTrue(EP.look_is_mono(look))
        self.assertFalse(EP.look_is_mono(EP.with_pct(look, 50)))
        out = E.apply_look(picture(), look)
        self.assertLess(float(np.ptp(out, axis=-1).max()), 0.01)

    def test_uno_perdido_no_cambia_nada(self):
        y = picture()
        self.assertIs(E.apply_look(y, "preset:studio:Nada#0000@80"), y)
        self.assertEqual(EP.label("preset:studio:Nada#0000@80"), "Nada · 80 %")

    def test_todos_los_de_serie_se_aplican(self):
        y = picture(90, 60)
        for p in self.lib.all():
            out = EP.apply_spec(y, p.spec)
            self.assertEqual((out.shape, out.dtype), (y.shape, np.float32), p.id)
            self.assertTrue(np.isfinite(out).all(), p.id)
            if p.mono:
                self.assertIn("bn", p.events, p.id)


class Sesion(Base):
    def test_se_guarda_con_la_sesion(self):
        """La sesión sale igual aunque el preset se cambie o se borre."""
        pid = self.lib.create("Mío", {"contrast": 40, "temp": 30})
        self.assertEqual(self.lib.get(pid).spec["s"], {"contrast": 40})
        look = self.lib.get(pid).look(70)
        a = photo("a", look=look)
        work = os.path.join(self.cfg, "work")
        E.save_review([a], work)
        before = E.apply_look(picture(), look)
        self.lib.delete(pid)
        EP._SPECS.clear()
        b = photo("a")
        E.load_review([b], work)
        self.assertEqual(b.look, look)
        np.testing.assert_array_equal(E.apply_look(picture(), b.look), before)

    def test_el_de_la_sesion_va_con_sus_ajustes(self):
        import session_presets as SP
        look = EP.make_look("studio:x", {"k": "studio", "s": {"contrast": 33}, "name": "x"})
        work = os.path.join(self.cfg, "work")
        SP.save_for_session(work, {"look": look})
        EP._SPECS.clear()
        self.assertEqual(SP.load_for_session(work)["look"], look)
        self.assertEqual(EP.name_of(look), "x")

    def test_un_cube_viaja_con_la_sesion(self):
        src = self.cube()
        pid = self.lib.bring([EP.inspect(src)])[0]
        look = self.lib.get(pid).look()
        work = os.path.join(self.cfg, "work")
        EP.remember(work, [look])
        os.remove(self.lib.get(pid).spec["path"])
        L._CACHE.clear()
        EP._SPECS.clear()
        EP._COPIES.clear()
        EP.attach(work)
        out = E.apply_look(np.full((4, 4, 3), 0.8, np.float32), look)
        np.testing.assert_allclose(out[0, 0], (0.4, 0.4, 0.8), atol=1e-3)

    def test_exportar_bn_a_su_carpeta(self):
        src = os.path.join(self.cfg, "foto.jpg")
        cv2.imwrite(src, (picture() * 255).astype(np.uint8))
        ph = photo("foto", look=self.lib.get("bw:Editorial").look())
        ph.path, ph.crops, ph.best = src, {"Original": (0.0, 0.0, 1.0, 1.0)}, "Original"
        out = os.path.join(self.cfg, "sale")
        E.export(ph, E.Settings(bw=True, sizes=["max"]), out)
        self.assertEqual(os.listdir(os.path.join(out, "Entrega")), ["Blanco y negro"])


class Biblioteca(Base):
    def test_por_evento(self):
        for e in EP.EVENTS:
            self.assertGreaterEqual(len(self.lib.by_event(e)), 3, e)
        ids = [p.id for p in self.lib.all()]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(EP.event_of_style("Discoteca / noche"), "discoteca")
        # ningún nombre de marca entre los que trae PhootFlow
        marks = ("kodak", "fuji", "agfa", "ilford", "portra", "velvia")
        self.assertFalse([p.name for p in self.lib.all() if any(m in p.name.lower() for m in marks)])

    def test_favoritos_y_recientes(self):
        self.lib.set_favorite("look:Dorado", True)
        self.lib.note_used("look:Cálido")
        self.lib.note_used("look:Mate")
        self.lib.note_used("look:Cálido")
        again = EP.Library(self.cfg)
        self.assertEqual([p.name for p in again.favorites()], ["Dorado"])
        self.assertEqual([p.name for p in again.recents()], ["Cálido", "Mate"])
        self.assertEqual([p.name for p in again.for_session("boda", 3)], ["Dorado", "Cálido", "Mate"])
        again.set_favorite("look:Dorado", False)
        self.assertEqual(again.counts()["favorites"], 0)

    def test_buscar_sin_tildes(self):
        self.assertIn("Cálido", [p.name for p in self.lib.search("calido boda")])
        self.assertEqual(self.lib.search("zzz"), [])

    def test_los_mios(self):
        pid = self.lib.create("Uno", {"contrast": 10}, ["boda"])
        self.lib.set_favorite(pid, True)
        new = self.lib.rename(pid, "Dos")
        self.assertEqual([p.id for p in self.lib.favorites()], [new])
        self.assertEqual(self.lib.get(new).events, ("boda",))
        copy = self.lib.duplicate(new)
        self.assertEqual(self.lib.get(copy).spec, self.lib.get(new).spec)
        self.assertEqual(self.lib.get(copy).name, "Dos (copia)")
        dest = os.path.join(self.cfg, "sale.json")
        self.lib.export(new, dest)
        with open(dest, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["contrast"], 10)
        self.lib.delete(new)
        self.assertEqual([p.id for p in self.lib.mine()], [copy])
        self.assertEqual(self.lib.favorites(), [])
        with self.assertRaises(ValueError):
            self.lib.delete("look:Dorado")

    def test_ajustes_de_sesion_y_lote(self):
        import session_presets as SP
        SP.save_preset(self.cfg, "Bodas 24", {"style": "Boda", "lut": "", "quality": 95})
        EP._write(os.path.join(self.cfg, EP.SUBDIR, "candidatos.json"), {"presets": [
            {"nombre": "Seda", "tipo": "Boda", "estilo": {"contrast": 5, "exposure": 1}},
            {"nombre": "Tinta", "tipo": "Blanco y negro", "blanco_y_negro": True, "estilo": {"hsl_red_l": 30}}, "x"]})
        self.lib.reload()
        s = self.lib.get("session:Bodas 24")
        self.assertIsNone(s.spec)
        with self.assertRaises(ValueError):
            s.look()
        seda, tinta = self.lib.get("pack:candidatos/Seda"), self.lib.get("pack:candidatos/Tinta")
        self.assertEqual((seda.events, seda.spec["s"], seda.mine), (("boda",), {"contrast": 5}, False))
        self.assertTrue(tinta.mono)


class Traer(Base):
    def test_que_falta_en_cada_uno(self):
        full = EP.inspect(self.file("a.xmp", XMP.format('crs:Contrast2012="+20" crs:Exposure2012="+0.50"', "Seda")))
        part = EP.inspect(self.file("b.xmp", XMP.format('crs:Contrast2012="+20" crs:GrainAmount="20" crs:GrainSize="50"',
                                                        "Grano")))
        cube, bad = EP.inspect(self.cube()), EP.inspect(self.file("roto.xmp", "\x00nada"))
        self.assertEqual([i.state for i in (full, part, cube, bad)], ["full", "partial", "color", "bad"])
        self.assertEqual((full.name, full.own_light, part.missing), ("Seda", True, ("el tamaño del grano",)))
        self.assertTrue(bad.why)
        ids = self.lib.bring([full, part, cube, bad], ["boda"], "Bodas de Ana")
        self.assertEqual(len(ids), 3)
        got = self.lib.get(ids[0])
        self.assertEqual((got.spec["s"], got.events, got.folder, got.origin),
                         ({"contrast": 20.0}, ("boda",), "Bodas de Ana", "Traído de Lightroom"))
        self.assertEqual(self.lib.get(ids[1]).missing, ("el tamaño del grano",))
        self.assertEqual(self.lib.get(self.lib.bring([full], strip_light=False)[0]).spec["s"]["exposure"], 0.5)
        self.assertEqual(len([p for p in self.lib.mine() if p.name.startswith("Seda")]), 2)     # nunca pisa

    def test_archivos_raros(self):
        for name, text in (("a.json", "[1]"), ("b.json", "{"), ("c.cube", "hola"), ("d.txt", "x"),
                           ("e.xmp", XMP.format('crs:Exposure2012="+1"', "Solo luz"))):
            i = EP.inspect(self.file(name, text))
            self.assertEqual(i.state, "bad", name)
        self.assertEqual(EP.inspect("no existe.xmp").state, "bad")

    def test_una_carpeta(self):
        self.file("dentro/a.xmp", "x")
        self.file("dentro/otra/b.cube", "x")
        self.file("dentro/c.txt", "x")
        got = EP.expand([os.path.join(self.cfg, "fuera", "dentro")])
        self.assertEqual([os.path.basename(p) for p in got], ["a.xmp", "b.cube"])


class Poner(Base):
    def setUp(self):
        super().setUp()
        t = dt.datetime(2026, 6, 6, 18)
        self.ph = [photo(f"f{i}", t + dt.timedelta(minutes=i if i < 5 else 120 + i), lum_med=i / 10) for i in range(10)]
        self.studio = lambda p: p is self.ph[9]
        self.a, self.b = self.lib.get("look:Dorado").look(80), self.lib.get("look:Mate").look()

    def test_toda_la_sesion_y_deshacer(self):
        self.ph[2].look = self.b
        pl = EP.plan(self.ph, self.a, retouched=self.studio)
        self.assertEqual((len(pl.targets), len(pl.studio)), (9, 1))
        self.assertEqual(EP.put(pl, "Natural"), self.a)
        self.assertEqual({p.look for p in self.ph}, {""})
        self.assertEqual(EP.undo(pl, self.ph), "Natural")
        self.assertEqual(self.ph[2].look, self.b)

    def test_una_parte_y_dejar_los_que_ya_tienen(self):
        self.ph[0].look = self.b
        parts = EP.parts(self.ph)
        self.assertEqual([len(p["photos"]) for p in parts], [5, 5])
        pl = EP.plan(self.ph, self.a, parts[0]["photos"], replace=False, retouched=self.studio)
        self.assertEqual((len(pl.targets), len(pl.kept)), (4, 1))
        self.assertEqual(EP.put(pl, "Natural"), "Natural")
        self.assertEqual((self.ph[0].look, self.ph[1].look, self.ph[6].look), (self.b, self.a, ""))
        self.assertEqual(dict(EP.usage(self.ph, "Natural", self.studio)), {"Dorado": 4, "Mate": 1, "Natural": 4, "Studio": 1})

    def test_quitar_el_de_una_parte(self):
        """Si la sesión lleva uno, «Natural» en unas fotos se queda en Natural."""
        pl = EP.plan(self.ph, "Natural", self.ph[:2])
        EP.put(pl, self.a)
        self.assertEqual([p.look for p in self.ph[:3]], ["Natural", "Natural", ""])

    def test_tres_fotos_de_prueba(self):
        self.ph[4].face_boxes = [(0.2, 0.2, 0.5, 0.6, 0)]
        got = EP.samples(self.ph)
        self.assertEqual([p.name for p in got], ["f9", "f0", "f4"])
        self.assertEqual(EP.samples([]), [])


if __name__ == "__main__":
    unittest.main()
