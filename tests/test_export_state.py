"""Lo que hay en la entrega sigue a lo decidido: rehacer lo cambiado, apartar lo descartado y no tocar lo demás (`export_state`)."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import engine as E  # noqa: E402
import export_state as ES  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.out = os.path.join(self.d, "Editadas")
        rng = np.random.default_rng(1)
        for i in range(4):
            Image.fromarray(rng.integers(60, 190, (60, 90, 3), np.uint8)).save(os.path.join(self.d, f"A{i}.jpg"))
        self.ph = E.list_photos(self.d)
        for p in self.ph:
            p.thumb = b"x"
            p.crops = {"Original": (0, 0, 1, 1), "4:5": (.2, 0, .73, 1)}
        self.st = E.Settings(sizes=["max"], ratios=["4:5"], workers=1, style_sig="deporte")

    def tearDown(self):
        shutil.rmtree(self.d, True)

    def export(self, st=None):
        """Como la ventana: lo cambiado se rehace, lo descartado se aparta."""
        st = st or self.st
        pl = ES.plan(self.ph, st, self.out)
        ES.redo(self.out, pl.all)
        moved = ES.retire(self.out, self.ph)
        return E.export_many([p for p in self.ph if p.keep], st, self.out), moved

    def jpg(self, i, *sub):
        return os.path.join(self.out, *(sub or ("Entrega", "Color")), f"A{i}.jpg")


class Changes(Base):
    def test_nothing_changed_nothing_done(self):
        self.assertEqual(self.export()[0], 8)
        self.assertEqual(self.export(), (0, []))
        # lo que se calcula solo (curva, recorte automático, hilos, ZIP) no obliga a rehacer
        self.ph[0].ev, self.ph[1].best = 0.4, "4:5"
        self.st.style, self.st.workers, self.st.archive_originals, self.st.write_xmp = {"lut": [1, 2], "contrast": .3}, 2, False, False
        self.assertEqual(self.export(), (0, []))

    def test_each_decision_redoes_only_its_photo(self):
        self.export()
        for change in (lambda p: (setattr(p, "best", "4:5"), p.hand.update(best=True)), lambda p: setattr(p, "look", "Vintage"),
                       lambda p: (p.crops.update({E.CUSTOM_CROP: (0, 0, .5, .5)}), setattr(p, "best", E.CUSTOM_CROP)),
                       lambda p: p.crops.update({E.CUSTOM_CROP: (0, 0, .5, .6)}), lambda p: p.hand.update(ev=.5), lambda p: p.hand.update(angle=2.0),
                       lambda p: setattr(p, "bokeh", E.BOKEH_NONE)):
            change(self.ph[2])
            self.assertEqual([p.name for p in ES.plan(self.ph, self.st, self.out).photos], ["A2"])
            self.assertGreater(self.export()[0], 0)
            self.assertEqual(self.export()[0], 0)

    def test_favourite_is_not_a_change(self):
        self.export()
        self.ph[0].fav = True
        self.assertEqual(self.export()[0], 0)

    def test_session_setting_asks(self):
        self.export()
        st = E.replace_style(self.st, {})
        st.quality = 70
        pl = ES.plan(self.ph, st, self.out)
        self.assertEqual((len(pl.settings), pl.photos), (4, []))
        self.assertIn("Todas las fotos", ES.question(pl, 4))
        self.assertEqual(ES.question(ES.plan(self.ph, self.st, self.out), 4), "")
        st.sizes = ["1080"]                                  # la entrega cambia de tamaño: se pregunta igual
        self.assertEqual(len(ES.plan(self.ph, st, self.out).settings), 4)
        st = E.replace_style(self.st, {})
        st.style_sig = ""                                    # la exporta otro módulo: no se compara
        st.quality = 70
        self.assertEqual(ES.plan(self.ph, st, self.out).all, [])

    def test_missing_jpg_comes_back(self):
        self.export()
        os.remove(self.jpg(1))
        self.assertGreater(self.export()[0], 0)
        self.assertTrue(os.path.exists(self.jpg(1)))

    def test_discarded_leaves_the_delivery_and_comes_back(self):
        self.export()
        os.makedirs(os.path.join(self.out, "Personas", "Ana"))
        shutil.copy2(self.jpg(0), os.path.join(self.out, "Personas", "Ana", "A0.jpg"))
        self.ph[0].keep = False
        n, moved = self.export()
        self.assertEqual((n, len(moved)), (0, 3))
        self.assertFalse(os.path.exists(self.jpg(0)))
        self.assertTrue(os.path.exists(self.jpg(0, "Retiradas", "Entrega", "Color")))
        self.assertEqual(sorted(ES.gone_from_delivery(self.out)),
                         [os.path.join("Entrega", "Color", "A0.jpg"), os.path.join("Formatos", "4x5", "A0_4x5_max.jpg")])
        self.assertTrue(os.path.exists(self.ph[0].path))     # el original, en su sitio
        self.ph[0].keep = True
        self.assertGreater(self.export()[0], 0)
        self.assertTrue(os.path.exists(self.jpg(0)))
        self.assertEqual(ES.gone_from_delivery(self.out), [])

    def test_rescued_original_comes_back_from_discarded(self):
        self.ph[0].keep = False
        self.assertEqual(E.move_discards(self.ph, self.d), 1)
        self.assertFalse(os.path.exists(self.ph[0].path))
        self.assertEqual(E.bring_back(self.ph, self.d), 0)   # sigue descartada
        self.ph[0].keep = True
        self.assertEqual(E.bring_back(self.ph, self.d), 1)
        self.assertGreater(self.export()[0], 0)
        self.assertTrue(os.path.exists(self.jpg(0)))
        self.assertEqual(E.bring_back(self.ph, self.d), 0)

    def test_a_delivered_photo_is_never_discarded_on_its_own(self):
        for p, sharp in zip(self.ph, (.010, .012, .030, .031)):
            p.sharp = sharp
        rest = [E.Photo(os.path.join(self.d, f"B{i}.jpg"), name=f"B{i}", thumb=b"x", sharp=.031) for i in range(4)]
        self.export()
        for p in self.ph + rest:                             # al reabrir solo quedan las buenas: la media sube
            p.dhash = hash(p.name) & (2 ** 64 - 1)
        E.cull(self.ph + rest, E.Settings(cull_dupes=False))
        self.assertFalse(self.ph[0].keep)
        self.assertEqual(ES.keep_delivered(self.ph + rest, self.out), 2)
        self.assertTrue(all(p.keep for p in self.ph))
        self.ph[1].keep, self.ph[1].reviewed = False, True   # la descarta una persona
        self.assertEqual(ES.keep_delivered(self.ph, self.out), 0)
        self.export()
        self.ph[1].reviewed = False                          # ya retirada: no cuenta como entregada
        self.assertEqual(ES.keep_delivered(self.ph, self.out), 0)

    def test_discarded_are_listed_again_on_reopening(self):
        import cv2
        wd = os.path.join(self.out, ".phootflow")
        for p in self.ph:
            p.thumb = cv2.imencode(".jpg", np.full((20, 30, 3), 90, np.uint8))[1].tobytes()
        E.save_session(self.ph, self.st, wd)
        self.ph[0].keep = False
        E.move_discards(self.ph, self.d)
        gone = os.path.join(self.d, "Descartadas")
        shutil.copy2(os.path.join(self.d, "A1.jpg"), os.path.join(gone, "otra.jpg"))        # ajena a la sesión: ni se mira
        shutil.copy2(os.path.join(self.d, "A1.jpg"), os.path.join(gone, "A1.jpg"))          # también está en la carpeta: manda esa
        self.assertEqual(len(E.list_photos(self.d)), 3)      # los demás módulos, como siempre
        ph = E.list_photos(self.d, wd)
        self.assertEqual([p.name for p in ph], ["A1", "A2", "A3", "A0"])
        self.assertEqual([E.is_apart(p) for p in ph], [False] * 3 + [True])
        self.assertEqual(E.load_session(ph, self.st, wd), 4)                                # sin analizar otra vez
        E.still_apart(ph)
        self.assertEqual([p.keep for p in ph], [True] * 3 + [False])
        self.assertEqual((E.move_discards(ph, self.d), E.bring_back(ph, self.d)), (0, 0))
        ph[3].keep = ph[3].reviewed = True
        E.still_apart(ph)
        self.assertEqual((ph[3].keep, E.bring_back(ph, self.d)), (True, 1))
        self.assertEqual(ph[3].path, os.path.join(self.d, "A0.jpg"))
        self.assertTrue(os.path.exists(ph[3].path))

    def test_unreadable_is_not_a_discard(self):
        bad = self.ph[1]
        bad.error, bad.keep = "no se puede leer", False
        self.assertEqual((E.move_discards(self.ph, self.d), E.discard_files(self.ph, self.d)), (0, []))
        bad.reviewed = True                                  # la descarta una persona
        self.assertEqual(E.move_discards(self.ph, self.d), 1)

    def test_saving_never_recreates_a_moved_session(self):
        import session_presets as SP
        wd = os.path.join(self.d, "Editadas", ".phootflow")
        E.save_review(self.ph, wd, {})
        new = self.d + "-otra"
        shutil.move(self.d, new)
        self.addCleanup(shutil.rmtree, new, True)
        for save in (lambda: E.save_review(self.ph, wd, {}), lambda: E.save_session(self.ph, self.st, wd), lambda: SP.save_for_session(wd, {})):
            self.assertRaises(E.FolderGone, save)
        self.assertFalse(os.path.exists(self.d))

    def test_a_format_no_longer_made_is_retired(self):
        self.export()
        st = E.replace_style(self.st, {})
        st.ratios = []
        self.export(st)
        self.assertEqual(os.listdir(os.path.join(self.out, "Formatos", "4x5")), [])
        self.assertEqual(len(os.listdir(os.path.join(self.out, "Retiradas", "Formatos", "4x5"))), 4)

    def test_what_someone_retouched_outside_is_kept(self):
        self.export()
        with open(self.jpg(3), "ab") as f:
            f.write(b"retocada fuera")
        with open(self.jpg(3), "rb") as f:
            mine = f.read()
        self.assertEqual(self.export()[0], 0)                # sin cambios en PhootFlow no se toca
        self.ph[3].look = "Vintage"
        self.export()
        with open(self.jpg(3, "Retiradas", "Entrega", "Color"), "rb") as f:
            self.assertEqual(f.read(), mine)

    def test_session_from_an_older_version(self):
        self.export()
        os.remove(ES._path(self.out))
        self.assertEqual(self.export()[0], 0)                # sin ficha no se rehace nada
        self.assertEqual(ES.adopt(self.ph, self.st, self.out), 4)
        self.ph[1].look = "Vintage"
        self.assertEqual([p.name for p in ES.plan(self.ph, self.st, self.out).photos], ["A1"])
        with open(ES._path(self.out), "w", encoding="utf-8") as f:
            f.write("{roto")
        self.assertEqual(ES.adopt(self.ph, self.st, self.out), 4)

    def test_cancelled_redo_goes_on_next_time(self):
        self.export()
        for p in self.ph:
            p.look = "Vintage"
        ES.redo(self.out, ES.plan(self.ph, self.st, self.out).all)
        n = [0]

        def stop():
            n[0] += 1
            return n[0] > 2
        E.export_many(self.ph, self.st, self.out, cancelled=stop)
        left = {p.name for p in self.ph} - {os.path.splitext(x)[0] for x in E.exported_names(self.out)}
        self.assertTrue(left)
        self.assertGreater(self.export()[0], 0)
        self.assertEqual(self.export()[0], 0)

    def test_studio_retouch_removed_later(self):
        self.export()
        ES.others(self.out, [self.ph[0]], "studio")
        self.assertEqual(ES.undone(self.out, self.ph, {"A0.jpg"}), [])
        self.assertEqual(ES.undone(self.out, self.ph, set()), [self.ph[0]])

    def test_moved_folder_keeps_the_analysis(self):
        wd = os.path.join(self.out, ".phootflow")
        os.makedirs(os.path.join(wd, "previas"))
        for p in self.ph:
            p.preview_path = os.path.join(wd, "previas", p.name + ".jpg.prev.jpg")
            shutil.copy2(p.path, p.preview_path)
        E.save_session(self.ph, self.st, wd)
        new = self.d + "-movida"
        shutil.move(self.d, new)
        self.addCleanup(shutil.rmtree, new, True)
        ph = E.list_photos(new)
        self.assertEqual(E.load_session(ph, self.st, os.path.join(new, "Editadas", ".phootflow")), 4)
        self.assertTrue(all(p.preview_path.startswith(new) for p in ph))


class Cloud(Base):
    def test_discarded_is_taken_out_of_drive_and_of_the_synced_folder(self):
        from collab.transport import events as CTE
        from tests.fake_drive import FakeDrive
        cfg = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, cfg, True)
        self.export()
        drv = FakeDrive()
        tree = [(r, f) for r, _d, fs in os.walk(os.path.join(self.out, "Entrega")) for f in fs]
        CTE.publish_session(drv, "Sesión", self.out, tree, cfg_dir=cfg)
        self.assertEqual(CTE.withdraw_retired(drv, cfg, self.out, ES.gone_from_delivery(self.out)), "")
        self.ph[0].keep = False
        self.export()
        with mock.patch.object(drv, "trash", wraps=drv.trash) as t:
            said = CTE.withdraw_retired(drv, cfg, self.out, ES.gone_from_delivery(self.out))
        self.assertIn("1 archivo", said)
        self.assertEqual(t.call_count, 1)
        self.assertEqual(CTE.withdraw_retired(drv, cfg, self.out, ES.gone_from_delivery(self.out)), "")

    def test_synced_folder_drops_it_too_and_says_when_it_cannot(self):
        import app as A
        from storage.providers import local as LO
        A.make_app()
        cloud = os.path.join(self.d, "..", os.path.basename(self.d) + "-nube")
        os.makedirs(cloud)
        self.addCleanup(shutil.rmtree, cloud, True)
        there = os.path.join(cloud, os.path.basename(self.d), "Editadas", "Entrega", "Color")

        def upload(trash):
            w = A.Worker("export", self.ph, self.st, self.d, self.out, {"kind": 2, "folder": cloud})
            w.held_note = ""
            with mock.patch.object(w, "delivery_privacy", lambda tree: tree), \
                    mock.patch.object(LO.LocalProvider, "trash", trash):
                w.upload(None)
            return w.held_note
        real = LO.LocalProvider.trash

        def gone(prov, path):                                # como la Papelera, sin usar la de Windows
            prov._trash = lambda paths: [os.remove(p) for p in paths]
            real(prov, path)

        def cannot(prov, path):
            raise PermissionError("en uso")
        self.export()
        self.assertEqual((upload(gone), len(os.listdir(there))), ("", 4))
        self.ph[0].keep = False
        self.export()
        self.assertIn("siguen en la carpeta sincronizada", upload(cannot))
        self.assertEqual(upload(gone), "")
        self.assertEqual(sorted(os.listdir(there)), ["A1.jpg", "A2.jpg", "A3.jpg"])


if __name__ == "__main__":
    unittest.main()
