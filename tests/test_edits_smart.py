"""Objetos inteligentes y ajustes de capa reutilizables de Edits (edits_smart, D3)."""
import os
import tempfile
import time
import unittest

import cv2
import numpy as np

import tests._qt_env as QE
import edits_engine as EE
import edits_smart as ES


def png(path, color):
    cv2.imwrite(path, np.full((20, 30, 3), color, np.uint8))


class SmartObjectTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.folder = os.path.join(self.tmp, "sesion")
        os.makedirs(self.folder)
        self.orig = os.path.join(self.tmp, "logo.png")
        png(self.orig, (0, 0, 255))

    def layer(self):
        lay = EE.new_layer("image", path=EE.import_image(self.folder, self.orig), width=33, angle=12)
        return ES.make_smart(lay, self.orig)

    def test_state_and_update(self):
        lay = self.layer()
        self.assertEqual(ES.state(lay), "ok")
        first = lay["path"]
        time.sleep(0.02)
        png(self.orig, (0, 255, 0))
        self.assertEqual(ES.state(lay), "modified")
        doc = {"layers": [lay]}
        self.assertEqual(ES.changed_layers(doc), [lay])
        self.assertTrue(ES.update(self.folder, lay))
        self.assertNotEqual(lay["path"], first)                     # otra copia: la de antes sigue
        self.assertTrue(os.path.exists(first))
        self.assertEqual(cv2.imread(lay["path"])[0, 0].tolist(), [0, 255, 0])
        self.assertEqual((lay["width"], lay["angle"]), (33, 12))     # la capa no se mueve
        self.assertEqual(ES.state(lay), "ok")
        self.assertFalse(ES.update(self.folder, lay))

    def test_touched_but_same_content_is_ok(self):
        lay = self.layer()
        os.utime(self.orig, (time.time() + 50, time.time() + 50))
        self.assertEqual(ES.state(lay), "ok")

    def test_missing_relink_unlink(self):
        lay = self.layer()
        moved = os.path.join(self.tmp, "logo2.png")
        os.replace(self.orig, moved)
        self.assertEqual(ES.state(lay), "missing")
        ES.relink(self.folder, lay, moved)
        self.assertEqual(ES.state(lay), "ok")
        ES.unlink(lay)
        self.assertEqual(ES.state(lay), "")


class PresetTest(unittest.TestCase):
    def test_save_apply_and_masks(self):
        cfg = tempfile.mkdtemp()
        adj = EE.new_layer("adjust", adj="curves", p={"x": 1})
        adj["mask"] = {"shapes": [{"type": "subject", "op": "add"}]}
        skin = EE.new_layer("skin")
        skin["mask"] = {"shapes": [{"type": "lasso", "op": "add", "pts": [[0, 0], [1, 0], [1, 1]]}]}
        ret = EE.new_layer("retouch")
        preset, dropped = ES.make_preset("Mi look", [adj, skin, ret])
        self.assertEqual([l["kind"] for l in preset["layers"]], ["adjust", "skin"])
        self.assertIn("mask", preset["layers"][0])                   # la de IA vale en otra foto
        self.assertNotIn("mask", preset["layers"][1])                # la trazada a mano no
        self.assertEqual(len(dropped), 1)
        ES.save_preset(cfg, preset)
        again = ES.save_preset(cfg, ES.make_preset("Mi look", [adj])[0])
        self.assertEqual([p["id"] for p in ES.presets(cfg)], ["mi-look", "mi-look-2"])
        doc = EE.new_doc()
        added = ES.apply_preset(doc, ES.presets(cfg)[0])
        self.assertEqual(sorted(l["kind"] for l in doc["layers"]), ["adjust", "skin"])   # en su sitio natural
        a = next(l for l in added if l["kind"] == "adjust")
        self.assertNotEqual(a["id"], adj["id"])
        self.assertEqual(a["p"].get("x"), 1)
        ES.delete_preset(cfg, again["id"])
        self.assertEqual(len(ES.presets(cfg)), 1)

    def test_apply_to_photos_replaces_previous(self):
        folder = tempfile.mkdtemp()
        preset = dict(ES.make_preset("Look", [EE.new_layer("adjust", adj="curves", p={})])[0], id="look")
        photos = [os.path.join(folder, n) for n in ("a.jpg", "b.jpg")]
        self.assertEqual(ES.apply_to_photos(folder, photos, preset), 2)
        self.assertEqual(ES.apply_to_photos(folder, photos, preset), 2)
        self.assertEqual(len(EE.load(folder, photos[0])["layers"]), 1)   # no se duplica


class ViewTest(unittest.TestCase):
    def test_view(self):
        import edits
        import edits_smart_ui as ESU
        QE.app()
        with tempfile.TemporaryDirectory() as cfg, tempfile.TemporaryDirectory() as folder:
            orig = os.path.join(cfg, "foto.png")
            png(orig, (10, 20, 30))
            v = edits.EditsView(cfg)
            v.folder, v.doc = folder, EE.new_doc()
            labels = []
            v._commit = labels.append
            lay = v.add_image(orig)
            self.assertTrue(ES.is_smart(lay))
            v.layer_id = lay["id"]
            v._show_props()
            self.assertFalse(v.smart_update.isVisibleTo(v))
            self.assertFalse(v.smart_box.head.isChecked())          # «Original enlazado» plegado
            time.sleep(0.02)
            png(orig, (200, 20, 30))
            v._show_props()
            self.assertTrue(v.smart_box.head.isChecked())           # cambió: se abre solo
            self.assertTrue(v.smart_update.isVisibleTo(v.smart_box))
            self.assertEqual(ESU.update_all(v), 1)
            self.assertIn("Actualizar objetos inteligentes", labels)
            adj = EE.add_layer(v.doc, "adjust")
            v.layer_id = adj["id"]
            ESU._ask_text = lambda *a, **k: "Contraste"
            self.assertEqual(ESU.save_layers(v)["name"], "Contraste")
            ESU._ask_choice = lambda *a, **k: 0
            self.assertEqual(ESU.apply_saved(v), 1)
            self.assertEqual(sum(l["kind"] == "adjust" for l in v.doc["layers"]), 2)
            v.shutdown()


if __name__ == "__main__":
    unittest.main()
