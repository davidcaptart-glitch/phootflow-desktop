"""Lo de antes se abre igual después del panel «Marca» común (D-325) y de quitar la edición de marca de Graphics y
Flow: diseños de Graphics, documentos de Flow y dibujos de Vector, con y sin la marca de antes, con el kit antiguo de
Graphics (`diseños\\marca.json` sin brand_core). Al abrirlos no cambia ni un píxel ni un byte del archivo."""
import hashlib
import json
import os
import tempfile
import time
import unittest

import tests._qt_env  # noqa: F401

from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import graphics_engine as G  # noqa: E402
import vector_model as VM  # noqa: E402
import vector_render as VR  # noqa: E402

OLD_KIT = {"name": "Estudio Norte", "colors": ["#1F4D3A", "#D9623B", "#F3E9DA"], "palettes": [
    {"name": "Otoño", "colors": ["#8A3B12", "#F3E9DA"]}], "title_font": "Georgia", "body_font": "Segoe UI",
    "logos": []}
OLD_REF = {"id": "estudio-norte", "name": "Estudio Norte", "revision": 3, "hash": "0123456789abcdef"}


def sha(path, skip=("modified",)):
    """Huella del contenido; `modified` fuera: Graphics guarda al abrir (miniatura y fecha) desde antes."""
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    for k in skip:
        d.pop(k, None)
    return hashlib.sha256(json.dumps(d, sort_keys=True).encode()).hexdigest()


def same(a, b) -> bool:
    return a.size() == b.size() and a.convertToFormat(b.format()) == b


def pump():
    for _ in range(6):
        APP.processEvents()
        time.sleep(0.01)


def old_cfg(cfg):
    os.makedirs(os.path.join(cfg, "diseños"), exist_ok=True)
    with open(os.path.join(cfg, "diseños", "marca.json"), "w", encoding="utf-8") as f:
        json.dump(OLD_KIT, f)


def design(brand: bool) -> dict:
    d = G.new_design(800, 1000, name="Cartel antiguo", bg="#F3E9DA")
    G.sync_page(d)
    els = d["pages"][0]["elements"]
    els.append(G.shape_el(d, "rect", x=40, y=40, w=720, h=300, fill="#1F4D3A"))
    els.append(G.text_el(d, "Feria del libro", "title", color="#D9623B", font="Georgia"))
    els.append(G.text_el(d, "Sábado 12", "body", color="#05070F", font="Segoe UI", y=700))
    if brand:
        d["brand"] = dict(OLD_REF)
    G.sync_page(d)
    return d


class GraphicsLegacyTest(unittest.TestCase):
    def test_open_same(self):
        import graphics as GV
        for brand in (False, True):
            with self.subTest(brand=brand), tempfile.TemporaryDirectory() as cfg:
                old_cfg(cfg)
                d = design(brand)
                path = G.save(d, G.designs_dir(cfg))
                h0 = sha(path)
                before = G.render_image(G.load(path), G.ImageCache(), 0.5, True)
                v = GV.GraphicsView(cfg)
                v.resize(1400, 900)
                v.load_design(G.load(path))
                v.brand_panel.refresh()
                pump()
                after = G.render_image(v.d, G.ImageCache(), 0.5, True)
                self.assertTrue(same(before, after), "se ve igual")
                self.assertEqual(sha(path), h0, "abrirlo no toca el archivo")
                self.assertEqual(v.brand_panel.st["kind"], "other" if brand else "none")
                v.deleteLater()
                with open(os.path.join(cfg, "diseños", "marca.json"), encoding="utf-8") as f:
                    kit = json.load(f)
                self.assertEqual(kit["colors"], OLD_KIT["colors"], "el kit antiguo no se borra")


class FlowLegacyTest(unittest.TestCase):
    def test_open_same(self):
        import flow
        import flow_model as FM
        import flow_render as FR
        import flow_store as FS
        for brand in (False, True):
            with self.subTest(brand=brand), tempfile.TemporaryDirectory() as cfg:
                old_cfg(cfg)
                doc = FM.new_document("Álbum antiguo", FM.MULTIPAGE, preset_name="Álbum 30×30 cm", pages=2)
                doc["pages"][0]["elements"].append(G.text_el(doc, "Capítulo uno", "title", color="#8A3B12",
                                                             font="Georgia"))
                doc["pages"][1]["elements"].append(G.shape_el(doc, "ellipse", fill="#1F4D3A"))
                if brand:
                    doc["brand"] = dict(OLD_REF)
                path = FS.save(cfg, doc, version=False)
                h0 = sha(path)
                before = [FR.render_page(FS.read(path), i, G.ImageCache(), 0.3, True) for i in range(2)]
                v = flow.FlowView(cfg)
                v.open_path(path)
                v.brand_panel.refresh()
                pump()
                after = [FR.render_page(v.doc, i, G.ImageCache(), 0.3, True) for i in range(2)]
                for a, b in zip(before, after):
                    self.assertTrue(same(a, b), "se ve igual")
                self.assertEqual(sha(path), h0, "abrirlo no toca el archivo")
                v.deleteLater()


class VectorLegacyTest(unittest.TestCase):
    def test_open_same(self):
        import vector as V
        with tempfile.TemporaryDirectory() as cfg:
            old_cfg(cfg)
            doc = VM.new_document(600, 400, name="Logo antiguo")
            layer = VM.layers(doc)[0]
            layer["children"].append(VM.rect(40, 40, 200, 120, st=VM.style(fill="#D9623B")))
            layer["children"].append(VM.rect(300, 60, 200, 200, rx=40, st=VM.style(fill="#1F4D3A",
                                                                                   stroke="#05070F")))
            folder = os.path.join(cfg, "vectores")
            os.makedirs(folder, exist_ok=True)
            path = VM.save(doc, os.path.join(folder, "logo_antiguo.pfvector"))
            h0 = sha(path)
            with open(path, encoding="utf-8") as f:
                before = VR.render_image(json.load(f), 0, 0.5)
            v = V.VectorView(cfg)
            self.assertTrue(v.open_path(path, quiet=True))
            v.brand_panel.refresh()
            pump()
            after = VR.render_image(v.doc, 0, 0.5)
            self.assertTrue(same(before, after), "se ve igual")
            self.assertEqual(sha(path), h0, "abrirlo no toca el archivo")
            v.deleteLater()


if __name__ == "__main__":
    unittest.main()
