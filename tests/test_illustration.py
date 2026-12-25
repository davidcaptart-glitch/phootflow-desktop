"""ILLUSTRATION STUDIO, motor (D-357): medidas, posturas, límites, cara, manos, guía, dibujo por capas y hoja. Todo son
dibujos nuestros hechos con números."""
import copy
import json
import math
import os
import shutil
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication

import vector_model as VM
import vector_raster as VRA
import vector_render as VR
import vector_svg as VS
from illustration import anatomy as A
from illustration import face as F
from illustration import figure as G
from illustration import guide as D
from illustration import hands as M
from illustration import model as IM
from illustration import scene as SC
from illustration import sheet as SH
from illustration import store as ST

app = QApplication.instance() or QApplication([])


def limb_lengths(J):
    return {k + str(i): math.dist(J[a][i], J[k][i]) for i in (0, 1) for a, k in (("S", "E"), ("E", "W"), ("H", "K"), ("K", "A"))}


class Tmp(unittest.TestCase):
    def setUp(self):
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)


class TestAnatomia(unittest.TestCase):
    def test_medidas(self):
        for _k, _n, b in A.AGES:
            for legs in (.7, 1, 1.3):
                b2 = A.clean_body(dict(b, legs=legs))
                J = A.skeleton(b2, A.pose_by("de-pie"), 1000, 300, 900)
                self.assertAlmostEqual(J["u"], 1000 / b2["heads"], 3)
                top = J["C"][1] - J["u"] / 2
                self.assertAlmostEqual(900 - top, 1000, delta=20)                   # la altura es la misma con cualquier pierna
                self.assertAlmostEqual(max(p[1] for p in J["A"]) + J["foot"], 900, 6)  # y pisa el suelo
                self.assertGreater(J["T"], 0)
        a, b = (A.measures(A.clean_body({"legs": x}), 1000) for x in (1, 1.2))
        self.assertGreater(b["leg"], a["leg"])
        self.assertLess(b["T"], a["T"])

    def test_las_posturas_de_fabrica_no_fuerzan_nada(self):
        ps = A.poses()
        self.assertEqual([p["name"] for p in ps], ["De pie", "Relajada", "Saludar", "Andar", "Correr", "Saltar", "Sentada", "Señalar"])
        for p in ps:
            self.assertEqual(A.strained(p), [], p["name"])
            self.assertEqual(A.strained(A.mirror(p)), [], p["name"])

    def test_darle_la_vuelta(self):
        for p in A.poses():
            q = A.mirror(p)
            J, K = (A.skeleton({}, x, 1000) for x in (p, q))
            for k in ("S", "E", "W", "H", "K", "A"):
                for i in (0, 1):
                    self.assertAlmostEqual(J[k][i][0], -K[k][1 - i][0], 6)
                    self.assertAlmostEqual(J[k][i][1], K[k][1 - i][1], 6)
            self.assertEqual(A.mirror(q), A.clean_pose(p))

    def test_arrastrar_sin_estirar(self):
        body = A.clean_body({})
        for p in A.poses():
            J = A.skeleton(body, p, 1000, 0, 0)
            was = limb_lengths(J)
            for key in ("W1", "E0", "K1", "A0", "neck", "C", "S1"):
                x, y = A.point(J, key)
                q = A.drag_pose(body, p, key, (x + 60, y - 90), J)
                now = limb_lengths(A.skeleton(body, q, 1000, 0, 0))
                for k in was:
                    self.assertAlmostEqual(was[k], now[k], 6, f"{p['name']} {key} {k}")

    def test_el_punto_va_donde_se_lleva(self):
        body, p = A.clean_body({}), A.pose_by("de-pie")
        J = A.skeleton(body, p, 1000)
        target = (J["E"][1][0] + 200, J["E"][1][1] - 40)
        q = A.drag_pose(body, p, "W1", target, J)
        K = A.skeleton(body, q, 1000)
        self.assertEqual(K["E"][1], J["E"][1])                                      # el codo no se mueve
        a, b = (math.atan2(t[1] - J["E"][1][1], t[0] - J["E"][1][0]) for t in (target, K["W"][1]))
        self.assertAlmostEqual(a, b, 6)
        q = A.drag_pose(body, p, "W1", target, J, keep_length=False)
        self.assertLess(math.dist(A.skeleton(body, q, 1000)["W"][1], target), 1e-3 * 1000)
        q = A.drag_pose(body, p, "W1", (5000, 0), J, keep_length=False)
        self.assertEqual(q["len"]["fa1"], A.STRETCH[1])                             # se estira, con un tope
        q = A.drag_pose(body, p, "neck", (J["neck"][0] + 80, J["neck"][1]), J)
        self.assertGreater(q["ln"], 0)
        q = A.drag_pose(body, p, "C", (J["C"][0] + 40, J["C"][1]), J)
        self.assertGreater(q["ht"], 0)
        K = A.skeleton(body, q, 1000)
        self.assertGreater(K["C"][0], J["C"][0])

    def test_avisa_si_se_fuerza(self):
        p = A.pose_by("correr")
        p["fa"][1] = A.wrap(p["ua"][1] - 60)                                        # el codo, al revés
        i, = A.strained(p)
        self.assertEqual((i["key"], i["text"]), ("W1", "El codo se dobla demasiado (derecha)"))
        self.assertAlmostEqual(i["by"], 50, 3)
        p = A.pose_by("andar")
        p["sh"][0] = A.wrap(p["th"][0] + 60)
        self.assertEqual([x["key"] for x in A.strained(p)], ["A0"])
        self.assertEqual([x["key"] for x in A.strained(A.mirror(p))], ["A1"])
        self.assertEqual([x["key"] for x in A.strained(dict(A.pose_by("de-pie"), ht=80))], ["C"])

    def test_arrastrar_una_medida(self):
        p = A.pose_by("de-pie")
        b = A.clean_body({"heads": 6.5})
        J = A.skeleton(b, p, 1000)
        for key, what, d in (("S1", "shoulders", (30, 0)), ("H0", "hips", (-15, 0)), ("W0", "arms", (0, 40)), ("K1", "legs", (0, 20))):
            x, y = A.point(J, key)
            n = A.drag_body(b, p, key, (x + d[0], y + d[1]), J)
            self.assertGreater(n[what], 1.0, key)
            self.assertEqual({k: v for k, v in n.items() if k != what}, {k: v for k, v in b.items() if k != what})
        x, y = J["C"]
        self.assertLess(A.drag_body(b, p, "C", (x, y + 20), J)["heads"], 6.5)       # cabeza más grande = menos cabezas
        self.assertAlmostEqual(A.drag_body(b, p, "C", (x, y), J)["heads"], 6.5, 3)
        self.assertEqual(A.drag_body(b, p, "S0", (1e6, 0), J)["shoulders"], A.BODY_RANGE["shoulders"][1])
        self.assertEqual(A.say("heads", 6.5), "6,5 cabezas")
        self.assertEqual((A.say("legs", 1), A.say("legs", 1.1), A.say("hips", .6)), ("normal", "un poco largas", "muy estrecha"))

    def test_datos_raros(self):
        for bad in (None, 3, {"ua": "x", "ln": "nan", "len": [1]}, {"ua": [1], "fs": -4, "up": 1e9}):
            p = A.clean_pose(bad)
            self.assertTrue(all(math.isfinite(v) for v in (p["ln"], p["ht"], *p["ua"], p["fs"])))
        c = A.clean_character({"look": {"skin": "javascript:", "with": ["capa", "bomba"]}, "style": "realista", "pose": 4})
        self.assertEqual((c["look"]["skin"], c["look"]["with"], c["style"]), (G.LOOK["skin"], ["capa"], "plano"))
        self.assertEqual(A.clean_character(c), c)


class TestDibujo(unittest.TestCase):
    def img(self, node, W=500, H=600, x=250, y=560):
        d = VM.new_document(W, H, "")
        d["root"]["children"] = [VM.group([node], "x", layer=True)]
        node["transform"] = [1, 0, 0, 1, x, y]
        return VR.render_image(VM.normalize(d), 0, 1, True)

    def test_los_nueve_y_todas_las_posturas(self):
        cs = A.characters()
        self.assertEqual([c["name"] for c in cs], ["Exploradora", "Abuelo", "Niña", "Cocinero", "Guitarrista", "Corredora", "Maga", "Robot", "Zorro"])
        for c in cs:
            for p in A.poses():
                g = G.draw(dict(c, pose=p), 400)
                names = {n["name"] for n, _p, _d in VM.walk(g)}
                self.assertTrue({"Cabeza", "Ropa", "Brazo izquierda", "Pierna derecha"} <= names, c["name"])
        a = IM.cropped(self.img(G.draw(cs[0], 400)))
        self.assertTrue(400 <= a.height() <= 440)                                   # la altura pedida, más el sombrero

    def test_cara(self):
        base = json.dumps(F.values({"mood": "risa", "amount": 0}))
        self.assertEqual(base, json.dumps(F.values({"mood": "normal"})))
        half = F.values({"mood": "sorpresa", "amount": .5})
        self.assertAlmostEqual(half["open"], (1 + 1.35) / 2)
        pics = [self.img(G.draw_head(dict(A.character(), face={"mood": m}), 300, 0, 0), y=300) for m in F.MOODS]
        self.assertFalse([1 for i, p in enumerate(pics) for q in pics[:i] if p == q])   # seis gestos, seis dibujos
        x0, x1 = F.turned({"yaw": 0})(0, 0)[0], F.turned({"yaw": 30})(0, 0)[0]
        self.assertAlmostEqual(x0, 0)
        self.assertGreater(x1, .08)                                                 # mira a la derecha: la nariz se va a la derecha
        for yaw, pitch in F.LOOKS:                                                  # ojos y boca, siempre dentro de la cara
            at = F.turned({"yaw": yaw, "pitch": pitch})
            for q in ((-.165, .06), (.165, .06), (0, .29)):
                x, y = at(*q)
                self.assertLess(abs(x), .36)
                self.assertTrue(-.3 < y < .46)

    def test_manos(self):
        c = A.character()
        for name in M.SHAPES:
            self.assertEqual(len(M.fingers(name)), 5)
            c["hands"] = M.clean([{"shape": name}, {"shape": name, "size": 9, "turn": -300}])
            self.assertEqual((c["hands"][1]["size"], c["hands"][1]["turn"]), (1.6, -90))
            hands = [n for n, _p, _d in VM.walk(G.draw(c, 400)) if n["name"] == "Mano" and n["type"] == "group"]
            self.assertEqual(len(hands), 2)
            a, b = (n["transform"] for n in hands)
            self.assertLess((a[0] * a[3] - a[1] * a[2]) * (b[0] * b[3] - b[1] * b[2]), 0)   # una es el espejo de la otra
        self.assertEqual(M.clean([{"shape": "garra"}, None])[0]["shape"], M.SIMPLE)

    def test_comic_todos_en_todas_las_posturas(self):
        self.assertEqual(list(G.STYLES), ["plano", "comic"])                        # el realista es el modelo 3D (D-365)
        cs = A.characters("comic")
        self.assertEqual(len(cs), 20)
        self.assertEqual({c["style"] for c in cs}, {"comic"})
        self.assertNotIn("fotografa", [c["id"] for c in A.characters()])
        for c in cs:
            self.assertEqual(A.clean_character(c), c)
            self.assertEqual(c["back"]["kind"], "puntos")
            for p in A.poses():
                g = G.draw(dict(c, pose=p), 400)
                names = {n["name"] for n, _p, _d in VM.walk(g)}
                self.assertTrue({"Cabeza", "Ropa", "Brazo izquierda", "Pierna derecha", "Sombra", "Línea"} <= names, c["name"])
                for n, _p, _d in VM.walk(g):
                    for s in n.get("subs", ()):
                        self.assertTrue(all(math.isfinite(v) for q in s["nodes"] for v in (*q["p"], *q["i"], *q["o"])))
        a = IM.cropped(self.img(G.draw(cs[1], 400)))
        self.assertTrue(385 <= a.height() <= 425, a.height())

    def test_piezas_nuevas_en_los_dos_estilos(self):
        want = {"casco": "Casco", "antifaz": "Antifaz", "bigote": "Bigote", "pajarita": "Pajarita", "fonendo": "Campana"}
        for st in G.STYLES:
            c = A.character("guitarrista", "comic")
            c["style"] = st
            for k, name in want.items():
                c["look"] = dict(c["look"], **{"with": [k]})
                self.assertIn(name, {n["name"] for n, _p, _d in VM.walk(G.draw(c, 400))}, f"{st} {k}")
            for h in ("melena", "coleta"):
                c["look"] = dict(c["look"], hair=h, **{"with": []})
                self.assertIn("Coleta" if (st, h) == ("comic", "coleta") else "Pelo de detrás", {n["name"] for n, _p, _d in VM.walk(G.draw(c, 400))})

    def test_comic_color_con_su_sombra(self):
        def fills(c):
            top = next(n for n, _p, _d in VM.walk(G.draw(c, 400)) if n["name"] == "Ropa")
            return [n["style"]["fill"] for n in top["children"][1:3]]
        from illustration import comic as C
        c = A.character("exploradora", "comic")
        a = fills(c)
        self.assertEqual(a, [C.dark(c["look"]["top"]), c["look"]["top"]])
        c["look"]["top"] = "#D8506A"
        b = fills(c)
        self.assertEqual(b, [C.dark("#D8506A"), "#D8506A"])                         # cambia el color y su sombra va con él
        c["look"]["shades"] = {"top": "#101010", "otro": "#FFFFFF"}
        self.assertEqual(fills(c)[0], "#101010")                                    # o la que elijas
        self.assertEqual(A.clean_character(c)["look"]["shades"], {"top": "#101010"})
        self.assertEqual([n for _k, n, _c in G.colors(c["look"], "comic")], ["Piel", "Pelo", "Camisa", "Pantalón", "Botas", "Sombrero", "Ojos"])
        thin, thick = (self.img(G.draw(dict(c, look=dict(c["look"], ink=k)), 400)) for k in (.5, 1.8))
        self.assertNotEqual(thin, thick)
        self.assertNotIn("Sombra", {n["name"] for n, _p, _d in VM.walk(G.draw(dict(c, look=dict(c["look"], shade=0)), 400)["children"][-2])})

    def test_comic_caras_y_manos(self):
        c = A.character("corredora", "comic")
        pics = [self.img(G.draw_head(dict(c, face={"mood": m, "yaw": 28}), 300, 0, 0), y=300) for m in F.MOODS]
        self.assertFalse([1 for i, p in enumerate(pics) for q in pics[:i] if p == q])
        r, le = (self.img(G.draw_head(dict(c, face={"yaw": y}), 300, 0, 0), y=300) for y in (28, -28))
        from PySide6.QtCore import Qt as Q
        m = r.flipped(Q.Horizontal) if hasattr(r, "flipped") else r.mirrored(True, False)
        self.assertLess(abs(sum(m.pixelColor(x, 250).lightness() - le.pixelColor(x, 250).lightness() for x in range(0, 500, 5))), 400)
        for name in M.SHAPES:
            c["hands"] = M.clean([{"shape": name}, {"shape": name}])
            a, b = (n["transform"] for n, _p, _d in VM.walk(G.draw(dict(c, pose=A.pose_by("de-pie")), 400)) if n["name"] == "Mano" and n["type"] == "group" and n["children"][0]["type"] == "group")
            self.assertLess((a[0] * a[3] - a[1] * a[2]) * (b[0] * b[3] - b[1] * b[2]), 0)

    def test_miembro_de_una_pieza(self):
        """El contorno de un miembro no se cruza y la luz queda siempre dentro."""
        from PySide6.QtGui import QColor, QImage, QPainter
        from illustration import comic as C
        for end in ((200, 60), (120, 90), (0, 95), (100, 200)):
            t = C.tube([(0, 0), (100, 0), end], [22, 18, 14])
            self.assertEqual(len(t.subs()), 1)
            a, b = VR.subs_qpath(t.subs()), VR.subs_qpath(t.subs((-10, -4)))
            for q in (0, 1), (100, 0), end:
                self.assertTrue(a.contains(__import__("PySide6.QtCore", fromlist=["QPointF"]).QPointF(*q)))
            pic = [QImage(260, 260, QImage.Format_Grayscale8) for _ in (a, b)]
            for im, path in zip(pic, (a, b)):
                im.fill(0)
                q = QPainter(im)
                q.translate(30, 30)
                q.fillPath(path, QColor("white"))
                q.end()
            out = sum(pic[1].pixelColor(x, y).value() > 0 and not pic[0].pixelColor(x, y).value() for x in range(260) for y in range(260))
            self.assertLess(out, 30)


class TestEscena(Tmp):
    def setUp(self):
        super().setUp()
        self.vd = SC.build("Prueba", A.character())

    def test_capas(self):
        names = [n["name"] for n in VM.layers(self.vd)]
        self.assertEqual(names, ["Personaje", "Guía", "Boceto", "Color", "Sombras", "Tinta"])
        g = SC.layer_of(self.vd, D.ROLE)
        self.assertTrue(g["locked"])
        self.assertTrue(VM.layers(self.vd)[4]["clip"])
        blank = SC.build("Nada", None)
        self.assertEqual([n["name"] for n in VM.layers(blank)], list(SC.LAYERS))
        only = SC.build("Calcar", A.character(), figure=False)
        self.assertIsNone(SC.layer_of(only, SC.ROLE))

    def test_la_guia_no_sale_nunca(self):
        """Ni en imagen, ni en SVG, ni en PDF, ni en EPS: por ninguno de los exportadores de VECTOR."""
        import vector_export as VE
        import vector_pdf as VPDF
        without = copy.deepcopy(self.vd)
        without["root"]["children"] = [n for n in without["root"]["children"] if n.get("pf_role") != D.ROLE]
        self.assertEqual(VR.render_image(self.vd, 0, .2), VR.render_image(without, 0, .2))
        self.assertEqual(VS.to_svg(self.vd), VS.to_svg(without))
        self.assertNotIn(D.COLOR.lower(), VS.to_svg(self.vd).lower())
        for ext, fn in ((".pdf", lambda d, p: VPDF.export_pdf(d, p)), (".eps", lambda d, p: VE.export(d, p))):
            a, b = (os.path.join(self.cfg, n + ext) for n in "ab")
            fn(self.vd, a), fn(without, b)
            if ext == ".eps":
                a, b = (next(os.path.join(self.cfg, n) for n in os.listdir(self.cfg) if n[0] == k and n.endswith(ext)) for k in "ab")
            self.assertAlmostEqual(os.path.getsize(a), os.path.getsize(b), delta=8)
        guide = dict(self.vd, root=dict(self.vd["root"], children=[SC.layer_of(self.vd, D.ROLE)]))
        self.assertEqual(VR.render_image(guide, 0, .2, True), VR.render_image(SC.build("x", None), 0, .2, True))
        from PySide6.QtGui import QImage, QPainter
        im = QImage(480, 480, QImage.Format_ARGB32_Premultiplied)
        im.fill(0)
        q = QPainter(im)
        q.scale(.2, .2)
        VR.paint_document(q, guide, screen=True)                                    # en el lienzo sí se ve
        q.end()
        self.assertIsNotNone(IM.cropped(im))

    def test_cambiar_la_postura_no_toca_lo_pintado(self):
        import numpy as np
        ink = VM.layers(self.vd)[-1]
        r = VRA.make(100, 100, 300, 300)
        VRA.from_rgba(r, np.full((300, 300, 4), 200, np.uint8))
        ink["children"].append(r)
        ink["children"].append(VM.line(0, 0, 500, 500))
        before = copy.deepcopy(ink)
        self.assertEqual(SC.painted(self.vd), ["Tinta"])
        old = SC.signature(SC.layer_of(self.vd, SC.ROLE))
        out = SC.update(self.vd, dict(A.character(), pose=A.pose_by("correr")))
        self.assertEqual(out["kept"], "")
        self.assertEqual(VM.layers(self.vd)[-1], before)
        self.assertNotEqual(SC.signature(SC.layer_of(self.vd, SC.ROLE)), old)
        self.assertEqual(len(VM.layers(self.vd)), 6)

    def test_lo_retocado_a_mano_se_guarda(self):
        p = os.path.join(self.cfg, "a.pfvector")
        VM.save(self.vd, p)
        vd = VM.load(p)
        self.assertEqual(SC.update(vd, A.character())["kept"], "")                  # guardar y abrir no es retocar
        lay = SC.layer_of(vd, SC.ROLE)
        lay["opacity"] = .5
        self.assertEqual(SC.update(vd, A.character())["kept"], "")                  # la opacidad de la capa, tampoco: se respeta
        self.assertEqual(SC.layer_of(vd, SC.ROLE)["opacity"], .5)
        mine = next(n for n, _p, _d in VM.walk(SC.layer_of(vd, SC.ROLE)) if n["name"] == "Ropa")
        mine["style"]["fill"] = "#123456"
        out = SC.update(vd, dict(A.character(), pose=A.pose_by("saltar")))
        self.assertIn("retocado a mano", out["kept"])
        kept = next(n for n in VM.layers(vd) if n["name"] == out["kept"])
        self.assertFalse(kept["visible"])
        self.assertIn("#123456", json.dumps(kept))
        self.assertEqual(sum(n.get("pf_role") == SC.ROLE for n in VM.layers(vd)), 1)
        self.assertEqual(SC.update(vd, A.character())["kept"], "")

    def test_ida_y_vuelta_svg(self):
        g, rep = VS.parse_svg(VS.to_svg(self.vd), untrusted=True)
        self.assertGreater(sum(1 for _ in VM.walk(g)), 40)


class TestProyecto(Tmp):
    def test_guardar_abrir_duplicar(self):
        import numpy as np
        doc = IM.new_project("Ana", A.character("maga"))
        ST.save(self.cfg, doc)
        d = ST.project_dir(self.cfg, doc["id"])
        IM.create_drawing(doc, d)
        self.assertEqual(ST.load(self.cfg, doc["id"])["character"], doc["character"])
        vd = IM.load_drawing(d)
        r = VRA.make(0, 0, 256, 256)
        VRA.from_rgba(r, np.full((256, 256, 4), 255, np.uint8))
        VM.layers(vd)[-1]["children"].append(r)
        VRA.save_all(vd, os.path.join(self.cfg, "vectores", "recursos"))
        VM.save(vd, IM.drawing_path(d))
        new = ST.duplicate(self.cfg, doc)
        n, = VRA.raster_nodes(IM.load_drawing(ST.project_dir(self.cfg, new["id"])))
        self.assertNotEqual(n["id"], r["id"])
        self.assertTrue(os.listdir(n["src"]))
        self.assertEqual(IM.sync(doc, d)["painted"], ["Tinta"])
        with self.assertRaises(ValueError):
            IM.normalize({"format": "otra"})
        with self.assertRaises(ValueError):
            IM.normalize(dict(doc, version=99))

    def test_lo_mio(self):
        p = ST.save_pose(self.cfg, A.mirror(A.pose_by("correr")), "Correr / al revés")
        q = ST.save_pose(self.cfg, A.pose_by("andar"), "Correr / al revés")
        self.assertNotEqual(p["id"], q["id"])
        self.assertEqual(len(ST.own_poses(self.cfg)), 2)
        self.assertTrue(ST.drop_pose(self.cfg, p["id"]))
        self.assertFalse(ST.drop_pose(self.cfg, "../../x"))
        self.assertEqual([x["id"] for x in ST.own_poses(self.cfg)], [q["id"]])
        ST.save_character(self.cfg, A.character(), "Lía")
        c, = ST.own_characters(self.cfg)
        self.assertEqual((c["name"], c["group"]), ("Lía", "Los míos"))
        with open(os.path.join(self.cfg, "illustration", "personajes", "roto.json"), "w") as f:
            f.write("{")
        self.assertEqual(len(ST.own_characters(self.cfg)), 1)

    def test_sacar(self):
        from PIL import Image
        doc = IM.new_project("Ana", A.character())
        d = os.path.join(self.cfg, "p")
        IM.create_drawing(doc, d)
        vd = IM.load_drawing(d)
        p = IM.export_png(vd, os.path.join(self.cfg, "a.png"), 1)
        with Image.open(p) as im:
            self.assertEqual(im.mode, "RGBA")
            self.assertEqual(im.getpixel((0, 0))[3], 0)
            self.assertLess(im.size[0], SC.SIDE * .7)                               # recortada a lo que ocupa
        IM.export_svg(vd, os.path.join(self.cfg, "a.svg"))
        with self.assertRaises(ValueError):
            IM.export_png(SC.build("x", None), os.path.join(self.cfg, "b.png"))
        self.assertFalse([n for n in os.listdir(self.cfg) if n.endswith(".part")])

    def test_hoja(self):
        doc = IM.new_project("Exploradora", A.character())
        d = os.path.join(self.cfg, "p")
        IM.create_drawing(doc, d)
        sh = IM.sheet_document(doc, d)
        self.assertEqual([n["name"] for n in VM.layers(sh)], ["Título", "Posturas", "Caras", "Colores"])
        for lay in VM.layers(sh):
            import vector_geom as VG
            x0, y0, x1, y1 = VG.visual_bbox(sh, lay["id"])
            self.assertTrue(0 <= x0 and 0 <= y0 and x1 <= SH.W and y1 <= SH.H, (lay["name"], x0, y0, x1, y1))
        texts = [n["text"] for n, _p, _d in VM.walk(sh["root"]) if n["type"] == "text"]
        for t in ("Exploradora", "De pie", "Correr", "Risa", "Piel", "Paja"):
            self.assertIn(t, texts)
        self.assertNotIn(D.COLOR, json.dumps(sh))
        vd = IM.load_drawing(d)
        VM.layers(vd)[-1]["children"].append(VM.line(0, 0, 500, 500))
        VM.save(vd, IM.drawing_path(d))
        self.assertIn("Mi dibujo", json.dumps(IM.sheet_document(doc, d), ensure_ascii=False))
        pdf = IM.export_pdf(sh, os.path.join(self.cfg, "a.pdf"))
        import production as PR
        info = PR.inspect_pdf(pdf)
        self.assertEqual(info["pages"], 1)
        w, h = info["page_sizes_pt"][0]
        self.assertAlmostEqual(w / 72 * 25.4, 297, delta=1)
        self.assertAlmostEqual(h / 72 * 25.4, 210, delta=1)
        self.assertEqual(SH.clean({"poses": ["nada", {"ln": 3}], "moods": ["risa", "risa"]})["moods"], ["risa"])


class Host:
    """El Shell, reducido a prestar la VectorView de verdad."""

    def __init__(self, cfg):
        import vector as V
        self.vector, self.holder, self.went = V.VectorView(cfg), None, []

    def borrow_view(self, env, holder):
        self.holder = holder
        return self.vector

    def return_views(self):
        h, self.holder = self.holder, None
        if h is not None:
            h.release_view("vector", self.vector)

    def switch(self, env):
        self.went.append(env)
        return True


class TestFondo(Tmp):
    def test_puntos_solo_si_se_piden(self):
        c = A.character("exploradora", "comic")
        vd = SC.build("Prueba", c)
        self.assertEqual(vd["root"]["children"][0]["pf_role"], SC.BACK)
        self.assertEqual(SC.painted(vd), [])
        out = os.path.join(self.cfg, "a.png")
        from PySide6.QtGui import QImage
        IM.export_png(vd, out, .2)
        self.assertEqual(QImage(out).pixelColor(1, 1).alpha(), 0)
        IM.export_png(vd, out, .2, back=True)
        im = QImage(out)
        self.assertEqual((im.width(), im.pixelColor(1, 1).name().upper()), (480, c["back"]["colors"][0]))
        IM.export_svg(vd, out + ".svg")
        with open(out + ".svg", encoding="utf-8") as f:
            self.assertNotIn(c["back"]["colors"][1].lower(), f.read().lower())
        self.assertEqual(SC.update(vd, dict(c, back={"kind": "nada", "colors": c["back"]["colors"]}))["kept"], "")
        self.assertIsNone(SC.layer_of(vd, SC.BACK))
        SC.update(vd, A.character("abuelo", "comic"))
        self.assertEqual(vd["root"]["children"][0]["children"][0]["style"]["fill"], "#FFE766")


class TestVentana(Tmp):
    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QSettings
        from illustration.view import IllustrationView
        QSettings("PhootFlow", "PhootFlow").remove("illustration/last")
        self.host = Host(self.cfg)
        self.v = IllustrationView(self.cfg, self.host)
        self.said = []
        self.v._info = self.said.append
        self.v._confirm = lambda _t: True
        self.addCleanup(self.v.deleteLater)
        self.addCleanup(self.v.shutdown)

    def begin(self, cid="exploradora"):
        self.v.choose(cid)
        self.v.start()
        return self.v.doc

    def paint_line(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        c = self.host.vector.canvas
        c.resize(800, 600)
        c.fit_artboard(0)
        a, b = (QPoint(*(int(t) for t in c.to_screen(*q))) for q in ((400, 400), (900, 900)))
        QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, a)
        for i in range(1, 6):
            QTest.mouseMove(c, a + (b - a) * i / 5)
        QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, b)

    def test_comic(self):
        v = self.v
        v.style_chips["comic"].click()
        self.assertEqual(len(v.tiles), 21)                                          # la hoja en blanco y los veinte
        v.choose("corredora")
        self.assertFalse(v.d_back.isHidden())
        v.back_chips["liso"].click()
        self.assertEqual(v.draft["back"]["kind"], "liso")
        v._fill_look()
        self.assertIn("De cintura para arriba", [a.text() for a in v.look_menu.actions()])
        v.start()
        self.assertEqual((v.doc["character"]["style"], v.doc["character"]["back"]["kind"]), ("comic", "liso"))
        v.frame.go("poses")
        v.moods2["enfado"].click()
        self.assertEqual(v.doc["character"]["face"]["mood"], "enfado")
        self.assertTrue(v.moods["enfado"].isChecked())
        v.frame.go("colors")
        v._pick = lambda _now, _t: "#123456"
        v._change_color("top", "Camiseta")
        self.assertEqual((v.doc["character"]["look"]["top"], v.before["look"]["top"] == "#123456"), ("#123456", False))
        v._change_shade("top", "Camiseta")
        self.assertEqual(v.doc["character"]["look"]["shades"], {"top": "#123456"})
        v._paint_look({"ink": 1.6}, "Grosor de la línea")
        self.assertAlmostEqual(v.b_ink.value() if hasattr(v.b_ink, "value") else 1.6, 1.6, 1)
        for _ in range(3):
            v.undo()
        self.assertEqual(v.doc["character"]["look"], v.before["look"])
        for f in (v.k_pieces, v.st_pose, v.f_mine):
            f.resize(200, 500)
            self.assertFalse(f.grab().isNull())
        v.frame.go("sheet")
        self.assertFalse(v.c_back.isHidden())
        out = os.path.join(self.cfg, "f.png")
        v._path = lambda *_a: out
        v.c_back.setChecked(True)
        v.export()
        from PySide6.QtGui import QImage
        self.assertEqual(QImage(out).pixelColor(2, 2).alpha(), 255)
        v.outs["svg"].click()
        self.assertTrue(v.c_back.isHidden())
        v.frame.go("panel")
        v.choose("doc")
        v._restyle("plano")
        self.assertEqual(v.doc["character"]["style"], "plano")
        self.assertTrue(v.d_back.isHidden())
        v.frame.go("colors")
        self.assertTrue(v.k_draw.isHidden())                                        # línea y sombra, solo en el cómic

    def test_empezar(self):
        v = self.v
        self.assertEqual(len(v.tiles), 10)                                          # la hoja en blanco y los nueve
        self.assertFalse(v.frame.nav.item(1).flags() & __import__("PySide6.QtCore", fromlist=["Qt"]).Qt.ItemIsEnabled)
        self.assertEqual([k for k, b in v.style_chips.items() if b.isEnabled()], ["plano", "comic"])
        v.choose("maga")
        v._look(top="#112233", hair="moño")
        v.start()
        self.assertEqual((v.doc["name"], v.doc["character"]["look"]["top"], v.doc["character"]["look"]["hair"]), ("Maga", "#112233", "moño"))
        self.assertEqual(v.frame.current(), "measures")
        self.assertEqual(A.character("maga")["look"]["hair"], "largo")              # el de fábrica no cambia
        v.frame.go("panel")
        self.assertEqual(v.chosen, "doc")
        first = v.doc["id"]
        self.begin("robot")
        self.assertNotEqual(v.doc["id"], first)
        self.assertEqual(len(ST.list_projects(self.cfg)), 2)
        v.filters["Animales"].click()
        self.assertEqual(list(v.tiles), ["zorro"])

    def test_medidas_y_posturas_con_deshacer(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        v = self.v
        self.begin()
        v.ages["bebe"].click()
        self.assertEqual(v.doc["character"]["body"]["heads"], 4)
        v.bars["shoulders"].s.setValue(120)
        self.assertEqual(v.doc["character"]["body"]["shoulders"], 1.2)
        v.undo()
        self.assertNotEqual(v.doc["character"]["body"]["shoulders"], 1.2)
        v.frame.go("poses")
        v.pose_cards["correr"].click()
        st = v.st_pose
        st.resize(600, 500)
        q = st.to_view(*A.point(st.joints(), "W1")).toPoint()
        n = len(v.hist.labels())
        QTest.mousePress(st, Qt.LeftButton, Qt.NoModifier, q)
        for i in range(1, 9):
            QTest.mouseMove(st, q + QPoint(-4 * i, 6 * i))
        QTest.mouseRelease(st, Qt.LeftButton, Qt.NoModifier, q + QPoint(-32, 48))
        self.assertEqual(len(v.hist.labels()), n + 1)                               # un arrastre, un paso
        self.assertEqual(v.j_name.text(), "MUÑECA DERECHA")
        self.assertFalse(any(c.isChecked() for c in v.pose_cards.values()))
        v.undo()
        self.assertTrue(v.pose_cards["correr"].isChecked())
        p = v.doc["character"]["pose"]
        p["fa"][1] = p["ua"][1] + 175
        v._refresh()
        self.assertIn("El codo se dobla demasiado", v.n_force.t.text())
        v._ask = lambda *_: "La mía"
        v._save_pose()
        self.assertEqual(v.doc["character"]["pose"]["name"], "La mía")
        self.assertEqual(len(v.pose_cards), 9)

    def test_cara_y_manos(self):
        v = self.v
        self.begin()
        v.frame.go("face")
        v.moods["risa"].click()
        v.hand_cards["senalar"].click()
        v.sides[0].click()
        v.b_hturn.s.setValue(12)
        c = v.doc["character"]
        self.assertEqual((c["face"]["mood"], c["hands"][1]["shape"], c["hands"][0]["turn"]), ("risa", "senalar", 12))
        v._turn_face()
        self.assertEqual(v.doc["character"]["hands"][0]["shape"], "senalar")

    def test_pintar_y_volver(self):
        v = self.v
        self.begin()
        v.frame.go("paint")
        vv = self.host.vector
        self.assertIs(v.paint.view, vv)
        lay = lambda: VM.find(vv.doc, vv.canvas.active_layer)[0]["name"]  # noqa: E731
        self.assertEqual(lay(), "Tinta")
        v.paint.use("pf.pencil")
        self.assertEqual((lay(), vv.canvas.tool), ("Boceto", "paint"))
        v.paint.b_steady.click()
        self.assertEqual(vv.canvas.raster.brush["stab"], 5)
        v.paint.use("pf.ink")
        v.paint.set_color("#aa0000")
        self.assertEqual(vv.canvas.brush_color(), "#AA0000")
        self.paint_line()
        v.frame.go("poses")                                                         # se devuelve el lienzo y todo queda guardado
        self.assertIsNone(v.paint.view)
        self.assertIsNone(self.host.holder)
        self.assertEqual(v._painted(), ["Tinta"])
        self.assertIn("Tinta", v.n_paint.s.text())
        before = json.dumps(VM.layers(IM.load_drawing(v._pdir()))[-1])
        v.pose_cards["saltar"].click()
        v.frame.go("sheet")
        vd = IM.load_drawing(v._pdir())
        self.assertEqual(json.dumps(VM.layers(vd)[-1]), before)
        self.assertEqual(vd["ilu_state"], IM.state_of(v.doc))
        self.assertIsNotNone(v.sheet_pic.pm)
        self.assertFalse(v.s_chips["drawing"].isHidden())

    def test_la_guia_del_lienzo_se_respeta(self):
        v = self.v
        self.begin()
        v.frame.go("paint")
        vv = self.host.vector
        g = SC.layer_of(vv.doc, D.ROLE)
        vv._do("Ocultar", lambda tx: tx.set(g, "visible", False))
        v.frame.go("measures")
        self.assertFalse(v.doc["guide"]["visible"])
        v.ages["heroe"].click()
        v.frame.go("paint")
        self.assertFalse(SC.layer_of(vv.doc, D.ROLE)["visible"])

    def test_deshacer_tambien_rehace_el_dibujo(self):
        v = self.v
        self.begin()
        v.frame.go("poses")
        v._sync()
        a = IM.load_drawing(v._pdir())["ilu_state"]
        v.pose_cards["correr"].click()
        v._sync()
        self.assertNotEqual(IM.load_drawing(v._pdir())["ilu_state"], a)
        v.undo()
        v._sync()
        self.assertEqual(IM.load_drawing(v._pdir())["ilu_state"], a)

    def test_hoja_y_guardar(self):
        import free_export as FE
        v = self.v
        self.begin()
        v.frame.go("sheet")
        v.s_chips["moods"].click()
        self.assertEqual(v.doc["sheet"]["moods"], [])
        out = {}
        v._path = lambda name, kind: out.setdefault("p", os.path.join(self.cfg, name))
        for k in ("png", "pdf", "svg"):
            out.clear()
            v.outs[k].click()
            p = v.export()
            self.assertTrue(os.path.getsize(p) > 500, k)
        self.assertEqual([e["format"] for e in v.doc["exports"]], ["png", "pdf", "svg"])
        self.assertEqual(self.said, [])
        import entitlements as EN
        import free_export_ui as FEU
        old = FEU._show
        FEU._show = lambda _p, _t, text, _b: self.said.append(text) or 0
        FE.set_source(lambda: EN.Entitlements({"v": 2, "derechos": [], "uso": {"vector": "gratuita"}, "limites": {"export_max_px": 900}}))
        try:
            if FE.blocked("vector", FE.PRINT):
                v.outs["pdf"].click()
                self.assertEqual(v.export(), "")
                self.assertTrue(self.said)
        finally:
            FE.set_source(None)
            FEU._show = old

    def test_usar_en_otro_modulo(self):
        import shell_open as SO
        v = self.v
        self.begin()
        put = []

        class Fashion:
            def add_design(self, p, quiet=False):
                put.append(p)
                return len(put) > 1
        self.host.fashion = Fashion()
        self.assertFalse(v.use_in("fashion"))
        self.assertIn("FASHION", self.said[-1])
        self.assertTrue(v.use_in("fashion"))
        self.assertEqual(put[1], IM.drawing_path(v._pdir()))
        self.assertEqual(os.path.basename(put[1]), "Exploradora.pfvector")
        self.assertEqual(self.host.went, ["fashion", "fashion"])
        self.assertFalse(SO.place_in(self.host, "nada", put[1])[0])
        import graphics_vector_link as GL
        a = GL.vector_sig(put[1])
        v.pose_cards["correr"].click()
        v._sync()
        self.assertNotEqual(GL.vector_sig(put[1]), a)                               # allí avisará de que ha cambiado

    def test_versiones_mios_y_papelera(self):
        v = self.v
        self.begin()
        v._ask = lambda *_: "Ana"
        v.save_mine()
        self.assertIn("mi-ana", v.tiles if v.frame.current() == "panel" else [c["id"] for c in ST.own_characters(self.cfg)])
        v.save_version()
        self.assertEqual(ST.versions(self.cfg, v.doc["id"])[0]["label"], "Ana")
        pid = v.doc["id"]
        v.delete()
        self.assertIsNone(v.doc)
        self.assertEqual(v.frame.current(), "panel")
        r, = ST.deleted_projects(self.cfg)
        ST.restore_deleted(self.cfg, r["folder"])
        self.assertTrue(v.open_project(pid))

    def test_hoja_en_blanco(self):
        v = self.v
        self.begin("blank")
        self.assertEqual(v.frame.current(), "paint")
        self.assertIsNone(v.doc["character"])
        self.paint_line()
        for k in ("measures", "poses", "face", "sheet", "panel"):
            v.frame.go(k)
        self.assertEqual(v._painted(), ["Tinta"])

    def test_cabe_en_1366(self):
        v = self.v
        self.begin()
        for k in ("panel", "measures", "poses", "face", "paint", "sheet"):
            v.frame.go(k)
            app.processEvents()
            self.assertLessEqual(v.minimumSizeHint().width(), 1290, k)
        v.paint.view or v.frame.go("paint")
        v.paint.b_more.click()
        app.processEvents()
        self.assertLessEqual(v.minimumSizeHint().width(), 1290)
        self.assertTrue(v.paint.side.isHidden())

    def test_registro(self):
        from workspaces import registry as R
        w = R.get("illustration")
        self.assertTrue(w.functional and R.reserved(w))
        self.assertEqual(R.load_errors(), {})


if __name__ == "__main__":
    unittest.main()
