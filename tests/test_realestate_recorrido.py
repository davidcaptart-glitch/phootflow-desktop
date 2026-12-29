"""Recorrido de REAL ESTATE con la ventana real (RealEstateView): propiedad con sus datos y su fuente, fotos
inventadas en horquillados (con hora y exposición en los EXIF), selección, HDR, perspectiva, luz, plano, ficha y
folleto, dossier en FLOW, entrega, entrega repetida, compartir con Drive simulado, cerrar y abrir, y la carpeta de
las fotos movida. Nada se inventa de la vivienda: los datos los pone la prueba con su fuente."""
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton  # noqa: E402

APP = QApplication.instance() or QApplication([])

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402
from PIL.TiffImagePlugin import IFDRational  # noqa: E402

import engine as E  # noqa: E402
import realestate.handover as HO  # noqa: E402
import realestate.marketing as MK  # noqa: E402
import realestate.model as RM  # noqa: E402
import realestate.plans as PL  # noqa: E402
import realestate.process as RP  # noqa: E402
import realestate.qc as QC  # noqa: E402
import realestate.store as RS  # noqa: E402
import workspaces.photo_delivery as FD  # noqa: E402
from tests.test_module_share import FakeDrive  # noqa: E402
from tests.test_realestate_plans import plan_png  # noqa: E402

ROOMS = ("salon", "cocina", "dormitorio", "bano")
W, H = 900, 600


def _room(seed):
    """Interior inventado: paredes, marcos, una ventana clara, una franja de cielo y muebles distintos en cada una
    (todas se parecen por fuera, como las estancias de un mismo piso)."""
    rng = np.random.default_rng(seed)
    img = np.full((H, W, 3), 0.18, np.float32) + (rng.random((H, W, 1)) * 0.04).astype(np.float32)
    for x in range(30, W, 70):
        img[:, x:x + 4] = 0.03
    img[H // 4: H // 2, W // 3: W // 2] = 1.2
    img[: H // 10] = [0.85, 0.87, 0.9]
    for _ in range(6):
        x0, y0 = int(rng.integers(0, W - 150)), int(rng.integers(H // 2, H - 100))
        img[y0:y0 + int(rng.integers(40, 100)), x0:x0 + int(rng.integers(60, 150))] = rng.random(3) * 0.6
    return img


def _jpg(path, lin, when, denom):
    rgb = (np.clip(lin, 0, 1) ** (1 / 2.2) * 255 + 0.5).astype(np.uint8)
    ex = Image.Exif()
    ex[0x010F], ex[0x0110] = "Cámara", "Modelo"
    sub = ex.get_ifd(0x8769)
    sub[0x9003], sub[0x829A], sub[0x829D], sub[0x8827], sub[0x920A] = (when, IFDRational(1, denom),
                                                                       IFDRational(8, 1), 100, 16.0)
    Image.fromarray(rgb).save(path, exif=ex, quality=92)


def _wait(v):
    while v.jobs:
        v.jobs[0].wait(50)
        APP.processEvents()
    APP.processEvents()


def _view(cfg, msgs, asks):
    from realestate.view import RealEstateView
    v = RealEstateView(cfg, None)
    v.qs = QSettings(os.path.join(cfg, "t.ini"), QSettings.IniFormat)
    v._info = msgs.append
    v._ask = lambda t: asks.append(t) or True
    v.open_in = lambda env, path: msgs.append(f"abrir en {env}")
    v.resize(1366, 768)
    v.show()
    APP.processEvents()
    return v


def _close(v):
    v.save_now()
    v.shutdown()
    v.close()
    v.deleteLater()
    APP.processEvents()


class Recorrido(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.base, True)
        self.cfg = os.path.join(self.base, "cfg")
        self.shoot = os.path.join(self.base, "Sesion piso")
        os.makedirs(self.cfg)
        os.makedirs(self.shoot)
        self.paths = []
        k = 0
        for r, room in enumerate(ROOMS):
            sc = _room(r)
            for b, g in enumerate((0.25, 1.0, 4.0)):               # un horquillado de tres por estancia
                p = os.path.join(self.shoot, f"DSC{k:04d}.jpg")
                _jpg(p, sc * g, f"2026:12:20 10:{r:02d}:{b:02d}", int(60 / g))
                self.paths.append((p, room))
                k += 1
        self.msgs, self.asks = [], []

    def test_whole_job(self):
        v = _view(self.cfg, self.msgs, self.asks)
        doc = RM.new_property("Piso de prueba", "piso")
        RS.STORE.save(self.cfg, doc)
        v._set_doc(doc)
        d = v.doc
        for key, val, src in (("bedrooms", 1, "Cliente"), ("usable_m2", 52.0, "Nota simple"),
                              ("price", 180000, "Cliente")):
            RM.set_fact(d, key, val, src)
        added, warns = RM.add_files(d, [p for p, _ in self.paths])
        v._after_add(added, warns)
        for x, (_, room) in zip(added, self.paths):
            RM.set_item(d, x["id"], room=room)
        v._changed("Estancias")
        self.assertEqual(warns, [])

        # selección: una por estancia (las tres tomas de un horquillado se parecen; las estancias, no son la misma)
        v.show_section("selection")
        v.run_qc()
        _wait(v)
        v.apply_suggestion()
        yes = [x for x in RM.items(d, "photo") if x["pick"] == "yes"]
        self.assertEqual(sorted(x["room"] for x in yes), sorted(ROOMS))

        # HDR de cada serie (por los EXIF)
        v.show_section("hdr")
        v.find_series()
        self.assertEqual(v.hdr_list.count(), len(ROOMS))
        for i in range(v.hdr_list.count()):
            v.hdr_list.setCurrentRow(i)
            v.run_hdr()
            _wait(v)
        hdrs = [x for x in d["items"] if x["process"].get("op") == "hdr"]
        self.assertEqual(len(hdrs), len(ROOMS))

        # perspectiva y luz sobre el HDR del salón
        salon = next(x for x in hdrs if any(RM.item(d, s)["room"] == "salon" for s in x["derived_from"]))
        v.show_section("perspective")
        v.pp_photo.setCurrentIndex(v.pp_photo.findData(salon["id"]))
        v._persp_load()
        _wait(v)
        v.p_sl["vertical"].set(3.0)
        v.run_perspective()
        _wait(v)
        persp = [x for x in d["items"] if x["process"].get("op") == "perspective"]
        self.assertEqual(len(persp), 1)
        v.show_section("lighting")
        v.lt_photo.setCurrentIndex(v.lt_photo.findData(persp[0]["id"]))
        v._light_load()
        _wait(v)
        v.lt_sky.setCurrentIndex(v.lt_sky.findData("clear"))
        v.run_lighting()
        _wait(v)
        light = [x for x in d["items"] if x["process"].get("op") == "lighting"]
        self.assertEqual(light[0]["edit"], "composite")
        self.assertTrue(RM.disclosure(light[0]))
        v.undo()
        self.assertFalse([x for x in v.doc["items"] if x["process"].get("op") == "lighting"], "Deshacer")
        v.redo()
        d = v.doc
        self.assertTrue([x for x in d["items"] if x["process"].get("op") == "lighting"], "Rehacer")

        # plano, ficha y folleto
        res = RS.results_dir(self.cfg, d["id"])
        png = os.path.join(self.base, "planta.png")
        plan_png(png)
        pl = PL.import_plan(d, png, res)
        PL.calibrate(pl, [50, 50], [450, 50], 8)
        PL.add_room(pl, [[50, 50], [450, 50], [450, 350], [50, 350]], room="salon")
        PL.save_render(d, pl, res)
        v._changed("Plano")
        v.show_section("marketing")
        mp = v.extra["marketing"]
        mp.wait()
        sheet = os.path.join(self.base, "ficha.pdf")
        with mock.patch("realestate.marketing_view.QFileDialog.getSaveFileName", lambda *a, **k: (sheet, "")):
            mp.b_pdf.click()                         # con el botón: antes el clic mandaba «False» como ruta y fallaba
        self.assertTrue(os.path.isfile(sheet))
        mp.set_tab("brochure")
        mp._ensure()
        mp.wait()
        bro = MK.latest(v.doc, "brochure")
        self.assertTrue(bro and os.path.isfile(bro["path"]))

        # dossier en FLOW: el folleto (diseño de Graphics) y las fotos que van, en un documento de FLOW
        import flow
        import flow_assets as FA
        import flow_store as FS
        import production as PR
        fv = flow.FlowView(self.cfg)
        fdoc = PR.new_print_document("Revista A4", pages=1, name="Dossier")
        fv.load_doc(fdoc, FS.doc_path(self.cfg, fdoc["id"]))
        fv.place_asset(FA.asset_record(bro["path"], "graphics"))
        for x in MK.photos(v.doc):
            fv.place_asset(FA.asset_record(RM.item_path(v.doc, x), "file"))
        fv.save_now()
        self.assertEqual(len(fv.doc["pages"][0]["elements"]), 1 + len(MK.photos(v.doc)))
        pdf = os.path.join(self.base, "dossier.pdf")
        PR.export_print_pdf(fv.doc, pdf, fv.cache, fv._profile())
        self.assertEqual(PR.inspect_pdf(pdf)["pages"], 1)
        fv.close()
        fv.deleteLater()

        # entrega: los resultados (HDR, perspectiva, luz) no cuentan como «sin editar»
        v.show_section("handover")
        hp = v.extra["handover"]
        hp._primary()
        with mock.patch("realestate.handover_view.QFileDialog.getExistingDirectory", lambda *a, **k: os.path.join(self.base, "Entrega")):
            next(b for b in hp.page.findChildren(QPushButton) if b.text() == "Elegir carpeta…").click()
        hp.prepare(wait=True)
        e1 = HO.latest(v.doc)
        self.assertTrue(e1["files"])
        self.assertFalse([n for n in e1["notes"] if "sin editar" in n], e1["notes"])
        n_files = len([f for _, _, fs in os.walk(e1["root"]) for f in fs])
        hp.prepare(wait=True)                                    # entrega repetida: no se mezcla ni se duplica
        e2 = HO.latest(v.doc)
        self.assertNotEqual(e1["id"], e2["id"])
        self.assertEqual(e1["root"], e2["root"])
        self.assertEqual(len([f for _, _, fs in os.walk(e2["root"]) for f in fs]), n_files)
        self.assertEqual(HO.changed(v.doc, e2), [])
        drive = FakeDrive()
        hp.share_factory = lambda: drive
        hp.share(wait=True)
        self.assertTrue(HO.latest(v.doc).get("url"))

        # cerrar y abrir
        pid, n_items = v.doc["id"], len(v.doc["items"])
        _close(v)
        v = _view(self.cfg, self.msgs, self.asks)
        v.open_property(pid)
        self.assertEqual(len(v.doc["items"]), n_items)
        self.assertEqual(len([e for e in v.doc["deliveries"] if e.get("what") == "handover"]), 2)
        self.assertTrue(HO.latest(v.doc).get("url"))
        _close(v)

        # la carpeta de las fotos movida: al enlazar una, las demás que están allí se enlazan solas
        moved = self.shoot + " (movida)"
        os.rename(self.shoot, moved)
        v = _view(self.cfg, self.msgs, self.asks)
        v.open_property(pid)
        miss = [i for i, s in RM.links(v.doc).items() if s == "missing"]
        self.assertEqual(len(miss), len(self.paths))
        first = RM.item(v.doc, miss[0])
        n = v.relink_to(first["id"], os.path.join(moved, first["name"] + ".jpg"))
        self.assertEqual(n, len(self.paths) - 1)
        self.assertEqual([i for i, s in RM.links(v.doc).items() if s != "ok"], [])
        self.assertIn("otros", self.msgs[-1])
        _close(v)


class Fixes(unittest.TestCase):
    def _files(self, n):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        out = []
        for i in range(n):
            out.append(os.path.join(d, f"{i}.jpg"))
            Image.new("RGB", (40, 30), (10 * i, 80, 90)).save(out[-1])
        return out

    def test_rooms_are_never_twins(self):
        doc = RM.new_property("x")
        for p, room in zip(self._files(3), ("salon", "cocina", "salon")):
            x = RM.add_file(doc, p)
            x["room"], x["qc"] = room, {"dhash": "0000202080c0c941", "sig": [1], "sharp": 0.02, "burnt": 0,
                                         "dark": 0}
        self.assertEqual(len(QC.twins(doc)), 1)
        self.assertEqual(len(QC.twins(doc)[0]), 2)              # los dos del salón, no la cocina

    def test_a_bracket_is_one_take(self):
        """Las tres tomas de un horquillado son una sola, aunque con tanta diferencia de luz no se parezcan."""
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        doc = RM.new_property("x")
        sc = _room(2)
        for b, g in enumerate((0.1, 1.0, 10.0)):
            p = os.path.join(d, f"{b}.jpg")
            _jpg(p, sc * g, f"2026:12:20 10:00:{b:02d}", int(60 / g))
            RM.add_file(doc, p)["room"] = "dormitorio"
        QC.measure_all(doc)
        self.assertEqual([len(g) for g in QC.twins(doc)], [3])
        self.assertEqual(sorted(QC.suggest_picks(doc).values()), ["no", "no", "yes"])

    def test_jpeg_loads_like_engine(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "a.jpg")
        _jpg(p, _room(1), "2026:12:20 10:00:00", 60)
        a, b = E.load_linear(p, False), RP.load_linear(p)
        self.assertEqual(a.shape, b.shape)
        self.assertEqual(float(np.abs(a - b).max()), 0.0)        # el mismo número, con una tabla
        small = RP.load_linear(p, 300)
        self.assertEqual(max(small.shape[:2]), 300)

    def test_moved_root(self):
        self.assertEqual(RM.moved_root(r"C:\a\b\Sesion\x.jpg", r"D:\c\Sesion\x.jpg"), (r"C:\a\b", r"D:\c"))
        self.assertIsNone(RM.moved_root(r"C:\a\x.jpg", r"C:\a\y.jpg"))

    def test_moved_never_takes_another_photo(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        old, new = os.path.join(d, "antes"), os.path.join(d, "ahora")
        os.makedirs(old)
        for n in ("a.jpg", "b.jpg"):
            with open(os.path.join(old, n), "wb") as f:
                f.write(b"x" * 10)
        doc = RM.new_property("x")
        xa, xb = (RM.add_file(doc, os.path.join(old, n)) for n in ("a.jpg", "b.jpg"))
        os.rename(old, new)
        with open(os.path.join(new, "b.jpg"), "wb") as f:       # otra foto con el mismo nombre
            f.write(b"y" * 20)
        n, *_ = RM.relink_moved(doc, xa["id"], os.path.join(new, "a.jpg"))
        self.assertEqual(n, 0)
        self.assertEqual(RM.links(doc)[xb["id"]], "missing")

    def test_base_note_counts_only_originals(self):
        doc = RM.new_property("x")
        a, b = self._files(2)
        orig = RM.add_file(doc, a)
        res = RM.add_derived(doc, b, [orig["id"]], "photo", {"op": "hdr"})
        note = FD.BASE_NOTE.format(n=2)
        out = HO._base_note(doc, [res], [note, "otra"])
        self.assertEqual(out, ["otra"])
        out = HO._base_note(doc, [orig, res], [note])
        self.assertEqual(out, [FD.BASE_NOTE.format(n=1)])


if __name__ == "__main__":
    unittest.main()
