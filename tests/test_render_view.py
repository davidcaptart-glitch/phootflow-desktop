"""La ventana de RENDER: traer un modelo, luz, materiales, cámara, salida y deshacer, con la vista de verdad."""
import json
import os
import sys
import tempfile
import time
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QImage  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton, QToolButton  # noqa: E402

import render_actions  # noqa: E402
import render_panels as RP  # noqa: E402
import render_view as RV  # noqa: E402
from actions import bind as AB  # noqa: E402
from actions import nav3d  # noqa: E402
from actions import registry as R  # noqa: E402
from render3d import gizmo as GZ  # noqa: E402
from render3d import link as LNK  # noqa: E402
from render3d import materials as MT  # noqa: E402
from render3d import pbr  # noqa: E402
from render3d import scene as SC  # noqa: E402
from render3d import scene_doc as SD  # noqa: E402
from render3d import scene_glb as SG  # noqa: E402

app = QApplication.instance() or QApplication([])
GL = pbr.SceneOffscreen().ok


def model(path: str, r: float = 20.0) -> str:
    """Una bola y una peana dentro de «Pieza»."""
    sc = SC.new_scene()
    a, b = (SC.add_material(sc, SC.material(name=n, color=c)) for n, c in (("Rojo", "#C03030"), ("Azul", "#3050C0")))
    pos, tri, nrm, uv = RP._sphere(r, 12)
    top = SC.add_node(sc, None, "Pieza")
    SC.add_object(sc, SC.prim(pos + [0, r, 0], tri, nrm, uv, a), "Bola", parent=top)
    SC.add_object(sc, SC.prim(pos * [1.4, 0.2, 1.4], tri, nrm, uv, b), "Peana", parent=top)
    return SG.export(path, sc, "Pieza")


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.cfg = os.path.join(t.name, "cfg")
        self.path = model(os.path.join(t.name, "pieza.glb"))
        self.said = []
        self.v = self.make()

    def make(self):
        v = RV.RenderView(self.cfg)
        v._warn = v._info = self.said.append
        v._ask = lambda _t: True
        v._pick = lambda _t, items: 0
        v._name = lambda _t, _x: "Otro nombre"
        v.bg.sync = True
        v.ui.samples.failed = True                                 # las muestras tienen su prueba
        v.resize(1300, 800)
        self.addCleanup(v.deleteLater)
        self.addCleanup(v.shutdown)
        return v

    def node(self, name):
        return next(n["id"] for n in self.v.doc["nodes"] if n["name"] == name)

    def wait(self, ok, secs=60):
        end = time.time() + secs
        while not ok() and time.time() < end:
            app.processEvents()
            time.sleep(0.005)
        self.assertTrue(ok())


class Escena(Base):
    def test_vacia_no_se_guarda_ni_se_puede_renderizar(self):
        v = self.v
        self.assertTrue(v.empty)
        self.assertFalse(v.ui.empty.isHidden())
        self.assertFalse(v.ui.go.isEnabled())
        self.assertIn("modelo", v.ui.go.toolTip())
        v.save_now()
        self.assertEqual(v.scenes(), [])

    def test_desde_esta_vista_dice_por_que_no_mueve_la_camara(self):
        v, told = self.v, []
        self.assertTrue(v.open_path(self.path))
        v.ui.say = lambda t, *a: told.append(t)
        steps = len(v.hist.undo_stack)
        v.from_view()                                              # ya se mira por ella
        v.look_through(False)
        cam = v.viewer.layout3d.cams[v.viewer.layout3d.main]
        cam.ortho = True
        v.from_view()
        self.assertEqual((len(told), len(v.hist.undo_stack)), (2, steps))
        self.assertIn("cámara", told[0])
        self.assertIn("plana", told[1])
        cam.ortho = False
        v.from_view()
        self.assertEqual((len(told), len(v.hist.undo_stack), v.through), (2, steps + 1, True))

    def test_traer_un_modelo_prepara_la_escena_en_un_paso(self):
        v = self.v
        v.ready("sand")
        self.assertTrue(v.open_path(self.path))
        self.assertFalse(v.empty)
        self.assertTrue(v.ui.empty.isHidden())
        self.assertEqual(v.doc["name"], "pieza")
        self.assertEqual(len(v.hist.undo_stack), 1)
        self.assertEqual([len(v.doc["lights"]), len(v.doc["shots"])], [5, 1])
        self.assertTrue(v.through and v.ui.go.isEnabled())
        v.undo()
        self.assertTrue(v.empty)
        v.redo()
        self.assertFalse(v.empty)
        v.save_now()
        pid = v.doc["id"]
        w = self.make()
        self.assertTrue(w.open_id(pid))
        self.assertEqual(w.doc["nodes"], v.doc["nodes"])

    def test_el_fondo_crece_con_lo_que_se_trae(self):
        """Con más modelos, el fondo infinito se rehace a la medida: antes se le veía el borde."""
        v = self.v
        v.ready("sand")
        v.open_path(self.path)
        color = v.doc["materials"][MT.of(v.doc, RV.LT.backdrop(v.doc)["id"])]["color"]
        for _ in range(3):
            v.import_file(self.path)
        self.assertFalse(RV.LT.backdrop_short(v.sc))
        self.assertEqual(len([n for n in v.doc["nodes"] if n.get("role") == "backdrop"]), 1)
        self.assertEqual(v.doc["materials"][MT.of(v.doc, RV.LT.backdrop(v.doc)["id"])]["color"], color)
        v.undo()
        self.assertFalse(RV.LT.backdrop_short(v.sc))

    def test_la_foto_360_no_queda_tapada_por_el_fondo(self):
        import cv2
        v, p = self.v, os.path.join(self.dir if hasattr(self, "dir") else tempfile.mkdtemp(), "cielo.hdr")
        cv2.imencode(".hdr", np.full((64, 128, 3), 0.5, np.float32))[1].tofile(p)
        v.open_path(self.path)
        seen = lambda: RV.LT.backdrop(v.doc).get("visible", True)  # noqa: E731
        self.assertTrue(seen())
        self.assertTrue(v.set_photo(p))
        self.assertFalse(seen())
        v.edit_env(show=False)                         # solo ilumina: vuelve el fondo
        self.assertTrue(seen())
        v.edit_env(show=True)
        self.assertFalse(seen())
        v.edit_env(kind="studio")
        self.assertTrue(seen())

    def test_el_boton_dice_la_tecla_de_lo_que_va_a_hacer(self):
        v = self.v
        v.open_path(self.path)
        said = []
        for k in ("image", "turntable", "path"):
            v.set_output(kind=k)
            said.append(v.ui.go.text())
        self.assertEqual(said[0], "Renderizar · F12")
        self.assertEqual(len(set(said)), 3)
        self.assertTrue(said[1].endswith("+F12") and said[2].startswith("Renderizar · Ctrl"), said)

    def test_el_segundo_modelo_se_pone_al_lado(self):
        v = self.v
        v.open_path(self.path)
        v.open_path(self.path)
        a, b = [SC.bbox(v.sc, SC.children(v.sc, [m["root"]])) for m in v.doc["models"].values()]
        self.assertGreater(b[0][0], a[1][0])
        self.assertEqual(len(v.doc["shots"]), 1)

    def test_lo_que_llega_se_ve(self):
        """La cámara que nadie ha movido abarca lo nuevo; la que has puesto tú no se toca. Y no se queda el resultado de antes a la vista."""
        v = self.v
        v.open_path(self.path)
        one = json.loads(json.dumps(v.doc["shots"][0]["view"]))
        v.ui.show_tab("result")
        v.open_path(self.path)
        self.assertEqual(v.ui.tab, "scene")
        two = json.loads(json.dumps(v.doc["shots"][0]["view"]))
        self.assertGreater(two["dist"], one["dist"] * 1.2)
        self.assertEqual(json.loads(json.dumps(v.viewer.shot["view"])), two)
        v.undo()
        self.assertEqual(json.loads(json.dumps(v.doc["shots"][0]["view"])), one)
        v.edit_shot(size=[800, 600])                  # cambiar la proporción no es mover la cámara
        one = json.loads(json.dumps(v.doc["shots"][0]["view"]))
        v.open_path(self.path)
        self.assertNotEqual(json.loads(json.dumps(v.doc["shots"][0]["view"])), one)
        v.undo()
        v.doc["shots"][0]["view"]["dist"] *= 0.7
        mine = json.loads(json.dumps(v.doc["shots"][0]["view"]))
        v.open_path(self.path)
        self.assertEqual(json.loads(json.dumps(v.doc["shots"][0]["view"])), mine)

    def test_las_escenas_listas(self):
        v = self.v
        v.open_path(self.path)
        view = json.dumps(v.doc["shots"])
        for key, *_x in RV.READY:
            v.ready(key)
            self.assertIsNotNone(RV.LT.backdrop(v.doc), key)
            self.assertEqual(json.dumps(v.doc["shots"]), view)        # la cámara puesta no se toca
        self.assertEqual(MT.of(v.doc, RV.LT.backdrop(v.doc)["id"]) in v.doc["materials"], True)

    def test_colocar_con_los_campos(self):
        v = self.v
        v.open_path(self.path)
        root = v.top_of(self.node("Bola"))
        v.select("node", root)
        v.place_node(root, pos=[100, 30, -50])
        np.testing.assert_allclose(v.position(root), [100, 30, -50], atol=1e-6)
        v.place_node(root, turn=[10, 40, -20])
        v.place_node(root, scale=2.0)
        t, s = RV.parts(SC.node(v.doc, root))
        np.testing.assert_allclose([*t, s], [10, 40, -20, 2.0], atol=1e-6)
        self.assertEqual(round(v.ui.o_turn[1].value()), 40)
        v.to_floor()
        self.assertAlmostEqual(float(v.position(root)[1]), 0, places=6)

    def test_ocultar_duplicar_quitar_y_nombre(self):
        v = self.v
        v.open_path(self.path)
        v.set_visible(self.node("Bola"), False)
        self.assertFalse(SC.node(v.doc, self.node("Bola"))["visible"])
        v.select("light", v.doc["lights"][0]["id"])
        v.duplicate_item()
        self.assertEqual(len(v.doc["lights"]), 4)
        v.rename_item()
        self.assertEqual(v.light()["name"], "Otro nombre")
        v.delete_item()
        self.assertEqual(len(v.doc["lights"]), 3)
        v.select("node", self.node("Peana"))
        v.delete_item()
        self.assertNotIn("Peana", [n["name"] for n in v.doc["nodes"]])

    def test_el_original_cambia_avisa_y_solo_se_actualiza_al_pedirlo(self):
        v = self.v
        v.open_path(self.path)
        v.select("node", v.top_of(self.node("Bola")))
        size = SC.bbox(v.sc, SC.children(v.sc, [v.item[1]]))
        model(self.path, 35.0)
        v.check_links()
        mid = next(iter(v.doc["models"]))
        self.assertEqual(v.states[mid], "modified")
        self.assertFalse(v.ui.o_warn.isHidden())
        np.testing.assert_allclose(SC.bbox(v.sc, SC.children(v.sc, [v.item[1]])), size)
        v.update_model(mid)
        self.assertEqual(v.states[mid], "ok")
        self.assertTrue(v.ui.o_warn.isHidden())
        self.assertGreater(SC.bbox(v.sc, SC.children(v.sc, [v.item[1]]))[1][1], size[1][1])

    def test_un_modelo_roto_no_entra(self):
        with open(self.path, "wb") as f:
            f.write(b"\0" * 500)
        self.assertFalse(self.v.open_path(self.path))
        self.assertTrue(self.said and self.v.empty)


class Paneles(Base):
    def setUp(self):
        super().setUp()
        self.v.open_path(self.path)

    def test_sin_nada_elegido_se_dice_que_falta(self):
        import render_actions as RA
        v, told = self.v, []
        v.ui.say = lambda t, *a: told.append(t)
        h = RA.handlers(v)
        v.item = ("", "")
        for k in ("edit.floor", "edit.duplicate", "edit.delete", "view.isolate"):
            told.clear()
            h["render." + k]()
            self.assertIn("elige antes", " ".join(told).lower(), k)
        while v.hist.undo() is not None:
            pass
        v.undo()
        self.assertIn("No hay nada que deshacer", told)

    def test_una_escena_vacia_no_dice_que_ha_guardado(self):
        import render_actions as RA
        v, told = self.make(), []
        v.ui.say = lambda t, *a: told.append(t)
        RA.handlers(v)["render.file.save_version"]()
        self.assertEqual(len(told), 1)
        self.assertNotIn("Versión guardada", told)

    def test_todas_las_pestanas_se_ponen_al_dia(self):
        for k, _t in RP.TABS:
            self.v.ui.show_tab(k)
            self.assertIs(self.v.ui.pages.currentWidget(), self.v.ui.page[k])

    def test_cabe_en_un_portatil_con_el_carril(self):
        v = self.v
        v.resize(1366 - 76, 650)
        v.show()
        for k in ("image", "turntable", "path"):
            v.set_output(kind=k)
            app.processEvents()
            self.assertLessEqual(v.minimumSizeHint().width(), 1290, k)
            self.assertLessEqual(v.ui.out_box.layout().minimumSize().width(), v.ui.bar.width() - v.ui.go.sizeHint().width() - 7, k)
            self.assertTrue(v.ui.outs[k].text(), k)
        v.resize(1900, 800)
        app.processEvents()
        self.assertTrue(all(b.text() for b in v.ui.outs.values()))

    def test_luz(self):
        v = self.v
        v.ui.show_tab("light")
        v.add_light("spot")
        v.edit_light("ev", ev=2)
        v.edit_light("kelvin", kelvin=3200)
        lux = RV.LT.lux_at(v.light(), RV.LT.subject(v.sc)[0])
        v.edit_light("dist", dist=400)
        self.assertAlmostEqual(RV.LT.lux_at(v.light(), RV.LT.subject(v.sc)[0]), lux, places=6)
        v.edit_light("soft", soft=0.4)
        self.assertEqual([v.ui.l_ev.value(), v.ui.l_k.value(), round(v.ui.l_soft.value())], [2, 3200, 40])
        self.assertFalse(v.ui.l_cone.isHidden())
        v.solo_light(True)
        self.assertEqual(len(v.viewer.sc["lights"]), 1)
        v.solo_light(False)
        self.assertEqual(len(v.viewer.sc["lights"]), 4)
        v.recipe("outdoor")
        self.assertEqual([li["type"] for li in v.doc["lights"]], ["sun"])

    def test_materiales(self):
        v = self.v
        ball, foot = self.node("Bola"), self.node("Peana")
        v.select("node", ball)
        v.use_material("pf.gold")
        self.assertEqual(v.doc["materials"][MT.of(v.doc, ball)]["name"], "Oro amarillo")
        v.set_tool("paint")
        v._hit("paint", {"node": foot, "prim": 0, "point": [0, 0, 0]})
        self.assertEqual(MT.of(v.doc, foot), MT.of(v.doc, ball))
        v.split_material()                                     # solo la elegida
        v.edit_material(color="#112233", roughness=0.7)
        self.assertNotEqual(MT.of(v.doc, foot), MT.of(v.doc, ball))
        self.assertNotEqual(v.doc["materials"][MT.of(v.doc, foot)]["color"], "#112233")
        v.save_material()
        self.assertIn("Otro nombre", [m["name"] for m in v.lib.all() if m["mine"]])
        v._hit("dropper", {"node": foot, "prim": 0, "point": [0, 0, 0]})
        self.assertEqual([v.mat_id, v.tool()], [MT.of(v.doc, foot), "paint"])

    def test_camara(self):
        v = self.v
        v.ui.show_tab("camera")
        v.edit_shot(size=[1600, 900])
        v.edit_shot(focal=50)
        self.assertTrue(v.ui.c_ratio["16:9"].isChecked())
        v._hit("focus", {"node": self.node("Bola"), "prim": 0, "point": [1, 2, 3]})
        self.assertEqual([v.shot()["focus"], v.shot()["fstop"]], [[1.0, 2.0, 3.0], 4.0])
        d = v.shot()["view"]["dist"]
        v.ui._cam(dist=d * 2)
        self.assertAlmostEqual(v.shot()["view"]["dist"], d * 2)
        v.ui._cam(high=60)
        self.assertAlmostEqual(v.ui.c_high.value(), 60, delta=1)
        v.edit_shot(locked=True)
        before = json.dumps(v.shot())
        v.viewer.cameraChanged.emit(v.viewer.layout3d.main)     # bloqueada: se sale a mirar y no se mueve
        self.assertFalse(v.through)
        self.assertEqual(json.dumps(v.shot()), before)
        v.add_camera()
        self.assertEqual(len(v.doc["shots"]), 2)
        self.assertEqual(v.ui.outs["path"].isEnabled(), True)

    def test_salida(self):
        v = self.v
        v.set_output(kind="path")
        self.assertIn("dos", v.why_not())
        self.assertFalse(v.ui.go.isEnabled())
        v.set_output(kind="turntable", photos=24, seconds=6.0)
        self.assertEqual(v.ui.turn.currentText(), "24 fotos")
        self.assertTrue(v.ui.go.isEnabled())

    def test_ningun_boton_sin_funcion(self):
        sig = {QPushButton: "2clicked(bool)", QToolButton: "2clicked(bool)"}
        for kind, s in sig.items():
            for b in self.v.findChildren(kind):
                has = b.receivers(s) or (isinstance(b, QToolButton) and b.menu() is not None) or b.objectName() in ("foldPin", "qt_toolbar_ext_button")
                self.assertTrue(has, b.text() or b.toolTip() or b.objectName())


class Acciones(Base):
    def test_todas_enlazadas_sin_choques_y_con_las_comunes(self):
        mine = R.actions("render")
        self.assertEqual([a.id for a in mine if AB.handler(a.id) is None], [])
        ids = {a.id for a in mine}
        self.assertTrue({f"render.{aid}" for aid, *_x in nav3d.COMMON} <= ids)
        self.assertFalse([c for c in R.conflicts() if any("render." in str(x) for x in c)], R.conflicts())
        self.assertIn("F12", dict(render_actions.AB.help_rows(["render"]))["Renderizar la imagen"])

    def test_se_deshace_como_receta_y_desde_el_historial(self):
        v = self.v
        v.open_path(self.path)
        h = AB.history("render")
        t = h.token()
        AB.run("render.scene.area")
        self.assertEqual(len(v.doc["lights"]), 4)
        self.assertTrue(h.rollback(t))
        self.assertEqual(len(v.doc["lights"]), 3)
        v.undo()
        self.assertEqual(len(v.doc["lights"]), 4)
        self.assertTrue(h.hist_restore(json.loads(t[1])))
        self.assertEqual([len(v.doc["lights"]), v.hist.can_undo()], [3, False])

    def test_vistas_y_herramientas(self):
        v = self.v
        v.open_path(self.path)
        for aid, tool in (("edit.move", "move"), ("edit.rotate", "rotate"), ("material.apply", "paint"), ("measure.tape", "measure"), ("edit.select", "select")):
            v.brush = "pf.gold"
            AB.run("render." + aid)
            self.assertEqual(v.tool(), tool)
        AB.run("render.nav.pan")
        self.assertEqual(v.viewer.nav, "pan")
        AB.run("render.views.grid4")
        self.assertEqual(v.viewer.layout3d.mode, "quad")


@unittest.skipUnless(GL, "sin OpenGL 3.3")
class DeVerdad(Base):
    """Con la tarjeta gráfica (QT_QPA_PLATFORM=windows)."""

    def setUp(self):
        super().setUp()
        self.v.open_path(self.path)
        self.v.edit_shot(size=[160, 200])
        self.v.show()
        self.wait(lambda: self.v.viewer._live_img is not None)

    def test_vista_en_vivo_se_quita_al_mover(self):
        w = self.v.viewer
        self.assertEqual(round(w._live_rect.width() / w._live_rect.height(), 2), 0.8)
        w.cameraChanged.emit(w.layout3d.main)
        self.assertIsNone(w._live_img)
        self.v.ui.set_live(False)
        QTest.qWait(500)
        self.assertIsNone(w._live_img)

    def test_una_marca_puesta_en_la_escena(self):
        from brand_core import mockups as MK
        from brand_core import store as BS
        from tests import test_brand_mockups as TB
        v = self.v
        self.assertTrue(v.ui.sim.isHidden())                       # sin marca no hay nada que decir
        b = TB.brand(self.cfg)
        m = MK.new("bag", b)
        MK.save(self.cfg, b["id"], [m])
        v.new_scene()
        self.assertTrue(v.open_path(os.path.join(MK.folder(self.cfg, b["id"]), m["id"] + ".glb")))
        self.assertEqual((v.ui.sim.isHidden(), v.ui.sim.isChecked(), v.viewer.note), (False, True, MK.LABEL))
        b["colors"][0]["hex"] = "#224488"
        BS.save(self.cfg, b)
        v.check_links()
        self.assertIn("ha cambiado", v.ui.o_msg.text())
        self.assertEqual((v.ui.o_warn.isHidden(), v.ui.o_upd.text()), (False, "Traer los cambios"))
        v.update_model(next(iter(v.doc["models"])))
        self.assertTrue(v.ui.o_warn.isHidden())
        v.edit_shot(size=[400, 300])
        v.set_output(quality="draft")
        corner = []
        for on in (True, False):
            v.ui.sim.setChecked(not on)
            v.ui.sim.click()
            self.assertTrue(v.render())
            self.wait(lambda: v.job().is_final, 60)
            im = QImage(v.renders()[0]["path"])
            corner.append(im.pixelColor(13, im.height() - 16).lightness())
        self.assertLess(corner[0], 60)                              # el rótulo, solo si se deja puesto
        self.assertGreater(corner[1], 120)
        self.assertEqual(v.viewer.note, MK.LABEL)                   # en el programa se ve siempre
        self.assertEqual(self.said, [])

    def test_elegir_el_fondo_no_tine_la_escena(self):
        v, w = self.v, self.v.viewer
        v.ui.set_live(False)
        nid = RV.LT.backdrop(v.doc)["id"]

        def seen(ids):
            w.select(ids)
            last = [None]

            def still():                                            # hasta que la vista se queda quieta: dos veces lo mismo
                QTest.qWait(150)
                was, last[0] = last[0], w.grabFramebuffer()
                return not w._timer.isActive() and was is not None and was == last[0]
            self.wait(still)
            im = last[0]
            c = im.pixelColor(im.width() // 20, im.height() - im.height() // 20)
            return c.red(), c.green(), c.blue()
        a, b = seen([]), seen([nid])
        self.assertLess(max(abs(x - y) for x, y in zip(a, b)), 6, (a, b))

    def test_arrastrar_una_luz_y_pintar_con_el_raton(self):
        v, w = self.v, self.v.viewer
        v.ui.show_tab("light")
        v.look_through(False)
        cam = w.layout3d.cams[w.layout3d.main]
        cam.zoom(4)
        q, _ok = GZ.project(cam, w.width(), w.height(), [w.light_at(li) for li in v.doc["lights"]])
        k = next(i for i, p in enumerate(q) if 0 < p[0] < w.width() and 0 < p[1] < w.height())
        li, n = v.doc["lights"][k], len(v.hist.undo_stack)
        old, lux = list(li["pos"]), RV.LT.lux_at(li, RV.LT.subject(v.sc)[0])
        a = QPoint(*map(int, q[k]))
        QTest.mousePress(w, Qt.LeftButton, Qt.NoModifier, a)
        for d in (20, 60):
            QTest.mouseMove(w, a + QPoint(d, 10))
        QTest.mouseRelease(w, Qt.LeftButton, Qt.NoModifier, a + QPoint(60, 10))
        self.assertEqual([v.item, len(v.hist.undo_stack) - n], [("light", li["id"]), 1])
        new = next(x for x in v.doc["lights"] if x["id"] == li["id"])
        self.assertNotEqual(old, new["pos"])
        self.assertAlmostEqual(RV.LT.lux_at(new, RV.LT.subject(v.sc)[0]), lux, places=5)
        v.ui.show_tab("materials")
        v.viewer.fit()
        v.select("", "")
        v.use_material("pf.copper")
        q, _ok = GZ.project(cam, w.width(), w.height(), [[0, 20, 0]])
        QTest.mouseClick(w, Qt.LeftButton, Qt.NoModifier, QPoint(*map(int, q[0])))
        self.assertEqual(v.doc["materials"][MT.of(v.doc, self.node("Bola"))]["name"], "Cobre")

    def test_renderizar_comparar_volver_y_guardar(self):
        v = self.v
        v.set_output(quality="draft")
        for color in ("#20A040", "#A02080"):
            v.select("node", self.node("Bola"))
            v.mat_id = MT.of(v.doc, v.item[1])
            v.edit_material(color=color)
            self.assertTrue(v.render())
            self.wait(lambda: v.job().is_final and v.ui.bar.currentIndex() == 0)
        rows = v.renders()
        self.assertEqual([len(rows), v.ui.bar.currentIndex()], [2, 0])
        self.assertTrue(all(QImage(r["path"]).width() == 160 for r in rows))
        v.ui.toggle_compare()
        self.assertIsNotNone(v.ui.picture.other)
        v.back_to(rows[1])
        self.assertEqual(v.doc["materials"][MT.of(v.doc, self.node("Bola"))]["color"], "#20A040")
        v.undo()
        self.assertEqual(v.doc["materials"][MT.of(v.doc, self.node("Bola"))]["color"], "#A02080")
        dst = os.path.join(os.path.dirname(self.cfg), "copia.jpg")
        v._save_path = lambda *_a: dst
        self.assertEqual(v.save_render(rows[0]), dst)
        self.assertEqual(QImage(dst).height(), 200)

    def test_solo_una_zona(self):
        """Se arrastra sobre el encuadre, la vista en vivo pinta solo eso y la imagen sale de ese trozo."""
        v, w = self.v, self.v.viewer
        v.look_through(False)
        AB.run("render.output.region")
        self.assertEqual([v.through, v.tool()], [True, "region"])                    # hay que ver el encuadre
        f = w.frame()
        a, b = (QPoint(round(f.x() + f.width() * k), round(f.y() + f.height() * k)) for k in (0.25, 0.75))
        n = len(v.hist.undo_stack)
        QTest.mousePress(w, Qt.LeftButton, Qt.NoModifier, b)
        QTest.mouseMove(w, a)
        QTest.mouseRelease(w, Qt.LeftButton, Qt.NoModifier, a)
        self.assertEqual([v.tool(), len(v.hist.undo_stack) - n], ["select", 1])
        np.testing.assert_allclose(v.shot()["region"], [0.25, 0.25, 0.75, 0.75], atol=0.01)
        self.wait(lambda: w._live_img is not None)
        f = w.frame()
        self.assertAlmostEqual(w._live_rect.width() / f.width(), 0.5, delta=0.02)
        self.assertAlmostEqual(w._live_rect.x(), f.x() + f.width() / 4, delta=3)
        v.set_output(quality="draft")
        self.assertIn("Zona", v.ui.size_btn.text())
        v.render()
        self.wait(lambda: v.job().is_final)
        app.processEvents()
        img = QImage(v.renders()[0]["path"])
        self.assertAlmostEqual(img.width(), 80, delta=2)
        self.assertAlmostEqual(img.height(), 100, delta=2)
        v.set_output(kind="turntable", photos=2)                                    # el giro, entero
        v.render()
        self.wait(lambda: v.job().is_final)
        app.processEvents()
        d = v.renders()[0]["path"]
        self.assertEqual(QImage(os.path.join(d, os.listdir(d)[0])).width(), 160)
        v.set_tool("region")
        QTest.mouseClick(w, Qt.LeftButton, Qt.NoModifier, a)
        self.assertIsNone(v.shot()["region"])
        v.undo()
        self.assertIsNotNone(v.shot()["region"])

    def test_giro_y_video_entre_camaras(self):
        v = self.v
        v.set_output(kind="turntable", photos=8, quality="draft")
        self.assertTrue(v.render())
        self.wait(lambda: v.job().is_final, 60)
        app.processEvents()
        r = v.renders()[0]
        self.assertTrue(os.path.isdir(r["path"]))
        self.assertEqual(len(os.listdir(r["path"])), 8)
        v.add_camera()
        v.set_output(kind="path", seconds=1.0, photos=0)
        self.assertEqual(v.why_not(), "")
        self.assertTrue(v.render())
        self.wait(lambda: v.job().is_final, 60)
        app.processEvents()
        self.assertTrue(v.renders()[0]["path"].endswith(".mp4"))
        self.assertGreater(os.path.getsize(v.renders()[0]["path"]), 1000)

    def test_video_para_compartir(self):
        v, got = self.v, []
        v.set_output(kind="image", quality="draft", seconds=1.0)
        self.assertTrue(v.video_to_share(lambda *a: got.append(a)))
        self.wait(lambda: got, 60)
        self.assertEqual([len(got), got[0][1], got[0][0].endswith(".mp4"), v.output["kind"]], [1, "", True, "image"])
        self.assertEqual(v.video_to_share(lambda *a: got.append(a)), "")            # la escena no ha cambiado: el mismo
        self.assertEqual(got[1], got[0])
        v.edit_shot(exposure=1.0)
        self.assertEqual(v.shared_video(), "")
        v.video_to_share(lambda *a: got.append(a), "path")                          # con una cámara no hay recorrido
        self.assertEqual(got[2][0], "")
        self.assertIn("cámaras", got[2][1])
        v.video_to_share(lambda *a: got.append(a))
        v.cancel_render()
        self.wait(lambda: len(got) == 4)
        self.assertEqual(got[3][0], "")

    def test_pausar_y_cancelar(self):
        v = self.v
        v.edit_shot(size=[2400, 3000])
        v.render()
        self.wait(lambda: v.job().progress > 0.02)
        v.pause_render()
        seen = [-1.0]

        def still():                                # el trozo que estaba a medias se acaba: con el PC cargado tarda más
            p = v.job().progress
            QTest.qWait(300)
            seen.append(p)
            return v.job().progress == p == seen[-2]
        self.wait(still, 60)
        self.assertFalse(v.job().is_final)
        v.cancel_render()
        self.wait(lambda: v.job().is_final)
        self.wait(lambda: [d["status"] for d in v._queue._read()] == ["cancelled"])         # y apuntado en el disco
        self.assertEqual(v.renders(), [])

    def test_muestras_de_la_biblioteca(self):
        ui = self.v.ui
        ui.samples.failed = False
        m = self.v.lib.get("pf.gold")
        self.assertIsNone(ui.samples.get(m))
        self.wait(lambda: os.path.exists(ui.samples.path(m)))
        c = QImage(ui.samples.path(m)).pixelColor(64, 40)
        self.assertGreater(c.red(), c.blue())


class Enlaces(Base):
    def test_una_lectura_que_acaba_con_otra_escena_abierta_no_se_mete(self):
        v = self.v
        held = []
        v.bg.run = lambda work, done: held.append(done)
        v.bring([{"kind": "garment", "name": "Camiseta"}])
        v.new_scene()
        held[0]([{}], None)
        self.assertEqual(v.doc["models"], {})
        self.assertEqual(LNK.KINDS["garment"], "Prenda")
        self.assertEqual(SD.EXT, ".pfscene")


if __name__ == "__main__":
    unittest.main()
