"""ILLUSTRATION STUDIO y el cuerpo 3D común (D-365, D-374, D-380): la postura del dibujo en el esqueleto, el modelo para calcar y su capa.
El modelo va siempre vestido: aquí también se comprueba."""
import copy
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
        for k, v in m["same"].items():                                              # D-387: el cuerpo toma las del personaje
            self.assertAlmostEqual(v, 1, delta=.06, msg=k)
        long = B.match(dict(c, body=dict(c["body"], legs=1.2)))
        self.assertGreater(B.lengths_3d(long["spec"])["thigh"], B.lengths_3d(m["spec"])["thigh"])
        jump = B.match(dict(c, pose=A.pose_by("saltar")))
        self.assertTrue(any("salto" in n for n in jump["notes"]))
        self.assertTrue(any("Pierna" in n for n in jump["notes"]))

    def test_proporciones_de_todos(self):
        """Cada personaje que puede ser 3D: sus medidas, su altura exacta, y sigue siendo una persona adulta."""
        from body3d import toon
        import numpy as np
        for c in A.characters("comic"):
            if B.can_be_3d(c):
                continue
            for sex in BF.SEX:
                s = B.spec_of(c, sex)
                f = BF.figure(s)
                self.assertAlmostEqual(float(np.ptp(f.body[:, 1])), BF.HEIGHT[sex], 3)
                self.assertAlmostEqual(toon.heads(f), c["body"]["heads"], delta=.15)
                self.assertGreater(toon.legs(f), .4)
                for k, v in B.match(c, sex)["same"].items():
                    self.assertAlmostEqual(v, 1, delta=.09, msg=f"{c['id']} {sex} {k}")

    def test_seguir_al_personaje(self):
        c = A.character("exploradora", "comic")
        m = T.clean({"spec": {"sex": "female"}})
        s = T.follow(m, c)
        self.assertGreater(s["toon"]["head"], 1.2)
        self.assertEqual(T.follow(dict(m, spec=s), c), s)                           # repetirlo no lo cambia
        self.assertNotIn("toon", T.follow(dict(m, spec=s, like=False), c))
        self.assertNotIn("toon", T.follow(dict(m, spec=s), A.character("nina", "comic")))
        self.assertNotIn("toon", T.follow(dict(m, spec=s), None))
        # unas medidas de muñeco escritas en el archivo: sale el cuerpo de una persona
        bad = dict(m, spec=dict(s, toon={"head": 1.9, "thigh": .7, "calf": .7}))
        self.assertEqual(T.figure(bad).spec.get("toon"), None)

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
                m = T.start(None, sex)
                m["spec"] = B.spec_of(A.character("maga", "comic"), sex)            # también con las proporciones de cómic
                sc = p.scene(m, lines)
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

class FakePainter:
    """Como el de verdad pero sin OpenGL: una mancha del color del papel del modelo."""
    ok, why = True, ""
    made = []

    def __init__(self, folder=None):
        self.asked = []
        FakePainter.made.append(self)

    def view(self, m):
        return T.View(m)

    def picture(self, m, side, samples=1, lines=None):
        self.asked.append((side, samples))
        return flat()

    def crop(self, m, w, h, samples=1):
        return flat().scaled(w, h)

    def close(self):
        pass


class TestVentana(unittest.TestCase):
    def setUp(self):
        from unittest import mock
        from PySide6.QtCore import QSettings
        from illustration.view import IllustrationView
        from tests.test_illustration import Host
        self.cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.cfg, True)
        QSettings("PhootFlow", "PhootFlow").remove("illustration/last")
        for p in (mock.patch.object(T, "Painter", FakePainter),):
            p.start()
            self.addCleanup(p.stop)
        self.host = Host(self.cfg)
        self.v = IllustrationView(self.cfg, self.host)
        self.v._info, self.v._confirm = (lambda _t: None), (lambda _t: True)
        self.addCleanup(self.v.deleteLater)
        self.addCleanup(self.v.shutdown)
        self.p = self.v.p_model

    def wait(self, ok, secs=40):
        import time
        end = time.time() + secs
        while not ok() and time.time() < end:
            app.processEvents()
            time.sleep(.01)
        self.assertTrue(ok())

    def begin(self, cid="abuelo"):
        self.v.style_chips["comic"].click()
        self.v.choose(cid)
        self.v.c_model.setChecked(True)
        self.v.start()
        self.wait(lambda: self.p.ready and self.v.doc["model"] and not self.p._want)

    def test_sin_el_cuerpo_se_ofrece(self):
        from unittest import mock
        self.v.choose("exploradora")
        self.v.start()
        with mock.patch.object(source, "ready", return_value=False), mock.patch.object(source, "install") as get:
            self.v.frame.go("model")
            self.assertEqual(self.p.root.currentIndex(), 0)
            self.assertFalse(self.p.b_get.isHidden())
            get.assert_not_called()                                                 # nada se descarga solo
            self.assertIsNone(self.p.image(T.clean({})))
        self.assertIsNone(self.v.doc["model"])

    def test_sin_opengl_se_dice(self):
        from unittest import mock
        self.v.choose("exploradora")
        self.v.start()
        with mock.patch.object(source, "ready", return_value=True), mock.patch.object(FakePainter, "ok", False), \
                mock.patch.object(FakePainter, "why", "Este equipo no puede"):
            self.v.frame.go("model")
        self.assertEqual((self.p.root.currentIndex(), self.p.miss_text.text()), (0, "Este equipo no puede"))
        self.assertTrue(self.p.b_get.isHidden())

    @unittest.skipUnless(source.ready(), "sin los archivos del cuerpo")
    def test_empezar_calcando(self):
        self.begin()
        doc = self.v.doc
        self.assertEqual((self.v.frame.current(), doc["figure"], doc["guide"]["visible"]), ("model", False, False))
        self.assertEqual((doc["model"]["spec"]["sex"], doc["model"]["from"]), ("male", doc["character"]["pose"]["id"]))
        self.p.lights["lado"].click()
        self.p.go("trace")
        self.p.looks["entero"].click()
        self.assertEqual((T.light_of(doc["model"]), doc["model"]["look"]), ("lado", "entero"))
        self.p.b_op.s.setValue(12)
        self.assertAlmostEqual(self.v.doc["model"]["opacity"], .6)
        self.assertFalse(self.p.b_fashion.isEnabled())
        self.p.steps["trace"].primary.click()
        self.assertEqual(self.v.frame.current(), "paint")
        vd = IM.load_drawing(self.v._pdir())
        g = SC.layer_of(vd, SC.MODEL)
        self.assertEqual((g["locked"], g["opacity"], g["visible"]), (True, 1, True))
        self.assertIsNone(SC.layer_of(vd, SC.ROLE))
        n = len(self.p.painter.asked)
        self.v.frame.go("sheet")
        self.v.frame.go("paint")
        self.assertEqual(len(self.p.painter.asked), n)                              # sin cambios no se vuelve a pintar

    @unittest.skipUnless(source.ready(), "sin los archivos del cuerpo")
    def test_cuerpo_postura_y_deshacer(self):
        from PySide6.QtCore import QPoint, Qt
        from PySide6.QtTest import QTest
        self.begin("exploradora")
        self.assertEqual(self.v.doc["model"]["spec"]["sex"], "female")
        self.p.sexes["male"].click()
        self.p.kinds["heavy"].click()
        self.assertEqual((self.v.doc["model"]["spec"]["sex"], self.p.kinds["heavy"].title), ("male", "Grueso"))
        self.p.b_tall.s.setValue(190)
        self.assertEqual(self.v.doc["model"]["spec"]["height_mm"], 1900)
        toon = self.v.doc["model"]["spec"]["toon"]
        self.p.likes[False].click()
        self.assertNotIn("toon", self.v.doc["model"]["spec"])
        self.p.likes[True].click()
        self.assertEqual(self.v.doc["model"]["spec"]["toon"], toon)
        self.p.pose_cards["senalar"].click()
        self.assertEqual(self.v.doc["model"]["from"], "senalar")
        st, was = self.p.stage, copy.deepcopy(self.v.doc["model"])
        st.resize(500, 600)
        a = st.to_view(*st.view.handles()["codo.L"]).toPoint()
        QTest.mousePress(st, Qt.LeftButton, Qt.NoModifier, a)
        QTest.mouseMove(st, a + QPoint(10, -20))
        QTest.mouseMove(st, a + QPoint(20, -40))
        QTest.mouseRelease(st, Qt.LeftButton, Qt.NoModifier, a + QPoint(20, -40))
        now = self.v.doc["model"]
        self.assertNotEqual(now["pose"], was["pose"])
        self.assertEqual((st.focus_key, now["from"]), ("codo.L", ""))
        self.assertIn("CODO IZQUIERDO", self.p.j_head.text().upper())
        self.v.b_undo.click()                                                       # un arrastre, un paso
        self.assertEqual(self.v.doc["model"], was)
        self.assertEqual(self.p.m, was)
        q = QPoint(12, 300)
        QTest.mousePress(st, Qt.LeftButton, Qt.NoModifier, q)
        QTest.mouseMove(st, q + QPoint(40, 0))
        QTest.mouseRelease(st, Qt.LeftButton, Qt.NoModifier, q + QPoint(40, 0))
        self.assertAlmostEqual(A.wrap(self.v.doc["model"]["yaw"] - was["yaw"]), -20)
        self.assertEqual(self.v.doc["model"]["pose"], was["pose"])
        self.p.remove()
        self.assertIsNone(self.v.doc["model"])

    @unittest.skipUnless(source.ready(), "sin los archivos del cuerpo")
    def test_la_bola_de_la_luz(self):
        self.begin()
        b = self.p.ball
        b.resize(200, 176)
        for yaw, pitch in ((32, 52), (-78, 14), (0, 0), (90, 0), (120, 20)):
            b.set(yaw, pitch)
            q = b.spot()
            b._to(q)
            got = self.v.doc["model"]["light"]
            self.assertAlmostEqual(got[0], yaw, delta=1.5)
            self.assertAlmostEqual(got[1], pitch, delta=1.5)

    @unittest.skipUnless(source.ready(), "sin los archivos del cuerpo")
    def test_cambiar_las_medidas_cambia_el_modelo(self):
        self.begin("exploradora")
        was = self.v.doc["model"]["spec"]["toon"]
        self.v.doc["character"]["body"]["arms"] = .8
        self.v.frame.go("paint")
        self.assertLess(self.v.doc["model"]["spec"]["toon"]["upper_arm"], was["upper_arm"])
        self.v.doc["character"]["age"] = "nino"
        self.v.frame.go("model")
        self.assertNotIn("toon", self.v.doc["model"]["spec"])                       # un niño no pasa a 3D: el modelo es una persona adulta
        self.assertFalse(self.p.likes[True].isEnabled())
        self.assertIn("niño", self.p.l_adult.text())

    def test_la_edad(self):
        self.v.choose("exploradora")
        self.v.start()
        self.v.ages["nino"].click()
        self.assertEqual(self.v.doc["character"]["age"], "nino")
        self.assertTrue(B.can_be_3d(self.v.doc["character"]))
        self.v.ages["adulto"].click()
        self.assertFalse(B.can_be_3d(self.v.doc["character"]))


class TestGuardadas(unittest.TestCase):
    def test_estan_todas_y_son_las_de_ahora(self):
        for p in A.poses():
            self.assertTrue(B.quick(p) and B.quick(A.mirror(p)), p["name"])
        self.assertFalse(B.quick(dict(A.pose_by("correr"), ln=31.5)))

    @unittest.skipUnless(source.ready(), "sin los archivos del cuerpo")
    def test_calculada_otra_vez_da_lo_mismo(self):
        k = B.key_of(A.pose_by("senalar"))
        now, was = B._fit(k, None), B._known()[k]
        self.assertAlmostEqual(now["yaw"], was["yaw"], 3)
        for c, v in was["pose"].items():
            self.assertAlmostEqual(now["pose"][c], v, 2)


if __name__ == "__main__":
    unittest.main()
