"""RENDER, tanda 3 de las fichas 3D: la toma por capas, el despiece y el corte, los acabados y el giro para la web."""
import os
import unittest

import numpy as np

from render3d import exploded as EX
from render3d import finishes as FN
from render3d import layers as LY
from render3d import materials as MT
from render3d import motion as MO
from render3d import queue as Q
from render3d import scene as SC
from render3d import scene_doc as SD
from render3d import shots as SH
from render3d import still as ST
from tests.test_render3d_viewer import solid
from tests.test_render_tanda2 import OFF
from tests.test_render_view import Base

GL = unittest.skipUnless(OFF.ok, "sin OpenGL")


def run(sc, t):
    OFF.gl.make_current()
    try:
        return Q.KINDS[t["kind"]](Q.Run(OFF, sc, t, lambda: None, lambda _f: None, lambda _i: None))
    finally:
        OFF.gl.done()


@GL
class Capas(Base):
    def test_el_psd_trae_la_imagen_y_sus_piezas(self):
        from psd_tools import PSDImage
        v = self.v
        self.assertTrue(v.open_path(self.path))
        v.edit_shot(size=[240, 180])
        sc = v.sc
        t = Q.task(v.shot(), self.cfg, "draft", "psd", name="Capas")
        p = run(sc, t)
        self.assertTrue(p.endswith("Capas.psd"))
        d = PSDImage.open(p)
        self.assertEqual(d.size, (240, 180))
        by = {x.name: x for x in d.descendants()}
        self.assertEqual([x.name for x in d if x.visible], ["Imagen"])                         # todo lo demás, apagado
        for n in ("Bola", "Peana", "Entorno", "Profundidad (blanco, lo cercano)"):
            self.assertIn(n, by)
        t["format"] = "png"                                                                    # y la imagen es la de siempre
        from PIL import Image
        want = np.asarray(Image.open(run(sc, t)).convert("RGB")).astype(int)
        got = np.asarray(by["Imagen"].topil().convert("RGB")).astype(int)
        self.assertLessEqual(np.abs(want - got).max(), 1)
        a = {}                                                                                 # los recortes: donde está cada cosa, sin pisarse
        for n in ("Bola", "Peana"):
            c = Image.new("L", d.size)
            c.paste(by[n].topil().getchannel("A"), by[n].offset)
            a[n] = np.asarray(c).astype(int)
        self.assertGreater((a["Bola"] > 250).sum(), 200)
        self.assertLessEqual((a["Bola"] + a["Peana"]).max(), 258)
        ys = [np.average(np.arange(180), weights=a[n].sum(axis=1)) for n in ("Bola", "Peana")]
        self.assertLess(*ys)
        z = np.asarray(by["Profundidad (blanco, lo cercano)"].topil().convert("L"))
        self.assertGreater(z.max(), 150)
        self.assertLess(z[0, 0], 5)

    def test_despues_la_siguiente_imagen_es_la_normal(self):
        """Lo que se cambia para sacar las capas no se queda puesto."""
        v = self.v
        v.open_path(self.path)
        v.edit_shot(size=[160, 120])
        a = ST.render(OFF, v.sc, v.shot(), 6)
        run(v.sc, Q.task(v.shot(), self.cfg, "draft", "psd"))
        self.assertEqual(ST.render(OFF, v.sc, v.shot(), 6), a)

    def test_en_la_ventana(self):
        v = self.v
        v.open_path(self.path)
        self.assertGreaterEqual(v.ui.fmt.findData("psd"), 0)
        v.set_output(format="psd")
        self.assertEqual(v.ui.fmt.currentData(), "psd")
        v.edit_shot(size=[160, 120])
        v.set_output(quality="draft")
        self.assertTrue(v.render())
        self.wait(lambda: v.job().is_final)
        self.assertTrue(v.renders()[0]["path"].endswith(".psd"))
        from render_panels import thumb
        self.assertFalse(thumb(v.renders()[0]["path"], 100).isNull())


class Piezas(unittest.TestCase):
    def test_muchas_piezas_van_por_modelo(self):
        sc = SC.new_scene()
        top = SC.add_node(sc, None, "Motor")
        for k in range(LY.MOST + 5):
            SC.add_object(sc, solid(), f"t{k}", parent=top)
        self.assertEqual([n for n, _i in EX.pieces(sc, (), LY.MOST)], ["Motor"])


def rod(sc, name, y, r=10.0, h=10.0, x=0.0, parent=None):
    """Un bloque de 2r × h × 2r con su base a la altura `y`."""
    p = solid(1.0)
    q = p["pos"] - (p["pos"].min(axis=0) + p["pos"].max(axis=0)) / 2
    mat = SC.add_material(sc, SC.material("matte", color="#C0C0C0"))
    return SC.add_object(sc, SC.prim(q * [2 * r, h, 2 * r] + [x, y + h / 2, 0], p["tri"], p["nrm"], p["uv"], mat), name, parent=parent)


def tower():
    sc = SC.new_scene()
    for k, n in enumerate(("base", "medio", "tapa")):
        rod(sc, n, k * 10.0)
    return sc


def box_of(sc, name):
    i = next(n["id"] for n in sc["nodes"] if n["name"] == name)
    return SC.bbox(sc, {i})


class Despiece(unittest.TestCase):
    def test_en_vertical_no_se_tocan_y_la_de_abajo_no_se_mueve(self):
        sc = tower()
        got = EX.dress(sc, {"apart": {"way": "y", "amount": 100}})
        a, b, c = (box_of(got, n) for n in ("base", "medio", "tapa"))
        np.testing.assert_allclose(a[0], box_of(sc, "base")[0], atol=1e-6)
        self.assertGreater(b[0][1] - a[1][1], 1)
        self.assertGreater(c[0][1] - b[1][1], 1)
        half = EX.dress(sc, {"apart": {"way": "y", "amount": 50}})
        self.assertAlmostEqual(box_of(half, "tapa")[0][1], (20 + c[0][1]) / 2, 5)
        self.assertIsNot(got["nodes"][2], sc["nodes"][2])
        np.testing.assert_allclose(box_of(sc, "tapa")[0][1], 20, atol=1e-6)                     # la escena, igual

    def test_los_tornillos_de_la_misma_altura_salen_juntos(self):
        sc = tower()
        for k, x in enumerate((-30.0, 30.0)):
            rod(sc, f"t{k}", 30, 2, 10, x)
        got = EX.dress(sc, {"apart": {"way": "y", "amount": 100}})
        self.assertAlmostEqual(box_of(got, "t0")[0][1], box_of(got, "t1")[0][1], 6)
        self.assertGreater(box_of(got, "t0")[0][1], box_of(got, "tapa")[1][1])

    def test_nada_se_hunde_en_el_suelo(self):
        sc = tower()
        for way in EX.WAYS:
            got = EX.dress(sc, {"apart": {"way": way, "amount": 100}})
            self.assertGreaterEqual(min(box_of(got, n)[0][1] for n in ("base", "medio", "tapa")), -1e-6)

    def test_dentro_de_un_modelo_girado_y_escalado(self):
        sc = SC.new_scene()
        m = np.diag([2.0, 2, 2, 1])
        m[:3, 3] = 5, 0, 7
        top = SC.add_node(sc, None, "Modelo", m)
        up = rod(sc, "a", 0, parent=top)
        rod(sc, "b", 10, parent=up)                                                             # una pieza colgada de otra
        was = box_of(sc, "a")
        got = EX.dress(sc, {"apart": {"way": "y", "amount": 100}})
        i = {n["name"]: n["id"] for n in got["nodes"]}
        a, b = SC.bbox(got, {i["a"]}), SC.bbox(got, {i["b"]})
        np.testing.assert_allclose(a, was, atol=1e-6)
        self.assertGreater(b[0][1] - a[1][1], 2)

    def test_solo_se_escribe_si_se_usa(self):
        s = SH.clean({"apart": {"way": "y", "amount": 0}, "cut": {"at": 0}})
        self.assertFalse({"apart", "cut"} & s.keys())
        s = SH.clean({"apart": {"way": "raro", "amount": 900}, "cut": {"axis": "w", "at": 20, "color": "rojo", "skip": [1, "a"]}})
        self.assertEqual(s["apart"], {"way": "out", "amount": 100})
        self.assertEqual(s["cut"], {"axis": "z", "at": 20, "flip": False, "skip": ["a"]})
        sc = tower()
        self.assertIs(EX.dress(sc, SH.clean({})), sc)

    def test_entre_dos_camaras_se_abre(self):
        a, b = {}, {"apart": {"way": "y", "amount": 80}, "cut": {"axis": "x", "at": 50, "flip": False, "skip": []}}
        self.assertEqual(EX.between(a, b, 0.5)["apart"]["amount"], 40)
        self.assertEqual(EX.between(a, b, 0.5)["cut"]["at"], 25)
        self.assertEqual(EX.between(a, b, 0.0), {})
        c = {"apart": {"way": "x", "amount": 60}}
        self.assertNotIn("apart", EX.between(b, c, 0.5))
        self.assertEqual(EX.between(b, c, 0.75)["apart"], {"way": "x", "amount": 30})

    def test_en_el_giro_salen_y_vuelven(self):
        sc = tower()
        s = SH.clean({**SH.new(sc, "a", (64, 64)), "apart": {"way": "y", "amount": 100}, "cut": {"axis": "x", "at": 50}})
        t = MO.turntable_task(s, "", photos=8, opens=True)
        high = [SC.bbox(MO.at(sc, t, k, 8, np.zeros(3))[0])[1][1] for k in range(8)]
        self.assertAlmostEqual(high[0], 30, 5)
        self.assertEqual(int(np.argmax(high)), 4)
        self.assertAlmostEqual(high[1], high[7], 5)
        p = next(iter(MO.at(sc, t, 2, 8, np.zeros(3))[0]["away"].values()))                     # y el corte da la vuelta con la pieza
        np.testing.assert_allclose(np.abs(p[:3]), [0, 0, 1], atol=1e-9)


@GL
class Corte(unittest.TestCase):
    SIZE = (160, 160)

    def shot(self, sc, **kw):
        s = SH.new(sc, "T", self.SIZE)
        cam = SH.camera(s)
        cam.yaw, cam.pitch = 0, 0
        s["view"] = cam.state()
        return SH.clean({**s, "auto": False, "transparent": True, **kw})

    def img(self, sc, s, n=8):
        import export_formats as EF
        return EF.qimage_to_array(ST.render(OFF, sc, s, n)).astype(int)

    def scene(self, closed=True):
        sc = SC.new_scene()
        i = rod(sc, "caja", 0, 20, 40)
        if not closed:
            p = sc["meshes"][SC.node(sc, i)["mesh"]]["prims"][0]
            p["tri"] = p["tri"][:-2]
        sc["lights"].append(SC.light("sun", dir=[0, 0, -1], intensity=3))
        return sc

    def test_lo_macizo_sale_macizo_y_del_color_pedido(self):
        sc = self.scene()
        a = self.img(sc, self.shot(sc, cut={"axis": "z", "at": 50, "color": "#FF0000"}))[80, 80]
        self.assertGreater(a[3], 250)
        self.assertGreater(a[0], a[1] + 60)
        b = self.img(sc, self.shot(sc, cut={"axis": "z", "at": 50}))[80, 80]
        self.assertLess(abs(b[0] - b[1]), 12)

    def test_la_cara_del_corte_esta_en_su_sitio(self):
        """La luz y las sombras la ven donde está, no en la espalda de la pieza."""
        sc = self.scene()
        whole = self.shot(sc)
        half = SC.new_scene()                                                                   # lo mismo, modelado ya por la mitad
        p = solid(1.0)
        q = p["pos"] - (p["pos"].min(axis=0) + p["pos"].max(axis=0)) / 2
        SC.add_object(half, SC.prim(q * [40, 40, 20] + [0, 20, -10], p["tri"], p["nrm"], p["uv"], SC.add_material(half, SC.material("matte", color="#C0C0C0"))), "media")
        half["lights"] = [SC.light("point", pos=[30, 60, 50], intensity=2e3)]
        sc["lights"] = half["lights"]
        a, b = self.img(sc, {**whole, "cut": {"axis": "z", "at": 50, "flip": False, "skip": []}}, 32), self.img(half, whole, 32)
        self.assertLess(np.abs(a - b)[40:120, 40:120].max(), 6)

    def test_lo_abierto_sale_hueco_y_lo_que_se_deja_entero_no_cambia(self):
        self.assertEqual(EX.solid(self.scene()["meshes"].popitem()[1]["prims"]), 1)
        self.assertEqual(EX.solid(self.scene(False)["meshes"].popitem()[1]["prims"]), 0)
        sc = self.scene()
        i = sc["nodes"][0]["id"]
        want, s = self.img(sc, self.shot(sc)), self.shot(sc, cut={"axis": "z", "at": 50, "skip": [i]})
        np.testing.assert_array_equal(self.img(sc, s), want)

    def test_se_toca_lo_que_se_ve(self):
        from render3d.pick import pick_scene
        sc = tower()
        cut = EX.dress(sc, {"cut": {"axis": "y", "at": 60, "flip": False, "skip": []}})
        name = lambda h: SC.node(sc, h["node"])["name"]  # noqa: E731
        o, d = (0.5, 100, 0.3), (0, -1, 0)
        self.assertEqual(name(pick_scene(sc, o, d)), "tapa")
        self.assertEqual(name(pick_scene(cut, o, d)), "base")


class Acabados(Base):
    def paint(self, name, colour):
        v = self.v
        v.select("node", self.node(name))
        v.mat_id = MT.of(v.doc, self.node(name), 0)
        v.edit_material(color=colour)

    def colour(self, name):
        return self.v.doc["materials"][MT.of(self.v.doc, self.node(name), 0)]["color"].upper()

    def test_guardar_cambiar_y_volver(self):
        v = self.v
        v.open_path(self.path)
        self.assertNotIn("finishes", v.doc)
        self.paint("Bola", "#112233")
        v._name = lambda _t, _x: "Azul"
        v.save_finish()
        self.paint("Bola", "#AA5500")
        v.split_material()                                                                      # otro material, no solo otro color
        v._name = lambda _t, _x: "Naranja"
        v.save_finish()
        blue, orange = (f["id"] for f in v.doc["finishes"])
        self.assertEqual(FN.current(v.doc), orange)
        v.put_finish(blue)
        self.assertEqual((self.colour("Bola"), FN.current(v.doc)), ("#112233", blue))
        self.paint("Bola", "#000000")                                                           # cambiar la escena no cambia lo guardado
        self.assertEqual(FN.current(v.doc), "")
        v.put_finish(orange)
        self.assertEqual(self.colour("Bola"), "#AA5500")
        v.undo()
        self.assertEqual(self.colour("Bola"), "#000000")
        self.assertEqual(SD.normalize(v.doc)["finishes"], v.doc["finishes"])
        v.drop_finish(blue)
        v.drop_finish(orange)
        self.assertNotIn("finishes", v.doc)

    def test_dos_piezas_con_la_misma_malla(self):
        v = self.v
        v.open_path(self.path)
        a = SC.node(v.doc, self.node("Bola"))
        v.doc["nodes"].append({**a, "id": "otra", "name": "Otra"})
        MT.assign(v.doc, ["otra"], MT.of(v.doc, self.node("Peana"), 0))
        fid = FN.save(v.doc, "x")
        want = {n["id"]: MT.of(v.doc, n["id"], 0) for n in v.doc["nodes"] if n["mesh"]}
        SC.node(v.doc, "otra")["mesh"] = a["mesh"]
        FN.put(v.doc, fid)
        self.assertEqual({n["id"]: MT.of(v.doc, n["id"], 0) for n in v.doc["nodes"] if n["mesh"]}, want)

    def test_la_textura_guardada_no_se_pierde(self):
        v = self.v
        v.open_path(self.path)
        mid = MT.of(v.doc, self.node("Bola"), 0)
        v.doc["textures"]["t"] = {"name": "", "mime": "image/png", "wrap": "repeat", "file": "0" * 64}
        v.doc["materials"][mid]["maps"] = {"base": "t"}
        FN.save(v.doc, "con dibujo")
        before = SD.used_materials(v.doc)
        MT.assign(v.doc, [self.node("Bola")], MT.of(v.doc, self.node("Peana"), 0))
        SD.prune(v.doc, before)
        self.assertIn("t", v.doc["textures"])

    @GL
    def test_todos_de_una_vez(self):
        from PIL import Image
        v = self.v
        v.open_path(self.path)
        self.assertFalse(v.render(all_finishes=True))                                           # aún no hay ninguno, y lo dice
        v.edit_shot(size=[96, 96])
        v.set_output(quality="draft", kind="image", format="png")
        for n, c in (("Rojo/uno", "#E01010"), ("Verde", "#10C010")):
            self.paint("Bola", c)
            v._name = lambda _t, _x, n=n: n
            v.save_finish()
        self.assertTrue(v.render(all_finishes=True))
        self.wait(lambda: v.job().is_final)
        got = {r["name"].rsplit(" · ", 1)[1]: np.asarray(Image.open(r["path"]).convert("RGB")) for r in v.renders()}
        self.assertEqual(set(got), {"Rojo_uno", "Verde"})
        many = {k: (int(((a[..., 0] > a[..., 1] + 60)).sum()), int((a[..., 1] > a[..., 0] + 60).sum())) for k, a in ((k, a.astype(int)) for k, a in got.items())}
        self.assertGreater(many["Rojo_uno"][0], 100)
        self.assertGreater(many["Verde"][1], 100)
        self.assertEqual((many["Rojo_uno"][1], many["Verde"][0]), (0, 0))


class Web(Base):
    def test_la_version_gratuita_no_se_salta_el_limite(self):
        """El PSD y las fotos sueltas del giro no pasan por `free_export.finish`: se piden ya a su tamaño."""
        from unittest import mock

        import free_export as FE
        v, got = self.v, []
        v.open_path(self.path)
        v.edit_shot(size=[3000, 4000])
        full = mock.Mock(id="x")
        with mock.patch("free_export_ui.ask", return_value=True), mock.patch.object(v.queue, "add", side_effect=lambda _d, t: got.append(t[0]["shot"]["size"]) or full):
            for limited in (False, True):
                p = FE.Policy("render", True, 2048) if limited else FE.Policy("render")
                with mock.patch.object(FE, "policy", return_value=p):
                    for o in ({"kind": "image", "format": "psd"}, {"kind": "turntable", "photos": 36}):
                        v.set_output(**o)
                        self.assertTrue(v.render())
        v.job_id = ""
        self.assertEqual([list(x) for x in got], [[3000, 4000]] * 2 + [[1536, 2048]] * 2)
        self.assertEqual(list(v.shot()["size"]), [3000, 4000])                                  # la cámara no cambia

    def test_la_pagina_lo_lleva_todo_dentro(self):
        from render3d import webturn as WT
        t = WT.page([b"a", b"b", b"c"], 'Taza <"roja">', "#112233")
        self.assertEqual(t.count("data:image/jpeg;base64,"), 3)
        self.assertNotIn("http", t)
        self.assertNotIn("@", t.split("<script>")[0].replace("@media", ""))
        self.assertIn("Taza &lt;&quot;roja&quot;&gt;", t)
        self.assertEqual(WT.size((3000, 1500)), (1200, 600))
        self.assertEqual(WT.size((300, 150)), (300, 150))

    @GL
    def test_se_hace_se_ve_y_se_guarda(self):
        from render_panels import thumb
        v = self.v
        v.open_path(self.path)
        v.edit_shot(size=[80, 100])
        v.set_output(kind="turntable", photos=-6, quality="draft")
        self.assertTrue(v.render())
        self.wait(lambda: v.job().is_final)
        r = v.renders()[0]
        self.assertTrue(r["path"].endswith(".html"), v.job().warnings)
        with open(r["path"], encoding="utf-8") as f:
            self.assertEqual(f.read().count("<img"), 6)
        self.assertEqual((thumb(r["path"], 400).width(), thumb(r["path"], 400).height()), (80, 100))


class Ventana(Base):
    def test_se_separa_se_corta_y_se_deshace(self):
        v = self.v
        v.open_path(self.path)
        before = [n["matrix"] for n in v.doc["nodes"]]
        v.edit_apart(amount=100)
        self.assertGreater(SC.bbox(v.viewer.sc)[1][1], SC.bbox(v.sc)[1][1] + 1)
        self.assertEqual(before, [n["matrix"] for n in v.doc["nodes"]])
        v.set_tool("move")                                                                      # para colocar, montada: lo que se mueve es lo de verdad
        self.assertIs(v.viewer.sc, v.sc)
        v.set_tool("select")
        self.assertIsNot(v.viewer.sc, v.sc)
        v.edit_apart(way="x")
        v.edit_apart(amount=0)
        self.assertNotIn("apart", v.shot())
        self.assertIs(v.viewer.sc, v.sc)
        v.edit_apart(amount=30)
        self.assertEqual(v.shot()["apart"]["way"], "x")                                         # como estaba
        v.edit_cut(at=50)
        v.select("node", self.node("Bola"))
        v.cut_whole(True)
        self.assertEqual(v.shot()["cut"]["skip"], [self.node("Bola")])
        self.assertNotIn(self.node("Bola"), v.viewer.sc["away"])
        self.assertIn(self.node("Peana"), v.viewer.sc["away"])
        for _k in range(9):
            v.undo()
        self.assertFalse({"apart", "cut"} & (v.shot() or {}).keys())

    def test_la_casilla_del_giro_solo_si_hay_que_abrir(self):
        v = self.v
        v.open_path(self.path)
        v.set_output(kind="turntable")
        self.assertTrue(v.ui.opens.isHidden())
        v.edit_apart(amount=60)
        self.assertFalse(v.ui.opens.isHidden())


if __name__ == "__main__":
    unittest.main()
