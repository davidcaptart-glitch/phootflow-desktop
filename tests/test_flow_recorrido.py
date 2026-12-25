"""Recorrido de FLOW con la ventana real (FlowView): álbum de 40 páginas de laboratorio, catálogo con CSV, revista
con texto enlazado y notas al pie, y lona. Crear, cerrar y reabrir, deshacer, revisión previa, PDF y compartir con
Drive simulado. Fotos sintéticas pequeñas; el PDF, de unas páginas (el completo se mide aparte)."""
import os
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._qt_env  # noqa: F401,E402
from PySide6.QtWidgets import QApplication  # noqa: E402

APP = QApplication.instance() or QApplication([])

import numpy as np  # noqa: E402
import cv2  # noqa: E402

import flow  # noqa: E402
import flow_albums as FAL  # noqa: E402
import flow_albums_ui as FAU  # noqa: E402
import flow_assets as FA  # noqa: E402
import flow_merge as MG  # noqa: E402
import flow_model as FM  # noqa: E402
import flow_notes as FN  # noqa: E402
import flow_render as FR  # noqa: E402
import flow_share as SH  # noqa: E402
import flow_store as FS  # noqa: E402
import flow_story as ST  # noqa: E402
import flow_text as FT  # noqa: E402
import production as PR  # noqa: E402
from tests.test_flow_share import FakeDrive  # noqa: E402


def _photos(d, n):
    os.makedirs(d, exist_ok=True)
    rng = np.random.default_rng(3)
    out = []
    for i in range(n):
        w, h = (600, 400) if i % 3 else (400, 600)
        img = np.zeros((h, w, 3), np.uint8)
        img[:] = rng.integers(40, 200, 3)
        cv2.circle(img, (w // 2, h // 2), min(w, h) // 3, tuple(int(x) for x in rng.integers(0, 255, 3)), -1)
        p = os.path.join(d, f"foto_{i:03d}.jpg")
        cv2.imwrite(p, img)
        out.append(p)
    return out


class RecorridoTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.cfg = os.path.join(cls.tmp, "cfg")
        os.makedirs(cls.cfg)
        cls.ph = _photos(os.path.join(cls.tmp, "fotos"), 30)
        cls.v = flow.FlowView(cls.cfg)
        cls.v.resize(1400, 900)
        cls.v.show()
        APP.processEvents()
        lab = PR.normalize_profile({"id": "lab", "name": "Laboratorio de prueba", "bleed_mm": 5, "safe_mm": 10,
                                    "paper": {"leaf_mm": 0.6}, "binding": {"board_mm": 2.5, "wrap_mm": 15}})
        FAL.set_album(lab, {"id": "a30", "name": "30×30", "w_mm": 300, "h_mm": 300, "min_pages": 20,
                            "max_pages": 80, "step": 2, "price": {"base": 90, "base_pages": 20, "per_step": 4}})
        cls.lab = cls.v.profiles.save(lab)

    @classmethod
    def tearDownClass(cls):
        cls.v.close()
        cls.v.deleteLater()
        APP.processEvents()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def _reopen(self):
        v = self.v
        v.save_now()
        p = v.path
        v.go_home()
        v.open_path(p)
        return v.doc

    def test_0_save_asks_for_the_backup(self):
        """Guardar un documento pide la copia de seguridad (storage.hooks.after_save) con su cfg_dir; el
        autoguardado no; y si la copia falla, el guardado sigue."""
        import storage.hooks as SHK
        doc = FM.new_document("Copia", FM.MULTIPAGE, "Álbum 30×30 cm", pages=1)
        with mock.patch.object(SHK, "after_save") as hook:
            p = FS.save(self.cfg, doc)
            FS.autosave(self.cfg, doc)
        hook.assert_called_once_with([p], "flow", cfg_dir=self.cfg)
        with mock.patch.object(SHK, "after_save", side_effect=RuntimeError("sin red")):
            self.assertEqual(FS.save(self.cfg, doc), p)
        self.assertTrue(os.path.exists(p))

    def test_1_album(self):
        v = self.v

        def pick40(d):
            d.findChildren(flow.QSpinBox)[0].setValue(40)
            return True
        doc = FAU.new_album(v, accept=pick40)
        self.assertEqual(len(doc["pages"]), 40)
        recs = [FA.asset_record(p, "file") for p in self.ph]
        info = ST.build(v.doc, recs, at=0, density="fit")
        v.commit("Maquetar con fotos")
        v.refresh_pages()
        self.assertEqual(len(v.doc["pages"]), 40)               # usa las páginas del álbum, no añade
        used = sum(1 for pg in v.doc["pages"] for e in pg["elements"] if e.get("type") == "image" and e.get("path"))
        self.assertEqual(used, 30)
        self.assertGreater(info["reused"], 15)
        PR.add_cover(v.doc, FAL.album_profile(self.lab, "a30"))
        v.commit("Cubierta")
        v.refresh_pages()
        self.assertTrue(v.doc["pages"][0].get("cover"))
        self.assertEqual(FAL.doc_issues(v.doc, FAL.album(self.lab, "a30")), [])
        # deshacer y rehacer sin volver a pintar las miniaturas de las páginas que no cambian
        n0 = len(v.doc["pages"])
        with mock.patch.object(FR, "thumbnail", wraps=FR.thumbnail) as th:
            t = time.perf_counter()
            v.undo()
            v.redo()
            dt = time.perf_counter() - t
        self.assertEqual(len(v.doc["pages"]), n0)
        self.assertLessEqual(th.call_count, 4, "deshacer vuelve a pintar todas las miniaturas")
        self.assertLess(dt, 2.0)
        lst = v.pages_list
        self.assertEqual(lst.count(), n0)
        self.assertTrue(all(not lst.item(k).icon().isNull() for k in range(lst.count())))   # todas con miniatura
        iss = PR.preflight(v.doc, v._profile(), v.cache, "pdf")
        errs = [i for i in iss if i["level"] == PR.ERROR]
        self.assertEqual({i["code"] for i in errs}, {"dpi"})       # solo las fotos de prueba, de 600 px
        self.assertEqual(len(errs), 30)
        pdf = os.path.join(self.tmp, "album.pdf")
        PR.export_print_pdf(v.doc, pdf, v.cache, v._profile(), pages=[0, 1, 2])
        info = PR.inspect_pdf(pdf)
        self.assertEqual(info["pages"], 3)
        q = FAL.quote(self.lab, "a30", 40, 2)
        self.assertTrue(q["ok"])
        self.assertEqual(q["subtotal"], 2 * (90 + 10 * 4))
        doc = self._reopen()
        self.assertEqual(len(doc["pages"]), 41)
        self.assertEqual(PR.spec(doc)["album"], "a30")
        # compartir una revisión con Drive simulado (3 páginas)
        fake = FakeDrive()
        fake.connected = lambda: True
        v._gdrive = fake
        s = SH.new_share(v.doc, "review", "Revisión del álbum")
        items = SH.review_items(v.doc)[:3]
        paths = v._render_share(s, items)
        SH.publish(fake, s, items, lambda it: paths[it["key"]])
        v._share_changed(s)
        self.assertEqual(len([f for f in fake.files.values() if not f.get("folder")]), 3)
        self.assertFalse(v.hist.dirty())

    def test_2_catalog_csv(self):
        v = self.v
        csvp = os.path.join(self.tmp, "productos.csv")
        with open(csvp, "w", encoding="utf-8") as f:
            f.write("Nombre;Precio;Foto\n")
            for k in range(12):
                f.write(f"Producto {k + 1};{10 + k},50 €;{os.path.basename(self.ph[k])}\n")
        tpl = PR.new_print_document("Catálogo A4 horizontal", pages=1, name="Plantilla")
        v.load_doc(tpl, FS.doc_path(self.cfg, tpl["id"]))
        fr = FM.add_frame(v.doc, 0, 40, 40, 1000, 700)
        fr["field"] = "Foto"
        FM.add_text(v.doc, 0, "{{Nombre}}", "title", x=40, y=760, w=1000, h=120)
        FM.add_text(v.doc, 0, "{{Precio}}", "body", x=40, y=900, w=1000, h=80)
        v.commit("Plantilla")
        cols, rows = MG.read_table(csvp)
        self.assertEqual(cols, ["Nombre", "Precio", "Foto"])
        out, warns = MG.merge(v.doc, rows, os.path.dirname(self.ph[0]), cols=2, grid_rows=3, name="Catálogo")
        self.assertEqual(warns, [])
        v.load_doc(out, FS.doc_path(self.cfg, out["id"]))
        v.save_now()
        self.assertEqual(len(v.doc["pages"]), 2)
        texts = [e.get("text", "") for pg in v.doc["pages"] for e in pg["elements"] if e.get("type") == "text"]
        self.assertIn("Producto 12", texts)
        self.assertIn("21,50 €", texts)
        imgs = [e for pg in v.doc["pages"] for e in pg["elements"] if e.get("type") == "image"]
        self.assertTrue(all(e.get("path") for e in imgs))
        doc = self._reopen()
        self.assertEqual(len(doc["pages"]), 2)
        PR.export_print_pdf(doc, os.path.join(self.tmp, "catalogo.pdf"), v.cache, v._profile())
        self.assertEqual(PR.inspect_pdf(os.path.join(self.tmp, "catalogo.pdf"))["pages"], 2)

    def test_3_magazine_story_notes(self):
        v = self.v
        md = os.path.join(self.tmp, "articulo.md")
        with open(md, "w", encoding="utf-8") as f:
            f.write("# Un día en la feria\n\n")
            for k in range(30):
                f.write(f"Párrafo {k + 1}. " + "La feria abre temprano y los puestos se llenan de gente. " * 10
                        + "\n\n")
        rev = PR.new_print_document("Revista A4", pages=2, name="Revista")
        v.load_doc(rev, FS.doc_path(self.cfg, rev["id"]))
        with mock.patch.object(flow.QMessageBox, "information"):
            v.place_text_file(md)
        s = next(iter(FT.stories(v.doc).values()))
        self.assertGreater(len(s["frames"]), 2)                    # sigue en marcos enlazados de varias páginas
        self.assertFalse(s.get("overflow"))
        n_frames = len(s["frames"])
        for k, at in enumerate((150, 1800, 5000)):
            FN.add_note(v.doc, s["id"], at, f"Nota número {k + 1}.")
        FT.reflow(v.doc)
        v.commit("Notas")
        self.assertEqual([n for n, _, _ in FN.notes_list(FT.stories(v.doc)[s["id"]])], [1, 2, 3])
        v.undo()
        self.assertEqual(FN.notes_list(FT.stories(v.doc)[s["id"]]), [])
        v.redo()
        self.assertEqual(len(FN.notes_list(FT.stories(v.doc)[s["id"]])), 3)
        doc = self._reopen()
        s2 = FT.stories(doc)[s["id"]]
        self.assertEqual(len(FN.notes_list(s2)), 3)
        self.assertGreaterEqual(len(s2["frames"]), n_frames)
        self.assertEqual(FN.orphans(s2), [])
        notes_on_pages = [e for pg in doc["pages"] for e in pg["elements"] if e.get("fn_of")]
        self.assertTrue(notes_on_pages)
        iss = PR.preflight(doc, v._profile(), v.cache, "pdf")
        self.assertEqual(PR.summary(iss)[PR.ERROR], 0, [i["message"] for i in iss if i["level"] == PR.ERROR])
        PR.export_print_pdf(doc, os.path.join(self.tmp, "revista.pdf"), v.cache, v._profile(), pages=[0, 1])

    def test_4_banner(self):
        v = self.v

        def lona(d):
            d.findChildren(flow.QComboBox)[1].setCurrentText("Lona PVC 300×100")
            return True
        v.new_print_document("Rotulación y gran formato", accept=lona)
        self.assertEqual(PR.spec(v.doc)["product"], "Lona PVC 300×100")
        self.assertEqual(PR.spec(v.doc)["scale"], 10.0)
        FM.add_frame(v.doc, 0, 0, 0, v.doc["w"], v.doc["h"], path=self.ph[0])
        PR.add_hem(v.doc, 0, 30)
        sp = PR.signage_settings(v._profile())
        PR.add_eyelets(v.doc, 0, sp["eyelet_d_mm"], sp["eyelet_inset_mm"], sp["eyelet_every_mm"])
        v.commit("Acabados")
        iss = PR.preflight(v.doc, v._profile(), v.cache, "pdf")
        self.assertTrue(any(i["code"] == "dpi" and i["level"] == PR.ERROR for i in iss))   # 600 px en 3 m
        v.undo()
        self.assertFalse(PR.tech_elements(v.doc, 0))
        v.redo()
        self.assertTrue(PR.tech_elements(v.doc, 0))
        doc = self._reopen()
        self.assertTrue(PR.tech_elements(doc, 0))
        PR.export_print_pdf(doc, os.path.join(self.tmp, "lona.pdf"), v.cache, v._profile())
        self.assertEqual(PR.inspect_pdf(os.path.join(self.tmp, "lona.pdf"))["pages"], 1)


if __name__ == "__main__":
    unittest.main()
