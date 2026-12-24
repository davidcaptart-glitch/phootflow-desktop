"""Mockups de marca (D-326): `brand_core.mockups` y la sección de BRAND STUDIO (`brand_studio.mockups_ui`).

Sin OpenGL en las pruebas: el pintor se sustituye por uno que hace una imagen plana del color del objeto. Con
`PF_GL=1` se pinta de verdad una pieza con RENDER."""
import os
import tempfile
import unittest

import tests._qt_env  # noqa: F401

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import flow_assets as FA  # noqa: E402
from brand_core import kit as BK  # noqa: E402
from brand_core import mockups as MK  # noqa: E402
from brand_core import model as BM  # noqa: E402
from brand_core import store as BS  # noqa: E402

VERDE, TEJA, CREMA = "#1F4D3A", "#D9623B", "#F3E9DA"


def logo(path, ink):
    im = QImage(300, 200, QImage.Format_ARGB32)
    im.fill(Qt.transparent)
    p = QPainter(im)
    p.fillRect(60, 40, 180, 120, QColor(ink))
    p.end()
    im.save(path)


def brand(cfg, negative=True):
    pos, neg = os.path.join(cfg, "pos.png"), os.path.join(cfg, "neg.png")
    logo(pos, VERDE)
    logo(neg, "#FFFFFF")
    b = BS.create(cfg, "Café Solana", colors=[BM.new_color(VERDE, "Verde"), BM.new_color(TEJA, "Teja", "secondary"),
                                              BM.new_color(CREMA, "Crema", "neutral")])
    b["logos"] = [BM.new_logo(FA.asset_record(pos, "brand"), "principal", "light")]
    if negative:
        b["logos"].append(BM.new_logo(FA.asset_record(neg, "brand"), "negativo", "dark"))
    b = BS.save(cfg, b)
    BK.set_active(cfg, b["id"])
    return b


class FakeRenderer:
    err = ""

    def __init__(self):
        self.calls = []

    def ok(self):
        return True

    def __call__(self, cfg, b, m, size, angle="turn"):
        self.calls.append((m["kind"], angle))
        im = QImage(size[0] // 4, size[1] // 4, QImage.Format_RGB32)
        im.fill(QColor(MK.object_color(b, m)[:7]))
        return im


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_logo_choice_and_contrast(self):
        b = brand(self.cfg)
        bag = MK.new("bag", b)
        self.assertEqual(bag["color"], VERDE)
        self.assertEqual(MK.logo_of(b, bag)["variant"], "negativo", "sobre verde va el negativo")
        self.assertTrue(MK.fit(b, bag)["ok"])
        self.assertIn("Se lee bien", MK.fit(b, bag)["text"])
        bad = dict(bag, logo="principal")
        f = MK.fit(b, bad)
        self.assertFalse(f["ok"])
        iss = MK.issues(b, bad)
        fixes = [x["text"] for x in iss[0]["fixes"]]
        self.assertIn("Usar el negativo", fixes)
        self.assertTrue(any(t.startswith("Bolsa de tela en ") for t in fixes))

    def test_warnings(self):
        b = brand(self.cfg, negative=False)
        b["logos"][0]["min"] = {"mm": 20, "px": 0}
        b = BS.save(self.cfg, b)
        mug = dict(MK.new("mug", b), width=12, color="#123456")
        kinds = {x["kind"] for x in MK.issues(b, mug)}
        self.assertEqual(kinds >= {"small", "no_negative", "off_palette"}, True)
        small = next(x for x in MK.issues(b, mug) if x["kind"] == "small")
        self.assertIn("12 mm; el mínimo de tu marca es 20", small["text"])

    def test_store_state_and_no_auto_update(self):
        b = brand(self.cfg)
        items = MK.ensure_defaults(self.cfg, b)
        self.assertEqual({m["kind"] for m in items}, set(MK.KINDS))
        self.assertTrue(all(MK.state(b, m) == "none" for m in items))
        img = os.path.join(self.cfg, "x.png")
        QImage(10, 10, QImage.Format_RGB32).save(img)
        for m in items:
            m.update(image=img, fp=BM.fingerprint(b), palette=BM.palette(b))
        MK.save(self.cfg, b["id"], items)
        b2 = BS.load(self.cfg, b["id"])
        b2["colors"][0]["hex"] = "#23395B"
        b2 = BS.save(self.cfg, b2)
        again = MK.load(self.cfg, b["id"])
        self.assertTrue(all(MK.state(b2, m) == "stale" for m in again), "avisa")
        self.assertEqual(again[0]["image"], img, "nada se actualiza solo")
        ch = MK.changes(b2, again)
        self.assertEqual(len(ch["stale"]), 6)
        self.assertIn((VERDE, "#23395B"), ch["colors"])
        approved = dict(again[0], status="approved")
        out = MK.update(self.cfg, b2, [approved] + again[1:], [approved["id"]], off=None)
        copy_ = next(m for m in out if m.get("replaces") == approved["id"])
        self.assertEqual(copy_["status"], "draft", "la aprobada no se toca: copia en borrador")
        self.assertIn(approved, out)
        bag = next(m for m in again if m["kind"] == "bag")
        self.assertEqual(MK.remap(b2, bag)["color"], "#23395B", "el color de la marca sigue a la marca")

    def test_label_and_save(self):
        im = QImage(400, 300, QImage.Format_RGB32)
        im.fill(QColor("#FFFFFF"))
        lab = MK.label(im)
        self.assertNotEqual(lab.pixelColor(40, 285), im.pixelColor(40, 285), "lleva el rótulo")
        self.assertEqual(im.pixelColor(40, 285), QColor("#FFFFFF"), "la de entrada no cambia")
        p = os.path.join(self.cfg, "a.png")
        self.assertEqual(MK.save_image(im, p, True), p)
        self.assertEqual(MK.save_image(im, p, False), os.path.join(self.cfg, "a-2.png"), "nunca pisa")

    def test_sheet_and_graphics_design(self):
        b = brand(self.cfg)
        ims = [QImage(200, 150, QImage.Format_RGB32) for _ in range(4)]
        for lay in MK.LAYOUTS:
            s = MK.sheet(b, ims, lay, (800, 566))
            self.assertEqual((s.width(), s.height()), (800, 566))
        paths = []
        for i, im in enumerate(ims):
            paths.append(os.path.join(self.cfg, f"{i}.png"))
            im.save(paths[-1])
        d = MK.sheet_design(self.cfg, b, paths, "a")
        els = d["pages"][0]["elements"]
        self.assertEqual(sum(e["type"] == "image" for e in els), 4)
        self.assertIn(b["name"], [e.get("text") for e in els])
        self.assertIn(MK.LABEL, [e.get("text") for e in els], "el rótulo va como texto: se puede quitar")


class SectionTest(unittest.TestCase):
    def test_grid_piece_fix_compare(self):
        from brand_studio import mockups_ui as MKU
        with tempfile.TemporaryDirectory() as cfg:
            b = brand(cfg)
            fake = FakeRenderer()
            s = MKU.MockupsSection(cfg, None, fake)
            s.resize(1400, 900)
            s.set_brand(b)
            while s._queue:
                s._paint_next()
            self.assertEqual(len(fake.calls), 6, "las seis piezas, una vez")
            self.assertTrue(all(MK.state(s.b, m) == "current" for m in s.items))
            self.assertEqual(s.chips["Producto"].text().split()[-1], "2")
            self.assertIn("4", s.b_sheet.text())
            bag = next(m for m in s.items if m["kind"] == "bag")
            s.open_piece(bag["id"])
            self.assertEqual(s.p_fit_title.text(), "Se lee bien")
            self.assertIn("negativo", s.p_logo.itemText(0), "dice cuál ha elegido solo")
            self.assertIn("logotipo", s.p_make_open.text(), "y a dónde ir para fabricarlo")
            s.set_value("logo", "principal")
            self.assertEqual(s.p_fit_title.text(), "Algo no va bien")
            self.assertIn("negativo", " ".join(s.p_fixes.itemAt(i).widget().text()
                                                for i in range(s.p_fixes.count())))
            s.set_many({"logo": "negativo"})
            self.assertEqual(s.p_fit_title.text(), "Se lee bien")
            # la marca cambia: aviso, comparar sin cambiar nada, actualizar al pedirlo
            b2 = BS.load(cfg, b["id"])
            b2["colors"][0]["hex"] = "#23395B"
            BS.save(cfg, b2)
            s.set_brand(b2)
            self.assertFalse(s.warn.isHidden())
            before = [m["image"] for m in s.items]
            n = len(fake.calls)
            s.open_compare()
            self.assertEqual([m["image"] for m in s.items], before, "comparar no cambia nada")
            s.update_stale()
            self.assertGreater(len(fake.calls), n)
            self.assertTrue(s.warn.isHidden())

    def test_save_and_sheet(self):
        from brand_studio import mockups_ui as MKU
        with tempfile.TemporaryDirectory() as cfg:
            b = brand(cfg)
            s = MKU.MockupsSection(cfg, None, FakeRenderer())
            s.set_brand(b)
            while s._queue:
                s._paint_next()
            s.open_piece(s.items[0]["id"])
            out = os.path.join(cfg, "taza.png")
            s.ask_save = lambda: (out, (400, 300), False)
            self.assertEqual(s.save_dialog(), out)
            s.open_sheet()
            self.assertEqual(s.s_list.count(), 4)
            s.ask_open = lambda name: os.path.join(cfg, "lamina.pdf")
            self.assertTrue(os.path.exists(s.save_sheet()))
            path = s.sheet_to_graphics()
            self.assertTrue(path.endswith(".json") and os.path.exists(path))


@unittest.skipUnless(os.environ.get("PF_GL"), "PF_GL=1 para pintar con RENDER (necesita OpenGL 3.3)")
class RealRenderTest(unittest.TestCase):
    def test_bag(self):
        from render3d import pbr
        off = pbr.SceneOffscreen()
        self.assertTrue(off.ok, off.err)
        with tempfile.TemporaryDirectory() as cfg:
            b = brand(cfg)
            m = MK.make(off, cfg, b, MK.new("bag", b), (400, 300), 8)
            self.assertTrue(os.path.exists(m["image"]))
            self.assertEqual(MK.state(b, m), "current")


if __name__ == "__main__":
    unittest.main()
