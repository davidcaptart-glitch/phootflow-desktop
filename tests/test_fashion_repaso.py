"""Segunda pasada de FASHION: lo que se rompía con la ventana real. Todo inventado; el disco lleno y los archivos dañados
son simulados."""
import json
import os
import tempfile
import time
import unittest
from unittest import mock

import tests._qt_env  # noqa: F401
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QPainter
from PySide6.QtWidgets import QApplication, QMessageBox

APP = QApplication.instance() or QApplication([])

import fashion  # noqa: E402
import fashion_design as DZ  # noqa: E402
import fashion_doc as FD  # noqa: E402
import fashion_dtf as FX  # noqa: E402
import fashion_garments as FG  # noqa: E402
import fashion_mesh as FM  # noqa: E402
import fashion_sim as FS  # noqa: E402
import fashion_techpack as TP  # noqa: E402

FULL = OSError(28, "No space left on device")


def spin(cond=lambda: False, t=0.3):
    end = time.time() + t
    while time.time() < end and not cond():
        APP.processEvents()
        time.sleep(0.01)


def png(path, w=600, h=400, margin=0, color="#C02020"):
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.fillRect(margin, margin, w - 2 * margin, h - 2 * margin, QColor(color))
    p.end()
    img.save(path)
    return path


class Base(unittest.TestCase):
    def setUp(self):
        self.cfg, self.out = tempfile.mkdtemp(), tempfile.mkdtemp()
        self.cat = FG.catalog(self.cfg)
        self.said = []
        self.answer = QMessageBox.No
        ps = [mock.patch.object(QMessageBox, n, staticmethod(lambda *a, **k: self.said.append(a[2])))
              for n in ("information", "warning")]
        ps.append(mock.patch.object(QMessageBox, "question", staticmethod(
            lambda *a, **k: (self.said.append(a[2]), self.answer)[1])))
        ps.append(mock.patch.object(FS, "drape", self.drape))
        for p in ps:
            p.start()
            self.addCleanup(p.stop)

    @staticmethod
    def drape(defn, size, spacing=None, progress=None, **_k):
        return FM.build(defn, size or defn.get("base", "M"), spacing=24)

    def project(self, name="Uno", garment="tee-classic"):
        d = FD.new_project(name)
        FD.add_garment(d, self.cat[garment])
        FD.save(self.cfg, d, version=False)
        time.sleep(0.02)
        return d

    def view(self, doc=None):
        v = fashion.FashionView(self.cfg)
        self.addCleanup(v.shutdown)
        v._thumb_queue = []
        v.resize(1400, 900)
        if doc is not None:
            v.set_doc(doc)
        v.canvas.fit()
        return v

    def disk(self, pid):
        with open(FD.path_of(self.cfg, pid), encoding="utf-8") as f:
            return json.load(f)


class Documento(Base):
    def test_el_que_se_abre_no_lo_tapa_el_ultimo(self):
        a, b = self.project("Viejo"), self.project("Reciente")
        v = self.view()
        self.assertTrue(v.open_path(FD.path_of(self.cfg, a["id"])))
        spin()
        self.assertEqual(v.doc["name"], "Viejo")
        w = self.view()                                 # sin pedir nada, el último
        spin()
        self.assertEqual(w.doc["name"], b["name"])

    def test_disco_lleno_no_pierde_los_cambios_al_cambiar(self):
        a, b = self.project("A"), self.project("B")
        v = self.view(a)
        v.doc["name"] = "A con cambios"
        v.commit("Renombrar")
        with mock.patch.object(FD, "_write_json", side_effect=FULL):
            self.assertFalse(v.open_path(FD.path_of(self.cfg, b["id"])))
        self.assertEqual(v.doc["name"], "A con cambios")
        self.assertIn("disco está lleno", self.said[-1])
        self.assertTrue(v.save_timer.isActive())        # se vuelve a intentar solo
        self.assertTrue(v.open_path(FD.path_of(self.cfg, b["id"])))
        self.assertEqual(self.disk(a["id"])["name"], "A con cambios")

    def test_ocupado_no_es_danado(self):
        a = self.project("Bueno")
        FD.snapshot(self.cfg, dict(a, name="Antiguo"))
        with mock.patch.object(FD, "read", side_effect=PermissionError(13, "Permission denied")):
            with self.assertRaises(ValueError):
                FD.load(self.cfg, a["id"])
        self.assertEqual(self.disk(a["id"])["name"], "Bueno")

    def test_danado_recupera_la_version_que_se_pueda_leer(self):
        a = self.project("Bueno")
        FD.snapshot(self.cfg, a)
        time.sleep(0.01)
        bad = FD.snapshot(self.cfg, a)
        with open(bad, "w", encoding="utf-8") as f:
            json.dump({"version_time": time.time() + 9}, f)
        with open(FD.path_of(self.cfg, a["id"]), "w", encoding="utf-8") as f:
            f.write('{"for')
        doc, warn = FD.load(self.cfg, a["id"])
        self.assertEqual(doc["name"], "Bueno")
        self.assertIn("recuperado", warn)
        d = FD.new_project("Con basura")
        d["garments"] = ["x", None, {"id": "g"}, FD.new_garment(self.cat["polo"] if "polo" in self.cat else
                                                               self.cat["tee-classic"])]
        self.assertEqual(len(FD.normalize(d)["garments"]), 1)

    def test_la_simulacion_que_falla_o_llega_tarde(self):
        v = self.view(self.project())
        with mock.patch.object(FS, "drape", side_effect=ValueError("could not broadcast")):
            v._size_changed("XL")
            spin(lambda: not v.loading, 5)
        self.assertIn("Prueba con otra", v.busy.text())
        self.assertNotIn("broadcast", v.busy.text())
        v._size_changed("M")                            # se borra la prenda mientras cae
        v.remove_garment()
        spin(lambda: not v.loading, 20)
        self.assertIsNone(v.cur())

    def test_la_prenda_que_se_mira_va_primero(self):
        done = []

        def slow(defn, size, spacing=None, progress=None, **_k):
            for k in range(6):
                progress(k / 6)
                time.sleep(0.02)
            done.append(defn["id"])
            return FM.build(defn, size, spacing=30)
        v = self.view(self.project())
        spin(lambda: not v.loading, 20)
        with mock.patch.object(FS, "drape", slow):
            for gid in ("hoodie", "tee-oversize", "polo", "longsleeve"):
                if gid in self.cat:
                    v.add_from_catalog(gid)
            last = v.cur()["garment"]
            spin(lambda: not v.loading, 30)
        self.assertGreater(len(done), 1)
        self.assertIn(last, done[:2])                   # la que ya estaba acabando, como mucho, delante


class Arte(Base):
    def setUp(self):
        super().setUp()
        self.v = self.view(self.project())
        self.v._add_files([png(os.path.join(self.out, "logo.png"), margin=100)], "front", None)

    def mouse(self, kind, p):
        c = self.v.canvas
        c.event(QMouseEvent(kind, QPointF(*p), c.mapToGlobal(QPointF(*p)), Qt.LeftButton, Qt.LeftButton,
                            Qt.NoModifier))

    def test_deshacer_con_el_arte_agarrado(self):
        v = self.v
        L = v._cur_layer()
        at, steps = (L["x"], L["y"]), v.hist.labels()
        c = v.canvas.to_screen("front", [at])[0]
        self.mouse(QEvent.MouseButtonPress, c)
        self.mouse(QEvent.MouseMove, c + [40, 30])
        self.assertNotEqual((v._cur_layer()["x"], v._cur_layer()["y"]), at)
        v.undo()
        self.mouse(QEvent.MouseMove, c + [60, 30])      # sigue moviendo el ratón y suelta
        self.mouse(QEvent.MouseButtonRelease, c + [60, 30])
        self.assertEqual((v._cur_layer()["x"], v._cur_layer()["y"]), at)
        self.assertEqual(v.hist.labels(), steps)

    def test_un_clic_no_es_un_cambio(self):
        v = self.v
        v.add_vector("shape")
        v.undo()
        v._camera_moved()
        v.cur()["view"]["yaw"] = 77.0
        L = v.cur()["layers"][0]
        c = v.canvas.to_screen("front", [(L["x"], L["y"])])[0]
        self.mouse(QEvent.MouseButtonPress, c)
        self.mouse(QEvent.MouseButtonRelease, c)
        self.assertTrue(v.hist.can_redo(), "un clic se llevaba lo que se podía rehacer")
        v.redo()
        self.assertEqual(len(v.cur()["layers"]), 2)
        self.assertEqual(v.cur()["view"]["yaw"], 77.0)  # deshacer y rehacer no mueven la cámara

    def test_imagen_que_falta_o_danada(self):
        v, L = self.v, self.v._cur_layer()
        h = DZ.height_mm(L)
        with open(L["src"], "wb") as f:                 # dañada; el original sigue
            f.write(b"xx")
        DZ.forget_image(L["src"])
        self.assertEqual(DZ.repair_project(self.cfg, v.doc), [])
        self.assertAlmostEqual(DZ.height_mm(L), h, places=3)
        self.assertFalse(DZ.layer_image(L, 64).isNull())
        here = L["src"]
        L["src"] = "D:\\Users\\otro\\AppData\\fashion\\recursos\\" + os.path.basename(here)   # de otro equipo
        self.assertEqual(DZ.repair_project(self.cfg, v.doc), [])
        self.assertEqual(L["src"], here)
        os.remove(here)
        os.remove(L["orig"])
        DZ.forget_image(here)
        self.assertEqual(len(DZ.repair_project(self.cfg, v.doc)), 1)
        v._fill_layer_props()
        self.assertIn("Falta la imagen", v.orig_lbl.text())
        with self.assertRaises(ValueError) as e:        # nunca se manda a imprimir sin ella
            FX.send(self.cfg, v.doc, v.cur(), v.defn())
        self.assertIn("logo", str(e.exception) + "logo")

    def test_original_cambiado_no_se_cuela_al_reparar(self):
        L = self.v._cur_layer()
        os.remove(L["src"])
        DZ.forget_image(L["src"])
        png(L["orig"], color="#0000FF")
        self.assertEqual(len(DZ.repair_project(self.cfg, self.v.doc)), 1)

    def test_fotos_giradas_y_enormes(self):
        from PIL import Image
        im = Image.new("RGB", (300, 200), "red")
        ex = im.getexif()
        ex[274] = 6
        p = os.path.join(self.out, "movil.jpg")
        im.save(p, exif=ex)
        L = DZ.new_layer("image", "front", **DZ.import_asset(self.cfg, p))
        self.assertEqual(DZ.source_size(L), (200.0, 300.0))
        self.assertGreater(DZ.layer_image(L, 100).height(), DZ.layer_image(L, 100).width())
        p = os.path.join(self.out, "cartel.png")
        Image.new("L", (9000, 9000), 90).save(p, compress_level=1)
        L = DZ.new_layer("image", "front", **DZ.import_asset(self.cfg, p))
        small = DZ.layer_image(L, 300)
        self.assertFalse(small.isNull())
        self.assertLess(small.width(), 700)             # para verla no hace falta entera en memoria

    def test_la_cache_no_crece_sin_fin(self):
        with mock.patch.object(DZ, "CACHE_BYTES", 2 ** 20):
            for k in range(12):
                DZ.layer_image(DZ.new_layer("text", "front", text=f"T{k}"), 600)
            left = sum(i.sizeInBytes() for i in DZ._IMG_CACHE.values() if isinstance(i, QImage))
        self.assertLess(left, 2 ** 21)

    def test_capa_hecha_desde_fuera_va_a_su_sitio(self):
        g, pcs = self.v.cur(), self.v.pieces_of()
        L = DZ.add_layer(g, DZ.new_layer("text", "front", text="HOLA"))
        same = DZ.new_layer("text", "front", text="HOLA")
        self.v._auto_place(same)
        self.assertEqual((L["x"], L["y"], L["w"]), (same["x"], same["y"], same["w"]))
        k = DZ.add_layer(g, DZ.new_layer("shape", "front", w=50.0, h=30.0))
        self.assertEqual((k["w"], k["h"]), (50.0, 30.0))
        self.assertGreater(k["y"], 300.0)
        at0 = DZ.add_layer(g, DZ.new_layer("shape", "front", x=0.0, y=0.0))    # si se dice, se respeta
        self.assertEqual((at0["x"], at0["y"]), (0.0, 0.0))
        self.assertFalse(any("unplaced" in x for x in g["layers"]))
        self.assertTrue(all(FX._clip(FX._layer_box(x, pcs[0]), pcs[0]) is not None for x in (L, k)))

    def test_ir_a_graphics_y_volver(self):
        import graphics_engine as G
        d = G.new_design(400, 200, name="Escudo", bg="#FFFFFF")
        d["elements"].append({"id": "e1", "type": "shape", "shape": "rect", "x": 100, "y": 50, "w": 200, "h": 100,
                              "fill": "#C8102E"})
        path, v = G.save(d, self.cfg), self.v
        self.assertTrue(v.open_path(path, quiet=True))
        L = v._cur_layer()
        L["x"], L["w"] = 40.0, 90.0
        v.commit("Colocar", what="art")
        d["elements"][0]["fill"] = "#1040C0"
        G.save(d, self.cfg)
        v._back_here()
        self.assertIn("«Escudo»", v.saved_lbl.text())
        self.assertTrue(any("ha cambiado" in w for w in TP.summary(v.doc, v.cur(), v.defn(), "dtf")["warnings"]))
        src = L["src"]
        v._layer_op("update")
        self.assertNotEqual(L["src"], src)
        self.assertEqual((L["x"], L["w"]), (40.0, 90.0))
        v.undo()
        self.assertEqual(v._cur_layer()["src"], src)

    def test_combinacion_con_arte_borrado(self):
        g = self.v.cur()
        L = DZ.add_layer(g, DZ.new_layer("shape", "front", color="#00FF00"))
        cw = FD.add_colorway(g, "Verde")
        DZ.remove_layer(g, L["id"])
        self.assertTrue(FD.apply_colorway(g, cw["id"]))
        self.assertNotIn("#00FF00", FD.colorway_swatches(cw, g=g))


class Taller(Base):
    def setUp(self):
        super().setUp()
        self.doc = self.project()
        self.g = self.doc["garments"][0]
        self.d = self.cat["tee-classic"]
        self.up = DZ.add_layer(self.g, DZ.new_layer("text", "front", text="ARRIBA", x=0.0, y=500.0, w=150.0))
        self.low = DZ.add_layer(self.g, DZ.new_layer("text", "front", text="ABAJO", x=0.0, y=200.0, w=150.0))

    def send(self, job=None, **kw):
        return FX.send(self.cfg, self.doc, self.g, self.d, job_id=job and job["id"], **kw)

    def test_reenviar_tras_quitar_una_zona(self):
        import dtf.model as DM
        from dtf.store import STORE
        job, zs = self.send(qty=50)
        up, low = zs[0]["design"], zs[1]["design"]
        DM.set_design(job, low, qty=30)
        STORE.save(self.cfg, job)
        before = QImage(FX.d_path(job, DM.design(job, up)))
        DZ.remove_layer(self.g, self.up["id"])
        job, zs = self.send(job)
        self.assertEqual([z["design"] for z in zs], [low])
        self.assertEqual(DM.design(job, low)["qty"], 30)          # las copias pedidas se conservan
        self.assertEqual(QImage(FX.d_path(job, DM.design(job, up))), before)     # «ARRIBA» sigue siendo «ARRIBA»
        self.assertEqual([d["id"] for d in FX.leftovers(job, self.doc, self.g)], [up])
        self.assertEqual(FX.drop_leftovers(self.cfg, job, self.doc, self.g), 1)
        self.assertEqual([d["id"] for d in STORE.load(self.cfg, job["id"])["designs"]], [low])

    def test_anadir_encima_no_cambia_las_de_debajo(self):
        job, zs = self.send()
        ids = [z["design"] for z in zs]
        DZ.add_layer(self.g, DZ.new_layer("shape", "front", x=0.0, y=560.0, w=20.0, h=8.0))
        job, zs = self.send(job)
        self.assertEqual([z["design"] for z in zs if self.up["id"] in z["layers"]], ids[:1])
        self.assertEqual([z["design"] for z in zs if self.low["id"] in z["layers"]], ids[1:])
        self.assertFalse(FX.leftovers(job, self.doc, self.g))

    def test_trabajo_de_antes_sin_capas_apuntadas(self):
        from dtf.store import STORE
        job, zs = self.send()
        for d in job["designs"]:
            d["origin"].pop("layers")
        STORE.save(self.cfg, job)
        DZ.remove_layer(self.g, self.up["id"])
        job, z2 = self.send(job)
        self.assertEqual(z2[0]["design"], zs[1]["design"])

    def test_otro_trabajo_no_cambia_el_primero(self):
        import dtf.model as DM
        a, _ = self.send()
        self.up["text"] = "OTRO"
        self.send()
        self.assertEqual(set(DM.links(a).values()), {"ok"})

    def test_a_medias_no_cambia_nada(self):
        import dtf.model as DM
        job, _ = self.send()
        self.up["text"] = self.low["text"] = "NUEVO"
        real, n = QImage.save, []

        def save(img, path, *a):
            n.append(path)
            return len(n) < 2 and real(img, path, *a)
        with mock.patch.object(FX.QImage, "save", save), self.assertRaises(OSError):
            self.send(job)
        self.assertEqual(set(DM.links(job).values()), {"ok"})
        self.assertFalse([f for _r, _d, fs in os.walk(os.path.join(self.cfg, "fashion", "dtf")) for f in fs
                          if ".tmp" in f])

    def test_ficha_ventana_y_dtf_dicen_lo_mismo(self):
        import fashion_dtf_ui as XU
        p = png(os.path.join(self.out, "margen.png"), margin=100)       # un PNG con mucho borde vacío
        self.g["layers"] = [DZ.new_layer("image", "back", x=0.0, y=400.0, w=280.0, rot=15.0,
                                         **DZ.import_asset(self.cfg, p))]
        s = TP.summary(self.doc, self.g, self.d, "dtf")
        dlg = XU.SendDialog(self.cfg, self.doc, self.g, self.d)
        _job, zs = self.send(dpi=600)
        self.assertEqual(s["zones"][0]["where"], zs[0]["where"])
        self.assertIn(zs[0]["where"], dlg.list.item(0).text())
        img = QImage(zs[0]["path"])
        self.assertAlmostEqual(img.width() / 600 * 25.4, zs[0]["size_mm"][0], delta=0.2)

    def test_el_svg_lleva_los_degradados(self):
        from PySide6.QtSvg import QSvgRenderer
        self.g["layers"] = [DZ.new_layer("shape", "back", x=0.0, y=400.0, w=120.0, h=120.0, shape="ellipse",
                                         grad="linear")]
        _job, zs = self.send()
        img = QImage(120, 120, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        p = QPainter(img)
        QSvgRenderer(zs[0]["svg"]).render(p)
        p.end()
        self.assertEqual(img.pixelColor(60, 60).alpha(), 255)

    def test_ficha_sin_sitio_deja_la_de_antes(self):
        p = os.path.join(self.out, "ficha.pdf")
        TP.export(p, self.doc, self.g, self.d, "dtf")
        size = os.path.getsize(p)
        with mock.patch("os.replace", side_effect=FULL), self.assertRaises(OSError):
            TP.export(p, self.doc, self.g, self.d, "dtf")
        self.assertEqual((os.path.getsize(p), os.listdir(self.out)), (size, ["ficha.pdf"]))


if __name__ == "__main__":
    unittest.main()
