"""«Equipo de la temporada»: una serie de carteles, uno por equipo. Sin fotos reales ni nombres."""
import os
import tempfile
import unittest

import numpy as np

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication

import team_series as TS


def _cut(path, n=6, w=900, h=520):
    from PIL import Image
    a = np.zeros((h, w, 4), np.uint8)
    for k in range(n):
        a[40:500, 30 + k * (w - 60) // n:30 + k * (w - 60) // n + 80] = (200, 160, 40, 255)
    Image.fromarray(a, "RGBA").save(path)
    return path


class TestTeamSeries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_words(self):
        self.assertEqual(TS.split_word("Benjamín"), "BENJAMÍN")
        self.assertEqual(TS.split_word("Infantil femenino"), "INFANTIL\nFEMENINO")
        self.assertEqual(TS.safe_name('Sénior A: "1"'), "Sénior A 1")

    def test_series(self):
        import graphics_engine as G
        cfg = tempfile.mkdtemp()
        s = TS.new()
        a = TS.add_team(s, _cut(os.path.join(cfg, "a.png"), 6), "", "DSC0001.ARW")
        b = TS.add_team(s, _cut(os.path.join(cfg, "b.png"), 12, 1400), "Infantil femenino")
        self.assertEqual(TS.label(s, a), "EQUIPO 1")                  # sin categoría: nunca se adivina
        TS.update_all(s, cfg)
        da, db = G.load(a["design"]), G.load(b["design"])
        role = lambda d, r: next(e for e in d["elements"] if (e.get("champ") or {}).get("role") == r)
        self.assertEqual(role(da, "year")["text"], "26/27")
        for d in (da, db):                                            # las letras, a lo ancho sin salirse (con
            x0, y0, x1, y1 = TS._glyphs(role(d, "word"))              # su anchura máxima, D-426)
            self.assertGreater(x1 - x0, d["w"] * 0.4)
            self.assertGreaterEqual(x0, 0)
            self.assertLessEqual(x1, d["w"] + 1)
            top = role(d, "team")["y"]                                # las cabezas tapan la palabra hasta media altura
            self.assertTrue(y0 < top < y1, (y0, top, y1))
        self.assertEqual(role(db, "word")["text"], "INFANTIL\nFEMENINO")
        self.assertEqual(role(da, "sub")["text"], "")
        c = TS.add_team(s, _cut(os.path.join(cfg, "c.png"), 8), "Benjamín", sub="mixto")
        TS.update_all(s, cfg)
        dc = G.load(c["design"])
        sx0, sy0, sx1, sy1 = TS._glyphs(role(dc, "sub"))
        wx0, wy0, wx1, wy1 = TS._glyphs(role(dc, "word"))
        self.assertGreater(sy0, wy1)                                  # vertical (D-426): la línea aparte, justo
        #                                                               debajo de la palabra y sin tocarla
        self.assertLess(sy1 - sy0, (wy1 - wy0) * 0.5)                 # y más pequeña
        self.assertGreaterEqual(wy0, 0)                               # los acentos no se cortan
        fa, fb = (role(d, "team")["y"] + role(d, "team")["h"] for d in (da, db))
        self.assertLessEqual(fb, fa + 1)                              # vertical (D-426): el equipo más bajo, más
        self.assertLess(fa, da["h"])                                  # arriba, sin salirse
        # retocar uno suelto: lo añadido a mano se queda al cambiar lo común
        extra = G.text_el(da, "Gracias", "body")
        extra["champ"] = None
        da["elements"].append(extra)
        G.save(da, G.designs_dir(cfg))
        s["season"] = "27/28"
        TS.update_all(s, cfg)
        da = G.load(a["design"])
        self.assertEqual(role(da, "year")["text"], "27/28")
        self.assertTrue(any(e.get("text") == "Gracias" for e in da["elements"]))
        out = TS.export_all(s, cfg, os.path.join(cfg, "salida"))
        self.assertEqual([os.path.basename(p) for p in out], ["EQUIPO 1.jpg", "Infantil femenino.jpg", "Benjamín mixto.jpg"])

    def test_wide_4_3(self):
        """Apaisado: la palabra entre escudo y etiqueta, las cabezas en su tercio de abajo, el mismo tope de cabezas
        para equipos distintos, fondo propio y aviso si es pequeño."""
        from PIL import Image
        cfg = tempfile.mkdtemp()
        bgp = os.path.join(cfg, "fondo.png")
        Image.fromarray(np.full((300, 400, 3), 40, np.uint8)).save(bgp)
        s = TS.new()
        s.update(size="screen", bg_image=bgp)
        TS.add_team(s, _cut(os.path.join(cfg, "a.png")), "Benjamín", sub="mixto")
        TS.add_team(s, _cut(os.path.join(cfg, "b.png"), n=3, w=500, h=520), "Alevín")
        TS.update_all(s, cfg)
        heads = []
        for it in s["items"]:
            import graphics_engine as G
            d = G.load(it["design"])
            W, H = d["w"], d["h"]
            self.assertAlmostEqual(W / H, 4 / 3, 2)
            by = {(e.get("champ") or {}).get("role"): e for e in d["elements"]}
            gx0, gy0, gx1, gy1 = TS._glyphs(by["word"])
            cr, tg, tm = by["crest"], by["tag"], by["team"]
            from PySide6.QtCore import QRectF
            path = G.text_outline(by["word"])
            for e in (cr, tg):                                                             # las letras (y acentos)
                self.assertFalse(path.intersects(QRectF(e["x"] - by["word"]["x"], e["y"] - by["word"]["y"],
                                                        e["w"], e["h"])), e["name"])   # no tocan escudo ni etiqueta
            probe = dict(by["word"], text="H")
            probe["h"] = G.text_height(probe)
            heads.append(round(TS._glyphs(probe)[1] / H, 3))                              # la H, a la misma altura
            self.assertAlmostEqual(tm["x"] + tm["w"] / 2, W / 2, 0)                       # centrado
            self.assertTrue(abs(tm["h"] / H - TS.WIDE_TEAM_H) < 0.01 or abs(tm["w"] / W - TS.WIDE_TEAM_W) < 0.01)
            self.assertFalse(by["word"].get("stroke_w") or by["word"].get("outline_w"))  # sin borde: neblina
            self.assertEqual(by["word"]["tfx"]["type"], "mist")
            self.assertGreater(by["word"]["tfx"]["blur"], 5)
            self.assertEqual((by["word"]["grad"]["c1"], by["word"]["grad"]["c2"]), ("#F7F7F7", "#B3B3B3"))
            self.assertAlmostEqual((tm["y"] + tm["h"]) / H, TS.WIDE_FEET, 2)               # pies en el suelo
            self.assertFalse(by["bg"]["champ"]["painted"])
            roles = [(e.get("champ") or {}).get("role") for e in d["elements"]]
            self.assertLess(roles.index("shadow"), roles.index("team"))
            rules = [e for e in d["elements"] if (e.get("champ") or {}).get("role") == "rule"]
            self.assertEqual([r["hidden"] for r in rules], [not it["sub"]] * 2)
        self.assertEqual(heads[0], heads[1])
        self.assertAlmostEqual(heads[0], TS.WIDE_WORD_TOP, 2)
        self.assertIn("se amplía", TS.bg_warning(bgp, "wide"))
        self.assertEqual(TS.bg_warning(bgp, "nada") != "", True)

    def test_row_letter_width_and_team_shift_survive_update(self):
        import graphics_engine as G
        cfg = tempfile.mkdtemp()
        s = TS.new()
        s["size"] = "screen"
        a = TS.add_team(s, _cut(os.path.join(cfg, "a.png")), "Alevín")
        b = TS.add_team(s, _cut(os.path.join(cfg, "b.png")), "Alevín")
        b.update(letter_w=1.78, team_dx=-0.037)
        for _ in range(2):                                           # «Poner al día» dos veces: se conserva
            TS.update_all(s, cfg)
            da, db = G.load(a["design"]), G.load(b["design"])
            ra = {(e.get("champ") or {}).get("role"): e for e in da["elements"]}
            rb = {(e.get("champ") or {}).get("role"): e for e in db["elements"]}
            self.assertNotIn("stretch", ra["word"])
            self.assertEqual(rb["word"]["stretch"], 178.0)
            self.assertAlmostEqual(rb["team"]["x"] - ra["team"]["x"], -0.037 * db["w"], 1)
            sa = next(e for e in da["elements"] if (e.get("champ") or {}).get("role") == "shadow")
            sb = next(e for e in db["elements"] if (e.get("champ") or {}).get("role") == "shadow")
            self.assertAlmostEqual(sb["x"] - sa["x"], -0.037 * db["w"], 1)    # la sombra va con él

    def test_update_never_overwrites_hand_work(self):
        """Lo hecho a mano —la máscara del pincel, el sitio del equipo, el texto, el escudo movido— no se pisa al
        poner al día la serie; lo que no se tocó sí se pone al día."""
        import hashlib
        import graphics_engine as G
        from PIL import Image
        cfg = tempfile.mkdtemp()
        s = TS.new()
        s["size"] = "screen"
        cut = _cut(os.path.join(cfg, "a.png"))
        mask = os.path.join(cfg, "a_mascara.png")
        Image.open(cut).getchannel("A").save(mask)
        it = TS.add_team(s, cut, "Alevín", sub="mixto", mask=mask)
        TS.update_all(s, cfg)
        d = G.load(it["design"])
        by = {(e.get("champ") or {}).get("role"): e for e in d["elements"]}
        team0 = dict(by["team"])
        sh0 = dict(next(e for e in d["elements"] if (e.get("champ") or {}).get("role") == "shadow"))
        by["team"]["x"] += 120                                      # a mano en GRAPHICS
        by["word"]["text"] = "ALEVÍN B"
        by["crest"]["y"] += 30
        d["elements"].append(G.shape_el(d, "rect", x=10, y=10, w=50, h=50, name="Mío"))
        with open(it["design"], "w", encoding="utf-8") as f:
            __import__("json").dump(d, f)
        msha = hashlib.sha256(open(mask, "rb").read()).hexdigest()
        it["sub"] = "femenino"                                      # y cambia algo de la serie
        s["season"] = "27/28"
        TS.update_all(s, cfg)
        d = G.load(it["design"])
        by = {(e.get("champ") or {}).get("role"): e for e in d["elements"]}
        self.assertAlmostEqual(by["team"]["x"], team0["x"] + 120, 3)
        sh = next(e for e in d["elements"] if (e.get("champ") or {}).get("role") == "shadow")
        self.assertAlmostEqual(sh["x"], sh0["x"] + 120, 1)             # la sombra, con el equipo
        self.assertEqual(by["word"]["text"], "ALEVÍN B")
        self.assertEqual(by["sub"]["text"], "FEMENINO")                 # lo no tocado, al día
        self.assertEqual(by["year"]["text"], "27/28")
        self.assertTrue(any(e.get("name") == "Mío" for e in d["elements"]))
        self.assertEqual(hashlib.sha256(open(mask, "rb").read()).hexdigest(), msha)   # la máscara, intacta
        TS.update_all(s, cfg)                                       # y sigue así la vez siguiente
        d2 = G.load(it["design"])
        b2 = {(e.get("champ") or {}).get("role"): e for e in d2["elements"]}
        self.assertEqual((b2["team"]["x"], b2["word"]["text"], b2["crest"]["y"]),
                         (by["team"]["x"], by["word"]["text"], by["crest"]["y"]))

    def test_row_follows_poster_mask(self):
        """Repasar en el cartel → poner al día lo conserva; deshacer → poner al día vuelve a la de antes; también
        cerrando y abriendo el cartel entre medias y con la ventana de la serie abierta a la vez."""
        import graphics
        import graphics_engine as G
        import team_light as TL
        from PIL import Image
        from team_series_ui import SeriesDialog
        cfg = tempfile.mkdtemp()
        src = os.path.join(cfg, "grupo.png")
        rgb = np.full((300, 400, 3), 70, np.uint8)
        rgb[40:280, 50:350] = (150, 110, 90)
        Image.fromarray(rgb).save(src)
        full = np.zeros((300, 400, 4), np.uint8)
        full[..., :3] = rgb
        full[40:280, 50:350, 3] = 255
        cut = os.path.join(cfg, "recorte.png")
        Image.fromarray(full, "RGBA").save(cut)
        mask = os.path.join(cfg, "mascara.png")
        Image.fromarray(full[..., 3].copy(), "L").save(mask)
        s = TS.new()
        s["size"] = "screen"
        it = TS.add_team(s, cut, "Alevín", src=src, mask=mask)
        dlg = SeriesDialog(None, cfg, s)                          # la ventana de la serie, abierta a la vez
        TS.update_all(dlg.s, cfg)

        def team_of(path):
            d = G.load(path)
            return next(e for e in d["elements"] if (e.get("champ") or {}).get("role") == "team")

        v = graphics.GraphicsView(cfg)
        self.addCleanup(v.shutdown)
        v.load_design(G.load(it["design"]))
        self.assertTrue(v.retouch_team(dialog=lambda rgb, a8, p: np.where(np.arange(400)[None, :] >= 300, 0, a8)
                                       .astype(np.uint8)))
        new_mask = team_of(it["design"])["champ"]["mask"]
        self.assertNotEqual(new_mask, mask)
        TS.update_all(dlg.s, cfg)                                   # poner al día: sigue el repaso
        self.assertEqual(it["mask"], new_mask)
        self.assertEqual(team_of(it["design"])["champ"]["trim"], [50, 40, 300, 280])
        v2 = graphics.GraphicsView(cfg)                             # cerrar y volver a abrir el cartel
        self.addCleanup(v2.shutdown)
        v2.load_design(G.load(it["design"]))
        TS.update_all(TS.load(TS.save(dlg.s, cfg)), cfg)
        self.assertEqual(team_of(it["design"])["champ"]["mask"], new_mask)
        v.undo()                                                    # deshacer en el cartel: lo de la serie (el
        v.undo()                                                    # equipo centrado otra vez) y el repaso
        v.save_now()
        TS.update_all(dlg.s, cfg)
        self.assertEqual(it["mask"], mask)
        self.assertEqual(team_of(it["design"])["champ"]["trim"], [50, 40, 350, 280])
        self.assertEqual(TL._read_l(new_mask)[:, 300:].max(), 0)      # los dos archivos siguen: nada se pisa
        self.assertEqual(TL._read_l(mask)[:, 300:].max(), 255)
        # repasar en la ventana de la serie también lo apunta en el cartel
        TS.set_row_cutout(it, np.where((np.arange(300) < 100)[:, None, None], 0, full).astype(np.uint8),
                          os.path.join(G.designs_dir(cfg), "recortes"))
        TS.update_all(dlg.s, cfg)
        self.assertEqual(team_of(it["design"])["champ"]["trim"], [50, 100, 350, 280])

    def test_update_keeps_hand_effects(self):
        """Efecto, degradado, negrita, contorno, curva y tramos cambiados a mano en la palabra (y el color de la
        etiqueta) se conservan al poner al día, dos veces."""
        import json
        import graphics_engine as G
        cfg = tempfile.mkdtemp()
        s = TS.new()
        s["size"] = "screen"
        it = TS.add_team(s, _cut(os.path.join(cfg, "a.png")), "Alevín")
        TS.update_all(s, cfg)
        d = G.load(it["design"])
        by = {(e.get("champ") or {}).get("role"): e for e in d["elements"]}
        hand = {"tfx": {"type": "shadow", "offset": 30, "dir": 45, "blur": 10, "alpha": 50, "color": "#000000"},
                "grad": {"c1": "#FF0000", "c2": "#0000FF", "angle": 0.0}, "bold": True, "outline": "#112233",
                "outline_w": 4.0, "curve": 20.0, "runs": [{"t": "ALE", "b": True}, {"t": "VÍN"}]}
        by["word"].update(hand)
        by["tag"]["fill"] = "#123456"
        with open(it["design"], "w", encoding="utf-8") as f:
            json.dump(d, f)
        for _ in range(2):
            TS.update_all(s, cfg)
            by = {(e.get("champ") or {}).get("role"): e for e in G.load(it["design"])["elements"]}
            for k, v in hand.items():
                self.assertEqual(by["word"].get(k), v, k)
            self.assertEqual(by["tag"]["fill"], "#123456")

    def test_series_style_to_all(self):
        """Cambiar letra y efecto de la palabra en un cartel pasa a los demás con su texto; una excepción de fila y
        un retoque a mano sobreviven; deshacer devuelve todos; otra medida conserva el estilo."""
        import json
        import graphics_engine as G
        cfg = tempfile.mkdtemp()
        s = TS.new()
        s["size"] = "wide"
        its = [TS.add_team(s, _cut(os.path.join(cfg, f"{i}.png")), w) for i, w in
               enumerate(("Alevín", "Cadete", "Mini"))]
        its[1]["letter_w"] = 1.3                                         # excepción de la fila
        TS.update_all(s, cfg)

        def els(it):
            return {(e.get("champ") or {}).get("role"): e for e in G.load(it["design"])["elements"]}

        def put(it, fn):
            d = G.load(it["design"])
            fn({(e.get("champ") or {}).get("role"): e for e in d["elements"]})
            with open(it["design"], "w", encoding="utf-8") as f:
                json.dump(d, f)
        self.assertEqual(TS.style_from(G.load(its[0]["design"]), "word"), {})
        shadow = {"type": "shadow", "offset": 30, "dir": 45, "blur": 10, "alpha": 50, "color": "#000000"}
        put(its[0], lambda by: by["word"].update(font="Arial", tfx=dict(shadow)))
        put(its[2], lambda by: by["word"].update(color="#00FF00"))        # retoque a mano en otro cartel
        part = {"word": TS.style_from(G.load(its[0]["design"]), "word")}
        part["word"]["color"] = "#FF0000"
        self.assertEqual(part["word"]["font"], "Arial")
        self.assertEqual(part["word"]["tfx"]["type"], "shadow")
        before = {it["id"]: open(it["design"], encoding="utf-8").read() for it in its}
        rows = TS.style_preview(s, part, cfg, source=its[0]["id"])
        self.assertEqual({it["id"]: open(it["design"], encoding="utf-8").read() for it in its}, before)  # nada tocado
        self.assertTrue(any(c["key"] == "font" for c in rows[1]["changes"]))
        self.assertEqual([h["role"] for h in rows[2]["hand"]], ["word"])
        self.assertEqual(rows[0]["hand"], [])
        self.assertIn("1 cartel tiene cambiado a mano la palabra", TS.preview_text(rows))
        step = TS.apply_style(s, part, cfg, source=its[0]["id"])
        for it, word in zip(its, ("ALEVÍN", "CADETE", "MINI")):
            w = els(it)["word"]
            self.assertEqual(w["text"], word)
            self.assertEqual(w["font"], "Arial")
            self.assertEqual(w["tfx"]["type"], "shadow")
        self.assertEqual(els(its[1])["word"]["stretch"], 130.0)          # la excepción de la fila se queda
        self.assertEqual(els(its[0])["word"]["color"], "#FF0000")
        self.assertEqual(els(its[1])["word"]["color"], "#FF0000")
        self.assertEqual(els(its[2])["word"]["color"], "#00FF00")        # lo hecho a mano, también
        TS.update_all(s, cfg)                                             # y sigue tras poner al día
        self.assertEqual(els(its[2])["word"]["color"], "#00FF00")
        res = TS.undo_style(s, cfg, step)                                 # un paso: todos como antes
        s_old = res["series"]
        self.assertEqual({it["id"]: open(it["design"], encoding="utf-8").read() for it in its}, before)
        self.assertNotIn("style", s_old)
        self.assertEqual(res["kept"], [])
        # igualar: el retoque a mano se olvida
        TS.apply_style(s_old, part, cfg, keep_hand=False, source=its[0]["id"])
        self.assertEqual(els(s_old["items"][2])["word"]["color"], "#FF0000")
        # el alto de la H, común; el ancho, de cada palabra; la etiqueta, en su sitio relativo en otra medida
        TS.apply_style(s_old, {"word": {"cap": 0.27}, "tag": {"y": 0.05}}, cfg)
        caps = []
        for it in s_old["items"]:
            d = G.load(it["design"])
            w = els(it)["word"]
            caps.append(TS._cap_of(w, d["w"], d["h"]))
            self.assertAlmostEqual(els(it)["tag"]["y"] / d["h"], 0.05, 4)
        for c in caps:
            self.assertAlmostEqual(c, 0.27, delta=0.01)
        s_old["size"] = "screen"
        TS.update_all(s_old, cfg)
        for it in s_old["items"]:
            d = G.load(it["design"])
            self.assertEqual(d["w"], 2048)
            self.assertAlmostEqual(els(it)["tag"]["y"] / d["h"], 0.05, 4)
            self.assertAlmostEqual(TS._cap_of(els(it)["word"], d["w"], d["h"]), 0.27, delta=0.01)

    def test_row_cap_and_gap(self):
        """Alto de las mayúsculas y hueco tras una letra, por fila: palabra inventada de cinco letras con acento al
        final. Las filas sin ellos quedan como antes."""
        import graphics_engine as G
        cfg = tempfile.mkdtemp()
        s = TS.new()
        s["size"] = "wide"
        a = TS.add_team(s, _cut(os.path.join(cfg, "a.png")), "Tervé")
        b = TS.add_team(s, _cut(os.path.join(cfg, "b.png")), "Tervé")
        TS.update_all(s, cfg)

        def word(it):
            d = G.load(it["design"])
            return d, next(e for e in d["elements"] if (e.get("champ") or {}).get("role") == "word")
        _d, plain0 = word(b)
        a.update(cap=0.27, gap={"after": 3, "em": 0.10})
        TS.update_all(s, cfg)
        d, w = word(a)
        _d, plain = word(b)
        self.assertEqual({k: plain[k] for k in ("size", "x", "y", "spacing")},
                         {k: plain0[k] for k in ("size", "x", "y", "spacing")})        # la otra fila, igual
        self.assertNotIn("runs", plain)
        self.assertAlmostEqual(TS._cap_of(w, d["w"], d["h"]), 0.27, delta=0.01)
        gx0, _gy0, gx1, _gy1 = TS._glyphs(w)
        self.assertAlmostEqual((gx1 - gx0) / d["w"], 0.905, delta=0.02)
        self.assertEqual("".join(r["t"] for r in w["runs"]), w["text"])               # sigue siendo texto
        # letras por columnas del contorno (el acento cae encima de su letra)
        spans = []
        for poly in G.text_outline(w).toSubpathPolygons():
            r = poly.boundingRect()
            spans.append([r.left(), r.right()])
        spans.sort()
        cols = []
        for l0, r0 in spans:
            if cols and l0 <= cols[-1][1]:
                cols[-1][1] = max(cols[-1][1], r0)
            else:
                cols.append([l0, r0])
        self.assertEqual(len(cols), 5)
        gaps = [cols[i + 1][0] - cols[i][1] for i in range(4)]
        self.assertGreater(gaps[2], max(gaps[0], gaps[1], gaps[3]))
        self.assertIsNone(w["champ"].get("too_wide"))

    def test_style_with_poster_open_and_later_work(self):
        """Con el cartel abierto en GRAPHICS: lo que tenía sin guardar cuenta como hecho a mano, el estilo le llega
        como UN paso de su Ctrl+Z y guardar no pisa lo de la serie. Deshacer el estilo no pierde lo hecho después
        (un retoque, un equipo nuevo) y lo dice. Un archivo cambiado fuera no se pisa: lo de la vista va a una copia."""
        import json
        import graphics
        import graphics_engine as G
        cfg = tempfile.mkdtemp()
        s = TS.new()
        s["size"] = "screen"
        its = [TS.add_team(s, _cut(os.path.join(cfg, f"{i}.png")), w) for i, w in enumerate(("Uno", "Dos", "Tres"))]
        TS.update_all(s, cfg)

        def word(d):
            return next(e for e in d["elements"] if (e.get("champ") or {}).get("role") == "word")

        def disk(it):
            return word(G.load(it["design"]))
        v = graphics.GraphicsView(cfg)
        self.addCleanup(v.shutdown)
        v.load_design(G.load(its[0]["design"]))
        word(v.d)["color"] = "#00FF00"                              # sin guardar todavía
        v.commit()
        n_undo = len(v.undo_st)
        step = TS.apply_style(s, {"word": {"font": "Arial"}}, cfg)
        self.assertEqual(word(v.d)["font"], "Arial")                  # le llega a la vista abierta…
        self.assertEqual(word(v.d)["color"], "#00FF00")               # …y lo suyo sin guardar se quedó
        self.assertEqual(len(v.undo_st), n_undo + 1)                  # un solo paso
        v.save_now()
        self.assertEqual(disk(its[0])["font"], "Arial")               # guardar no deshace lo de la serie
        v.undo()
        self.assertNotEqual(word(v.d)["font"], "Arial")              # Ctrl+Z en el cartel lo quita ahí
        v.redo()
        v.save_now()
        # «Poner al día» con el cartel abierto: igual
        word(v.d)["color"] = "#0000FF"
        v.commit()
        TS.update_all(s, cfg)
        self.assertEqual(word(v.d)["color"], "#0000FF")
        self.assertEqual(disk(its[0])["color"], "#0000FF")
        # lo hecho después del estilo: un retoque a mano en otro cartel y un equipo nuevo
        step = TS.apply_style(s, {"word": {"font": "Courier New"}}, cfg)
        untouched = open(its[2]["design"], encoding="utf-8").read()
        d1 = G.load(its[1]["design"])
        word(d1)["opacity"] = 0.5
        with open(its[1]["design"], "w", encoding="utf-8") as f:
            json.dump(d1, f)
        new = TS.add_team(s, _cut(os.path.join(cfg, "n.png")), "Nuevo")
        TS.update_all(s, cfg)
        back3 = json.load(open(os.path.join(TS._undo_dir(cfg, s["id"]), step, "paso.json"), encoding="utf-8"))
        before3 = open(back3["files"][its[2]["design"]], encoding="utf-8").read()
        res = TS.undo_style(s, cfg, step)
        self.assertEqual(res["kept"], [its[1]["id"]])
        self.assertIn("1 cartel se tocaron después", res["text"].replace("1 cartel se", "1 cartel se"))
        self.assertEqual(open(its[2]["design"], encoding="utf-8").read(), before3)   # tal cual estaba
        self.assertNotEqual(untouched, open(its[2]["design"], encoding="utf-8").read())
        self.assertEqual(disk(its[1])["font"], "Arial")              # el estilo de antes…
        self.assertEqual(disk(its[1])["opacity"], 0.5)               # …con lo hecho después
        ids = [it["id"] for it in res["series"]["items"]]
        self.assertIn(new["id"], ids)                                 # el equipo nuevo se queda
        self.assertEqual(word(v.d)["font"], "Arial")                  # y la vista abierta lo ve
        # alguien escribe el archivo por fuera con la vista abierta: guardar no lo pisa
        d0 = G.load(its[0]["design"])
        word(d0)["text"] = "FUERA"
        with open(its[0]["design"], "w", encoding="utf-8") as f:
            json.dump(d0, f)
        word(v.d)["color"] = "#FF00FF"
        v.commit()
        v.save_now()
        self.assertEqual(disk(its[0])["text"], "FUERA")
        copies = [n for n in os.listdir(v.ddir) if n.endswith(".json")
                  and "copia" in (G.load(os.path.join(v.ddir, n)).get("name") or "")]
        self.assertEqual(len(copies), 1)
        self.assertNotIn("series", G.load(os.path.join(v.ddir, copies[0])))

    def test_style_pieces_for_the_screen(self):
        """Cancelar a mitad no cambia nada; igualar uno a uno; lo propio de un equipo y volver al de todos; un
        estilo guardado toma los colores del club donde se usa; volver a la serie; avisos; de qué serie es."""
        import json
        import graphics_engine as G
        cfg = tempfile.mkdtemp()
        s = TS.new()
        s["size"] = "screen"
        s["colors"] = ["#112233", "#445566"]
        its = [TS.add_team(s, _cut(os.path.join(cfg, f"{i}.png")), w) for i, w in enumerate(("Uno", "Dos", "Tres"))]
        TS.update_all(s, cfg)

        def word(it):
            return next(e for e in G.load(it["design"])["elements"] if (e.get("champ") or {}).get("role") == "word")

        def hand(it, **kv):
            d = G.load(it["design"])
            next(e for e in d["elements"] if (e.get("champ") or {}).get("role") == "word").update(kv)
            with open(it["design"], "w", encoding="utf-8") as f:
                json.dump(d, f)
        self.assertEqual(TS.series_of(G.load(its[1]["design"]), cfg)[1]["id"], its[1]["id"])
        self.assertIsNone(TS.series_of({"elements": []}, cfg))
        before = {it["id"]: open(it["design"], encoding="utf-8").read() for it in its}
        seen = []
        with self.assertRaises(TS.Cancelled):
            TS.apply_style(s, {"word": {"font": "Arial"}}, cfg,
                           progress=lambda i, n, txt: seen.append(i), cancel=lambda: len(seen) >= 2)
        self.assertEqual({it["id"]: open(it["design"], encoding="utf-8").read() for it in its}, before)
        self.assertNotIn("style", s)
        # igualar uno a uno: en «Dos» se iguala, en «Tres» se deja
        hand(its[1], color="#00FF00")
        hand(its[2], color="#00FF00")
        rows = TS.style_preview(s, {"word": {"color": "#FF0000"}}, cfg)
        self.assertEqual([bool(r["hand"]) for r in rows], [False, True, True])
        self.assertIsNotNone(rows[0]["after"])
        TS.apply_style(s, {"word": {"color": "#FF0000"}}, cfg, equalize={its[1]["id"]})
        self.assertEqual([word(it)["color"] for it in its], ["#FF0000", "#FF0000", "#00FF00"])
        # lo propio de un equipo, y volver al de todos
        TS.set_own(its[0], "word", "font", "Courier New")
        TS.update_all(s, cfg)
        self.assertEqual(word(its[0])["font"], "Courier New")
        self.assertNotEqual(word(its[1])["font"], "Courier New")
        self.assertEqual(TS.own_keys(its[0]), {"word": ["font"]})
        TS.back_to_all(its[0], "word", "font")
        TS.update_all(s, cfg)
        self.assertNotEqual(word(its[0])["font"], "Courier New")
        self.assertNotIn("style", its[0])
        with self.assertRaises(ValueError):
            TS.set_own(its[0], "word", "text", "NO")                    # el texto nunca es del estilo
        # volver a la serie: «Tres» olvida su color a mano
        self.assertIn("color", TS.hand_roles(G.load(its[2]["design"]))["word"])
        TS.reset_poster(s, its[2], cfg)
        self.assertEqual(word(its[2])["color"], "#FF0000")
        self.assertNotIn("word", TS.hand_roles(G.load(its[2]["design"])))
        # estilo guardado: el color del club se guarda como «el del club» y en otro club toma el suyo
        TS.apply_style(s, {"tag": {"fill": "#445566"}, "word": {"color": "#FF0000"}}, cfg)
        TS.save_named(cfg, "Mi estilo", s)
        self.assertIn("Mi estilo", TS.named_styles(cfg))
        s2 = TS.new()
        s2["size"] = "screen"
        s2["colors"] = ["#AA0000", "#00AA00"]
        it2 = TS.add_team(s2, _cut(os.path.join(cfg, "x.png")), "Otro")
        TS.update_all(s2, cfg)
        part = TS.named_part(cfg, "Mi estilo", s2)
        self.assertEqual(part["tag"]["fill"], "#00AA00")                # el 2.º color de ESTE club
        self.assertEqual(part["word"]["color"], "#FF0000")              # lo que no era del club, tal cual
        TS.apply_style(s2, part, cfg)
        tag = next(e for e in G.load(it2["design"])["elements"] if (e.get("champ") or {}).get("role") == "tag")
        self.assertEqual(tag["fill"], "#00AA00")
        # aviso: la palabra pisa el escudo
        d = G.load(its[0]["design"])
        by = {(e.get("champ") or {}).get("role"): e for e in d["elements"]}
        by["crest"]["path"] = by["crest"].get("path") or "x.png"
        by["crest"].update(hidden=False)
        gx0, gy0, gx1, gy1 = TS._glyphs(by["word"])
        by["crest"].update(x=gx0, y=gy0, w=gx1 - gx0, h=gy1 - gy0)
        self.assertTrue(any("pisa el escudo" in w for w in TS.poster_warnings(d)))

    def test_mist_paints_two_soft_layers(self):
        import graphics_textfx as FXT
        el = {"type": "text", "text": "AB", "x": 0, "y": 0, "w": 400, "h": 200, "size": 120, "font": "Impact",
              "color": "#FFFFFF", "tfx": {"type": "mist", "blur": 30, "alpha": 70, "color": "#2B7533"}}
        blurs = [L for L in FXT.layers(el) if L["k"] == "blur"]
        self.assertEqual(len(blurs), 2)
        self.assertAlmostEqual(blurs[0]["r"], blurs[1]["r"] * 2.5, 3)

    def test_level_tilted_group(self):
        import champions as CH
        import cv2
        a = np.zeros((600, 1200, 4), np.uint8)
        for k in range(8):                                                # ocho «personas» de pie
            a[100:520, 60 + k * 140:60 + k * 140 + 90] = (90, 90, 200, 255)
        M = cv2.getRotationMatrix2D((600, 300), -3.0, 1.0)              # torcido 3° (baja a la derecha)
        t = cv2.warpAffine(a, M, (1200, 600), flags=cv2.INTER_NEAREST)
        self.assertAlmostEqual(CH.tilt(t[..., 3]), 3.0, delta=0.5)
        self.assertAlmostEqual(CH.tilt(CH.level(t)[..., 3]), 0.0, delta=0.4)
        self.assertEqual(CH.tilt(a[..., 3]), 0.0)                         # recto: no se toca

    def test_dialog(self):
        from team_series_ui import SeriesDialog
        cfg = tempfile.mkdtemp()
        s = TS.new()
        TS.add_team(s, _cut(os.path.join(cfg, "a.png")), "Benjamín")
        opened = []
        dlg = SeriesDialog(None, cfg, s, open_design=opened.append)
        self.assertEqual(dlg.table.rowCount(), 1)
        dlg.season.setText("27/28")
        dlg.update_all()
        self.assertEqual(s["season"], "27/28")
        self.assertTrue(os.path.exists(s["items"][0]["design"]))
        dlg.retouch(s["items"][0])
        self.assertEqual(opened, [s["items"][0]["design"]])

    def test_many_and_group_photos(self):
        import json
        import product.cutout as PC
        from team_series_ui import SeriesDialog
        cfg = tempfile.mkdtemp()
        ses = os.path.join(cfg, "sesion")
        os.makedirs(os.path.join(ses, "Editadas", ".phootflow"))
        rows = {}
        for k, (faces, when) in enumerate([(12, "18:00"), (1, "18:01"), (9, "17:00")]):
            n = f"F{k}.png"
            _cut(os.path.join(ses, n))
            rows[n] = {"data": {"faces": faces, "objects": [], "when": f"2026-01-01T{when}:00"}}
        with open(os.path.join(ses, "Editadas", ".phootflow", "analisis.json"), "w") as f:
            json.dump(rows, f)
        got = TS.group_photos(ses)
        self.assertEqual([os.path.basename(p) for p in got], ["F2.png", "F0.png"])     # las de grupo, por hora
        old = TS.cut_photo, PC.model_ready
        TS.cut_photo = lambda p, out: (_cut(os.path.join(out, os.path.basename(p) + ".png")),
                                       _cut(os.path.join(out, os.path.basename(p) + "_m.png")),
                                       {"people_in": 6, "people": 6})
        PC.model_ready = lambda: True
        try:
            dlg = SeriesDialog(None, cfg, TS.new())
            dlg.cut_many(got, sync=True)
        finally:
            TS.cut_photo, PC.model_ready = old
        self.assertEqual(len(dlg.s["items"]), 2)
        self.assertTrue(all(it["review"] and it["src"] for it in dlg.s["items"]))


if __name__ == "__main__":
    unittest.main()


def _people(path, n, w, h):
    """Equipo inventado: n siluetas (cabeza + cuerpo) en un recorte de w × h."""
    from PIL import Image
    a = np.zeros((h, w, 4), np.uint8)
    step = (w - 40) // n
    for k in range(n):
        x = 20 + k * step
        a[int(h * 0.18):h - 4, x + 6:x + step - 6] = (60, 70, 190, 255)
        a[int(h * 0.04):int(h * 0.18), x + step // 2 - 20:x + step // 2 + 20] = (200, 150, 110, 255)
    Image.fromarray(a, "RGBA").save(path)
    return path


def gx0_hits(tc, d):
    """¿La palabra (con acentos) queda encima del escudo en horizontal?"""
    gx0, _y0, gx1, _y1 = TS._glyphs(tc.role(d, "word"))
    c = tc.role(d, "crest")
    return gx0 < c["x"] + c["w"] and c["x"] < gx1


class TestTallFormats(unittest.TestCase):
    """D-425/D-426: historia, 4:5, cuadrado y A3 con el estilo del apaisado y las medidas aprobadas en 1080 × 1920."""

    @classmethod
    def setUpClass(cls):
        import graphics_engine as G
        cls.app = QApplication.instance() or QApplication([])
        cls.cfg = tempfile.mkdtemp()
        s = TS.new()
        s.update(size="story", colors=["#1F4FD1", "#F2C230"])
        cases = (("Escuela", "", 10, 1500, 520), ("Prebenjamín", "", 8, 900, 700), ("Élite", "", 3, 600, 700),
                 ("Alevín", "femenino", 9, 1200, 800), ("Junior B", "", 7, 1000, 760), ("Cadete", "", 12, 1600, 600))
        cls.items = [TS.add_team(s, _people(os.path.join(cls.cfg, f"{i}.png"), n, w, h), c, sub=sub)
                     for i, (c, sub, n, w, h) in enumerate(cases)]
        TS.update_all(s, cls.cfg)
        cls.s = s
        cls.d = {it["category"]: G.load(it["design"]) for it in cls.items}

    def role(self, d, r):
        return next(e for e in d["elements"] if (e.get("champ") or {}).get("role") == r)

    def body(self, d):
        """Caja del cuerpo de la palabra (sin acentos)."""
        w = self.role(d, "word")
        p = dict(w, text=TS.plain(w["text"]))
        if w.get("runs"):
            p["runs"] = [dict(r, t=TS.plain(r["t"])) for r in w["runs"]]
        return TS._glyphs(p)

    def test_word_rows(self):
        self.assertEqual(TS.word_rows("Escuela"), ["ESCUELA"])
        self.assertEqual(TS.word_rows("Prebenjamín"), ["PRE", "BENJAMÍN"])
        self.assertEqual(TS.word_rows("Infantil mixto"), ["INFANTIL", "MIXTO"])
        self.assertEqual(TS.word_rows("Infantil mixto", has_sub=True), ["INFANTIL MIXTO"])   # con línea, en una
        self.assertEqual(TS.word_rows("Prebenjamín", 0), ["PREBENJAMÍN"])                   # a mano: en una
        self.assertEqual(TS.word_rows("Prebenjamín", 6), ["PREBEN", "JAMÍN"])              # a mano: dónde

    def test_layout(self):
        for cat, d in self.d.items():
            W, H = d["w"], d["h"]
            crest, team, tag = self.role(d, "crest"), self.role(d, "team"), self.role(d, "tag")
            self.assertAlmostEqual(crest["x"], 55, delta=1)                           # escudo a la izquierda
            self.assertGreater(tag["x"], W / 2)                                       # temporada a la derecha
            x0, y0, x1, y1 = self.body(d)
            accent = any(c in self.role(d, "word")["text"] for c in "ÁÉÍÓÚÜÑ")
            if accent and gx0_hits(self, d):                                          # un acento sobre el escudo
                self.assertGreaterEqual(y0, 413)                                      # la baja si hace falta
            else:
                self.assertAlmostEqual(y0, 415, delta=2, msg=cat)                     # la palabra, siempre ahí
            self.assertGreaterEqual(x0, -1)
            self.assertLessEqual(x1, W + 1)
            gx0, gy0, gx1, gy1 = TS._glyphs(self.role(d, "word"))                     # un acento no toca el escudo
            self.assertGreater(gy0, crest["y"] + crest["h"], cat)
            self.assertGreaterEqual(team["w"], 900 if cat != "Élite" else 0)
            self.assertLessEqual(team["w"], 988 + 1)                                  # casi de lado a lado
            self.assertLess(team["y"] + team["h"], H)                                 # en el suelo, dentro
            self.assertLess(self.role(d, "word")["stretch"], 92.1)                    # anchura máxima de letra
        # sin línea aparte: el equipo tapa la palabra; con ella, la línea va debajo de la palabra
        d = self.d["Escuela"]
        y0, y1 = self.body(d)[1], self.body(d)[3]
        self.assertTrue(y0 < self.role(d, "team")["y"] < y1)
        d = self.d["Alevín"]
        wy1 = self.body(d)[3]
        sx0, sy0, sx1, sy1 = TS._glyphs(self.role(d, "sub"))
        self.assertGreater(sy0, wy1)
        self.assertLessEqual(sy1, self.role(d, "team")["y"] + 1)                      # sin taparla
        rules = [e for e in d["elements"] if (e.get("champ") or {}).get("role") == "rule"]
        self.assertTrue(all(not r.get("hidden") for r in rules))
        self.assertTrue(all(r.get("hidden") for r in self.d["Escuela"]["elements"]
                            if (r.get("champ") or {}).get("role") == "rule"))

    def test_low_team_rises_and_two_rows(self):
        feet = {c: self.role(d, "team")["y"] + self.role(d, "team")["h"] for c, d in self.d.items()}
        self.assertLess(feet["Escuela"], feet["Élite"])                               # el bajo y ancho, más arriba
        w = self.role(self.d["Prebenjamín"], "word")
        self.assertEqual(w["text"], "PRE\nBENJAMÍN")                                  # una sola capa, dos filas
        self.assertEqual(len([e for e in self.d["Prebenjamín"]["elements"]
                              if (e.get("champ") or {}).get("role") == "word"]), 1)

    def test_club_colors_and_one_shadow(self):
        d = self.d["Élite"]
        self.assertEqual(self.role(d, "rule")["fill"].upper(), "#1F4FD1")             # del club, no la de fábrica
        self.assertEqual(self.role(d, "word")["tfx"]["color"].upper(), TS.mist_color("#1F4FD1").upper())
        shadows = [e for e in d["elements"] if (e.get("champ") or {}).get("role") == "shadow"]
        self.assertEqual(len(shadows), 1)                                             # una sola capa de sombra,
        self.assertIn("_", os.path.basename(shadows[0]["path"]).replace("sombra_", ""))   # más fuerte

    def test_cut_by_hand_and_safe_zone(self):
        import graphics_engine as G
        it = self.items[1]
        it["cut"] = 0
        TS.reset_poster(self.s, it, self.cfg)
        self.assertEqual(self.role(G.load(it["design"]), "word")["text"], "PREBENJAMÍN")
        self.assertIn("filas", TS.row_own(it))
        it.pop("cut")
        self.s["safe"] = {"top": 0.14, "bottom": 0.20}
        TS.reset_poster(self.s, it, self.cfg)
        d = G.load(it["design"])
        team = self.role(d, "team")
        self.assertLessEqual(team["y"] + team["h"] * 0.97, d["h"] * 0.80 + 1)         # abajo, libre
        self.assertGreater(self.role(d, "crest")["y"], d["h"] * 0.14 - 1)             # arriba, libre
        self.s.pop("safe")
        TS.reset_poster(self.s, it, self.cfg)
