"""REAL ESTATE · entrega a la agencia (lámina RealEstateEntrega, D-339, pantallas 5 y 6): orden, tamaños, nombres, el
aviso de imagen modificada en la foto y en el archivo, la ubicación fuera, las marcas de privacidad (un documento
impide preparar), la etiqueta energética que avisa pero deja, rehacer solo lo cambiado y la ventana a 1366 px.
Fotos sintéticas, sin red."""
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: E402,F401

import cv2  # noqa: E402
import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

import realestate.handover as HO  # noqa: E402
import realestate.model as RM  # noqa: E402
import realestate.plans as PL  # noqa: E402
import realestate.store as RS  # noqa: E402
from tests.test_realestate_plans import plan_png  # noqa: E402


def gps_jpg(path, col, size=(1800, 1200)):
    """Una foto sintética con la ubicación guardada (como la deja la cámara)."""
    img = np.full((size[1], size[0], 3), col, np.uint8)
    cv2.rectangle(img, (size[0] // 4, size[1] * 2 // 3), (size[0] * 3 // 4, size[1] - 40), (60, 70, 90), -1)
    ex = Image.Exif()
    ex[0x010F] = "Cámara"
    gps = ex.get_ifd(0x8825)
    gps[1], gps[2], gps[3], gps[4] = "N", (40.0, 25.0, 0.0), "W", (3.0, 42.0, 0.0)
    Image.fromarray(img[..., ::-1]).save(path, exif=ex, quality=92)


def make_doc(folder, res):
    d = RM.new_property("Piso calle Olmo")
    d["zone"] = "Zona Olmo"
    for k, v, s in (("bedrooms", 2, "Cliente"), ("usable_m2", 70.9, "Nota simple")):
        RM.set_fact(d, k, v, s)
    for i, room in enumerate(("salon", "dormitorio", "fachada")):
        p = os.path.join(folder, f"f{i}.jpg")
        gps_jpg(p, (170 + i * 20, 180, 190))
        x = RM.add_file(d, p)
        RM.set_item(d, x["id"], room=room, pick="yes")
    sky = os.path.join(folder, "cielo.jpg")
    gps_jpg(sky, (200, 170, 120))
    RM.add_derived(d, sky, [d["items"][2]["id"]], "composite", {"op": "lighting", "params": {"sky": True}})
    png = os.path.join(folder, "planta.png")
    plan_png(png)
    pl = PL.import_plan(d, png, res)
    PL.calibrate(pl, [50, 50], [450, 50], 8)
    PL.add_room(pl, [[50, 50], [450, 50], [450, 350], [50, 350]], room="salon")
    PL.save_render(d, pl, res)
    return d


class Engine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        QApplication.instance() or QApplication([])

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")
        res = os.path.join(self.dir, "res")
        os.makedirs(res)
        self.doc = make_doc(self.dir, res)
        HO.set_option(self.doc, "dest", os.path.join(self.dir, "Piso calle Olmo"))

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_order_and_names(self):
        ids = [x["id"] for x in HO.photos(self.doc)]
        self.assertEqual(len(ids), 3)
        HO.move(self.doc, ids[2], 0)
        first = HO.photos(self.doc)[0]
        self.assertEqual(first["id"], ids[2])
        self.assertEqual(first["room"], "dormitorio")
        self.assertEqual(HO.name_for(self.doc, 0, first), "01_dormitorio")
        self.assertEqual(HO.name_for(self.doc, 0, first, "room_n"), "dormitorio_01")
        self.assertEqual(HO.name_for(self.doc, 0, first, "name_n"), "piso-calle-olmo_01")
        self.assertEqual(HO.example_path(self.doc), "Piso calle Olmo › Entrega › Portales › 01_dormitorio.jpg")

    def test_review_blocks_and_warns(self):
        rv = HO.review(self.doc)
        self.assertEqual(rv["block"], [])
        self.assertTrue(any("etiqueta energética" in w["title"] for w in rv["warn"]), "avisa…")
        self.assertTrue(HO.can_prepare(self.doc), "…pero deja entregar")
        self.assertTrue(any(o["title"] == HO.LOCATION_OK for o in rv["ok"]))
        bed = next(x for x in HO.photos(self.doc) if x["room"] == "dormitorio")
        HO.set_mark(self.doc, bed["id"], "document")
        rv = HO.review(self.doc)
        self.assertEqual(rv["block"][0]["title"], "En la foto del dormitorio se lee un documento")
        self.assertFalse(HO.can_prepare(self.doc))
        with self.assertRaises(ValueError):
            HO.prepare(self.cfg, self.doc)
        self.assertFalse(os.path.exists(HO.dest_root(self.doc)), "no se escribe nada")
        HO.set_mark(self.doc, bed["id"], "document", False)
        fac = next(x for x in HO.photos(self.doc) if x["room"] == "fachada")
        HO.set_mark(self.doc, fac["id"], "house_number")
        self.assertTrue(any("número del portal" in w["title"] for w in HO.review(self.doc)["warn"]))
        self.doc["address_show"] = "full"
        self.assertFalse(any("número del portal" in w["title"] for w in HO.review(self.doc)["warn"]))
        # la marca sobrevive a guardar y abrir
        self.assertEqual(RM.item(RM.normalize(self.doc), fac["id"])["privacy"], ["house_number"])

    def test_prepare_notice_location_sizes_and_redo(self):
        HO.set_option(self.doc, "sizes", ["portals", "print", "social"])
        order = [x["room"] for x in HO.photos(self.doc)]
        self.assertEqual(order, ["fachada", "salon", "dormitorio"], "la fachada primero, como en los portales")
        e = HO.prepare(self.cfg, self.doc)
        root = HO.dest_root(self.doc)
        names = sorted(os.path.relpath(f["path"], root).replace(os.sep, "/") for f in e["files"])
        for want in ("Portales/01_fachada.jpg", "Imprenta/02_salon.jpg", "Redes/03_dormitorio.jpg",
                     "Plano/plano.pdf", "Plano/plano.png", "Ficha y folleto/ficha.pdf",
                     "Ficha y folleto/folleto.pdf"):
            self.assertIn(want, names)
        comp = os.path.join(root, "Portales", "01_fachada.jpg")
        self.assertEqual(HO.read_notice(comp), RM.disclosure(RM.item(self.doc, HO.photos(self.doc)[0]["id"])),
                         "el aviso va en los datos del archivo")
        with Image.open(comp) as im:
            ex = im.getexif()
            self.assertEqual(ex.get(0x010E), HO.read_notice(comp), "también en el EXIF, con sus tildes")
            self.assertFalse(ex.get_ifd(0x8825), "la ubicación no va")
            self.assertNotIn(0x010F, ex, "ni la cámara")
            px = np.asarray(im.convert("RGB"))
            self.assertLess(px[-5:, :, :].mean(), 90, "y dentro de la foto: la franja oscura abajo")
            self.assertEqual(max(im.size), 1800, "sin ampliar")
        with Image.open(os.path.join(root, "Redes", "02_salon.jpg")) as im:
            self.assertAlmostEqual(im.size[0] / im.size[1], 0.8, 2)
            self.assertEqual(HO.read_notice(im.filename), "", "una foto sin cambios no lleva aviso")
        with Image.open(os.path.join(root, "Imprenta", "02_salon.jpg")) as im:
            self.assertEqual(tuple(round(v) for v in im.info.get("dpi", (0, 0))), (300, 300))
        self.assertEqual(self.doc["status"], "entregado")
        self.assertEqual(HO.changed(self.doc, e), [])
        # cambia una foto después de entregar: solo se rehace esa
        salon = HO.photos(self.doc)[1]
        before = {f["path"]: os.path.getmtime(f["path"]) for f in e["files"]}
        time.sleep(0.05)
        gps_jpg(RM.item_path(self.doc, salon), (90, 90, 90))
        self.assertEqual([x["id"] for x in HO.changed(self.doc, e)], [salon["id"]])
        redone = HO.redo(self.cfg, self.doc, e)
        self.assertEqual({os.path.basename(f["path"]) for f in redone}, {"02_salon.jpg"})
        for f in e["files"]:
            if os.path.basename(f["path"]) != "02_salon.jpg":
                self.assertEqual(os.path.getmtime(f["path"]), before[f["path"]], "lo demás no se toca")
        self.assertEqual(HO.changed(self.doc, e), [])
        self.assertEqual(len([f for f in e["files"] if f.get("item") == salon["id"]]), 3, "sin duplicar")
        items = HO.share_items(self.doc, e)
        self.assertIn("Portales/02_salon.jpg", {i.name for i in items})
        self.assertTrue(all(i.final for i in items), "la entrega va tal cual, sin marca")


class Window(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def test_setup_review_prepare(self):
        from realestate.view import RealEstateView
        cfg = tempfile.mkdtemp()
        res = os.path.join(cfg, "res")
        os.makedirs(res)
        v = RealEstateView(cfg, None)
        v.qs = QSettings(os.path.join(cfg, "t.ini"), QSettings.IniFormat)
        msgs, asks = [], []
        v._info = msgs.append
        v._ask = lambda t: asks.append(t) or True
        opened = []
        v.open_in = lambda env, path: opened.append((env, path))
        doc = make_doc(cfg, res)
        RS.STORE.save(cfg, doc)
        v._set_doc(doc)
        v.resize(1366, 768)
        v.show()
        v.show_section("handover")
        pg = v.extra["handover"]
        self.assertEqual(pg.page.h1.text(), "Entrega")
        self.assertEqual(pg.order.count(), 3)
        self.assertIn("PhootFlow no sube nada a los portales", pg.path_lbl.text())
        names = [pg.order.item(i).data(0x0100) for i in range(3)]
        pg._moved(list(reversed(names)))                          # arrastrar = otro orden
        self.assertEqual([x["id"] for x in HO.photos(v.doc)], list(reversed(names)))
        v.undo()
        self.assertEqual([x["id"] for x in HO.photos(v.doc)], names, "Deshacer")
        pg.size_btn["social"].click()
        self.assertIn("social", HO.settings(v.doc)["sizes"])
        pg._primary()
        self.assertEqual(pg.page.h1.text(), "Revisión de la entrega")
        self.assertFalse(pg.b_go.isEnabled(), "sin carpeta no se prepara")
        pg.choose_dest(os.path.join(cfg, "Piso calle Olmo"))
        self.assertTrue(pg.b_go.isEnabled(), "falta la etiqueta: avisa, pero deja")
        bed = next(x for x in HO.photos(v.doc) if x["room"] == "dormitorio")
        pg.mark(bed["id"], "document", True)
        self.assertFalse(pg.b_go.isEnabled(), "un documento que se lee impide preparar")
        titles = " ".join(w.findChildren(QLabel)[1].text() for w in pg._check_widgets)
        self.assertIn("se lee un documento", titles)
        self.assertIn(HO.LOCATION_OK, titles)
        b = next(x for w in pg._check_widgets for x in w.findChildren(QPushButton) if x.text() == "Abrir en EDITS")
        b.click()
        self.assertEqual(opened[-1][0], "edits")
        pg.mark(bed["id"], "document", False)
        self.assertTrue(pg.b_go.isEnabled())
        self.assertIsNotNone(pg.prev._pm, "la foto con su aviso, a la vista")
        pg.prepare(wait=True)
        e = HO.latest(v.doc)
        self.assertTrue(e and os.path.isfile(os.path.join(e["root"], "Redes", "01_fachada.jpg")))
        self.assertTrue(pg.after_card.isVisibleTo(pg.page), "después de entregar")
        # Drive: por el camino común (falso aquí) y con la pregunta antes
        sent = []
        HO_share = HO.share
        try:
            HO.share = lambda drive, cfg_, d, entry, **kw: (sent.append(entry["id"]),
                                                            entry.update(url="https://drive.test/x"),
                                                            {"url": "https://drive.test/x"})[2]
            pg.share_factory = lambda: object()
            pg.share(wait=True)
        finally:
            HO.share = HO_share
        self.assertEqual(sent, [e["id"]])
        self.assertIn("90 días", asks[-1])
        self.assertEqual(HO.latest(v.doc)["url"], "https://drive.test/x")
        pg.share_factory = lambda: None
        pg.share(wait=True)
        self.assertEqual(msgs[-1], __import__("realestate.handover_view", fromlist=["x"]).NO_DRIVE)
        self.assertLessEqual(v.minimumSizeHint().width(), 1366 - 72, "cabe a 1366 px con el carril")
        v.shutdown()
        v.close()
        v.deleteLater()
        self.app.processEvents()
        shutil.rmtree(cfg, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
