"""Fotos para tiendas de PRODUCT STUDIO (`product.shop`, D-332). Imágenes sintéticas; nada se sube a ninguna tienda."""
import json
import os
import shutil
import tempfile
import unittest

import cv2
import numpy as np

import tests._qt_env  # noqa: F401

import product.cutout as C  # noqa: E402
import product.model as PM  # noqa: E402
import product.scene as SC  # noqa: E402
import product.shop as SH  # noqa: E402


def photo(path, size=(1400, 1000)):
    h, w = size
    img = np.full((h, w, 3), (236, 232, 226), np.uint8)
    cv2.rectangle(img, (w // 2 - 120, h // 6), (w // 2 + 120, h - h // 8), (40, 90, 170), -1)
    cv2.putText(img, "ALBA", (w // 2 - 90, h // 2), cv2.FONT_HERSHEY_SIMPLEX, 2, (250, 250, 250), 5)
    cv2.imencode(".png", img[..., ::-1])[1].tofile(path)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.cfg = os.path.join(self.dir, "cfg")
        self.folder = os.path.join(self.dir, "Fotos")
        self.src = os.path.join(self.dir, "sérum.png")
        photo(self.src)
        self.doc = PM.new_project("Alba", "cosmetica", self.folder)
        self.p = PM.add_product(self.doc, "Sérum facial", sku="ALB-SER-30")
        im = PM.import_photos(self.doc, self.p["id"], [self.src], role="principal")[0]
        self.cut = C.save(self.doc, self.p["id"], im["id"], {"method": "classic"})[0]
        SC.save(self.doc, self.p["id"], self.cut["id"], {"background": "gris_estudio"})

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class ProfilesTest(unittest.TestCase):
    def test_sources_and_dates(self):
        st = SH.stores()
        for s in st.values():
            if not s.get("own"):
                self.assertTrue(s["url"].startswith("https://"), s["id"])
                self.assertEqual(s["checked"], "2026-12-23")
        self.assertIn("Sin comprobar", SH.checked_text(st["amazon"]), "Amazon no se pudo leer: se ve")
        self.assertEqual(SH.unverified(st["shopify"]), [])
        self.assertIn("proporción", SH.unverified(st["instagram"]))

    def test_user_profile_wins(self):
        with tempfile.TemporaryDirectory() as cfg:
            SH.save_store(cfg, {"id": "woocommerce", "long_px": 900})
            s = SH.stores(cfg)["woocommerce"]
            self.assertEqual(s["long_px"], 900)
            self.assertEqual(s["name"], "WooCommerce")


class NamesAndFitTest(Base):
    def test_names(self):
        self.assertEqual(SH.file_name(self.p, "principal"), "ALB-SER-30_principal.jpg")
        self.assertIn("{foto}", SH.name_error("{referencia}"))
        self.assertTrue(SH.name_error("{foto}"))
        self.assertTrue(SH.name_error("{precio} {foto} {producto}"))
        with self.assertRaises(ValueError):
            SH.set_name_pattern(self.doc, "hola")
        before = SH.plan(self.doc, ["shopify"], ("principal",), self.cfg)[0]
        st = SH.load_state(self.doc)
        first = SH.write(self.doc, before, SH.make(self.doc, before, self.cfg), st)
        SH.save_state(self.doc, st)
        SH.set_name_pattern(self.doc, "{producto} / {tienda} - {foto}")
        jobs = SH.plan(self.doc, ["shopify", "etsy"], ("principal",), self.cfg)
        self.assertEqual(os.path.basename(jobs[1]["dest"]), "Sérum facial Etsy - principal.jpg")
        self.assertEqual(SH.target(self.doc, jobs[0], SH.load_state(self.doc)), first)     # la guardada, su nombre

    def test_same_name_never_overwrites(self):
        """Dos productos con la misma referencia: la segunda foto pisaba la primera."""
        q = PM.add_product(self.doc, "Otro", sku="ALB-SER-30")
        st = SH.load_state(self.doc)
        a = SH.plan(self.doc, ["shopify"], ("principal",), self.cfg)[0]
        one = SH.write(self.doc, a, SH.make(self.doc, a, self.cfg), st)
        self.assertNotEqual(SH.target(self.doc, dict(a, pid=q["id"]), st), one)

    def test_fit(self):
        """«Encajarlo»: el producto pegado al borde queda dentro, idéntico, y la escena no cambia."""
        im = PM.image(self.doc, self.p["id"], self.cut["id"])
        im["scene"] = dict(im["scene"], x=0.0, floor=1.0, scale=0.98)
        scene = json.dumps(im["scene"], sort_keys=True)
        job = next(j for j in SH.plan(self.doc, ["instagram"], ("secundaria",), self.cfg))
        r = SH.make(self.doc, job, self.cfg)
        self.assertIn("fits", [c["key"] for c in SH.review(r)])
        self.assertFalse(SH.can_save(SH.review(r)))
        sig = r["src_sig"]
        SH.set_fitted(self.doc, job)
        r = SH.make(self.doc, job, self.cfg)
        checks = {c["key"]: c["level"] for c in SH.review(r)}
        self.assertNotIn("fits", checks)
        self.assertEqual(checks["fidelity"], "ok")
        self.assertTrue(SH.can_save(SH.review(r)))
        self.assertNotEqual(r["src_sig"], sig)
        self.assertEqual(json.dumps(im["scene"], sort_keys=True), scene)
        wide = SH.fit_settings(np.full((100, 900, 4), 255, np.uint8), dict(im["scene"], aspect="4:5"))
        lay = SC.layout(100, 900, wide)
        self.assertGreater(lay["x0"], 0)
        self.assertLess(lay["x0"] + 900, lay["w"])


class ShopTest(Base):
    def test_plan_several_stores_and_aspects(self):
        jobs = SH.plan(self.doc, ["amazon", "shopify", "instagram"], cfg=self.cfg)
        got = {(j["store"], j["role"]) for j in jobs}
        self.assertIn(("amazon", "principal"), got)
        self.assertNotIn(("amazon", "secundaria"), got, "Amazon: solo la principal")
        self.assertIn(("instagram", "secundaria"), got)
        self.assertTrue(all(j["dest"].endswith(".jpg") and "ALB-SER-30" in j["dest"] for j in jobs))
        sizes = {}
        for j in jobs:
            res = SH.make(self.doc, j, self.cfg)
            sizes[j["store"]] = res["img"].shape[:2]
            checks = SH.review(res)
            self.assertTrue(SH.can_save(checks), (j, checks))
            if j["role"] != "detalle":
                self.assertEqual(next(c for c in checks if c["key"] == "fidelity")["level"], "ok")
        self.assertEqual(sizes["instagram"][1] * 5, sizes["instagram"][0] * 4)

    def test_principal_white_and_small_warning(self):
        job = next(j for j in SH.plan(self.doc, ["amazon"], cfg=self.cfg))
        res = SH.make(self.doc, job, self.cfg)
        checks = {c["key"]: c for c in SH.review(res)}
        self.assertEqual(checks["white"]["level"], "ok")
        self.assertEqual(checks["size"]["level"], "warn", "1400 px: más pequeña de lo pedido; no se amplía")
        self.assertLessEqual(max(res["img"].shape[:2]), 2000)

    def test_changed_product_blocks(self):
        job = next(j for j in SH.plan(self.doc, ["web"], roles=["secundaria"], cfg=self.cfg))
        res = SH.make(self.doc, job, self.cfg)
        self.assertTrue(SH.can_save(SH.review(res)))
        h, w = res["img"].shape[:2]
        res["img"][h // 2 - 5:h // 2 + 5, w // 2 - 5:w // 2 + 5] = (255, 0, 0)    # algo toca el producto
        checks = SH.review(res)
        self.assertFalse(SH.can_save(checks), "si el producto cambia, no se guarda")

    def test_batch_resume_never_overwrites_and_outdated(self):
        jobs = SH.plan(self.doc, ["shopify", "ebay"], cfg=self.cfg)
        foreign = jobs[0]["dest"]
        os.makedirs(os.path.dirname(foreign), exist_ok=True)
        with open(foreign, "wb") as f:
            f.write(b"de otro programa")
        b = SH.Batch(self.doc, jobs, self.cfg)
        b.run(progress=lambda d, t, j: d == 2 and b.cancel())
        self.assertEqual(SH.Batch.pending(self.doc), len(jobs) - 2)
        b2 = SH.Batch(self.doc, None, self.cfg)          # reanudar
        b2.run()
        self.assertEqual(SH.Batch.pending(self.doc), 0)
        with open(foreign, "rb") as f:
            self.assertEqual(f.read(), b"de otro programa", "nunca pisa lo que no hizo PhootFlow")
        st = SH.load_state(self.doc)
        self.assertTrue(st["made"][SH._key(jobs[0])]["path"].endswith("-2.jpg"))
        self.assertEqual(SH.outdated(self.doc), [])
        self.cut["scene"]["background"] = "blanco"
        self.assertTrue(SH.outdated(self.doc), "la escena cambió: avisa")
        rows = SH.csv_rows(self.doc)
        self.assertEqual(rows[0][0], "producto")
        self.assertEqual(len(rows) - 1, len(jobs))

    def test_missing(self):
        p = PM.add_product(self.doc, "Aceite")
        self.assertEqual(SH.missing(self.doc, p["id"], ["principal"]), ["Falta el recorte"])


class CatalogTest(Base):
    def test_catalog_in_flow_and_scene_to_all(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])          # el maquetado de FLOW mide el texto con Qt
        import product.catalog as CT
        import flow_store as FS
        p2 = PM.add_product(self.doc, "Aceite", sku="ALB-ACE")
        done, skipped = CT.apply_scene(self.doc, {"background": "negro", "reflect": 40})
        self.assertEqual(len(done), 1)
        self.assertEqual(skipped, ["Aceite: falta el recorte"])
        SH.Batch(self.doc, SH.plan(self.doc, ["web"], ["principal"], self.cfg), self.cfg).run()
        self.assertIn(os.sep + SH.TIENDA + os.sep, CT.photo_for(self.doc, self.p))
        path, warns = CT.build(self.cfg, self.doc)
        out = FS.read(path) if hasattr(FS, "read") else json.load(open(path, encoding="utf-8"))
        self.assertEqual(len(out["pages"]), 1, "dos productos en una página de 2 × 2")
        self.assertTrue(any("Aceite" in w for w in warns))
        self.assertTrue(p2)


class PageTest(Base):
    def test_scene_retouched_in_edits(self):
        """Lo que retocas en Edits sobre la escena llega a la tienda, y lo guardado antes se avisa."""
        job = next(j for j in SH.plan(self.doc, ["instagram"]) if j["role"] == "secundaria")
        before = SH.make(self.doc, job)
        SH.keep(self.doc, job, before)
        self.assertEqual(SH.outdated(self.doc), [])
        path = PM.image_path(self.doc, PM.derived(self.doc, self.p["id"], self.cut["id"], "scene")[0])
        import studio_engine as SE
        SE.save(os.path.dirname(path), path, dict(SE.DEFAULTS, exposure=-1.5))
        after = SH.make(self.doc, job)
        self.assertEqual(after["img"].shape[0] * 4, after["img"].shape[1] * 5)
        self.assertLess(after["img"].mean(), before["img"].mean() - 10)
        checks = SH.review(after)
        self.assertIn("retouched", [c["key"] for c in checks])
        self.assertTrue(SH.can_save(checks))
        self.assertEqual(len(SH.outdated(self.doc)), 1)

    def test_page_review_and_batch(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from product import shop_ui as SHU

        from product.work import WorkMixin

        class View(WorkMixin):
            doc, cfg = self.doc, self.cfg
        pg = SHU.ShopPage(View())
        pg.refresh()
        self.assertIn("Sin comprobar", " ".join(w.toolTip() for w in pg.findChildren(type(pg.where))
                                                 if w.toolTip()))
        self.assertTrue(pg.jobs)
        pg.start_review()
        self.assertIn("1 de", pg.r_title.text())
        self.assertEqual(pg.save_all(), len(pg.jobs))
        pg.open_all()
        self.assertTrue(pg.old.isHidden())
        pg.store_checks["ebay"].setChecked(True)
        pg.run_all(wait=True)
        self.assertEqual(SH.Batch.pending(self.doc), 0)
        pg.ask_csv = lambda: os.path.join(self.dir, "lista.csv")
        self.assertTrue(os.path.exists(pg.export_csv()))
        self.assertTrue(os.path.exists(pg.catalog()))

    def test_like_the_sheet(self):
        """Lámina «ProductLuzTienda»: miniaturas, tienda propia, filtros y el botón de cada fila."""
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from product import shop_ui as SHU
        bare = PM.add_product(self.doc, "Sin recorte")
        went = []

        from product.work import WorkMixin

        class View(WorkMixin):
            doc, cfg = self.doc, self.cfg
            cutout_for = staticmethod(went.append)
        pg = SHU.ShopPage(View())
        pg.refresh()
        self.assertFalse(pg.role_pics["principal"].pixmap().isNull())
        self.assertTrue(pg.role_pics["promocional"].pixmap().isNull())
        self.assertTrue(all(not p.pixmap().isNull() for p in pg.store_pics.values()))
        dlg = SHU.StoreDialog(pg, SH.stores(self.cfg))
        self.assertFalse(dlg.b_ok.isEnabled())
        dlg.e_name.setText("Mi tienda")
        dlg.c_aspect.setCurrentText("4:5")
        dlg.s_long.setValue(1500)
        sid = pg.edit_store(dlg.profile())
        s = SH.stores(self.cfg)[sid]
        self.assertEqual((s["name"], s["aspect"], s["long_px"]), ("Mi tienda", "4:5", 1500))
        self.assertEqual(SH.checked_text(s), "Medida tuya")
        self.assertTrue(pg.store_checks[sid].isChecked())
        dlg = SHU.StoreDialog(pg, SH.stores(self.cfg))        # cambiar una de las que vienen
        dlg.c_which.setCurrentIndex(dlg.c_which.findData("woocommerce"))
        dlg.s_long.setValue(900)
        self.assertEqual(pg.edit_store(dlg.profile()), "woocommerce")
        self.assertEqual(SH.stores(self.cfg)["woocommerce"]["long_px"], 900)
        pg.open_all()
        self.assertEqual([pg.chips[k].text().split()[-1] for k in ("all", "warn", "todo")], ["2", "1", "2"])
        pg.chips["warn"].click()
        self.assertTrue(pg.row_of[self.p["id"]][0].isHidden())
        self.assertFalse(pg.row_of[bare["id"]][0].isHidden())
        pg._row_action(bare["id"], True)
        self.assertEqual(went, [bare["id"]])


if __name__ == "__main__":
    unittest.main()
