"""ILLUSTRATION STUDIO y el cuerpo 3D común (D-365, D-374, D-380): la postura del dibujo en el esqueleto, el modelo para calcar y su capa.
El modelo va siempre vestido: aquí también se comprueba."""
import glob
import json
import math
import os
import shutil
import tempfile
import unittest

import tests._qt_env  # noqa: F401
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

import vector_model as VM
import vector_svg as VS
from body3d import figure as BF
from body3d import source
from body3d import wear as W
from illustration import anatomy as A
from illustration import body as B
from illustration import model as IM
from illustration import scene as SC
from illustration import tracing as T

app = QApplication.instance() or QApplication([])
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def flat(color="#335577"):
    im = QImage(300, 300, QImage.Format_RGBA8888)
    im.fill(QColor(color))
    return im


class TestDatos(unittest.TestCase):
    def test_limpio(self):
        m = T.clean({"spec": {"sex": "male", "height_mm": 1200}, "pose": {"elbow.": 500, "cola": 3}, "yaw": 270, "pitch": "x", "light": [1], "look": "?",
                     "opacity": float("nan"), "power": 9})
        self.assertEqual((m["spec"]["sex"], m["spec"]["height_mm"]), ("male", 1770))      # una altura de niño no se queda
        self.assertEqual(m["pose"], {"elbow.L": 145, "elbow.R": 145})
        self.assertEqual((m["yaw"], m["pitch"], m["light"], m["look"], m["opacity"], m["power"]), (-90, 4, [32, 52], "calcar", .4, 1))
        self.assertEqual(T.clean(m), m)
        self.assertEqual(T.light_of(m), "arriba")
        self.assertEqual(set(m), set(T.STATE))

    def test_quien_puede_ser_en_3d(self):
        ok = {c["id"] for c in A.characters("comic") if not B.can_be_3d(c)}
        self.assertEqual({c["id"] for c in A.characters("comic")} - ok, {"nina", "robot", "zorro"})
        self.assertIn("adultas", B.can_be_3d(A.character("nina")))
        self.assertEqual(A.clean_character({"age": "nino"})["age"], "nino")
        self.assertIn("muñeco", B.can_be_3d(A.clean_character({"body": {"heads": 3}})))
        self.assertEqual((B.bone("E1"), B.bone("H0"), B.bone("neck")), ("lowerarm01.L", "upperleg01.R", "neck01"))

    def test_nadie_pide_el_cuerpo_sin_ropa(self):
        for p in glob.glob(os.path.join(HERE, "illustration", "*.py")):
            with open(p, encoding="utf-8") as f:
                s = f.read()
            self.assertNotRegex(s, r"\bbare\s*=|W\.model\([^)]*,[^)]*,[^)]*\)\s*,\s*True", p)
            self.assertNotIn("BARE", s, p)


class TestCapa(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)

    def test_va_debajo_y_no_sale(self):
        doc = IM.new_project("Calcar", A.character("exploradora", "comic"), figure=False)
        self.assertIsNone(doc["model"])
        doc["model"] = T.clean({})
        IM.sync(doc, self.d)
        self.assertTrue(IM.model_stale(doc, self.d))
        IM.sync_model(doc, self.d, flat())
        self.assertFalse(IM.model_stale(doc, self.d))
        vd = IM.load_drawing(self.d)
        names = [n["name"] for n in VM.layers(vd)]
        self.assertEqual(names, ["Fondo", "Guía", "Modelo 3D", "Boceto", "Color", "Sombras", "Tinta"])
        g = SC.layer_of(vd, SC.MODEL)
        self.assertTrue(g["locked"])
        self.assertAlmostEqual(g["opacity"], .4)
        self.assertEqual(SC.painted(vd), [])                                        # no cuenta como dibujado
        self.assertNotIn("Modelo 3D", [n["name"] for n in VM.out_layers(vd)])
        out = os.path.join(self.d, "a.svg")
        IM.export_svg(vd, out)
        with open(out, encoding="utf-8") as f:
            self.assertNotIn("<image", f.read())
        with self.assertRaises(ValueError):                                         # sin nada dibujado, no hay imagen que guardar
            IM.export_png(vd, out + ".png")
        IM.export_png(vd, out + ".png", .1, back=True)
        self.assertNotEqual(QImage(out + ".png").pixelColor(20, 20).name(), "#335577")

    def test_cambiar_no_toca_lo_dibujado(self):
        doc = IM.new_project("Calcar", None)
        doc["model"] = T.clean({})
        IM.sync(doc, self.d)
        IM.sync_model(doc, self.d, flat())
        vd = IM.load_drawing(self.d)
        vd["root"]["children"][-1]["children"].append(VM.rect(10, 10, 50, 50))
        mine = json.dumps(vd["root"]["children"][-1], sort_keys=True)
        SC.layer_of(vd, SC.MODEL)["visible"] = False
        VM.save(vd, IM.drawing_path(self.d))
        self.assertTrue(IM.read_back(doc, self.d))                                  # apagarlo en el lienzo se recuerda
        self.assertFalse(doc["model"]["on"])
        self.assertFalse(IM.read_back(doc, self.d))
        doc["model"] = T.clean(dict(doc["model"], on=True, yaw=40))
        self.assertTrue(IM.model_stale(doc, self.d))
        IM.sync_model(doc, self.d, flat("#aa0000"))
        vd = IM.load_drawing(self.d)
        self.assertEqual(json.dumps(vd["root"]["children"][-1], sort_keys=True), mine)
        self.assertEqual(len(glob.glob(os.path.join(self.d, "dibujo", "modelo-*.png"))), 1)
        doc["model"]["look"] = "entero"
        doc["model"]["opacity"] = .4
        IM.sync_model(doc, self.d, flat())
        self.assertEqual(SC.layer_of(IM.load_drawing(self.d), SC.MODEL)["opacity"], 1)
        self.assertFalse(IM.read_back(doc, self.d))
        doc["model"] = None
        IM.sync_model(doc, self.d)
        self.assertIsNone(SC.layer_of(IM.load_drawing(self.d), SC.MODEL))
        self.assertEqual(glob.glob(os.path.join(self.d, "dibujo", "modelo-*.png")), [])
        VS.to_svg(IM.load_drawing(self.d), 0)


@unittest.skipUnless(source.ready(), "sin los archivos del cuerpo")
class TestCuerpo(unittest.TestCase):
    def test_las_ocho_posturas(self):
        for p in A.poses():
            f = B.fit(p)
            self.assertEqual(math.copysign(1, f["yaw"]) if f["yaw"] else 0, -p["side"], p["name"])
            worst = max(f["off"].values())
            self.assertLess(worst, 20 if p["id"] == "saltar" else 3.5, p["name"])

    def test_los_huesos_van_por_donde_el_dibujo(self):
        """Medido otra vez desde fuera, con el cuerpo ya movido y visto con la cámara del modelo."""
        for pid in ("saludar", "correr", "senalar"):
            c = A.character("abuelo", "comic")
            c["pose"] = A.pose_by(pid)
            v, J = T.View(T.start(c)), SC.skeleton(c)
            for a, b in ("SE", "EW", "HK", "KA"):
                for i in (0, 1):
                    p, q = v.point(B.bone(f"{a}{i}")), v.point(B.bone(f"{b}{i}"))
                    one = math.degrees(math.atan2(q[0] - p[0], q[1] - p[1]))
                    two = math.degrees(math.atan2(J[b][i][0] - J[a][i][0], J[b][i][1] - J[a][i][1]))
                    self.assertLess(abs(A.wrap(one - two)), 9, f"{pid} {a}{i}")      # la perspectiva cambia algún grado

    def test_medidas(self):
        c = A.character("exploradora", "comic")
        m = B.match(c)
        self.assertEqual(m["why"], "")
        for k in ("thigh", "calf", "trunk"):
            self.assertAlmostEqual(m["same"][k], 1, delta=.2)
        self.assertLess(m["same"]["upper_arm"], .75)                                # los brazos dibujados son más largos que los de nadie
        long = B.match(dict(c, body=dict(c["body"], legs=1.2)))
        self.assertGreater(B.lengths_3d(long["spec"])["thigh"], B.lengths_3d(m["spec"])["thigh"])
        jump = B.match(dict(c, pose=A.pose_by("saltar")))
        self.assertTrue(any("salto" in n for n in jump["notes"]))
        self.assertTrue(any("Pierna" in n for n in jump["notes"]))

    def test_pies_en_el_suelo_y_altura(self):
        v = T.View(T.clean({"spec": {"sex": "male"}, "pose": T.BB_STAND, "pitch": 0}))
        x, y = v.point("foot.L")
        self.assertTrue(SC.FLOOR - 140 < y < SC.FLOOR)
        top = v.at(v.joints["head"] + [0, BF.HEIGHT["male"] - v.f.joint("head")[1], 0])
        self.assertAlmostEqual(SC.FLOOR - top[1], SC.HEIGHT, delta=40)

    def test_tirar_de_un_punto(self):
        m = T.clean({"spec": {"sex": "male"}, "pose": T.BB_STAND, "yaw": -60})
        z = T.View(m).point("wrist.L")
        n = dict(m, **T.pull(m, "codo.L", (z[0] + 260, z[1] - 160)))
        self.assertGreater(T.value(n, "elbow.L"), T.value(m, "elbow.L") + 25)
        self.assertEqual({k: v for k, v in n["pose"].items() if k != "elbow.L"}, {k: v for k, v in m["pose"].items() if k != "elbow.L"})
        self.assertEqual(T.pull(m, "codo.L", z)["pose"]["elbow.L"], m["pose"]["elbow.L"])
        self.assertEqual(T.put(m, "arm_out.L", 170)["pose"]["arm_out.L"], 120)
        self.assertEqual((T.say("codo.R"), T.say("muneca.L"), T.say("cuello")), ("Codo derecho", "Muñeca izquierda", "Cuello"))
        self.assertLess(T.value(T.clean({}), "knee.L"), 25)

    def test_siempre_vestido(self):
        for sex in BF.SEX:
            p = T.Painter.__new__(T.Painter)                                        # sin OpenGL: solo la escena
            p.folder, p._model = None, ("", None)
            for lines in (False, True):
                sc = p.scene(T.start(None, sex), lines)
                names = {n["name"] for n in sc["nodes"]}
                self.assertEqual(names, {W.SKIN, W.WEAR, W.EYES})
                mat = next(m for m in sc["materials"].values() if m["name"] == W.WEAR)
                self.assertEqual((mat["opacity"], mat["alpha"]), (1, "opaque"))

    def test_pintado(self):
        p = T.Painter()
        if not p.ok:
            self.assertIn("tarjeta gráfica", p.why)
            self.skipTest("sin OpenGL")
        self.addCleanup(p.close)
        m = T.start(None, "male")
        im = p.picture(m, 400, 4)
        self.assertEqual((im.width(), im.pixelColor(2, 2).alpha()), (400, 0))
        self.assertGreater(im.pixelColor(200, 190).alpha(), 200)
        li = p.picture(dict(m, look="lineas"), 400, 4)
        self.assertLess(sum(li.pixelColor(200, y).alpha() > 128 for y in range(400)), 60)


if __name__ == "__main__":
    unittest.main()
