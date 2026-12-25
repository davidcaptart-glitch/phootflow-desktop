"""Recorrido de cierre de EDITS con la ventana real: una foto grande inventada (12 MP) y muchas capas. Corrector,
quitar con un clic, retrato, capas de ajuste con máscara, texto con formato y en arco, objeto inteligente, deshacer y
rehacer, cerrar y volver a abrir, exportar y PSD de ida y vuelta. Ninguna foto real."""
import os
import tempfile
import time
import unittest

import numpy as np

import tests._qt_env  # noqa: F401
from PySide6.QtWidgets import QApplication

APP = QApplication.instance() or QApplication([])

W, H = 4000, 3000
N_ADJ = 24


def _photo(path):
    from PIL import Image, ImageDraw
    y, x = np.mgrid[0:H, 0:W]
    a = np.stack([90 + 60 * x / W, 110 + 40 * y / H, 140 - 50 * x / W], -1)
    a += np.random.default_rng(3).normal(0, 4, a.shape)                 # algo de grano, como una foto
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    dr = ImageDraw.Draw(im)
    dr.ellipse((2900, 600, 3200, 900), fill=(20, 20, 20))               # algo que quitar
    dr.ellipse((1000, 1400, 1060, 1460), fill=(200, 60, 60))            # una mancha para el corrector
    im.save(path, quality=92)


def _pump(cond, timeout=60.0):
    t = time.time()
    while not cond() and time.time() - t < timeout:
        APP.processEvents()
        time.sleep(0.02)
    return cond()


class TestEditsWalkthrough(unittest.TestCase):
    def test_full_walkthrough(self):
        import edits
        import edits_engine as EE
        import edits_psd as EP
        import edits_remove as ER
        cfg, folder = tempfile.mkdtemp(), tempfile.mkdtemp()
        src = os.path.join(folder, "retrato.jpg")
        _photo(src)
        logo = os.path.join(cfg, "logo.png")
        from PIL import Image
        Image.new("RGBA", (300, 120), (245, 13, 138, 255)).save(logo)

        v = edits.EditsView(cfg)
        v._ensure_lama = lambda: None
        v.open_folder(folder)
        self.assertTrue(_pump(lambda: v.cur is not None and v.base is not None, 120), "no se reveló la foto")
        t0 = time.time()

        # corrector sobre la mancha
        v.add_layer("retouch")
        lay = v._layer()
        lay["ops"].append({"id": "c0rr01", "tool": "heal", "r": 0.02, "pts": [[1030 / W, 1430 / H]], "src": None})
        v._commit("Corrector")
        # quitar con un clic: lo que hay bajo el clic, en una capa nueva
        prop = ER.propose(v.base, (3050 / W, 750 / H))
        self.assertIsNotNone(prop)
        ER.remove_layer(v.doc, ER.remove_op(v.base.shape, prop["sel"], v.base), prop["why"])
        v._commit("Quitar con un clic")
        # retrato (sin caras en la foto inventada: no debe romper nada)
        v.add_layer("portrait")
        # muchas capas de ajuste, una con máscara
        for i in range(N_ADJ):
            a = EE.add_layer(v.doc, "adjust")
            a["opacity"] = 40 + i
            if i == 3:
                a["mask"] = {"shapes": [{"type": "rect", "op": "add", "box": [0.1, 0.1, 0.4, 0.4]}],
                             "feather": 0.02}
        v._commit("Ajustes")
        # texto con formato y en arco
        v.add_layer("text")
        t = v._layer()
        t.update(text="Ana y Luis", runs=[{"t": "Ana", "b": True}, {"t": " y Luis"}], on_path={"bend": 40})
        v._commit("Texto")
        # objeto inteligente (imagen traída de fuera, enlazada)
        smart = v.add_image(logo)
        self.assertTrue(smart.get("link"))
        n_layers = len(v.doc["layers"])
        self.assertGreaterEqual(n_layers, N_ADJ + 5)

        # deshacer y rehacer
        before = EE.snapshot(v.doc)
        v.undo()
        self.assertLess(len(v.doc["layers"]), n_layers)
        v.redo()
        self.assertEqual(len(v.doc["layers"]), n_layers)
        self.assertEqual(EE.snapshot(v.doc), before)

        # la vista se compone (con muchas capas, sin colgarse)
        self.assertTrue(_pump(lambda: v.canvas.pm is not None and not v._busy() if hasattr(v, "_busy")
                              else v.canvas.pm is not None, 120), "la vista no se compuso")
        edit_secs = time.time() - t0

        # cerrar y volver a abrir: todo sigue ahí y editable
        v._save_doc()
        v.shutdown()
        v = edits.EditsView(cfg)
        self.addCleanup(v.shutdown)
        v.open_folder(folder)
        self.assertTrue(_pump(lambda: v.cur is not None and v.base is not None, 120))
        self.assertEqual(len(v.doc["layers"]), n_layers)
        kinds = [l["kind"] for l in v.doc["layers"]]
        for k in ("retouch", "portrait", "adjust", "text", "image"):
            self.assertIn(k, kinds)
        t = next(l for l in v.doc["layers"] if l["kind"] == "text")
        self.assertEqual((t["text"], t["on_path"]["bend"]), ("Ana y Luis", 40))
        self.assertTrue(next(l for l in v.doc["layers"] if l["kind"] == "image").get("link"))

        # exportar a tamaño completo, como el botón de la ventana
        t1 = time.time()
        out = EE.export(v.folder, v.cur.path, v.doc, v._out_path(v.cur, "jpg"), "jpg", 92)
        export_secs = time.time() - t1
        self.assertTrue(os.path.isfile(out))
        with Image.open(out) as im:
            self.assertEqual(im.size, (W, H))
            a = np.asarray(im.convert("RGB")).astype(int)
        self.assertGreater(a[750, 3050].mean(), 60, "lo quitado sigue ahí")         # era negro (20)
        self.assertLess(abs(a[750, 3050].mean() - a[750, 2700].mean()), 30)         # ahora, como el fondo de al lado

        # PSD de ida y vuelta
        psd = os.path.join(tempfile.mkdtemp(), "retrato.psd")
        rep = EP.export_psd(v.folder, v.cur.path, v.doc, psd)
        self.assertTrue(os.path.isfile(psd), rep)
        canvas, doc2, rep2 = EP.import_psd(psd, tempfile.mkdtemp())
        self.assertTrue(doc2["layers"])
        like = EP.likeness(canvas, doc2)
        self.assertIsNotNone(like)
        print(f"\n[EDITS] {n_layers} capas · editar {edit_secs:.1f} s · exportar {export_secs:.1f} s · "
              f"PSD {len(doc2['layers'])} capas, parecido {like:.3f}")
        self.assertLess(like, EP.ALIKE)                                              # diferencia media sobre 255
        self.assertFalse(os.path.exists(os.path.join(folder, "retrato.psd")))       # el original no se toca
        with Image.open(src) as im:
            self.assertEqual(im.size, (W, H))


if __name__ == "__main__":
    unittest.main()
