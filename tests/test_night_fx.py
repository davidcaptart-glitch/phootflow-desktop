"""night_fx (NIGHTLIFE N2): el grano común da exactamente lo mismo que los tres que había (Studio, B/N de Events y
Edits), el grano orgánico y la óptica/película hacen lo que dicen, y Studio no cambia sin tocar los ajustes nuevos.
Imágenes sintéticas."""
import math
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2  # noqa: E402
import numpy as np  # noqa: E402

import night_fx as NF  # noqa: E402


# --- los tres granos tal como estaban antes de N2 (referencia de identidad) -------------------------------------

def old_studio(y, amount, seed):
    h, w = y.shape[:2]
    rng = np.random.default_rng(seed)
    g = cv2.GaussianBlur(rng.standard_normal((h, w)).astype(np.float32), (0, 0), 0.7 * max(h, w) / 2048 + 0.3)
    g /= g.std() + 1e-6
    lum = 0.2126 * y[..., 0] + 0.7152 * y[..., 1] + 0.0722 * y[..., 2]
    return np.clip(y + (g * 0.04 * amount / 100.0 * (1 - np.abs(lum - 0.5) * 1.2))[..., None], 0, 1)


def old_bw(y, grain, grain_size, mid, seed):
    h, w = y.shape[:2]
    rng = np.random.default_rng(seed)
    g = rng.standard_normal((h, w)).astype(np.float32)
    g = cv2.GaussianBlur(g, (0, 0), (0.6 + 0.0002 * max(h, w)) * grain_size)
    g /= g.std() + 1e-6
    return y + g * grain * (0.35 + np.clip(mid, 0, 1))


def old_edits(img, amount, size, rough, color, seed):
    if amount <= 0:
        return img
    H, W = img.shape[:2]
    cell = max(0.4, float(size)) * max(H, W) / 3000.0
    gh, gw = max(2, int(round(H / cell))), max(2, int(round(W / cell)))
    rng = np.random.default_rng(int(seed))
    nc = 3 if color > 0 else 1
    n = rng.standard_normal((gh, gw, nc), dtype=np.float32)
    soft = 0.6 + (1 - float(rough) / 100.0) * 1.2
    n = cv2.GaussianBlur(n, (0, 0), soft).reshape(gh, gw, nc)
    n /= n.std() + 1e-6
    g = cv2.resize(n, (W, H), interpolation=cv2.INTER_CUBIC if cell > 1 else cv2.INTER_AREA).reshape(H, W, nc)
    if nc == 3:
        mono = g.mean(-1, keepdims=True)
        g = mono + (g - mono) * (float(color) / 100.0)
    y = (0.3 * img[..., 0] + 0.59 * img[..., 1] + 0.11 * img[..., 2])[..., None]
    w = 0.25 + 3.0 * y * (1 - y)
    return np.clip(img + float(amount) / 100.0 * 0.11 * g * w, 0, 1).astype(np.float32)


def photo(h=240, w=360, seed=3):
    """Escena nocturna sintética: fondo oscuro con degradado, una persona gris media y dos focos blancos."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    img = np.zeros((h, w, 3), np.float32)
    img[...] = (0.04 + 0.10 * xx / w)[..., None] * np.array([0.6, 0.4, 1.0], np.float32)
    cv2.ellipse(img, (w // 2, int(h * 0.62)), (w // 9, h // 3), 0, 0, 360, (0.45, 0.38, 0.34), -1)
    for cx in (w // 5, 4 * w // 5):
        cv2.circle(img, (cx, h // 5), max(3, h // 30), (1.0, 1.0, 1.0), -1)
    return np.clip(img + rng.normal(0, 0.003, img.shape).astype(np.float32), 0, 1)


class Identidad(unittest.TestCase):
    """Decisión 2 de la fase 0: un solo grano; con las claves antiguas el resultado es idéntico."""

    def test_studio(self):
        y = photo()
        for amt, seed in ((25, 0), (100, 7)):
            np.testing.assert_array_equal(NF.studio_classic(y, amt, seed), old_studio(y, amt, seed))

    def test_bw_de_events(self):
        y = photo()[..., 1].copy()
        mid = 1 - np.abs(y - 0.5) * 2
        for g, sz in ((0.010, 1.0), (0.020, 1.6)):
            np.testing.assert_array_equal(NF.bw_classic(y, g, sz, mid, 5), old_bw(y, g, sz, mid, 5))

    def test_edits(self):
        img = photo()
        for args in ((25, 1.0, 50, 0, 11), (60, 2.5, 10, 40, 3), (40, 0.5, 90, 100, 1)):
            np.testing.assert_array_equal(NF.cell_grain(img, *args), old_edits(img, *args))
        self.assertIs(NF.cell_grain(img, 0, 1, 50, 0, 1), img)

    def test_los_que_lo_usan(self):
        import edits_adjust as A
        import engine as E
        import studio_engine as SE
        img = photo()
        np.testing.assert_array_equal(A.grain(img, 30, 1.2, 40, 20, 4), old_edits(img, 30, 1.2, 40, 20, 4))
        s = SE.new_settings(grain=40)
        np.testing.assert_array_equal(SE.effects_stage(img, s, 9), old_studio(img, 40, 9))
        self.assertEqual(E.bw_editorial(img, 2, "Película clásica").shape, img.shape)

    def test_studio_sin_ajustes_nuevos_no_cambia(self):
        import studio_engine as SE
        lin = NF._lin(photo())
        s = SE.new_settings(grain=30, contrast=20)
        a = SE.render(lin, s, seed=1)
        for k in NF.FILM_KEYS:
            self.assertEqual(SE.DEFAULTS[k], 0)
        self.assertFalse(NF.is_active(s))
        old = {k: v for k, v in s.items() if k not in NF.DEFAULTS}   # un JSON guardado antes de N2
        np.testing.assert_array_equal(SE.render(lin, old, seed=1), a)


class Grano(unittest.TestCase):
    def test_respuesta(self):
        y = np.array([0.0, 0.5, 1.0], np.float32)
        np.testing.assert_allclose(NF.response(y, 0.7, 1.0, 0.35), [0.7, 1.0, 0.35], atol=1e-6)
        self.assertTrue((NF.response(np.linspace(0, 1, 50, dtype=np.float32), 0, 0, 1.5) >= 0).all())

    def test_mismo_aspecto_a_cualquier_tamano(self):
        def size_of(n):     # tamaño del grano: anchura de la autocorrelación en px relativos al lado
            a = n[..., 0]
            c = a[:, :-1].ravel() @ a[:, 1:].ravel() / (a.ravel() @ a.ravel())
            return c
        small = NF.cell_noise(300, 450, 1, 3.0)
        big = NF.cell_noise(1200, 1800, 1, 3.0)
        # cuatro veces más píxeles: el grano ocupa más píxeles, la correlación entre vecinos sube
        self.assertGreater(size_of(big), size_of(small))

    def test_organico(self):
        img = photo()
        out = NF.organic(img, 60, seed=2)
        self.assertEqual((out.shape, out.dtype), (img.shape, np.float32))
        self.assertTrue(0 <= out.min() and out.max() <= 1)
        np.testing.assert_array_equal(out, NF.organic(img, 60, seed=2))             # repetible por foto
        self.assertFalse(np.array_equal(out, NF.organic(img, 60, seed=3)))
        self.assertIs(NF.organic(img, 0), img)
        # sin grano de color, la diferencia es gris (igual en los tres canales)
        d = out - img
        inside = (out > 0.01).all(-1) & (out < 0.99).all(-1)
        self.assertLess(np.abs(d[..., 0] - d[..., 2])[inside].max(), 1e-5)
        c = NF.organic(img, 60, color=100, seed=2) - img
        self.assertGreater(np.abs(c[..., 0] - c[..., 2])[inside].mean(), 1e-3)

    def test_sombras_y_luces(self):
        flat = lambda v: np.full((200, 200, 3), v, np.float32)     # noqa: E731
        def amount(v, **kw):
            return float((NF.organic(flat(v), 80, seed=1, **kw) - v).std())
        self.assertGreater(amount(0.5), amount(0.9))                       # por defecto, menos en las luces
        self.assertLess(amount(0.08, shadows=0, mids=100, highlights=100), amount(0.08, shadows=150))
        self.assertLess(amount(0.5, mids=0, shadows=0, highlights=0), 1e-6)

    def test_mascara(self):
        img = np.full((120, 160, 3), 0.5, np.float32)
        m = np.zeros((120, 160), np.float32)
        m[:, 80:] = 1
        out = NF.organic(img, 80, seed=1, mask=m)
        self.assertEqual(float(np.abs(out[:, :80] - 0.5).max()), 0.0)
        self.assertGreater(float(np.abs(out[:, 80:] - 0.5).mean()), 1e-3)

    def test_racimos_no_cambian_la_fuerza(self):
        img = np.full((1500, 1500, 3), 0.5, np.float32)      # grano de 2 → un píxel por grano
        a = (NF.organic(img, 50, size=2, clump=0, seed=1) - 0.5).std()
        b = (NF.organic(img, 50, size=2, clump=100, seed=1) - 0.5).std()
        self.assertAlmostEqual(float(a), float(b), delta=float(a) * 0.25)


class Pelicula(unittest.TestCase):
    def test_aberracion(self):
        img = photo()
        out = NF.chroma_aberration(img, 100)
        h, w = img.shape[:2]
        c = (slice(h // 2 - 3, h // 2 + 3), slice(w // 2 - 3, w // 2 + 3))
        np.testing.assert_allclose(out[c], img[c], atol=2e-3)                 # el centro no se mueve
        np.testing.assert_array_equal(out[..., 1], img[..., 1])                # el verde es la referencia
        self.assertGreater(float(np.abs(out - img).max()), 0.05)               # en los focos de los lados, sí
        self.assertIs(NF.chroma_aberration(img, 0), img)

    def test_halation_rojizo_alrededor_de_las_luces(self):
        img = photo()
        out = NF.halation(img, 80)
        d = out - img
        h, w = img.shape[:2]
        ring = d[h // 5 + h // 18, w // 5]            # junto al foco, fuera de él
        self.assertGreater(ring[0], 0.02)
        self.assertGreater(ring[0], ring[2] * 2)       # rojo, no blanco ni azul
        far = d[h - 5, w // 2 + w // 4]
        self.assertLess(float(np.abs(far).max()), ring[0] / 4)

    def test_bloom_del_color_de_la_luz(self):
        img = np.zeros((200, 300, 3), np.float32)
        cv2.circle(img, (150, 100), 8, (1.0, 0.1, 0.9), -1)    # neón magenta
        img[..., :] = np.maximum(img, 0.02)
        out = NF.bloom(img, 80, threshold=0.5)
        d = out[100, 150 + 25] - img[100, 150 + 25]
        self.assertGreater(d[0], 0.005)
        self.assertGreater(d[0], d[1] * 2)              # magenta, no verde
        self.assertTrue((out >= img - 1e-6).all())      # trama: solo aclara

    def test_pelicula_caducada(self):
        img = photo()
        out = NF.film_age(img, 100, seed=4)
        self.assertGreater(float(out.min()), 0.05)                 # negros velados
        sat = lambda x: float((x.max(-1) - x.min(-1)).mean())      # noqa: E731
        self.assertLess(sat(out), sat(img) + 0.05)
        np.testing.assert_array_equal(out, NF.film_age(img, 100, seed=4))

    def test_etapa_de_studio(self):
        img = photo()
        s = dict(NF.DEFAULTS)
        self.assertIs(NF.film_stage(img, s), img)
        s.update(halation=40, bloom=30, chroma_ab=50, film_age=20)
        out = NF.film_stage(img, s, 3)
        self.assertEqual((out.shape, out.dtype), (img.shape, np.float32))
        self.assertGreater(float(np.abs(out - img).mean()), 0.005)

    def test_grande_sin_coste_de_resplandor(self):
        import time
        img = np.full((3000, 4500, 3), 0.2, np.float32)
        img[1000:1100, 1000:1100] = 1
        t = time.thread_time()                     # lo que gasta esto, no el reloj: con el PC cargado no vale
        NF.halation(img, 50)
        self.assertLess(time.thread_time() - t, 8.0)


class EnStudio(unittest.TestCase):
    def test_render_con_todo(self):
        import studio_engine as SE
        lin = NF._lin(photo())
        s = SE.new_settings(grain=50, grain_model="organic", grain_color=30, halation=50, bloom=40, chroma_ab=30,
                            film_age=30)
        out = SE.render(lin, s, seed=2)
        self.assertEqual(out.shape, lin.shape)
        self.assertFalse(np.array_equal(out, SE.render(lin, SE.new_settings(grain=50), seed=2)))
        # la IA no se repite al tocar el grano ni la película
        for k in ("grain_size", "halation", "bloom_radius", "glow_threshold", "chroma_ab", "film_age"):
            self.assertTrue(k.startswith(SE._AI_AFTER), k)

    def test_grano_por_mascara_de_studio(self):
        import studio_engine as SE
        img = np.full((600, 900, 3), 0.5, np.float32)
        s = SE.new_settings(grain=80, grain_model="organic",
                            masks=[{"name": "izq", "parts": [{"type": "linear", "params": {"x0": 0.4, "y0": 0.5,
                                                                         "x1": 0.6, "y1": 0.5}}]}],
                            grain_mask=0)
        out = SE.effects_stage(img, s, 1)
        self.assertLess(float(np.abs(out[:, -10:] - 0.5).mean()), float(np.abs(out[:, :10] - 0.5).mean()))


def person(shape=(240, 360)):
    a = np.zeros(shape, np.float32)
    h, w = shape
    cv2.ellipse(a, (w // 2, int(h * 0.62)), (w // 9, h // 3), 0, 0, 360, 1.0, -1)
    return a


class Flash(unittest.TestCase):
    """N3: flash simulado sobre el lineal, con la máscara del sujeto y su profundidad."""

    def setUp(self):
        self.img = np.clip(photo() + 0.08, 0, 1)        # pared algo clara: se ve la sombra
        self.lin = NF._lin(self.img)
        self.a = person()
        h, w = self.a.shape
        self.sub = (slice(int(h * 0.55), int(h * 0.7)), slice(w // 2 - 8, w // 2 + 8))
        self.bg = (slice(5, 30), slice(5, 40))

    def test_cada_modo_aclara_el_sujeto_y_no_el_fondo(self):
        for mode in NF.FLASH_MODES:
            if mode == "none":
                continue
            out = NF.flash(self.lin, mode, 80, alpha=self.a)
            self.assertEqual((out.shape, out.dtype), (self.lin.shape, np.float32))
            gain_sub = NF.luma(out[self.sub]).mean() / NF.luma(self.lin[self.sub]).mean()
            gain_bg = NF.luma(out[self.bg]).mean() / NF.luma(self.lin[self.bg]).mean()
            self.assertGreater(gain_sub, 1.2, mode)
            if mode != "bounce":                        # el rebotado ilumina toda la sala: el fondo también
                self.assertLess(gain_bg, gain_sub * 0.8, mode)
        self.assertIs(NF.flash(self.lin, "none", 80, alpha=self.a), self.lin)
        self.assertIs(NF.flash(self.lin, "direct", 0, alpha=self.a), self.lin)

    def test_caida_y_sobreflash(self):
        bg = lambda o: float(NF.luma(o[self.bg]).mean())      # noqa: E731
        poca = NF.flash(self.lin, "direct", 80, falloff=0, alpha=self.a)
        mucha = NF.flash(self.lin, "direct", 80, falloff=100, alpha=self.a)
        self.assertLess(bg(mucha), bg(poca))
        over = NF.flash(self.lin, "overflash", 80, alpha=self.a)
        direct = NF.flash(self.lin, "direct", 80, alpha=self.a)
        self.assertGreater(float(over[self.sub].mean()), float(direct[self.sub].mean()) * 1.4)

    def test_sombra_detras_del_sujeto(self):
        a = self.a
        light, sh = NF.flash_light(a, "direct", shadow=100)
        self.assertGreater(float(sh.max()), 0.3)
        self.assertLess(float((sh * a).max()), 1e-3)               # nunca sobre el propio sujeto
        _, none = NF.flash_light(a, "bounce", shadow=100)
        self.assertEqual(float(none.max()), 0.0)                   # rebotado: sin sombra dura
        _, off = NF.flash_light(a, "direct", shadow=0)
        self.assertEqual(float(off.max()), 0.0)

    def test_lateral_ilumina_un_lado(self):
        light, _ = NF.flash_light(self.a, "side", angle=0)          # luz desde la derecha
        h, w = self.a.shape
        y = int(h * 0.62)
        self.assertGreater(light[y, w // 2 + w // 14], light[y, w // 2 - w // 14])

    def test_color_del_flash(self):
        cold = NF.flash(self.lin, "direct", 80, temp=-100, alpha=self.a)[self.sub].mean((0, 1))
        warm = NF.flash(self.lin, "direct", 80, temp=100, alpha=self.a)[self.sub].mean((0, 1))
        self.assertGreater(warm[0] / warm[2], cold[0] / cold[2])

    def test_los_focos_siguen_encendidos(self):
        out = NF.flash(self.lin, "compact", 100, alpha=self.a)
        h, w = self.a.shape
        lamp = (h // 5, w // 5)
        self.assertGreater(float(out[lamp].min()), 0.9)

    def test_sin_mascara_no_falla(self):
        out = NF.flash(self.lin, "direct", 60)
        self.assertEqual(out.shape, self.lin.shape)
        self.assertTrue(np.isfinite(out).all())


class RecuperarLuces(unittest.TestCase):
    def test_solo_el_sujeto_y_no_los_focos(self):
        img = np.full((240, 360, 3), 0.03, np.float32)
        a = person()
        img[a > 0.5] = (2.2, 1.6, 1.3)                    # cara quemada por el flash (lineal > 1)
        cv2.circle(img, (60, 40), 6, (3.0, 3.0, 3.0), -1)  # foco pequeño fuera del sujeto
        out = NF.recover_highlights(img, 100, alpha=a)
        self.assertLess(float(out[150, 180].max()), 1.0)               # el sujeto vuelve a tener detalle
        r, g, b = out[150, 180]
        self.assertGreater(r / b, 1.3)                                  # conserva el color (no se agrisa)
        np.testing.assert_allclose(out[40, 60], img[40, 60], rtol=0.05)  # el foco no se toca
        self.assertIs(NF.recover_highlights(img, 0, alpha=a), img)


class Texturas(unittest.TestCase):
    def test_las_ocho(self):
        img = photo()
        kinds = [k for k in NF.TEXTURES if k != "none"]
        self.assertEqual(len(kinds), 8)
        for k in kinds:
            out = NF.film_texture(img, k, 70, seed=3)
            self.assertEqual((out.shape, out.dtype), (img.shape, np.float32), k)
            self.assertTrue(0 <= out.min() and out.max() <= 1, k)
            self.assertGreater(float(np.abs(out - img).mean()), 1e-3, k)
            np.testing.assert_array_equal(out, NF.film_texture(img, k, 70, seed=3))   # repetible por foto
        self.assertIs(NF.film_texture(img, "none", 70), img)
        self.assertIs(NF.film_texture(img, "dust", 0), img)

    def test_mas_intensidad_mas_cambio(self):
        img = photo()
        for k in ("light_leak", "vhs", "photocopy"):
            lo = float(np.abs(NF.film_texture(img, k, 20, 1) - img).mean())
            hi = float(np.abs(NF.film_texture(img, k, 90, 1) - img).mean())
            self.assertGreater(hi, lo, k)


class Looks(unittest.TestCase):
    def test_cuantos_y_claves_de_studio(self):
        import night_looks as NL
        import studio_engine as SE
        self.assertEqual((len(NL.COLORS), len(NL.PRESETS)), (12, 15))
        for name, p in NL.PRESETS.items():
            self.assertTrue(set(p) <= set(SE.DEFAULTS), name)
            for k in ("exposure", "crop", "angle", "rating", "masks"):
                self.assertNotIn(k, p, name)                        # nunca toca la foto en sí

    def test_combinables_por_grupos(self):
        import night_looks as NL
        import studio_engine as SE
        s = SE.new_settings(exposure=0.7, rating=4)
        s = NL.apply(s, NL.preset("Flash directo de club"))
        s = NL.apply(s, NL.color_look("Ultravioleta"))
        self.assertEqual((s["flash_mode"], s["flash"]), ("direct", 70))   # el color no quita el flash
        self.assertEqual(s["grade_sh_hue"], 265)
        self.assertEqual(s["saturation"], 0)            # el «Flash blanco frío» anterior no deja restos
        self.assertEqual((s["exposure"], s["rating"]), (0.7, 4))
        s = NL.apply(s, NL.preset("Neón y bloom"))       # sin flash en su receta: lo conserva
        self.assertEqual(s["flash_mode"], "direct")
        with self.assertRaises(KeyError):
            NL.group_values("color", flash=10)
        self.assertEqual(NL.groups_of(NL.preset("Snapshot desechable")), ["flash", "tone", "grain", "film", "texture"])

    def test_cada_preset_se_revela(self):
        import night_looks as NL
        import studio_engine as SE
        lin = NF._lin(photo(120, 180))
        base = SE.render(lin, SE.new_settings(), seed=1)
        for name in NL.PRESETS:
            out = SE.render(lin, NL.apply(SE.new_settings(), NL.preset(name)), seed=1, key="t")
            self.assertEqual(out.shape, base.shape, name)
            self.assertGreater(float(np.abs(out - base).mean()), 0.005, name)


class VistaDeStudio(unittest.TestCase):
    """La sección «Grano y película» de Studio guarda los ajustes de la foto."""

    def test_seccion(self):
        import shutil
        import tempfile
        import time
        import tests._qt_env  # noqa: E402,F401  (offscreen + fuentes de Windows)
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        import studio
        tmp = tempfile.mkdtemp()
        try:
            photos = os.path.join(tmp, "fotos")
            os.makedirs(photos)
            cv2.imwrite(os.path.join(photos, "noche.jpg"), (photo() * 255).astype(np.uint8))
            v = studio.StudioView(os.path.join(tmp, "cfg"))
            v.open_folder(photos)
            t0 = time.time()
            while v.cur is None and time.time() - t0 < 30:
                app.processEvents()
                time.sleep(0.01)
            self.assertIsNotNone(v.cur)
            self.assertFalse(v.rows["grain_size"].isEnabled())                # clásico: sin ajustes del orgánico
            self.assertEqual(v.grain_mask.currentText(), "Toda la foto")
            v.grain_model.setCurrentIndex(v.grain_model.findData("organic"))
            v.grain_model.activated.emit(v.grain_model.currentIndex())
            self.assertEqual(v.cur.settings["grain_model"], "organic")
            self.assertTrue(v.rows["grain_size"].isEnabled())
            v._set("halation", 40.0, True)
            self.assertEqual(v.cur.settings["halation"], 40.0)
            self.assertFalse(v.rows["flash"].isEnabled())                      # sin flash simulado
            v.flash_mode.setCurrentIndex(v.flash_mode.findData("direct"))
            v.flash_mode.activated.emit(v.flash_mode.currentIndex())
            self.assertEqual(v.cur.settings["flash_mode"], "direct")
            self.assertTrue(v.rows["flash"].isEnabled())
            v.preset_search.setCurrentIndex(3)                                  # Noche
            names = [v.preset_list.item(i).text().strip() for i in range(v.preset_list.count())]
            self.assertIn("NOCHE", names)
            self.assertIn("Flash directo de club", names)
            self.assertIn("Ultravioleta", names)
            v.close()
            v.deleteLater()
            QApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
