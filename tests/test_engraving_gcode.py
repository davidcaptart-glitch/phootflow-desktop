"""ENGRAVING STUDIO fase 4: máquina, recorrido, tiempo, vista previa y archivo G-code, leído y comparado con el diseño por
un lector propio. Nada se conecta con ninguna máquina. Con dibujos y fotos inventados."""
import copy
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

import vector_model as VM  # noqa: E402
from engraving import gcode as GC  # noqa: E402
from engraving import imageprep as IP  # noqa: E402
from engraving import machine as MC  # noqa: E402
from engraving import materials as MT  # noqa: E402
from engraving import model as EM  # noqa: E402
from engraving import operations as OP  # noqa: E402
from engraving import products as PR  # noqa: E402
from engraving import store as ES  # noqa: E402
from engraving import toolpath as TP  # noqa: E402

K = PR.MM_PX
LASER = {"name": "Diodo de prueba", "w_mm": 400, "h_mm": 400, "s_max": 1000, "laser_mode": True, "max_speed": 6000,
         "accel": 500}
RED, BLUE, GREEN = "#FF0000", "#0000FF", "#00AA00"


def fill(c):
    return VM.style(fill=c, stroke=None)


def line(c):
    return VM.style(fill=None, stroke=c, stroke_w=1)


def rect(x, y, w, h, st):
    return VM.rect(x * K, y * K, w * K, h * K, st=st)


class Case(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.cfg = os.path.join(self.dir, "cfg")
        self.doc = EM.new_project("Placa ñandú", "placa_puerta", self.cfg)
        ES.save(self.cfg, self.doc)
        self.pd = ES.project_dir(self.cfg, self.doc["id"])
        EM.create_design(self.doc, self.pd)
        self.size = PR.flat_size_mm(self.doc["product"])
        self.doc["material"] = OP.snapshot(MT.new_material("Arce", "madera_maciza"))

    def design(self, nodes, **ops):
        vd = EM.load_design(self.doc)
        next(n for n in VM.layers(vd) if not PR.is_guide(n))["children"] = nodes
        EM.save_design(self.doc, VM.normalize(vd))
        vd = EM.load_design(self.doc)
        OP.sync(self.doc, vd)
        base = {"image": (35, 3000, None), "fill": (45, 2400, .2), "line": (30, 1200, None), "cut": (90, 300, None)}
        for o in self.doc["operations"]:
            if o["key"].endswith(GREEN):
                o["kind"] = "cut"
            p, s, i = base[o["kind"]]
            o.update(power=p, speed=s, interval_mm=i, passes=1)
        OP.sort_default(self.doc)
        return vd

    def full(self):
        """Foto, relleno con hueco y a medio pisar, texto, línea curva, símbolo girado y corte con agujero."""
        src = os.path.join(self.dir, "f.png")
        a = np.tile(np.linspace(0, 255, 120).astype(np.uint8), (60, 1))
        Image.fromarray(a).save(src)
        W, H = self.size
        donut = VM.path([{"nodes": [{k: [x * K, y * K] for k in "pio"} for x, y in pts], "closed": True} for pts in
                         ([(40, 8), (60, 8), (60, 28), (40, 28)], [(46, 14), (54, 14), (54, 22), (46, 22)])],
                        st=dict(fill(RED), fill_rule="evenodd"))
        turned = VM.group([rect(0, 0, 12, 6, fill(RED))])
        turned["transform"] = [.8, .6, -.6, .8, 70 * K, 10 * K]
        img = VM.image(src, 6 * K, 6 * K, 24 * K, 12 * K)
        vd = self.design([img, donut, rect(56, 20, 10, 12, fill(RED)), turned,
                          VM.text("Refugio", 40 * K, 42 * K, size=5 * K, st=fill(RED)),
                          VM.ellipse(19 * K, 30 * K, 11 * K, 6 * K, st=line(BLUE)),
                          VM.line(6 * K, 38 * K, 34 * K, 22 * K, st=line(BLUE)),
                          rect(2, 2, W - 4, H - 4, line(GREEN)), VM.ellipse((W - 9) * K, 7 * K, 2.5 * K, 2.5 * K, st=line(GREEN))])
        IP.set_prep(self.doc, IP.image_nodes(vd)[0]["id"], {"method": "jarvis", "dpi": 127})
        return vd

    def plan(self, vd, place=(30, 40), **mc):
        return TP.build(self.doc, vd, dict(LASER, **mc), place)

    def codes(self, plan):
        return {i["code"] for i in plan.issues if i["level"] == "error"}


class TestMaquina(Case):
    def test_perfil_sin_inventar(self):
        self.assertEqual(len(MC.missing({})), 4)
        self.assertIsNone(MC.clean({})["laser_mode"])
        self.assertIsNone(MC.clean({"s_max": -3})["s_max"])
        self.assertEqual(MC.missing(LASER), [])
        got = MC.from_settings("$30=255\n$32=0\n$110=5000.000\n$111=4000.000\n$120=300\n$121=500\n$130=410\n$131=0\nok\n")
        self.assertEqual(got, {"s_max": 255, "laser_mode": False, "max_speed": 4000, "accel": 300, "w_mm": 410})
        self.assertIsNone(MC.overscan(MC.clean({}), 3000))
        self.assertAlmostEqual(MC.overscan(MC.clean(LASER), 3000), 50 * 50 / 1000 * 1.1 + .1, 2)

    def test_biblioteca(self):
        lib = MC.Library(self.cfg)
        m = lib.save(dict(LASER, mio=1))
        self.assertEqual(lib.get(m["id"])["mio"], 1)
        with open(os.path.join(lib.dir, "roto.json"), "w") as f:
            f.write("{")
        self.assertEqual(len(lib.all()), 1)
        self.assertTrue(lib.delete(m["id"]))
        self.assertFalse(lib.delete("../x"))
        self.assertEqual(lib.all(), [])


class TestRecorrido(Case):
    def test_archivo_igual_que_el_diseno(self):
        """La prueba principal: se escribe, se lee del disco con el lector y se compara con el dibujo de Vector."""
        vd = self.full()
        before = copy.deepcopy(vd)
        plan = self.plan(vd)
        self.assertTrue(plan.ok, plan.issues)
        self.assertEqual([x.op["kind"] for x in plan.legs], ["image", "fill", "line", "cut"])
        out = os.path.join(self.dir, "placa")
        rec = GC.save(self.doc, plan, out)
        self.assertEqual(vd, before)
        with open(rec["path"], encoding="ascii") as f:
            text = f.read()
        b = GC.read(text, LASER)
        self.assertEqual((b.problems, GC.compare(plan, b)), ([], []))
        self.assertIn("SIN PROBAR EN NINGUNA MAQUINA", text)
        self.assertNotIn("M3", text)
        # sin la foto (tramada), dibujo y quemado coinciden a menos de lo que separa una línea de otra
        nof = copy.deepcopy(vd)
        for lay in VM.layers(nof):
            lay["children"] = [n for n in lay["children"] if n["type"] != "image"]
        self.doc["operations"] = [o for o in self.doc["operations"] if o["key"] != "image"]
        p2 = self.plan(nof)
        d = GC.against_design(self.doc, nof, p2, GC.read(GC.write(p2), LASER))
        self.assertLess(max(d.values()), .35, d)
        # y si el archivo fuera otro, se nota
        moved = GC.read(re.sub(r"X(\d+)", lambda m: f"X{int(m[1]) + 2}", GC.write(p2)), LASER)
        self.assertGreater(GC.against_design(self.doc, nof, p2, moved)["extra_mm"], 1)

    def test_foto_punto_a_punto(self):
        vd = self.full()
        self.doc["operations"] = [o for o in self.doc["operations"] if o["key"] == "image"]
        plan = self.plan(vd)
        node = IP.image_nodes(vd)[0]
        res = IP.render(self.doc, node)
        m = GC.read(GC.write(plan), LASER).moves
        w, h = res.px
        got = np.full((h, w), 255, np.uint8)
        p = np.vstack([[0, 0], m[:-1, :2]])
        x0, top = 30 + 6, 40 + self.size[1] - 6
        for (ax, ay), q in zip(p, m):
            if q[2] > 0:
                self.assertAlmostEqual(ay, q[1], 3)
                r = int((top - ay) / (12 / h))
                a, z = sorted((ax, q[0]))
                got[r, round((a - x0) / 24 * w):round((z - x0) / 24 * w)] = 0
        self.assertTrue((got == res.image).all())

    def test_orden_corte_al_final_y_agujeros_antes(self):
        vd = self.full()
        self.doc["operations"].sort(key=lambda o: o["kind"] != "cut")          # el corte, primero a propósito
        plan = self.plan(vd)
        self.assertEqual(plan.legs[-1].op["kind"], "cut")
        self.assertIn("order", {i["code"] for i in plan.issues})
        mv = plan.legs[-1].moves
        starts = np.flatnonzero(mv[:, 3] == 0)
        spans = [np.ptp(mv[a:b, 0]) for a, b in zip(starts, [*starts[1:], len(mv)])]
        self.assertEqual(len(spans), 2)
        self.assertLess(spans[0], spans[1])

    def test_lo_que_se_pisa_se_graba_una_vez(self):
        vd = self.design([rect(10, 10, 20, 10, fill(RED)), rect(20, 10, 20, 10, fill(RED))])
        plan = self.plan(vd)
        f = TP.facts(plan)[0]
        self.assertAlmostEqual(f["lit_mm"], 30 * 50, delta=31)
        self.assertEqual(f["lines"], 50)

    def test_pasadas(self):
        vd = self.design([rect(10, 10, 20, 10, line(GREEN)), VM.line(5 * K, 5 * K, 25 * K, 5 * K, st=line(BLUE))])
        for o in self.doc["operations"]:
            o["passes"] = 3
        f = {x["kind"]: x["lit_mm"] for x in TP.facts(self.plan(vd))}
        self.assertAlmostEqual(f["cut"], 180, 1)
        self.assertAlmostEqual(f["line"], 60, 1)

    def test_recorte_de_vector(self):
        base = rect(10, 10, 10, 10, fill(RED))
        big = dict(rect(5, 5, 40, 30, fill(BLUE)), clip=True)
        vd = self.design([base, big])
        plan = self.plan(vd)
        blue = next(x for x in plan.legs if x.op["key"].endswith(BLUE))
        lit = blue.moves[blue.moves[:, 2] > 0]
        self.assertGreaterEqual(lit[:, 0].min(), 30 + 10 - .01)
        self.assertLessEqual(lit[:, 0].max(), 30 + 20 + .01)

    def test_tiempo_y_vista(self):
        vd = self.full()
        a, b = self.plan(vd), self.plan(vd, accel=None, overscan_mm=3)
        self.assertGreater(a.seconds, b.seconds)
        self.assertTrue(a.exact_time and not b.exact_time)
        self.assertEqual(TP.time_text(52 * 60), "Unos 52 min")
        # un cuadrado de 20 mm a 10 mm/s con mucha aceleración: 8 s
        v2 = self.design([rect(0, 0, 20, 20, line(BLUE))])
        self.doc["operations"] = [dict(o, speed=600) for o in self.doc["operations"] if not o["missing"]]
        leg = self.plan(v2, accel=50000).legs[0]
        self.assertAlmostEqual(float(leg.times[1:].sum()), 8, 1)
        end = TP.at(a, a.seconds)
        self.assertEqual(end["leg"], len(a.legs) - 1)
        self.assertAlmostEqual(end["x"], a.legs[-1].moves[-1, 0], 2)
        reds = lambda im: int(((im[..., 0].astype(int) - im[..., 2]) > 60).sum())  # noqa: E731
        n = [reds(TP.draw(a, 4, s)) for s in (0, a.seconds / 2, a.seconds)]
        self.assertTrue(n[0] < n[1] < n[2], n)


class TestSeguridad(Case):
    def test_no_se_escribe_sin_datos(self):
        vd = self.full()
        o = self.doc["operations"][1]
        for k in ("power", "speed", "interval_mm"):
            old, o[k] = o[k], None
            plan = self.plan(vd)
            self.assertEqual(self.codes(plan), {"values"})
            self.assertEqual(len(plan.legs), 3)                                 # lo demás se sigue viendo
            with self.assertRaises(GC.Unsafe):
                GC.save(self.doc, plan, os.path.join(self.dir, "no.gcode"))
            o[k] = old
        self.assertEqual(self.codes(self.plan(vd, s_max=None)), {"machine"})
        self.assertEqual(self.codes(self.plan(vd, laser_mode=None)), {"laser_mode"})
        self.assertEqual(self.codes(self.plan(vd, laser_mode=False)), {"laser_mode"})
        self.doc["material"] = OP.snapshot(MT.new_material("PVC", "pvc"))
        self.assertEqual(self.codes(self.plan(vd)), {"material"})
        self.assertFalse([n for n in os.listdir(self.dir) if n.startswith("no")])

    def test_mesa(self):
        vd = self.full()
        self.assertEqual(self.codes(self.plan(vd, (400 - self.size[0] + 12, 0))), {"table"})
        self.assertEqual(self.codes(self.plan(vd, (0, 0), w_mm=50)), {"table"})
        vd = self.design([rect(1, 1, 10, 10, fill(RED))])                       # cabe lo grabado, no la carrerilla
        i = next(i for i in self.plan(vd, (0, 0)).issues if i["code"] == "table")
        self.assertIn("para frenar", i["detail"])

    def test_laser_apagado_en_todo_lo_demas(self):
        text = GC.write(self.plan(self.full()))
        L = [x for x in text.splitlines() if x and x[0] != ";"]
        self.assertEqual(L[:4], ["G21", "G90", "G94", "M5"])
        self.assertEqual(L[-3:], ["G0 X0 Y0 S0", "M5", "M2"])
        self.assertTrue(all(x.endswith(" S0") for x in L if x.startswith("G0 ")))
        self.assertLessEqual(max(float(s) for s in re.findall(r"S(\d+)", text)), 900)
        cut = GC.write(self.plan(self.full(), cut_m3=True))
        self.assertEqual((cut.count("M3 S0"), cut.count("M4 S0")), (1, 3))

    def test_el_lector_pilla_lo_malo(self):
        ok = GC.write(self.plan(self.full()))
        self.assertTrue(GC.read(ok, LASER).safe)
        big = ok.split("G1 ", 1)
        for bad, why in ((ok.replace("M2\n", ""), "terminado"), (ok.replace("G0 X0 Y0 S0\n", ""), "partida"),
                         (big[0] + "G1 X500 S10 F100\nG1 " + big[1], "mesa"), (ok.replace("S900", "S1001", 1), "máximo"),
                         (ok.replace("; Cero", "; Cero?", 1), "inmediata"), (ok.replace("G94", "G2 I3", 1), "no usa"),
                         (ok.replace("S0\nM5\n", "", 1).replace("M4 S0", "M4 S200", 2), "encendido"),
                         (re.sub(r"(G0 [^\n]*) S0", r"\1", ok).replace("S0\nM5", ""), "encendido"),
                         ("G21\nG90\nM5\nM4\nG1 X5 S10\nS0\nM5\nG0 X0 S0\nM2\n", "sin velocidad"),
                         ("G21\nG90\nM5\nM4 S0\nG1 X5 F100\nS50\nG1 X0 S0\nM5\nM2\n", "parada")):
            got = GC.read(bad, LASER).problems
            self.assertTrue(any(why in w for _n, w in got), (why, got[:3]))
        plan = self.plan(self.full())
        for bad in (ok.replace("S450", "S449", 1), ok.replace("F2400", "F2300", 1), re.sub(r"\nG1 X[^\n]*", "", ok, count=1)):
            self.assertTrue(GC.compare(plan, GC.read(bad, LASER)))

    def test_no_se_guarda_si_no_pasa_la_comprobacion(self):
        plan = self.plan(self.full())
        path = os.path.join(self.dir, "a.gcode")
        with open(path, "w") as f:
            f.write("lo de antes")
        real = GC.write
        GC.write = lambda *a: real(*a).replace("S450", "S449", 1)
        try:
            with self.assertRaises(GC.Unsafe):
                GC.save(self.doc, plan, path)
        finally:
            GC.write = real
        with open(path) as f:
            self.assertEqual(f.read(), "lo de antes")
        self.assertFalse(os.path.exists(path + ".part"))
        self.assertEqual(self.doc["exports"], [])

    def test_gratuita(self):
        import free_export as FE
        plan = self.plan(self.full())
        with mock.patch.object(FE, "blocked", return_value="No va en la gratuita"), self.assertRaises(PermissionError):
            GC.save(self.doc, plan, os.path.join(self.dir, "g"))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "g.gcode")))

    def test_uno_por_operacion(self):
        plan = self.plan(self.full())
        recs = GC.save_each(self.doc, plan, self.dir, "Placa")
        self.assertEqual(len(recs), 4)
        for r in recs:
            with open(r["path"], encoding="ascii") as f:
                self.assertTrue(GC.read(f.read(), LASER).safe)


if __name__ == "__main__":
    unittest.main()
