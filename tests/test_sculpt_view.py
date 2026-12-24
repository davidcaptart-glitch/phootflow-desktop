"""La ventana de SCULPT: traer un dibujo, darle profundidad, ordenar partes, esculpir y deshacer (sin tarjeta gráfica)."""
import copy
import os
import tempfile
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])
import vector_model as VM  # noqa: E402
from render3d import gizmo as GZ  # noqa: E402
from sculpt import doc as D  # noqa: E402
from sculpt import live as LV  # noqa: E402
from sculpt import store as ST  # noqa: E402
from sculpt_view import SculptView  # noqa: E402
from tests import sculpt_drawing as SD  # noqa: E402


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = os.path.join(cls.tmp.name, "Brote" + VM.EXT)
        VM.save(SD.character(), cls.path)
        cls.w = SculptView(os.path.join(cls.tmp.name, "cfg"))
        cls.said = []
        cls.w._warn = cls.w._info = cls.said.append
        cls.w.viewer.resize(900, 700)

    @classmethod
    def tearDownClass(cls):
        cls.w.shutdown()
        cls.w.deleteLater()
        cls.wait()
        cls.tmp.cleanup()

    @classmethod
    def wait(cls, ms=0):
        t = time.time()
        while cls.w.busy or time.time() - t < ms / 1000:
            APP.processEvents()
            time.sleep(0.002)
            if time.time() - t > 60:
                raise AssertionError("no acaba")
        APP.processEvents()

    made = {}                                        # el dibujo ya convertido: hacerlo cuesta segundos y sale siempre igual

    def bring(self):
        """Trae el dibujo por el camino de siempre. La cuenta se hace una vez por dibujo; después, una copia con otro id."""
        w, st = self.w, os.stat(self.path)
        real, key = w.work, (self.path, st.st_mtime_ns, st.st_size)

        def work(go, end, *a, **k):
            def once():
                if key not in Base.made:
                    Base.made.clear()
                    Base.made[key] = copy.deepcopy(go())
                got = copy.deepcopy(Base.made[key])
                got[0].doc["id"] = D.new_id()
                return got
            return real(once, end, *a, **k)
        w.work = work
        try:
            w.import_drawing(self.path)
        finally:
            del w.work
        self.wait()
        self.id = {p["name"]: p["id"] for p in self.w.model.doc["parts"]}

    def names(self):
        return [s["name"] for s in self.w.history.done]

    def px(self, point):
        v = self.w.viewer
        a, b, w, h = v._rect(v.layout3d.active)
        q = GZ.project(v.layout3d.cams[v.layout3d.active], w, h, point)[0][0]
        return QPoint(round(a + q[0]), round(b + q[1]))


class TestVentana(Base):
    def setUp(self):
        self.said.clear()
        self.bring()

    def test_el_dibujo_llega_con_profundidad_y_lo_dice(self):
        w = self.w
        self.assertEqual(self.said, [])
        self.assertTrue(w.step)
        self.assertEqual(w.kind, "")
        self.assertFalse(w.ui.step.isHidden())
        self.assertEqual(w.ui.tree.topLevelItemCount(), 15)
        self.assertEqual(w.ui.tree.topLevelItem(0).text(0), "Boca")          # la de delante, arriba
        self.assertIn("Propuesta", w.ui.why.text())
        self.assertIsNotNone(D.get(w.model.doc, self.id["Ojo"])["mirror"])
        self.assertIsNone(D.get(w.model.doc, self.id["Cabeza"])["mirror"])
        w.set_step(False)
        self.assertEqual(w.kind, "inflate")
        self.assertTrue(w.ui.step.isHidden())

    def test_un_regulador_es_un_solo_paso(self):
        w, pid = self.w, self.id["Nariz"]
        w.select(pid)
        antes = w.model.mesh(pid)["pos"].copy()
        for v in (14.0, 16.0, 18.0):
            w.ui.amount["thickness"].num.setValue(v)
            APP.processEvents()
        end = time.time() + 20                               # con el equipo cargado tarda más en asentarse
        while w._before is not None and time.time() < end:
            self.wait(50)
        self.assertEqual(self.names(), ["Grosor"])
        self.assertAlmostEqual(w.model.thickness(pid), 18)
        w.undo()
        self.wait()
        np.testing.assert_array_equal(w.model.mesh(pid)["pos"], antes)
        w.propose_part()
        self.wait()

    def test_ver_bloquear_y_ordenar(self):
        w, eye = self.w, self.id["Ojo"]
        w.flip(eye, "visible")
        self.wait()
        self.assertNotIn(eye, [n["id"] for n in w.viewer.sc["nodes"]])
        w.undo()
        self.wait()
        self.assertIn(eye, [n["id"] for n in w.viewer.sc["nodes"]])
        n = w.place_of(eye)
        w.order(eye, 0)
        self.wait()
        self.assertEqual(w.place_of(eye), 0)
        w.undo()
        self.wait()
        self.assertEqual(w.place_of(eye), n)
        w.select(eye)
        w.flip(eye, "locked")
        self.wait()
        self.assertFalse(w.ui.props.isEnabled())
        self.assertEqual(self.names(), ["Bloquear la parte"])

    def test_lo_que_no_cambia_es_el_mismo_objeto(self):
        w = self.w
        old = {n["id"]: w.viewer.sc["meshes"][n["mesh"]]["prims"] for n in w.viewer.sc["nodes"]}
        w.select(self.id["Brote"])
        w.change("Color", color="#112233")
        self.wait()
        for n in w.viewer.sc["nodes"]:
            now = w.viewer.sc["meshes"][n["mesh"]]["prims"]
            self.assertEqual(all(a is b for a, b in zip(now, old[n["id"]])), n["id"] != self.id["Brote"], n["name"])

    def test_lo_pesado_se_deja_hecho_en_el_otro_hilo(self):
        """Al acabar un cálculo la ventana recibe la malla ya preparada para la tarjeta, y es la misma que haría ella."""
        import threading
        from unittest import mock

        from render3d import uv as UV
        w, where, real = self.w, [], LV._Piece.__init__

        def spy(q, *a):
            where.append(threading.current_thread() is threading.main_thread())
            real(q, *a)
        w.select(self.id["Cuerpo"])
        with mock.patch.object(LV, "HEAVY", 100), mock.patch.object(LV._Piece, "__init__", spy):
            self.assertTrue(w.remake("subdivide"))
            self.wait()
        self.assertTrue(where)
        self.assertFalse(any(where))                            # la parte y lo que se apoya en ella, fuera del hilo de la ventana
        self.assertLess(len(where), len(w.model.doc["parts"]))
        for q in w.viewer.live.kept[w.sel][1].prims:
            t = q["tri"].reshape(-1)
            raw = np.concatenate([q["pos"][t], q["nrm"][t], q["uv"][t], UV.tangents(q)[t]], axis=1).astype(np.float32)
            np.testing.assert_array_equal(w.viewer._raw[id(q)].reshape(-1, 12), raw)
        m = w.model.mesh(w.sel)
        with mock.patch.object(LV, "HEAVY", 100):
            w.viewer.live.kept.clear()
            w.viewer.live.ahead(w.model)
        m["rev"] += 1                                           # si la malla cambia después, lo preparado no vale
        self.assertIsNone(w.viewer.live._good(w.viewer.live._ahead, w.part, m))
        m["rev"] -= 1

    def test_mas_y_menos_triangulos(self):
        w = self.w
        self.assertFalse(w.remake("reduce", 10) if not w.select("") and w.part is None else False)
        w.select(self.id["Cuerpo"])
        w.set_step(False)
        n, others = w.tris(w.sel), {k: m for k, m in w.model._mesh.items() if k != w.sel}
        from PySide6.QtWidgets import QMenu
        menu = QMenu()
        w.ui.fill_mesh("reduce", menu)
        half = next(a for a in menu.actions() if a.text().startswith("La mitad"))
        fmt = "{:,}".format
        self.assertEqual(half.text(), f"La mitad · {fmt(n)} → {fmt(round(n / 4) * 2)}".replace(",", "."))
        half.trigger()
        self.wait()
        now = w.tris(w.sel)
        self.assertAlmostEqual(now, n / 2, delta=3)
        self.assertEqual(w.ui.toast.text(), f"Cuerpo: {fmt(n)} → {fmt(now)} triángulos".replace(",", "."))
        self.assertTrue(w.ui.amount["thickness"].isHidden() and not w.ui.amount["depth"].isHidden())
        w.press("subdivide")
        self.wait()
        self.assertEqual(w.tris(w.sel), now * 4)
        w.remake("remesh", 3000)
        self.wait()
        self.assertAlmostEqual(w.tris(w.sel), 3000, delta=60)
        self.assertEqual(self.names()[-3:], ["Reducir", "Subdividir", "Remallar"])
        for k, m in others.items():
            if D.get(w.model.doc, k)["seat"] == "plane":
                self.assertIs(w.model.mesh(k), m)                      # las demás partes, ni tocarlas
        w.unsculpt(w.sel)
        self.wait()
        self.assertEqual((w.tris(w.sel), w.part["own"]), (n, None))
        for much in (3000, now * 4, now, n):
            w.undo()
            self.wait()
            self.assertAlmostEqual(w.tris(w.sel), much, delta=60)
        self.assertEqual((w.tris(w.sel), w.part["own"]), (n, None))
        self.assertFalse(w.remake("remesh", 5_000_000))

    def test_tornear_y_extruir_se_suman_a_la_figura(self):
        w, n = self.w, len(self.w.model.doc["parts"])
        path = os.path.join(self.tmp.name, "perfil.pfvector")
        d = VM.new_document(400, 400, "p")
        d["root"]["children"] = [SD.layer("Seta", VM.path([{"nodes": [VM.corner(200, 100), VM.corner(280, 170), VM.corner(220, 180), VM.corner(220, 300),
                                                                      VM.corner(200, 300)], "closed": False}], SD.line("#AA3322", 3), "Seta"))]
        VM.save(d, path)
        w._open_path = lambda *_a: path
        w.press("lathe")
        self.wait()
        self.assertEqual((len(w.model.doc["parts"]), w.part["name"], w.part["own"]["axis"]), (n + 1, "Seta", "left"))
        self.assertFalse(w.ui.axis.isHidden())
        self.assertTrue(w.ui.amount["thickness"].isHidden())
        w.set_axis("right")
        self.wait()
        w.press("ribbon")
        self.wait()
        self.assertEqual((w.part["name"], w.part["own"], w.ui.axis.isHidden()), ("Seta", None, True))
        self.assertEqual(self.names()[-3:], ["Tornear un perfil", "Eje del torneado", "Extruir un trazo"])
        for _ in range(3):
            w.undo()
            self.wait()
        self.assertEqual(len(w.model.doc["parts"]), n)
        w._open_path = lambda *_a: ""

    def test_abierto_con_detalle_pregunta_antes_de_cerrarlo(self):
        from tests import test_sculpt_bring as TB
        w, asked, used = self.w, [], []
        path = os.path.join(self.tmp.name, "abierto.stl")
        p, t = TB.fine(*TB.cube(20), times=7)
        TB.stl(path, p, t[6:])
        n = len(w.model.doc["parts"])
        for k in ("_ask_model", "_ask_shut", "_add_model"):
            self.addCleanup(w.__dict__.pop, k, None)
        w._ask_model = lambda info: ("mm", "Z")
        w._add_model = lambda info, units, up, detail: used.append(detail)
        w._ask_shut = lambda opened: asked.append(opened)              # «Cancelar»
        w.add_model(path)
        self.wait()
        self.assertEqual((asked, used, len(w.model.doc["parts"])), ([[len(t) - 6]], [], n))
        w._ask_shut = lambda opened: 250_000
        w.add_model(path)
        self.wait()
        self.assertEqual(used, [250_000])

    def test_traer_un_modelo(self):
        from tests import test_sculpt_bring as TB
        w, asked = self.w, []
        path = os.path.join(self.tmp.name, "cubo.stl")
        TB.stl(path, *TB.cube(30))
        n = len(w.model.doc["parts"])
        w._open_path = lambda *_a: path
        self.addCleanup(setattr, w, "_open_path", lambda *_a: "")
        self.addCleanup(w.__dict__.pop, "_ask_model", None)
        w._ask_model = lambda info: asked.append(info["suggest"])      # «Cancelar»
        w.bring_model()
        self.wait()
        self.assertEqual((asked, len(w.model.doc["parts"])), (["mm"], n))
        w._ask_model = lambda info: ("cm", "Z")
        w.bring_model()
        self.wait()
        self.assertEqual((len(w.model.doc["parts"]), w.part["name"], w.part["own"]["kind"]), (n + 1, "cubo", "model"))
        self.assertIn("300 × 300 × 300 mm", w.ui.toast.text())
        self.assertIn("modelo 3D", w.ui.why.text())
        self.assertTrue(w.ui.amount["thickness"].isHidden())
        w.undo()
        self.wait()
        self.assertEqual(len(w.model.doc["parts"]), n)
        old = w.model.doc["id"]
        self.assertTrue(w.open_path(path))                             # soltado o desde otro módulo: figura nueva
        self.wait()
        self.assertNotEqual(w.model.doc["id"], old)
        self.assertEqual([p["name"] for p in w.model.doc["parts"]], ["cubo"])
        with open(path, "wb") as f:
            f.write(b"nada")
        said, w._warn = [], None
        w._warn = said.append
        w.bring_model()
        self.wait()
        self.assertEqual(len(said), 1)

    def test_avisa_si_cambia_el_dibujo(self):
        w = self.w
        w.show()
        self.addCleanup(w.hide)
        path = os.path.join(self.tmp.name, "cambia.pfvector")

        def look():
            w.check_drawing()
            t = time.time()
            while w._reading and time.time() - t < 30:
                APP.processEvents()
                time.sleep(0.002)
        d = SD.character()
        VM.save(d, path)
        w.import_drawing(path)
        self.wait()
        look()
        self.assertTrue(w.ui.news.isHidden())
        one = {L["name"]: L for L in d["root"]["children"]}
        one["Nariz"]["children"][0]["style"]["fill"] = "#FF0000"
        one["Bolsillo"]["children"][0]["subs"][0]["nodes"][2]["p"][1] += 40
        d["root"]["children"].append(SD.layer("Gorro", VM.ellipse(450, 200, 90, 40, SD.fill("#3355AA"), "Gorro")))
        VM.save(d, path)
        before = {k: id(m) for k, m in w.model._mesh.items()}
        look()
        self.assertFalse(w.ui.news.isHidden())
        self.assertEqual(w.ui.news_lbl.text(), "Tu dibujo ha cambiado · contorno: Bolsillo · color: Nariz · capas nuevas: Gorro")
        self.assertEqual({k: id(m) for k, m in w.model._mesh.items()}, before)      # avisar no cambia nada
        w.not_now()
        self.assertTrue(w.ui.news.isHidden())
        w._seen = None                                          # ni al volver a mirar
        look()
        self.assertTrue(w.ui.news.isHidden())
        one["Nariz"]["children"][0]["style"]["fill"] = "#00FF00"
        VM.save(d, path)
        look()
        self.assertFalse(w.ui.news.isHidden())
        w.refresh_drawing(True)
        self.wait()
        got = {p["name"]: p["color"] for p in w.model.doc["parts"]}
        self.assertEqual((got["Nariz"], got["Gorro"], len(got)), ("#00FF00", "#3355AA", 16))
        self.assertTrue(w.ui.news.isHidden())
        w._seen = None
        look()
        self.assertTrue(w.ui.news.isHidden())
        os.remove(path)
        look()                                                  # sin el dibujo, nada que decir
        self.assertTrue(w.ui.news.isHidden())

    def test_alto(self):
        w = self.w
        w.set_height(150)
        self.wait()
        self.assertAlmostEqual(w.height_mm(), 150, delta=0.1)
        self.assertEqual(self.names(), ["Tamaño de la figura"])
        w.undo()
        self.wait()
        self.assertGreater(w.height_mm(), 290)

    def test_cancelar_no_cambia_nada(self):
        w = self.w
        antes = {k: id(m) for k, m in w.model._mesh.items()}
        w.set_detail(400_000)
        self.wait_started()
        w.cancel.set()
        self.wait()
        self.assertEqual({k: id(m) for k, m in w.model._mesh.items()}, antes)
        self.assertEqual(self.names(), [])
        self.assertIn("Cancelado", w.ui.toast.text())

    def wait_started(self):
        t = time.time()
        while time.time() - t < 0.3:
            APP.processEvents()

    def test_archivo_que_no_vale(self):
        p = os.path.join(self.tmp.name, "malo.svg")
        with open(p, "w") as f:
            f.write("<svg")
        antes = self.w.model
        self.w.open_path(p)
        self.wait()
        self.assertIs(self.w.model, antes)
        self.assertEqual(len(self.said), 1)


class TestPinceles(Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.w.import_drawing(cls.path)
        cls.wait()
        cls.id = {p["name"]: p["id"] for p in cls.w.model.doc["parts"]}

    def setUp(self):
        w = self.w
        while w.history.done:
            w.undo()
            self.wait()
        w.viewer.px, w.viewer.strength = 60, 0.6
        w.set_symmetry(True)
        w.set_brush("inflate")
        w.look_front()
        m = w.model.mesh(self.id["Cuerpo"])
        self.at = m["pos"][np.argmin(np.abs(m["pos"] - [12, 90, 1e3])[:, :2].sum(axis=1) + (m["pos"][:, 2] < 0) * 1e3)]

    def drag(self, kind, steps=8, mods=Qt.NoModifier, at=None, by=(5, 0)):
        v, p = self.w.viewer, at or self.px(self.at)
        self.w.set_brush(kind)
        QTest.mousePress(v, Qt.LeftButton, mods, p)
        for k in range(1, steps + 1):
            QTest.mouseMove(v, p + QPoint(k * by[0], k * by[1]))
        self.held = v._stroke
        QTest.mouseRelease(v, Qt.LeftButton, mods, p + QPoint(steps * by[0], steps * by[1]))

    def test_la_guia_de_academy_se_puede_seguir(self):
        """Los pasos de `sculpt-dibujo-a-figura`, con los botones que nombra."""
        from PySide6.QtWidgets import QPushButton
        w = self.w

        def push(text):
            b = [b for b in w.findChildren(QPushButton) if b.text() == text and b.isEnabled()]
            self.assertTrue(b, text)
            b[0].click()
            self.wait()
        w.set_step(True)
        push("De lado")
        first = w.sel
        w.change("Grosor", thickness=30)
        self.wait()
        push("Siguiente ›")
        self.assertNotEqual(w.sel, first)
        push("De frente")
        push("Así está bien: a esculpir")
        self.assertFalse(w.step)
        w.select(self.id["Cuerpo"])
        self.drag("clay")
        self.wait()
        self.assertTrue(w.is_sculpted(w.sel))
        n = w.tris(w.sel)
        push("Subdividir")
        self.assertEqual(w.tris(w.sel), 4 * n)
        for ext in ("glb", "stl"):
            p = os.path.join(self.tmp.name, "guia." + ext)
            w.export(p)
            self.wait()
            self.assertTrue(os.path.isfile(p), (self.said, w.ui.toast.text()))
            self.assertGreater(os.path.getsize(p), 10_000)
        more = [a.text() for a in w.ui.more.menu().actions()]
        self.assertEqual(more, ["Tornear un perfil…", "Extruir un trazo…", "Traer un modelo 3D…"])
        for name in ("Color", "Crear", "Poner al día", "Profundidad", "Exportar…"):
            self.assertTrue([b for b in w.findChildren(QPushButton) if b.text() == name], name)

    def test_cada_pincel_deja_un_paso_y_se_deshace_igual(self):
        w = self.w
        for kind, name in (("inflate", "Inflar"), ("smooth", "Suavizar"), ("pinch", "Pellizcar"), ("grab", "Arrastrar"), ("mask", "Máscara")):
            with self.subTest(kind):
                pid = w.viewer.hit(self.px(self.at).x(), self.px(self.at).y())["part"]
                m = w.model.mesh(pid)
                antes = m["pos"].copy(), m["mask"].copy()
                self.drag(kind)
                self.assertIsNotNone(self.held)
                self.assertEqual(self.names(), [name])
                self.assertFalse(np.array_equal(antes[kind == "mask"], m["mask" if kind == "mask" else "pos"]))
                w.undo()
                np.testing.assert_array_equal(m["pos"], antes[0])
                np.testing.assert_array_equal(m["mask"], antes[1])
                self.assertEqual(self.names(), [])
                self.wait()

    def test_a_la_tarjeta_solo_va_lo_cambiado_y_cuadra(self):
        """Lo enviado a trozos deja la primitiva igual que si se rehiciera entera."""
        w = self.w
        self.drag("inflate")
        pid = w.sel
        q = w.viewer.live.kept[pid][1]
        sent = sum(len(np.unique(np.concatenate([f for _p, f, _d in it]))) for it in w.viewer._send.values())
        self.assertTrue(0 < sent < 0.5 * len(q.m["tri"]))
        s = w.viewer.sculptors[pid]
        for prim, ids in zip(q.prims, q.ids):
            np.testing.assert_allclose(prim["pos"], q.m["pos"][ids], atol=1e-6)
            np.testing.assert_allclose(prim["nrm"], s.nrm[ids], atol=1e-6)
        from sculpt import mesh as M
        np.testing.assert_allclose(s.nrm, M.normals(q.m["pos"], q.m["tri"]), atol=2e-3)

    def test_simetria(self):
        w = self.w
        self.drag("inflate")
        st = w.history.done[-1]
        x = w.model.mesh(st["part"])["rest"][st["ids"].astype(int), 0]
        self.assertTrue(x.min() < -5 and x.max() > 5)
        w.undo()
        w.set_symmetry(False)
        self.drag("inflate")
        st = w.history.done[-1]
        self.assertGreater(w.model.mesh(st["part"])["rest"][st["ids"].astype(int), 0].min(), -15)

    def test_mayusculas_suaviza_y_ctrl_hunde(self):
        w = self.w
        self.drag("inflate", mods=Qt.ShiftModifier)
        self.assertEqual(self.names(), ["Suavizar"])
        w.undo()
        self.drag("inflate")
        a = w.history.done[-1]
        w.undo()
        self.drag("inflate", mods=Qt.ControlModifier)
        b = w.history.done[-1]
        self.assertGreater((a["after"] - a["before"])[:, 2].mean(), 0)
        self.assertLess((b["after"] - b["before"])[:, 2].mean(), 0)

    def test_fuera_gira_y_bloqueada_no_se_toca(self):
        w, v = self.w, self.w.viewer
        yaw = v.layout3d.cams[v.layout3d.active].yaw
        self.drag("inflate", at=QPoint(20, 350))
        self.assertEqual(self.names(), [])
        self.assertNotEqual(v.layout3d.cams[v.layout3d.active].yaw, yaw)
        w.look_front()
        pid = v.hit(self.px(self.at).x(), self.px(self.at).y())["part"]
        w.flip(pid, "locked")
        self.wait()
        self.drag("inflate")
        self.assertEqual(self.names(), ["Bloquear la parte"])
        self.assertIn("bloqueada", w.ui.toast.text())

    def test_esc_deja_el_trazo_como_estaba(self):
        w, v, p = self.w, self.w.viewer, self.px(self.at)
        QTest.mousePress(v, Qt.LeftButton, Qt.NoModifier, p)
        pid = v._stroke["pid"]
        QTest.mouseMove(v, p + QPoint(30, 0))
        self.assertTrue(D.Model.sculpted(w.model.mesh(pid)))
        QTest.keyClick(v, Qt.Key_Escape)
        self.assertFalse(D.Model.sculpted(w.model.mesh(pid)))
        QTest.mouseRelease(v, Qt.LeftButton, Qt.NoModifier, p)
        self.assertEqual(self.names(), [])

    def test_la_presion_cambia_la_fuerza(self):
        v, p = self.w.viewer, self.px(self.at)

        def go(press):
            self.w.set_brush("inflate")
            self.assertTrue(v.begin(p.x(), p.y(), Qt.NoModifier, press))
            v.drag(p.x() + 30, p.y(), press)
            v.finish()
            s = self.w.history.done[-1]
            self.w.undo()
            return np.abs(s["after"] - s["before"]).max()
        self.assertGreater(go(1.0), 2.5 * go(0.25))

    def test_quitar_e_invertir_la_mascara(self):
        w = self.w
        self.drag("mask")
        m = w.model.mesh(w.sel)
        n = m["mask"].sum()
        w.set_mask("invert")
        self.assertAlmostEqual(m["mask"].sum(), len(m["mask"]) - n, places=3)
        w.set_mask("clear")
        self.assertEqual(m["mask"].sum(), 0)
        w.undo()
        w.undo()
        self.assertAlmostEqual(m["mask"].sum(), n, places=3)

    def test_lo_de_encima_sigue_a_lo_esculpido(self):
        w = self.w
        pocket = self.id["Bolsillo"]
        antes = w.model.mesh(pocket)["pos"][:, 2].mean()
        m = w.model.mesh(pocket)
        self.at = w.model.mesh(self.id["Cuerpo"])["pos"][0]
        s = w.viewer._sculptor(self.id["Cuerpo"])
        from sculpt import brush as B
        c = m["pos"].mean(axis=0)
        st = s.stroke(B.Brush("inflate", 25, 1.0), [c[0], c[1], s.pos[s.near(c, 12)[0], 2].max()], (0, 0, 1), None)
        for k in range(6):
            st.dab(st.last, st.normal)
        w._stroked(st.end())
        self.wait(700)
        self.assertGreater(w.model.mesh(pocket)["pos"][:, 2].mean(), antes + 1)

    def test_trozos(self):
        self.assertEqual(LV.runs(np.array([1, 2, 5, 90, 91])), [(1, 6), (90, 92)])
        self.assertEqual(LV.runs(np.array([7])), [(7, 8)])


if __name__ == "__main__":
    unittest.main()
